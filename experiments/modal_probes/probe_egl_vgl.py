import subprocess
import modal

app = modal.App("gpu-egl-vgl-probe")

image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    .apt_install(
        "curl",
        "ca-certificates",
        "mesa-utils",
        "mesa-utils-extra",
        "xvfb",
        "libegl1",
        "libgl1",
        "libglvnd0",
        "weston",
        "xwayland",
        "vulkan-tools",
    )
    .run_commands(
        # Install VirtualGL .deb from GitHub releases
        "curl -fsSL -o /tmp/vgl.deb https://github.com/VirtualGL/virtualgl/releases/download/3.1.2/virtualgl_3.1.2_amd64.deb",
        "apt-get update && apt-get install -y /tmp/vgl.deb && rm -f /tmp/vgl.deb",
    )
)


def run(cmd: str) -> str:
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
    out = (p.stdout or "") + (p.stderr or "")
    return f"$ {cmd}\n[exit={p.returncode}]\n{out.strip()}\n"


@app.function(image=image, gpu="T4", timeout=180)
def probe():
    checks = [
        # 1. Check headless EGL devices (NVIDIA EGL without X11 or /dev/dri)
        "eglinfo -B 2>&1 | head -n 60 || true",
        # 2. Check VirtualGL with EGL backend against Xvfb
        "Xvfb :99 -screen 0 1280x720x24 >/dev/null 2>&1 & sleep 1; "
        "DISPLAY=:99 vglrun -d egl glxinfo -B 2>&1 | head -n 35 || true",
        # 3. Run glxgears briefly with vglrun -d egl and print FPS
        "DISPLAY=:99 timeout 3 vglrun -d egl glxgears 2>&1 || true",
        # 4. Check if weston headless + Xwayland lets vkcube (NVIDIA ICD) present
        "mkdir -p /tmp/xdg && chmod 700 /tmp/xdg; "
        "XDG_RUNTIME_DIR=/tmp/xdg weston --backend=headless-backend.so --use-pixman --xwayland >/tmp/weston.log 2>&1 & "
        "sleep 2; "
        "DISPLAY=:0 VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.json vkcube --c 5 2>&1 || true",
        "XDG_RUNTIME_DIR=/tmp/xdg WAYLAND_DISPLAY=wayland-1 VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.json vkcube-wayland --c 5 2>&1 || true",
        "cat /tmp/weston.log | tail -n 20",
    ]
    return "\n" + ("=" * 60 + "\n").join(run(c) for c in checks)


@app.local_entrypoint()
def main():
    print(probe.remote())
