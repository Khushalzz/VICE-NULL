"""Linux native launcher for the interactive VICE//NULL player."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import modal

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BASE_IMAGE_OVERRIDE = (
    os.environ.get("VI_CLOUD_VKX_BASE_IMAGE")
    or os.environ.get("VI_CLOUD_BASE_IMAGE")
    or ""
).strip()
BASE = BASE_IMAGE_OVERRIDE if BASE_IMAGE_OVERRIDE and BASE_IMAGE_OVERRIDE != "source" else "source"
APP = "nativ64-linux-1.6.1-x86_64.AppImage"
CACHE_ROOT = Path("/vkx_cache")
VKX_GPUS = ("L4", "L40S")
REQUIRED = {
    "NATIV64_VKX_PROFILE_LAZY": "on",
    "NATIV64_VKX_PRESET": "low",
    "NATIV64_VKX_RT_SHADOWS": "off",
    "NATIV64_VKX_BVH_QUALITY": "low",
    "NATIV64_VKX_GI_QUALITY": "low",
    "NATIV64_VKX_REFLECTION_QUALITY": "low",
    "NATIV64_VKX_SHADOW_QUALITY": "low",
    "NATIV64_VKX_MOTION_BLUR": "off",
    "NATIV64_VKX_VIGNETTE": "off",
    "NATIV64_VKX_DEPTH_OF_FIELD": "off",
    "NATIV64_VKX_HEAT_HAZE": "off",
    "NATIV64_VKX_HDR": "off",
    "NATIV64_VKX_NO_UPDATE_COMPACTION": "on",
    "NATIV64_VKX_RT_POOL_NO_ALIAS": "on",
    "NATIV64_VKX_PROBES": "on",
    "NATIV64_VKX_NV_DIAGNOSTICS": "on",
    "NATIV64_VKX_PUSH_HISTORY": "on",
    "NATIV64_VKX_INDIRECT_SENTINEL": "on",
    "NATIV64_VKX_FAULT_HISTORY": "on",
    "NATIV64_VKX_FAULT_CHECKPOINTS": "on",
    "NATIV64_VKX_BREADCRUMBS": "full",
    "NATIV64_VKX_PROVEN_PATHS": "on", "NATIV64_VKX_HUD": "full",
    "NATIV64_VKX_REFLEX": "off", "NATIV64_VKX_DLSS_FG": "off",
    "NATIV64_VKX_MOTION_FG": "off",
}


def build_image():
    if BASE != "source":
        base = modal.Image.from_id(BASE)
    else:
        from cloud_runtime import base_image
        base = base_image()
    if not modal.is_local():
        return base
    native = REPO_ROOT / "native"
    return (base.apt_install("pulseaudio", "pulseaudio-utils", "libxtst-dev", "xdotool", "openbox")
            .add_local_file(native / "patch_vkx_queue.py", "/tmp/queue_patch.py", copy=True)
            .add_local_file(native / "patch_wsi_capture_size.py", "/tmp/size_patch.py", copy=True)
            .add_local_file(native / "vi_input_daemon.c", "/tmp/input.c", copy=True)
            .run_commands(
                "python /tmp/queue_patch.py && python /tmp/size_patch.py && "
                "cmake --build /opt/vulkan-wsi-layer/build -j 32 && "
                "install -m 755 /opt/vulkan-wsi-layer/build/libVkLayer_window_system_integration.so /usr/lib/ && "
                "grep -aq WSI_VKX_PRESENT_QUEUE /usr/lib/libVkLayer_window_system_integration.so",
                "gcc -O2 /tmp/input.c -o /usr/local/bin/vi_input_daemon -lX11 -lXtst && "
                "ffmpeg -hide_banner -encoders | grep -q h264_nvenc && which parec xdotool Xvfb openbox"
            ).add_local_python_source("vkx_runtime"))


def save_slots(entries):
    """Match populated Victory save payloads, ignoring empty folders and metadata."""
    slots = set()
    for path, size in entries:
        match = re.search(r"(?:^|/)saves/[^/]+/[^/]+/(SARC[0-9]+)(?:~[^/]+)?/v[0-9]+/0$",
                          str(path).replace(chr(92), "/"))
        if size and match:
            slots.add(match[1])
    if not slots:
        raise RuntimeError("No populated Victory save slots under vi-cloud-play-state/data/7952987A/saves")
    return sorted(slots)


def check_volume():
    volume = modal.Volume.from_name("vi-cloud-play-state")
    entries = volume.listdir("/data/7952987A/saves", recursive=True)
    slots = save_slots((entry.path, entry.size) for entry in entries)
    print("Read-only Modal save check passed:", ", ".join(slots), flush=True)


def gpu_cache_prefix(gpu=None):
    return (gpu or os.environ.get("VI_CLOUD_PLAY_GPU", "L40S")).strip().lower() or "l40s"


def play_archive(root, label, guarded, *, writing=False, gpu=None):
    # vk_init.cpp gives guarded pipelines a different environment hash.
    prefix = gpu_cache_prefix(gpu)
    if guarded:
        return root / f"{prefix}-1.6.1-guard-{label}.tar"
    if writing:
        return root / f"{prefix}-1.6.1-{label}.tar"
    return cache_archive(root, label, gpu=gpu)


def cache_archive(root, label, gpu=None):
    prefix = gpu_cache_prefix(gpu)
    standard = root / f"{prefix}-1.6.1-{label}.tar"
    if label != "pipelines":
        return standard
    choices = [standard, root / f"recovery-{prefix}-1.6.1.tar"]
    return max((p for p in choices if p.is_file() and p.stat().st_size),
               key=lambda p: p.stat().st_mtime_ns, default=standard)


def parse_vkx_overrides(extra_args=None, raw_env=None):
    overrides = {}
    items = []
    if raw_env:
        items.extend(part.strip() for part in raw_env.split(",") if part.strip())
    for item in (extra_args or []):
        if item != "--set" and "=" in item:
            items.append(item.strip())
    for item in items:
        if "=" in item:
            key, val = item.split("=", 1)
            key, val = key.strip(), val.strip()
            if key:
                overrides[key] = val
    return overrides


class NativeSession:
    # --play returns a directory, not a foreground game process.
    pid = -1
    returncode = None

    def __init__(self, env, game, saves, duration, *, gpu=None, extra_args=None):
        self.work = Path(tempfile.mkdtemp(prefix="vkx-"))
        self.game = str(game)
        self.gpu = (gpu or os.environ.get("VI_CLOUD_PLAY_GPU", "L40S")).strip().upper() or "L40S"
        if self.gpu not in VKX_GPUS:
            raise ValueError(f"Unsupported VKX GPU {self.gpu!r}; expected one of {VKX_GPUS}")
        card_name = "NVIDIA L4" if self.gpu == "L4" else "NVIDIA L40S"
        self.env = env.copy()
        for key, sub in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"),
                         ("XDG_CACHE_HOME", "cache"), ("XDG_STATE_HOME", "state"),
                         ("XDG_DATA_HOME", "share")):
            (self.work / sub).mkdir()
            self.env[key] = str(self.work / sub)
        icd = next((p for base in ("/etc", "/usr/share")
                    for p in sorted(Path(base, "vulkan/icd.d").glob("nvidia_icd*.json"))), None)
        smi = subprocess.check_output(["nvidia-smi", "-L"], text=True)
        if not icd or card_name not in smi:
            raise RuntimeError(f"Missing {card_name} or NVIDIA ICD")
        self.env.update(DISPLAY=":99", SDL_VIDEODRIVER="x11", NATIV64_WINDOW_BACKEND="x11",
                        NATIV64_WINDOW_SIZE="1920x1080", NATIV64_ENGINE="vkx", GFX_VK_DEVICE="NVIDIA",
                        NATIV64_TIMEOUT=str(duration + 120), LARP_FRAME_RATE="60",
                        VK_DRIVER_FILES=str(icd), VK_ICD_FILENAMES=str(icd),
                        WSI_BYPASS_X11="1", WSI_NO_SYNC_FD="1", WSI_HIDE_LOW_LATENCY2="1",
                        WSI_VKX_PRESENT_QUEUE="1", WSI_TARGET_FPS="60")
        self.env.pop("DISABLE_WSI_LAYER", None)
        config = self.work / "config/nativ64-launcher"
        config.mkdir()
        (config / "config.toml").write_text(f'game_dir = {json.dumps(self.game)}\ncard_nvidia = {json.dumps(card_name)}\n')
        source = saves / "data/7952987A"
        slots = save_slots((p.relative_to(source).as_posix(), p.stat().st_size)
                           for p in (source / "saves").rglob("0") if p.is_file())
        print("Mounted save slots:", ", ".join(slots), flush=True)
        local = self.work / "victory/data/7952987A"
        shutil.copytree(source / "saves", local / "saves")
        binary = self.work / APP
        shutil.copyfile(Path("/nativ64_app") / APP, binary)
        binary.chmod(0o755)
        subprocess.run([binary, "--appimage-extract"], cwd=self.work, stdout=subprocess.DEVNULL,
                       check=True, timeout=120)
        self.launcher = self.work / "squashfs-root/AppRun"
        self.command("--self-check")
        self.command("--check")
        report = self.command("--import-saves", str(local), "--overwrite")
        if not any(f"/{slot}: imported" in report for slot in slots):
            raise RuntimeError(f"Launcher did not confirm a save import: {report[-1200:]}")
        print(report[-1200:], flush=True)
        self.command("--load-preset", "vkx 1080p native", "--card", "nvidia", "--print-env")
        settings = config / "settings.json"
        self.guarded = os.environ.get("VI_VKX_DESCRIPTOR_GUARD") == "1"
        required = dict(REQUIRED, NATIV64_VKX_DESCRIPTOR_GUARD="on" if self.guarded else "off")
        required.update(parse_vkx_overrides(extra_args, os.environ.get("VI_VKX_SET")))
        self.guarded = required.get("NATIV64_VKX_DESCRIPTOR_GUARD") == "on"
        data = json.loads(settings.read_text())
        data["extra"] = " ".join([data.get("extra") or "", *(f"{k}={v}" for k, v in required.items())]).strip()
        settings.write_text(json.dumps(data))
        effective = self.command("--print-env").splitlines()
        missing = [k for k, v in required.items() if f"{k}={v}" not in effective]
        if missing:
            raise RuntimeError(f"Incorrect launcher settings: {missing}")
        self.caches = {
            "pipelines": self.work / "cache/nativ64/vkx-pipelines",
            "nvidia": self.work / "state/nativ64-launcher/larp-cache/nvidia-glcache",
        }
        for label, directory in self.caches.items():
            directory.mkdir(parents=True, exist_ok=True)
            archive = play_archive(CACHE_ROOT, label, self.guarded, gpu=self.gpu)
            if archive.is_file():
                subprocess.run(["tar", "-xf", str(archive), "-C", str(directory)], check=True)
                print(f"VKX_CACHE_RESTORED {archive.name} {archive.stat().st_size} bytes", flush=True)
            else:
                print(f"VKX_CACHE_COLD {label}", flush=True)
        print("VKX lazy compilation enabled. Press Enter in the player to confirm.", flush=True)
        self.started = time.monotonic()
        directory = Path(self.command("--play").strip().splitlines()[-1])
        self.log = directory / "title.log"
        print(f"VKX_STARTED {directory}", flush=True)

    def command(self, *args):
        prefix = [] if args[0] == "--self-check" else ["--game-dir", self.game]
        result = subprocess.run([self.launcher, *prefix, *args], env=self.env, cwd=self.work,
                                capture_output=True, text=True, errors="replace", timeout=120)
        if result.returncode:
            raise RuntimeError(f"{args[0]} failed: {(result.stdout + result.stderr)[-2000:]}")
        return result.stdout

    def tail(self, size=4096):
        if not self.log.is_file():
            return ""
        with self.log.open("rb") as f:
            f.seek(max(0, self.log.stat().st_size - size))
            return f.read().decode(errors="replace")

    def poll(self):
        if match := re.search(r"^exit (-?\d+)\s*\Z", self.tail(), re.M):
            self.returncode = int(match[1])
            if self.returncode:
                with self.log.open(errors="replace") as log:
                    for line in log:
                        if "gpu.device_lost " in line and "event=" not in line:
                            raise RuntimeError("VKX device loss reported at " + line.strip()[:512])
        elif not self.log.exists() and time.monotonic() - self.started > 60:
            raise RuntimeError("Native launcher never created title.log")
        return self.returncode

    def save_caches(self, volume):
        for label, directory in self.caches.items():
            if not any(p.is_file() and p.stat().st_size for p in directory.rglob("*")):
                print(f"VKX_CACHE_EMPTY {label}", flush=True)
                continue
            archive = play_archive(CACHE_ROOT, label, self.guarded, writing=True, gpu=self.gpu)
            tmp = archive.with_suffix(f".{self.work.name}.tmp")
            subprocess.run(["tar", "-cf", str(tmp), "-C", str(directory), "."], check=True)
            tmp.replace(archive)
            print(f"VKX_CACHE_PACKED {label} {archive.stat().st_size} bytes", flush=True)
        volume.commit()
        print("VKX_CACHE_COMMITTED", flush=True)

    def terminate(self):
        try:
            self.poll()
        except RuntimeError:
            pass
        try:
            if self.returncode is None:
                self.command("--stop")
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            print(f"VKX_STOP_WARN {error}", flush=True)
