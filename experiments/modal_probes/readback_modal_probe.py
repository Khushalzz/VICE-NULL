"""Bounded T4 benchmark using the cached Wine and VKD3D runtime."""

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import modal


HERE = Path(__file__).resolve().parent
_mp = HERE.parents[1] / "config" / "runtime_manifest.json"
PIN = json.loads(_mp.read_text()) if modal.is_local() and _mp.is_file() else {}
app = modal.App("vi-cloud-readback-probe")
image = modal.Image.from_id(PIN.get("baseline_image", "im-REPLACE-WITH-YOUR-IMAGE-ID"))
if modal.is_local():
    image = image.add_local_file(HERE.parent / "artifacts/readback_probe.exe", "/tmp/readback_probe.exe")


@app.function(image=image, gpu="T4", cpu=2, memory=4096, timeout=100, retries=0)
def probe(expected_commit):
    vkd3d = Path("/opt/vkd3d-proton-3.2")
    commit = (vkd3d / "COMMIT.txt").read_text().strip()
    if commit != expected_commit:
        raise RuntimeError(f"Unexpected VKD3D pin {commit}")
    print(f"VKD3D_COMMIT={commit}", flush=True)
    subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                    "--format=csv,noheader"], check=True)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        exe = work / "readback_probe.exe"
        shutil.copy2("/tmp/readback_probe.exe", exe)
        for dll in ("d3d12.dll", "d3d12core.dll"):
            shutil.copy2(vkd3d / "x64" / dll, work / dll)
        shutil.copy2("/opt/dxvk/x64/dxgi.dll", work / "dxgi.dll")
        env = os.environ | {"DISPLAY": ":99", "WINEPREFIX": "/opt/wineprefix", "WINEDEBUG": "-all",
                            "WINEDLLOVERRIDES": "dxgi,d3d12,d3d12core=n;mscoree,mshtml=",
                            "VKD3D_DEBUG": "info"}
        display = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "640x480x24", "-nolisten", "tcp"])
        try:
            for _ in range(30):
                if Path("/tmp/.X11-unix/X99").exists():
                    break
                if display.poll() is not None:
                    raise RuntimeError("Xvfb exited during startup")
                time.sleep(0.1)
            else:
                raise RuntimeError("Xvfb startup timed out")
            subprocess.run(["/opt/wine/bin/wine", str(exe)], cwd=work, env=env,
                           check=True, timeout=40)
        finally:
            try:
                subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, timeout=5)
            finally:
                display.terminate()
                display.wait(timeout=5)


@app.local_entrypoint()
def main():
    probe.remote(PIN["vkd3d_commit"])
