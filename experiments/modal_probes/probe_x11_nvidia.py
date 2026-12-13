import subprocess
import modal

app = modal.App("gpu-x11-probe")

image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    .apt_install("xserver-xorg-core", "xserver-xorg-video-dummy", "mesa-utils", "vulkan-tools", "xvfb")
)


def run(cmd: str) -> str:
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
    out = (p.stdout or "") + (p.stderr or "")
    return f"$ {cmd}\n[exit={p.returncode}]\n{out.strip()}\n"


@app.function(image=image, gpu="T4", timeout=180)
def probe():
    checks = [
        "ls -la /usr/lib/x86_64-linux-gnu/*nvidia* /usr/lib/x86_64-linux-gnu/*GLX* /usr/lib/xorg/modules/drivers/ 2>&1 | head -n 60",
        "find /usr -name '*nvidia_drv*' -o -name '*libnvidia-glcore*' -o -name '*libGLX_nvidia*' 2>/dev/null",
        # Try vkcube with Mesa Zink or llvmpipe vs NVIDIA on Xorg dummy
        "cat << 'EOF' > /tmp/xorg.conf\n"
        "Section \"Device\"\n  Identifier \"Dummy\"\n  Driver \"dummy\"\n  VideoRam 256000\nEndSection\n"
        "Section \"Screen\"\n  Identifier \"Screen0\"\n  Device \"Dummy\"\n  DefaultDepth 24\n  SubSection \"Display\"\n    Depth 24\n    Modes \"1280x720\"\n  EndSubSection\nEndSection\n"
        "EOF\n"
        "Xorg :10 -noreset +extension GLX +extension RANDR +extension RENDER -config /tmp/xorg.conf >/tmp/xorg.log 2>&1 & "
        "sleep 2; "
        "DISPLAY=:10 glxinfo -B 2>&1 | head -n 25; "
        "DISPLAY=:10 VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.json vkcube --c 5 2>&1 || true",
        "cat /tmp/xorg.log | tail -n 30",
    ]
    return "\n" + ("=" * 60 + "\n").join(run(c) for c in checks)


@app.local_entrypoint()
def main():
    print(probe.remote())
