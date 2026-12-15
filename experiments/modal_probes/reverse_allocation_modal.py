"""Standalone L40S Vulkan probe using the cached your-modal-profile baseline."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import modal

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
app = modal.App("vi-cloud-reverse-allocation")
if modal.is_local():
    manifest_path = next((p for p in (REPO_ROOT / "config/runtime_manifest.json", ROOT / "runtime_manifest.json") if p.is_file()), None)
    manifest = json.loads(manifest_path.read_text()) if manifest_path else {}
    image = modal.Image.from_id(manifest["baseline_image"]).add_local_file(
        ROOT / "native/reverse_allocation.cpp", "/tmp/reverse_allocation.cpp"
    )
else:
    image = modal.Image.debian_slim()


@app.function(image=image, gpu="L40S", cpu=2, memory=4096, timeout=120, retries=0)
def probe():
    env = os.environ | {
        "VK_DRIVER_FILES": "/etc/vulkan/icd.d/nvidia_icd.json",
        "VK_ICD_FILENAMES": "/etc/vulkan/icd.d/nvidia_icd.json",
        "VK_LOADER_LAYERS_DISABLE": "~implicit~",
    }
    steps = [["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"]]
    logs = []
    with tempfile.TemporaryDirectory() as work:
        icd = Path(work) / "nvidia_headless.json"
        manifest = json.loads(Path(env["VK_DRIVER_FILES"]).read_text())
        manifest["ICD"]["library_path"] = "libEGL_nvidia.so.0"
        icd.write_text(json.dumps(manifest))
        env.update(VK_DRIVER_FILES=str(icd), VK_ICD_FILENAMES=str(icd))
        exe = str(Path(work) / "reverse_allocation")
        steps += [["g++", "-std=c++17", "-O2", "-I/opt/vulkan-headers/include",
                   "/tmp/reverse_allocation.cpp", "-o", exe, "-l:libvulkan.so.1"], [exe]]
        for argv in steps:
            result = subprocess.run(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, errors="replace", timeout=40)
            logs.append(f"COMMAND {argv!r} exit={result.returncode}\n{result.stdout}")
            if result.returncode:
                return result.returncode, "\n".join(logs)
    return 0, "\n".join(logs)


@app.local_entrypoint()
def main():
    code, log = probe.remote()
    dest = ROOT / "artifacts/reverse-allocation-l40s.log"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(log, encoding="utf-8")
    for line in log.splitlines():
        if not line.startswith("SAMPLE "):
            print(line)
    print(f"Full log: {dest}")
    if code:
        raise RuntimeError(f"Probe exit code {code}")

