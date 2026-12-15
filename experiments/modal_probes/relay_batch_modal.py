"""Compare adjacent readback batching through the VIctory title memory benchmark."""

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
_mp = next((p for p in (REPO_ROOT / "config/runtime_manifest.json", ROOT / "runtime_manifest.json") if p.is_file()), None)
PIN = json.loads(_mp.read_text()) if modal.is_local() and _mp else {}
app = modal.App("vi-cloud-relay-batch")
image = modal.Image.from_id(PIN.get("baseline_image", "im-REPLACE-WITH-YOUR-IMAGE-ID"))
COMPILER_DLLS = ("d3dcompiler_47.dll", "dxcompiler.dll", "dxil.dll")
if modal.is_local():
    image = (
        image.add_local_file(ROOT / "native/gvisor_sigsegv_fix.c", "/tmp/vi_fault.c", copy=True)
        .run_commands("gcc -O2 -shared -fPIC /tmp/vi_fault.c -o /opt/vi_fault.so -ldl")
        .add_local_file(ROOT / "artifacts/relay-batch-test.exe", "/tmp/relay-batch-test.exe")
    )
    for name in COMPILER_DLLS:
        dll = ROOT / "artifacts/bin" / name
        if not dll.is_file():
            dll = ROOT.parent / "artifacts/bin" / name
        image = image.add_local_file(dll, f"/tmp/{name}")


@app.function(image=image, gpu="L40S", cpu=32, memory=65536, timeout=300, retries=0)
def compare(expected_commit):
    vkd3d = Path("/opt/vkd3d-proton-3.2")
    if (vkd3d / "COMMIT.txt").read_text().strip() != expected_commit:
        raise RuntimeError("Unexpected VKD3D-Proton build")
    subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                    "--format=csv,noheader"], check=True)
    env = os.environ | {
        "DISPLAY": ":99", "WINEPREFIX": "/opt/wineprefix", "WINEDEBUG": "-all",
        "WINEDLLOVERRIDES": "dxgi,d3d12,d3d12core,d3dcompiler_47=n,b;mscoree,mshtml=",
        "VK_DRIVER_FILES": "/etc/vulkan/icd.d/nvidia_icd.json",
        "VK_ICD_FILENAMES": "/etc/vulkan/icd.d/nvidia_icd.json",
        "VKD3D_DISABLE_EXTENSIONS": "VK_NV_low_latency2", "LD_PRELOAD": "/opt/vi_fault.so",
        "VICTORY_RELAY": "2", "VICTORY_RELAY_COPY": "1",
        "VICTORY_CARD_BUFFERS_MIN_KB": "64", "VICTORY_CARD_ALL": "1",
    }
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        exe = work / "relay-batch-test.exe"
        shutil.copy2("/tmp/relay-batch-test.exe", exe)
        for name in ("d3d12.dll", "d3d12core.dll"):
            shutil.copy2(vkd3d / "x64" / name, work / name)
        shutil.copy2("/opt/dxvk/x64/dxgi.dll", work / "dxgi.dll")
        for name in COMPILER_DLLS:
            shutil.copy2(Path("/tmp") / name, work / name)
        env["VICTORY_DXC"] = "Z:" + str(work).replace("/", "\\")
        display = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "640x480x24", "-nolisten", "tcp"])
        try:
            for _ in range(30):
                if Path("/tmp/.X11-unix/X99").exists():
                    break
                if display.poll() is not None:
                    raise RuntimeError("Xvfb exited")
                time.sleep(0.1)
            else:
                raise RuntimeError("Xvfb did not become ready")
            for mode in ("0", "1", "1", "0"):
                print(f"RELAY_BATCH_MODE={mode}", flush=True)
                result = subprocess.run(
                    ["/opt/wine/bin/wine", str(exe), "memory_bench_relay_batch", "--ignored", "--nocapture"],
                    cwd=work, env=env | {"VICTORY_RELAY_BATCH": mode}, timeout=50,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                )
                lines = result.stdout.splitlines()
                print("\n".join(lines[-30:]), flush=True)
                result.check_returncode()
                if "RELAY_BATCH_RESULT" not in result.stdout:
                    raise RuntimeError("Relay benchmark produced no measurement")
        finally:
            try:
                subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, timeout=8)
            finally:
                display.terminate()
                display.wait(timeout=5)


@app.local_entrypoint()
def main():
    compare.remote(PIN["vkd3d_commit"])
