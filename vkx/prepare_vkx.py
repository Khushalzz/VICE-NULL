"""Prepare and snapshot VKX pipeline caches on Modal."""

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time

import modal

VKX_DIR = Path(__file__).resolve().parent
REPO_ROOT = VKX_DIR.parent
for entry in (str(REPO_ROOT), str(VKX_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from vkx_runtime import build_image, cache_archive, gpu_cache_prefix

app = modal.App("vi-cloud-vkx-prepare")
PREPARE_GPU = os.environ.get("VI_CLOUD_PLAY_GPU", "L40S").strip().upper() or "L40S"
CACHE_PREFIX = gpu_cache_prefix(PREPARE_GPU)
CARD_NAME = "NVIDIA L4" if PREPARE_GPU == "L4" else "NVIDIA L40S"
image = build_image()
cache = modal.Volume.from_name("vi-cloud-vkx-shaders", create_if_missing=True)
vols = {
    "/vkx_cache": cache,
    "/nativ64_app": modal.Volume.from_name("vi-cloud-nativ64-app").with_mount_options(read_only=True),
    "/game_assets": modal.Volume.from_name("victory-game-assets").with_mount_options(read_only=True),
}
game = Path("/game_assets") / os.environ.get("VI_CLOUD_GAME_DIR", "GTA6.Xbox.v1.0.2.1-CYBERLEEK")
root = Path("/vkx_cache")
store = root / f"{CACHE_PREFIX}-1.6.1-pipelines.tar"


def snapshot(src: Path, dest_root: Path, *, gpu_prefix: str = CACHE_PREFIX):
    idx = (src / "pipelines.bin.idx").read_bytes()
    dat = src / "pipelines.bin.dat"
    assert (len(idx) - 64) % 48 == 0
    with dat.open("rb") as f:
        assert f.read(64) == idx[:64]
    end = max(off + n for off, n, kind in struct.iter_unpack("<16xQI12xQ", idx[64:]) if kind in (0, 1))
    assert end <= dat.stat().st_size
    tmp = dest_root / f"recovery-{gpu_prefix}-1.6.1.partial"
    with tarfile.open(tmp, "w|", bufsize=2**20) as t:
        member = tarfile.TarInfo("pipelines.bin.idx")
        member.size = len(idx)
        t.addfile(member, io.BytesIO(idx))
        member = tarfile.TarInfo("pipelines.bin.dat")
        member.size = end
        with dat.open("rb") as f:
            t.addfile(member, f)
        for p in sorted(src.iterdir()):
            if p.is_file() and p.name not in ("pipelines.bin.dat", "pipelines.bin.idx") and not p.name.endswith(".lock"):
                t.add(p, arcname=p.name, recursive=False)
    assert (src / "pipelines.bin.idx").read_bytes().startswith(idx)
    dest = dest_root / f"recovery-{gpu_prefix}-1.6.1.tar"
    tmp.replace(dest)
    print("SNAPSHOT", dest.stat().st_size, len(idx), end, hashlib.sha256(idx).hexdigest(), flush=True)


def setup():
    w = Path(tempfile.mkdtemp(prefix="prepare-"))
    env = os.environ.copy()
    for k, d in [("HOME", "home"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
                 ("XDG_STATE_HOME", "state"), ("XDG_DATA_HOME", "share")]:
        (w / d).mkdir()
        env[k] = str(w / d)
    binary = w / "native.AppImage"
    shutil.copyfile("/nativ64_app/nativ64-linux-1.6.1-x86_64.AppImage", binary)
    binary.chmod(0o755)
    subprocess.run([binary, "--appimage-extract"], cwd=w, check=True, stdout=subprocess.DEVNULL)
    cfg = w / "config/nativ64-launcher"
    cfg.mkdir()
    (cfg / "config.toml").write_text(f'game_dir = "{game}"\ncard_nvidia = "{CARD_NAME}"\n')
    cmd = [str(w / "squashfs-root/AppRun"), "--game-dir", str(game)]
    env.update(NATIV64_ENGINE="vkx", VK_DRIVER_FILES="/etc/vulkan/icd.d/nvidia_icd.json",
               VK_ICD_FILENAMES="/etc/vulkan/icd.d/nvidia_icd.json")
    subprocess.run(cmd + ["--load-preset", "vkx 1080p native", "--card", "nvidia", "--print-env"],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    p = cfg / "settings.json"
    data = json.loads(p.read_text())
    data["extra"] = "NATIV64_VKX_PROVEN_PATHS=on NATIV64_VKX_PROFILE_LAZY=off NATIV64_VKX_REFLEX=off"
    p.write_text(json.dumps(data))
    printed = subprocess.check_output(cmd + ["--print-env"], env=env, text=True)
    assert "NATIV64_D3D12=vkx" in printed and f"NATIV64_GPU={CARD_NAME}" in printed, printed[-1500:]
    return w, cmd, env


@app.function(image=image, volumes=vols, timeout=600, cpu=2, memory=4096)
def inspect_cache():
    archive = store if store.exists() else max(root.glob(f"{CACHE_PREFIX}-1.6.1-pipelines.*.tmp"), key=lambda p: p.stat().st_size)
    with tarfile.open(archive) as t:
        files = [m for m in t if m.isfile()]
        assert all((m.isfile() or m.isdir()) and not m.name.startswith("/") and ".." not in Path(m.name).parts for m in t.getmembers())
        print("ARCHIVE", len(files), sum(m.size for m in files), [(m.name, m.size) for m in sorted(files, key=lambda m: -m.size)[:8]], flush=True)
    subprocess.run(["tar", "-tf", archive], stdout=subprocess.DEVNULL, check=True)
    setup()
    print("SHADERS", (game / "shaders.rpf").stat().st_size, flush=True)
    if archive != store:
        shutil.copyfile(archive, store)
        cache.commit()
        print("Recovered", store.stat().st_size)


@app.function(image=image.add_local_python_source("vkx_runtime"), volumes=vols, timeout=7200, cpu=60, memory=65536, gpu=PREPARE_GPU, retries=0)
def compile_shaders():
    subprocess.run(["nvidia-smi", "-L"], check=True)
    subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1920x1080x24", "-nolisten", "tcp"])
    os.environ.update(DISPLAY=":99", SDL_VIDEODRIVER="x11", NATIV64_WINDOW_BACKEND="x11", GFX_VK_DEVICE="NVIDIA",
                      WSI_BYPASS_X11="1", WSI_HIDE_LOW_LATENCY2="1", WSI_NO_SYNC_FD="1")
    w, cmd, env = setup()
    icd = Path(env["VK_DRIVER_FILES"])
    print("ICD", icd.read_text() if icd.exists() else "missing", flush=True)
    if not icd.exists():
        env.pop("VK_DRIVER_FILES")
        env.pop("VK_ICD_FILENAMES")
    env["VK_LOADER_DEBUG"] = "error,warn"
    runner = w / "squashfs-root/app/nativ64/target/larp/release/nativ64-run"
    wrapper = w / "prepare-run"
    wrapper.write_text(f'#!/bin/sh\nexec "{runner}" "$@" --threads 58\n')
    wrapper.chmod(0o755)
    p = w / "config/nativ64-launcher/settings.json"
    data = json.loads(p.read_text())
    data["extra"] += f" NATIV64_RUN={wrapper}"
    p.write_text(json.dumps(data))
    dirs = {"pipelines": w / "cache/nativ64/vkx-pipelines", "nvidia": w / "state/nativ64-launcher/larp-cache/nvidia-glcache"}
    for key, d in dirs.items():
        d.mkdir(parents=True, exist_ok=True)
        src = cache_archive(root, key, gpu=PREPARE_GPU)
        if src.exists():
            subprocess.run(["tar", "-xf", src, "-C", d], check=True)
            print("RESTORED", src.name, src.stat().st_size, flush=True)
    stamp = dirs["pipelines"] / "prepare-stamp.txt"
    stamp.unlink(missing_ok=True)
    proc = subprocess.Popen(cmd + ["--prepare"], env=env, cwd=w, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    last = 0
    checkpoint = time.monotonic()
    with (w / "prepare.log").open("w") as log:
        for line in proc.stdout:
            log.write(line)
            if time.monotonic() - checkpoint >= 300 and proc.poll() is None:
                try:
                    snapshot(dirs["pipelines"], root)
                    cache.commit()
                except Exception as exc:
                    print("Snapshot failed", exc, flush=True)
                checkpoint = time.monotonic()
            if line.startswith("prepare: pipelines "):
                if time.monotonic() - last < 10:
                    continue
                last = time.monotonic()
            if line.startswith("prepare:") or "error" in line.lower():
                print(line[:500].rstrip(), flush=True)
    rc = proc.wait()
    shutil.copyfile(w / "prepare.log", root / "prepare.log")
    stamp = dirs["pipelines"] / "prepare-stamp.txt"
    if stamp.exists():
        print(stamp.read_text()[:900], flush=True)
        shutil.copyfile(stamp, root / stamp.name)
    if stamp.exists() and (dirs["pipelines"] / "pipelines.bin.dat").stat().st_size > 0:
        for key, d in dirs.items():
            if not any(d.iterdir()):
                continue
            dest = root / f"{CACHE_PREFIX}-1.6.1-{key}.tar"
            tmp = dest.with_suffix(".preparing")
            subprocess.run(["tar", "-cf", tmp, "-C", d, "."], check=True)
            tmp.replace(dest)
            print("SAVED", key, dest.stat().st_size, flush=True)
    cache.commit()
    print("COMMITTED", rc, flush=True)
    if rc or not stamp.exists():
        print((w / "prepare.log").read_text()[-1500:], flush=True)
        raise RuntimeError(f"prepare incomplete rc={rc}")
