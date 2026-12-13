import subprocess
import modal

app = modal.App("gpu-gaming-probe")

# Use an NVIDIA CUDA / Ubuntu base or Debian with Vulkan + EGL + ffmpeg + wine checks
image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    .apt_install(
        "vulkan-tools",
        "mesa-utils",
        "xvfb",
        "xserver-xorg-video-dummy",
        "ffmpeg",
        "libvulkan1",
        "libgl1",
        "libegl1",
        "kmod",
        "pciutils",
    )
)


def run(cmd: str) -> str:
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    out = (p.stdout or "") + (p.stderr or "")
    return f"$ {cmd}\n[exit={p.returncode}]\n{out.strip()}\n"


@app.function(image=image, gpu="T4", timeout=300)
def probe():
    checks = [
        "nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader",
        "ls -la /dev/nvidia* /dev/dri /dev/uinput /dev/net/tun 2>&1 || true",
        "ls /usr/share/vulkan/icd.d /etc/vulkan/icd.d 2>&1 || true",
        "vulkaninfo --summary 2>&1 | head -n 60",
        "Xvfb :99 -screen 0 1280x720x24 >/dev/null 2>&1 & sleep 1; DISPLAY=:99 glxinfo -B 2>&1 | head -n 40",
        "ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc=size=1280x720:rate=60 -t 0.5 -c:v h264_nvenc -f null - 2>&1 && echo 'NVENC_OK' || echo 'NVENC_FAIL'",
        "uname -a; free -h",
    ]
    results = [run(c) for c in checks]
    return "\n" + ("=" * 60 + "\n").join(results)


@app.local_entrypoint()
def main():
    print(probe.remote())
