import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import modal

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

app = modal.App("vi-cloud-vkx32-build")
SRC_ZIP = os.environ.get("VI_CLOUD_VKX_SRC_ZIP", "")
if SRC_ZIP and not Path(SRC_ZIP).is_absolute() and not Path(SRC_ZIP).is_file():
    SRC_ZIP = str(REPO_ROOT / SRC_ZIP)
APP_NAME = "nativ64-linux-1.6.1-x86_64.AppImage"

def _build_base_image():
    override = (os.environ.get("VI_CLOUD_VKX_BASE_IMAGE") or os.environ.get("VI_CLOUD_BASE_IMAGE") or "").strip()
    if override and override != "source":
        return modal.Image.from_id(override)
    from cloud_runtime import base_image
    return base_image()


def _create_image():
    if not modal.is_local():
        return modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    img = (
        _build_base_image()
        .apt_install(
            "git", "curl", "patch", "gcc", "g++", "binutils", "pkg-config",
            "libvulkan-dev", "zlib1g-dev", "meson", "ninja-build", "cmake",
            "glslang-tools", "clang", "spirv-tools", "libzstd-dev",
            "liburing-dev", "squashfs-tools", "zstd", "file", "python3",
            "wine64-tools", "libx11-dev", "libxext-dev", "libxcursor-dev",
            "libxi-dev", "libxrandr-dev", "libxss-dev", "libwayland-dev",
            "wayland-protocols", "libasound2-dev", "libpulse-dev", "libdrm-dev",
            "libgbm-dev", "libegl-dev", "libxkbcommon-dev",
        )
        .run_commands(
            "git clone --depth 1 -b release-3.2.x https://github.com/libsdl-org/SDL.git /tmp/SDL && "
            "cmake -S /tmp/SDL -B /tmp/SDL/build -DCMAKE_BUILD_TYPE=Release && "
            "cmake --build /tmp/SDL/build -j 32 && cmake --install /tmp/SDL/build",
            "git clone --depth 1 -b v2023.4 https://github.com/google/shaderc.git /tmp/shaderc && "
            "cd /tmp/shaderc && python3 utils/git-update-deps && "
            "cmake -S . -B build -DCMAKE_BUILD_TYPE=Release "
            "-DSHADERC_SKIP_TESTS=ON -DSHADERC_SKIP_EXAMPLES=ON -DSHADERC_ENABLE_SPVC=OFF && "
            "cmake --build /tmp/shaderc/build -j 32 && "
            "install -m 755 /tmp/shaderc/build/glslc/glslc /usr/local/bin/glslc && glslc --version | head -1",
        )
    )
    if SRC_ZIP and Path(SRC_ZIP).is_file():
        img = img.add_local_file(SRC_ZIP, "/tmp/linux-native-src.zip", copy=True)
    return img


image = _create_image()

vol = modal.Volume.from_name("vi-cloud-nativ64-app")


def run(cmd, cwd=None, env=None):
    print("+", " ".join(cmd)[:200], flush=True)
    r = subprocess.run(cmd, cwd=cwd, env=env)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {cmd}")


@app.function(image=image, volumes={"/nativ64_app": vol}, cpu=32, memory=65536, timeout=3600, retries=0)
def build_all():
    src_zip = Path("/tmp/linux-native-src.zip")
    if not src_zip.is_file():
        raise FileNotFoundError("Set VI_CLOUD_VKX_SRC_ZIP to your local linux-native source ZIP before running build_vkx32.py")
    work = Path("/root/build-vkx32-surgical")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    with zipfile.ZipFile(src_zip) as z:
        z.extractall(work)
    src = work / "linux-native"
    env = dict(os.environ, JOBS="32")
    channel = "1.88.0"
    for line in (src / "rust-toolchain.toml").read_text().splitlines():
        if "channel" in line:
            channel = line.split('"')[1]
    run(["bash", "-c", f"curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain {channel}"])
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + os.pathsep + env["PATH"]
    # Split old AppImage into runtime prefix + squashfs, extract AppDir.
    old = Path("/nativ64_app") / APP_NAME
    data_head = old.read_bytes()[:8 * 1024 * 1024]
    # Full scan in chunks for hsqs at 4K alignment past 1MB (runtime is ~1MB).
    offset = None
    with old.open("rb") as f:
        blob = f.read()
    for m in re.finditer(b"hsqs", blob):
        if m.start() % 4096 == 0 and m.start() > 100000:
            r = subprocess.run(["unsquashfs", "-l", "-o", str(m.start()), str(old)], capture_output=True)
            if r.returncode == 0:
                offset = m.start()
                break
    assert offset, "squashfs offset not found"
    print("SQUASHFS_OFFSET", offset, "SIZE", len(blob), flush=True)
    (work / "runtime.bin").write_bytes(blob[:offset])
    appdir = work / "AppDir"
    run(["unsquashfs", "-o", str(offset), "-d", str(appdir), str(old)])
    del blob, data_head
    oldapp = appdir / "app"
    rel = oldapp / "nativ64/target/larp/release"
    assert (rel / "nativ64-run.bin").is_file(), "run bin missing"
    diag2 = oldapp / "lib/vkd3d/prefix-diag2/lib"
    assert (diag2 / "libvkd3d-proton-d3d12.so").is_file(), "diag2 lib missing"
    # Build libvkx.a only, reusing build.sh steps (winrs, dxc, SDKs, vkx).
    run(["bash", "-c", "set -euo pipefail; source ./build.sh; rust; winrs; dxc; upscaler_sdks; vkx; "
         "ls -la \"$BUILD/vkx-native\" | head -20"], cwd=src, env=env)
    dxc_prog = src / "build/dxc/bin/dxc"
    dxc_lib = oldapp / "lib/dxc/libdxcompiler.so"
    config = work / "cargo-larp.toml"
    config.write_text(
        "[target.x86_64-unknown-linux-gnu]\n"
        'rustflags = ["--cfg", "larp_linux_d3d12", '
        '"-C", "link-arg=-Wl,--disable-new-dtags,-rpath,$ORIGIN/../../../../lib/vkd3d/prefix-diag2/lib", '
        f'"--remap-path-prefix={src}=.", "--remap-path-prefix={Path.home()}/.cargo=cargo-home"]\n'
        "[env]\n"
        f'VKD3D_PROTON_LIB = "{diag2}"\n'
        f'D3D12_LIB_DIR = "{diag2}"\n'
        f'DXC = "{dxc_prog}"\n'
        f'LARP_DXCOMPILER = "{dxc_lib}"\n'
        'LARP_SHADERS = ""\n'
        'NATIV64_LARP_SHADER_REPLACE_AS = ""\n'
        f'VKX_NATIVE_LIB_DIR = "{src}/build/vkx-native"\n'
    )
    run(["cargo", "--config", str(config), "build", "--locked", "--release", "-j", "32",
         "-p", "nativ64-loader", "--bin", "nativ64-run",
         "--features", "larp,vkx,owner-durables", "--target-dir", str(work / "cargo-larp")],
        cwd=src / "nativ64", env=env)
    newbin = work / "cargo-larp/release/nativ64-run"
    assert newbin.is_file(), "cargo output missing"
    shutil.copyfile(newbin, rel / "nativ64-run.bin")
    os.chmod(rel / "nativ64-run.bin", 0o755)
    digest = hashlib.sha256((rel / "nativ64-run.bin").read_bytes()).hexdigest()
    wrapper = rel / "nativ64-run"
    text = wrapper.read_text()
    text2, n = re.subn(r"[0-9a-f]{64}", digest, text, count=1)
    wrapper.write_text(text2)
    print("WRAPPER_SHA_UPDATED", n, digest, flush=True)
    # Rebuild squashfs (fast zstd) and concat with old runtime prefix.
    run(["mksquashfs", str(appdir), str(work / "new.squashfs"), "-root-owned", "-noappend",
         "-quiet", "-comp", "zstd", "-Xcompression-level", "3", "-b", "1M", "-processors", "32"])
    newapp = work / "new.AppImage"
    with newapp.open("wb") as out, (work / "runtime.bin").open("rb") as inp:
        shutil.copyfileobj(inp, out, 8 * 1024 * 1024)
    with newapp.open("ab") as out, (work / "new.squashfs").open("rb") as inp:
        shutil.copyfileobj(inp, out, 8 * 1024 * 1024)
    os.chmod(newapp, 0o755)
    app_digest = hashlib.sha256(newapp.read_bytes()).hexdigest()
    print("BUILT", APP_NAME, newapp.stat().st_size, app_digest, flush=True)
    vol_dir = Path("/nativ64_app")
    bak = vol_dir / (APP_NAME + ".bak")
    if old.exists() and not bak.exists():
        shutil.copyfile(old, bak)
        print("BACKUP", bak.name, bak.stat().st_size, flush=True)
    shutil.copyfile(newapp, vol_dir / APP_NAME)
    vol.commit()
    print("INSTALLED", APP_NAME, (vol_dir / APP_NAME).stat().st_size, app_digest, flush=True)
    return app_digest


@app.local_entrypoint()
def main():
    print(build_all.remote())
