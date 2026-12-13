import subprocess
import modal

app = modal.App("gpu-gaming-probe-2")

image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    .apt_install(
        "vulkan-tools",
        "mesa-utils",
        "xvfb",
        "curl",
        "ca-certificates",
        "libvulkan1",
        "libgl1",
        "libegl1",
        "libx11-6",
        "libxcb1",
        "libxrandr2",
        "libxfixes3",
        "libxtst6",
        "libpulse0",
        "libva2",
        "libva-drm2",
        "libdrm2",
        "libcap2-bin",
        "libnotify4",
        "libopus0",
        "libevdev2",
        "libnuma1",
        "libminiupnpc17",
        "libssl3",
        "libcurl4",
    )
    .run_commands(
        "curl -fsSL -o /tmp/sunshine.deb https://github.com/LizardByte/Sunshine/releases/download/v2026.914.233613/sunshine_2026.914.233613-1+ubuntu22.04_amd64.deb",
        "apt-get update && apt-get install -y /tmp/sunshine.deb && rm -f /tmp/sunshine.deb",
    )
)


def run(cmd: str) -> str:
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
    out = (p.stdout or "") + (p.stderr or "")
    return f"$ {cmd}\n[exit={p.returncode}]\n{out.strip()}\n"


@app.function(image=image, gpu="T4", timeout=300)
def probe():
    checks = [
        # Test Vulkan WSI on Xvfb explicitly forcing NVIDIA ICD
        "Xvfb :99 -screen 0 1280x720x24 >/dev/null 2>&1 & sleep 1; "
        "DISPLAY=:99 VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.json vkcube --c 5 2>&1 || true",
        # Test EGL device query (NVIDIA hardware EGL without /dev/dri)
        "python3 -c \"import ctypes; egl=ctypes.CDLL('libEGL.so.1'); print('libEGL loaded')\"",
        # Test Sunshine version and short startup against Xvfb :99
        "sunshine --version 2>&1 || true",
        "DISPLAY=:99 timeout 6 sunshine 2>&1 || true",
    ]
    return "\n" + ("=" * 60 + "\n").join(run(c) for c in checks)


@app.local_entrypoint()
def main():
    print(probe.remote())
