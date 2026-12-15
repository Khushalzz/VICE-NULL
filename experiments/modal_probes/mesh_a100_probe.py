"""Bounded A100 D3D12 mesh-draw fixture validation on the pinned Wine/VKD3D image."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import modal


HERE = Path(__file__).resolve().parent
GT_ROOT = HERE.parent.parent
MANIFEST_NAME = os.environ.get("VI_CLOUD_MANIFEST", "config/runtime_manifest.json")
PIN = json.loads((GT_ROOT / MANIFEST_NAME).read_text()) if modal.is_local() and (GT_ROOT / MANIFEST_NAME).is_file() else {}
app = modal.App("vi-cloud-mesh-a100-probe")
image = modal.Image.from_id(PIN.get("baseline_image", "im-REPLACE-WITH-YOUR-IMAGE-ID"))
if modal.is_local():
    image = image.add_local_file(GT_ROOT / "artifacts/bin/mesh_draw_probe.exe", "/tmp/mesh_draw_probe.exe")


@app.function(image=image, gpu="A100-80GB", cpu=4, memory=4096, timeout=240, retries=0)
def probe(expected_commit):
    vkd3d = Path("/opt/vkd3d-proton-3.2")
    commit = (vkd3d / "COMMIT.txt").read_text().strip()
    print(f"VKD3D_COMMIT={commit}", flush=True)
    if commit != expected_commit:
        raise RuntimeError(f"Unexpected VKD3D pin {commit}")
    print("GPU:", subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version,compute_cap",
         "--format=csv,noheader"], capture_output=True, text=True, check=True).stdout.strip(), flush=True)
    cpu_model = "unknown"
    for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines():
        if line.startswith("model name"):
            cpu_model = line.split(":", 1)[1].strip()
            break
    print(f"CPU_MODEL={cpu_model}", flush=True)
    print("CPU_COUNT=", os.cpu_count(), flush=True)
    wine_ver = subprocess.run(["/opt/wine/bin/wine", "--version"],
                              capture_output=True, text=True, timeout=30)
    print(f"WINE_VERSION={wine_ver.stdout.strip()} rc={wine_ver.returncode}", flush=True)
    exe_hash = hashlib.sha256(Path("/tmp/mesh_draw_probe.exe").read_bytes()).hexdigest()
    print(f"MESH_EXE_SHA256={exe_hash}", flush=True)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        exe = work / "mesh_draw_probe.exe"
        shutil.copy2("/tmp/mesh_draw_probe.exe", exe)
        for dll in ("d3d12.dll", "d3d12core.dll"):
            shutil.copy2(vkd3d / "x64" / dll, work / dll)
        shutil.copy2("/opt/dxvk/x64/dxgi.dll", work / "dxgi.dll")
        env = os.environ | {
            "DISPLAY": ":99", "WINEPREFIX": "/opt/wineprefix", "WINEDEBUG": "-all",
            "WINEDLLOVERRIDES": "dxgi,d3d12,d3d12core=n;mscoree,mshtml=",
            "VK_ICD_FILENAMES": "/etc/vulkan/icd.d/nvidia_icd.json",
            "VK_DRIVER_FILES": "/etc/vulkan/icd.d/nvidia_icd.json",
            "VKD3D_DEBUG": "info",
        }
        display = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "640x480x24", "-nolisten", "tcp"])
        try:
            for _ in range(50):
                if Path("/tmp/.X11-unix/X99").exists():
                    break
                if display.poll() is not None:
                    raise RuntimeError("Xvfb exited during startup")
                time.sleep(0.1)
            else:
                raise RuntimeError("Xvfb startup timed out")
            result = subprocess.run(["/opt/wine/bin/wine", str(exe)], cwd=work, env=env,
                                    capture_output=True, text=True, timeout=90)
            print("---WINE STDOUT---", flush=True)
            print(result.stdout[-6000:], flush=True)
            print("---WINE STDERR (tail)---", flush=True)
            print(result.stderr[-3000:], flush=True)
            print(f"MESH_EXIT={result.returncode}", flush=True)
            if result.returncode != 0 or "result=PASS" not in result.stdout:
                raise RuntimeError(f"Mesh fixture failed rc={result.returncode}")
        finally:
            try:
                subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, timeout=5)
            finally:
                display.terminate()
                display.wait(timeout=5)


@app.local_entrypoint()
def main():
    probe.remote(PIN["vkd3d_commit"])
