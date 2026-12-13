"""Query the NVIDIA Vulkan driver on one L40S using the pinned your-modal-profile image."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import modal

IMAGE_ID = "im-REPLACE-WITH-YOUR-IMAGE-ID"
app = modal.App("gta6rt-l40s-vulkan-hardware")


@app.function(image=modal.Image.from_id(IMAGE_ID), gpu="L40S", cpu=1,
              memory=1024, timeout=35, startup_timeout=45, retries=0)
def probe():
    print(f"image={IMAGE_ID}", flush=True)
    subprocess.run(
        ["nvidia-smi", "--query-gpu=name,driver_version,memory.total,pci.device_id",
         "--format=csv,noheader"], timeout=8, check=True,
    )
    original = Path("/etc/vulkan/icd.d/nvidia_icd.json")
    manifest = json.loads(original.read_text())
    manifest["ICD"]["library_path"] = "libEGL_nvidia.so.0"
    with tempfile.TemporaryDirectory() as directory:
        icd = Path(directory) / "nvidia_headless.json"
        icd.write_text(json.dumps(manifest))
        env = {**os.environ, "VK_DRIVER_FILES": str(icd), "VK_ICD_FILENAMES": str(icd),
               "VK_LOADER_LAYERS_DISABLE": "~implicit~", "XDG_RUNTIME_DIR": directory}
        output = subprocess.run(
            ["vulkaninfo"], env=env, capture_output=True, text=True, timeout=18,
        )
    if output.returncode:
        raise RuntimeError(output.stderr[-3000:])
    devices = re.split(r"(?m)^GPU\d+:\s*$", output.stdout)[1:]
    if not devices and len(re.findall(r"(?m)^\s*deviceName\s*=", output.stdout)) == 1:
        devices = [output.stdout]
    if len(devices) != 1 or not all(re.search(pattern, devices[0], re.M) for pattern in (
        r"^\s*deviceName\s*=.*\bL40S\b", r"^\s*vendorID\s*=\s*0x10de",
        r"^\s*deviceType\s*=\s*PHYSICAL_DEVICE_TYPE_DISCRETE_GPU",
    )):
        raise RuntimeError("Expected one NVIDIA L40S Vulkan device. " + output.stdout[:2500])
    keys = (
        "apiVersion driverVersion vendorID deviceID deviceName deviceType driverID driverName driverInfo "
        "dynamicRendering synchronization2 timelineSemaphore separateDepthStencilLayouts bufferDeviceAddress "
        "sparseBinding sparseResidencyBuffer sparseResidencyAliased residencyNonResidentStrict "
        "bufferDeviceAddressCaptureReplay shaderInt64 sparseAddressSpaceSize maxMemoryAllocationCount "
        "queueFlags queueCount minImageTransferGranularity"
    ).split()
    fields = re.compile(r"^\s*(?:" + "|".join(keys) + r")\s*=")
    for line in devices[0].splitlines():
        if fields.match(line) or re.match(r"\s*queueProperties\[\d+\]", line):
            print(line.strip())


@app.local_entrypoint()
def main():
    probe.remote()