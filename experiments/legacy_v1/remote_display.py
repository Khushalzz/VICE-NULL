import os
import subprocess
import time
import modal

app = modal.App("remote-display-demo")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install(
        "xvfb",
        "x11vnc",
        "novnc",
        "websockify",
        "openbox",
        "xterm",
        "mesa-utils",
        "procps",
    )
)


@app.function(image=image, gpu="T4", timeout=1800)
def run_display(duration_seconds: int = 600):
    env = os.environ.copy()
    env["DISPLAY"] = ":1"

    # 1. Start virtual X11 display
    xvfb = subprocess.Popen(
        ["Xvfb", ":1", "-screen", "0", "1280x720x24"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    # 2. Start lightweight window manager
    wm = subprocess.Popen(
        ["openbox"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.5)

    # 3. Launch a terminal (showing GPU info) and animated glxgears window
    xterm = subprocess.Popen(
        [
            "xterm",
            "-geometry",
            "90x24+40+40",
            "-e",
            "bash -c 'nvidia-smi; echo \"---\"; echo \"Modal Remote Display Ready\"; bash'",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    gears = subprocess.Popen(
        ["glxgears", "-geometry", "400x400+760+120"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # 4. Start VNC server attached to :1
    vnc = subprocess.Popen(
        [
            "x11vnc",
            "-display",
            ":1",
            "-nopw",
            "-listen",
            "127.0.0.1",
            "-rfbport",
            "5900",
            "-forever",
            "-shared",
            "-noxdamage",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.0)

    # 5. Start noVNC / websockify on port 6080 and expose via Modal tunnel
    novnc = subprocess.Popen(
        ["websockify", "--web=/usr/share/novnc", "6080", "127.0.0.1:5900"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.0)

    try:
        with modal.forward(6080) as tunnel:
            url = f"{tunnel.url}/vnc.html?autoconnect=true&resize=scale"
            print(f"REMOTE_DISPLAY_URL={url}", flush=True)
            print(f"Keeping remote display alive for {duration_seconds}s...", flush=True)
            time.sleep(duration_seconds)
    finally:
        for proc in (novnc, vnc, gears, xterm, wm, xvfb):
            proc.terminate()


@app.local_entrypoint()
def main(duration: int = 600):
    run_display.remote(duration_seconds=duration)
