"""Isolated runtime helpers for VICE//NULL (read-only over baseline image and parent binaries).

Public-copy adaptations (see README.md): the baseline image can be built
from source in your own Modal account (``VI_CLOUD_BASE_IMAGE=source``, the
default when the manifest has no baseline image), external runtime folders
(``VIctory-NVIDIA/``, ``mandy-*/``, ``larp-*/``, ``artifacts/bin/``) are found
under ``VI_CLOUD_ASSET_PARENT``, and pinned local binaries that are not
present are skipped with a warning instead of aborting modes that do not
need them. Modes that need a missing binary fail later at launch.
"""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent
ASSET_PARENT = Path(os.environ.get("VI_CLOUD_ASSET_PARENT", ROOT.parent))
def resolve_manifest_path(root: Path) -> Path:
    configured = os.environ.get("VI_CLOUD_MANIFEST", "config/runtime_manifest.json").strip() or "config/runtime_manifest.json"
    for candidate in (root / configured, root / "config" / configured, root / Path(configured).name):
        if candidate.is_file():
            return candidate
    return root / configured


MANIFEST_PATH = resolve_manifest_path(ROOT) if modal.is_local() else Path("/root/runtime_manifest.json")
MANIFEST = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
REMOTE_BIN = "/opt/vi-cloud/bin"
PROBE_DLL = "VIctory-NVIDIA/tests/fixtures/hle-probe/target/debug/hle_probe.dll"
RUNTIME_FILES = {
    Path(relative).name: relative for relative in (
        MANIFEST["victory_executable"], PROBE_DLL,
        *(f"artifacts/bin/{name}" for name in (
            "victory_compat_probe.exe", "mesh_draw_probe.exe",
            "d3dcompiler_47.dll", "dxcompiler.dll", "dxil.dll", "dxc.exe",
        )),
    )
}


def resolve_local_asset(relative: str) -> Path:
    candidate = ROOT / relative
    if candidate.exists():
        return candidate
    parent_candidate = ASSET_PARENT / relative
    if parent_candidate.exists():
        return parent_candidate
    if relative.startswith("VIctory-NVIDIA/"):
        local = ROOT / MANIFEST.get("local_build_root", "local-builds") / "victory-nvidia" / relative.split("/", 1)[1]
        if local.is_file():
            return local
    raise FileNotFoundError(f"Could not locate read-only runtime asset: {relative}")


def base_image():
    existing = os.environ.get("VI_CLOUD_BASE_IMAGE")
    if existing and existing != "source":
        return modal.Image.from_id(existing)
    if existing == "source" or not MANIFEST.get("baseline_image"):
        # Source-built baseline (ported from the v1 launcher in the internal
        # tree): CUDA 12.4 Ubuntu 22.04 base plus native/build_modal_runtime.sh,
        # which fetches pinned Wine / DXVK / VKD3D-Proton / Vulkan-WSI builds.
        return (
            modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
            .apt_install(
                "build-essential", "cmake", "ninja-build", "pkg-config", "git", "curl",
                "autoconf", "bison", "flex", "perl", "gettext",
                "ca-certificates", "xz-utils", "zstd", "gcc-mingw-w64-x86-64", "glslang-tools",
                "libdrm-dev", "libxcb1-dev", "libxcb-shm0-dev", "libxcb-sync-dev", "libxcb-dri3-dev",
                "libxcb-present-dev", "libxcb-randr0-dev", "libx11-dev", "libx11-xcb-dev",
                "libxrandr-dev", "libvulkan-dev", "vulkan-tools", "xvfb", "ffmpeg", "x11-apps",
                "libfreetype6", "libfontconfig1", "libxcursor1", "libxi6", "libxcomposite1",
                "libxrender1", "libxfixes3", "libxinerama1", "libxext6", "xdotool", "openbox",
            )
            .add_local_file(ROOT / "native/patch_wsi.py", "/opt/vi-cloud/native/patch_wsi.py", copy=True)
            .add_local_file(ROOT / "native/build_modal_runtime.sh", "/tmp/build_modal_runtime.sh", copy=True)
            .add_local_file(ROOT / "native/wineserver-view-tree.patch", "/opt/vi-cloud/native/wineserver-view-tree.patch", copy=True)
            .run_commands("bash /tmp/build_modal_runtime.sh")
        )
    return modal.Image.from_id(MANIFEST["baseline_image"])


def resolve_leonida_executable(asset_parent: Path, builds_root: Path, env: dict | None = None) -> Path | None:
    """Resolve `leonida.exe` from explicit override, channel dir, or local-builds."""
    environ = os.environ if env is None else env
    custom_leonida = environ.get("VI_CLOUD_LEONIDA_EXE", "").strip()
    if custom_leonida:
        candidate = Path(custom_leonida)
        if not candidate.is_absolute():
            candidate = resolve_local_asset(custom_leonida)
        if not candidate.is_file():
            raise FileNotFoundError(f"VI_CLOUD_LEONIDA_EXE not found: {candidate}")
        return candidate

    mandy_channel = environ.get("VI_CLOUD_MANDY_CHANNEL", "next")
    consumer_channel = mandy_channel in ("consumer", "consumer-lab", "resident")
    channel_dir = (
        "mandy-perfexp"
        if mandy_channel == "perfexp"
        else "mandy-consumer-lab"
        if consumer_channel
        else "mandy-exp"
        if mandy_channel == "exp"
        else "mandy"
        if mandy_channel in ("prev", "legacy", "mandy")
        else "mandy-next"
    )
    mandy_root = asset_parent / channel_dir
    if not mandy_root.is_dir():
        local = builds_root / channel_dir
        if local.is_dir():
            mandy_root = local
        elif not consumer_channel:
            mandy_root = asset_parent / "mandy"

    for candidate in (
        mandy_root / "d3d12/target/play/leonida.exe",
        mandy_root / "d3d12/target/diag/leonida.exe",
        mandy_root / "d3d12/target/release/leonida.exe",
        mandy_root / "target/play/leonida.exe",
        mandy_root / "target/diag/leonida.exe",
        mandy_root / "target/release/leonida.exe",
    ):
        if candidate.is_file():
            return candidate

    if consumer_channel:
        raise FileNotFoundError(
            f"No play/diag/release leonida.exe found under {mandy_root} "
            f"(build with `cargo build --profile play -p leonida --features diagnostics` "
            f"or experiments/modal_probes/modal_build_mandy_consumer.py)"
        )
    return None


def local_image():
    base = base_image()
    if os.environ.get("VI_CLOUD_LAVAPIPE") == "1":
        base = (base.run_commands("chmod 1777 /tmp")
                .apt_install("software-properties-common", "vulkan-tools")
                .run_commands("add-apt-repository -y ppa:kisak/turtle",
                              "apt-get install -y mesa-vulkan-drivers=25.0.7~kisak4~j"))
    runtime = base.apt_install("pulseaudio", "pulseaudio-utils", "libxtst-dev")
    # Optional user-supplied NVIDIA Streamline DLLs (DLSS Frame Generation):
    # if a `streamline/` folder with the SDK's sl.*.dll and nvngx_dlssg.dll
    # sits next to this file, copy it into the image. NVIDIA's licence makes
    # these own-use only; they are never part of this repository.
    if (ROOT / "streamline").is_dir():
        runtime = runtime.add_local_dir(ROOT / "streamline", "/opt/vi-cloud/streamline", copy=True)
    runtime = runtime.add_local_dir(ROOT / "native", "/opt/vi-cloud/native", copy=True).run_commands(
            "python /opt/vi-cloud/native/patch_wsi_capture_size.py && "
            "touch /opt/vulkan-wsi-layer/wsi/x11/shm_presenter.cpp && "
            "cmake --build /opt/vulkan-wsi-layer/build -j 4 && "
            "install -m 755 /opt/vulkan-wsi-layer/build/libVkLayer_window_system_integration.so /usr/lib/",
            "gcc -O2 -shared -fPIC /opt/vi-cloud/native/gvisor_sigsegv_fix.c "
            "-o /usr/local/lib/gvisor_sigsegv_fix.so -ldl",
            "gcc -O2 /opt/vi-cloud/native/vi_input_daemon.c -o /usr/local/bin/vi_input_daemon -lX11 -lXtst",
            "mkdir -p /opt/vi-cloud/bin && x86_64-w64-mingw32-gcc -mavx2 "
            "/opt/vi-cloud/native/memory_fault_probe.c "
            "-o /opt/vi-cloud/bin/memory_fault_probe.exe",
            # Route Wine audio through PulseAudio for virtual sink capture
            "WINEPREFIX=/opt/wineprefix WINEDEBUG=-all /opt/wine/bin/wine reg add "
            "'HKCU\\Software\\Wine\\Drivers' /v Audio /d pulse /f || true; "
            "WINEPREFIX=/opt/wineprefix /opt/wine/bin/wineserver -w || true",
        )
    if os.environ.get("VI_CLOUD_STALL_TRACE") == "1":
        trace_patch = ROOT / "patch_wsi_stall_trace.py"
        if not trace_patch.is_file():
            raise FileNotFoundError(
                "VI_CLOUD_STALL_TRACE=1 requested, but optional patch_wsi_stall_trace.py is not present in the repository root."
            )
        runtime = runtime.add_local_file(
            trace_patch, "/tmp/patch_wsi_stall_trace.py", copy=True
        ).run_commands(
            "python /tmp/patch_wsi_stall_trace.py /opt/vulkan-wsi-layer && "
            "cmake --build /opt/vulkan-wsi-layer/build -j 4 && "
            "install -m 755 /opt/vulkan-wsi-layer/build/libVkLayer_window_system_integration.so /usr/lib/"
        )
    runtime = runtime.add_local_file(MANIFEST_PATH, "/root/runtime_manifest.json")
    for filename, relative in RUNTIME_FILES.items():
        try:
            runtime = runtime.add_local_file(resolve_local_asset(relative), f"{REMOTE_BIN}/{filename}")
        except FileNotFoundError:
            print(f"VI_CLOUD_OPTIONAL_MISSING skipped={relative}", flush=True)
    for test in MANIFEST["tests"].values():
        try:
            runtime = runtime.add_local_file(resolve_local_asset(test), f"{REMOTE_BIN}/tests/{Path(test).name}")
        except FileNotFoundError:
            print(f"VI_CLOUD_OPTIONAL_MISSING skipped={test}", flush=True)
    builds = ROOT / MANIFEST.get("local_build_root", "local-builds")
    leonida_exe = resolve_leonida_executable(ASSET_PARENT, builds)
    if leonida_exe is not None:
        runtime = runtime.add_local_file(leonida_exe, f"{REMOTE_BIN}/leonida.exe")
    larp_channel = os.environ.get("VI_CLOUD_LARP_CHANNEL", "main")
    larp_bin = (
        ASSET_PARENT / "larp-main-bin"
        if larp_channel == "main" and (ASSET_PARENT / "larp-main-bin").is_dir()
        else ASSET_PARENT / "larp-rc3/extracted/Larp/bin"
    )
    if not larp_bin.is_dir() and larp_channel == "main":
        larp_bin = builds / "larp" / "bin"
    if larp_bin.is_dir():
        runtime = runtime.add_local_dir(larp_bin, "/opt/vi-cloud/larp/bin")
    return runtime.add_local_python_source("cloud_runtime")


if modal.is_local():
    image = local_image()
elif MANIFEST.get("baseline_image"):
    image = modal.Image.from_id(MANIFEST["baseline_image"])
else:
    # Remote re-import placeholder only; Modal attaches the image built locally.
    image = modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")


def fingerprint(directory):
    directory = Path(directory)
    pins = {
        "vkd3d_commit": Path("/opt/vkd3d-proton-3.2/COMMIT.txt").read_text().strip(),
        "wsi_commit": Path("/opt/vulkan-wsi-layer/.git/HEAD").read_text().strip(),
    }
    for name, value in pins.items():
        if value != MANIFEST[name]:
            raise RuntimeError(f"Unexpected {name}: {value}")
    shim_source = "native/gvisor_sigsegv_fix.c"
    source = Path("/opt/vi-cloud") / shim_source
    source_hash = hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if source_hash != MANIFEST["sha256"][shim_source]:
        raise RuntimeError(f"Unexpected {shim_source} SHA-256: {source_hash}")
    wine_version = subprocess.check_output(
        ["/opt/wine/bin/wine", "--version"], text=True, timeout=10,
    ).strip()
    hashed = {}
    for path in (
        directory / "d3d12.dll", directory / "d3d12core.dll", directory / "dxgi.dll",
        directory / "victory.exe", directory / "leonida.exe",
        Path("/usr/lib/libVkLayer_window_system_integration.so"),
        Path("/usr/local/lib/gvisor_sigsegv_fix.so"),
    ):
        if path.is_file():
            hashed[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return pins | {
        "victory_commit": MANIFEST["victory_commit"],
        "wine_version": wine_version,
        "source_sha256": {shim_source: source_hash},
        "sha256": hashed,
    }


def wine_environment(directory="/tmp/vi-cloud-v2", *, shim=True):
    env = os.environ.copy()
    env.update(
        PATH="/opt/wine/bin:" + env.get("PATH", ""),
        WINEPREFIX="/opt/wineprefix",
        DISPLAY=":99",
        VK_ICD_FILENAMES="/etc/vulkan/icd.d/nvidia_icd.json",
        VK_DRIVER_FILES="/etc/vulkan/icd.d/nvidia_icd.json",
        WSI_X11_FORCE_SHM="1",
        WSI_NO_SYNC_FD="1",
        WSI_FAKE_DRM_DEVICE="0",
        WSI_EMULATE_DMABUF_EXPORT="0",
        WSI_HIDE_LOW_LATENCY2="1",
        VKD3D_DISABLE_EXTENSIONS="VK_NV_low_latency2",
        DXVK_CONFIG="dxvk.enableNvLowLatency2 = False; dxgi.enableNvLowLatency2 = False; dxgi.hideNvidiaGpu = False",
        WINEDLLOVERRIDES="d3d12,d3d12core,dxgi,d3dcompiler_47=n,b;mscoree,mshtml=",
        WINEDEBUG="-all,err+vulkan",
        WSI_BYPASS_X11="1",
        PULSE_SINK="vi_audio",
        VICTORY_DXC=directory,
        VICTORY_PC_DXC="Z:" + directory.replace("/", "\\") + "\\dxc.exe",
        VICTORY_HLE_PROBE="Z:" + directory.replace("/", "\\") + "\\hle_probe.dll",
    )
    if shim:
        env["LD_PRELOAD"] = "/usr/local/lib/gvisor_sigsegv_fix.so"
    else:
        env.pop("LD_PRELOAD", None)
    return env


def prepare_runtime(directory="/tmp/vi-cloud-v2"):
    import shutil

    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    for source in Path(REMOTE_BIN).glob("*"):
        if source.is_file():
            shutil.copy2(source, path / source.name)
    for relative in MANIFEST["tests"].values():
        filename = Path(relative).name
        staged = Path(REMOTE_BIN, "tests", filename)
        if staged.is_file():
            shutil.copy2(staged, path / filename)
    pinned_files = RUNTIME_FILES | {Path(test).name: test for test in MANIFEST["tests"].values()}
    for filename, relative in pinned_files.items():
        staged = path / filename
        if not staged.is_file():
            continue
        expected = MANIFEST.get("sha256", {}).get(relative)
        if expected and hashlib.sha256(staged.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Runtime artifact checksum mismatch: {filename}")
    for source in Path("/opt/vkd3d-proton-3.2/x64").glob("*.dll"):
        shutil.copy2(source, path / source.name)
    shutil.copy2("/opt/dxvk/x64/dxgi.dll", path / "dxgi.dll")
    return path
