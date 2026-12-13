"""Run an original PE fixture through VIctory's real console import resolver."""

from pathlib import Path
import subprocess
import time

import modal

from cloud_runtime import ROOT, image, prepare_runtime, wine_environment

app = modal.App("vi-cloud-xbox-entry-probe")

SOURCE = r"""
#include <windows.h>
#include <stdint.h>

__declspec(dllimport) HRESULT WINAPI XGameRuntimeInitialize(void);
__declspec(dllimport) HRESULT WINAPI D3D12XboxCreateDevice(const void *, const uint32_t *, const GUID *, void **);
__declspec(dllimport) extern const GUID IID_ID3D12Device;

typedef HRESULT (WINAPI *QueryInterface)(void *, const GUID *, void **);
typedef HRESULT (WINAPI *CheckFeature)(void *, UINT, void *, UINT);

DWORD WINAPI title_entry(void) {
    const uint32_t parameters[] = {0x00020004};
    void *device = NULL, *same = NULL;
    if (FAILED(XGameRuntimeInitialize())) return 10;
    if (FAILED(D3D12XboxCreateDevice(NULL, parameters, &IID_ID3D12Device, &device)) || !device) return 11;
    void **vtable = *(void ***)device;
    if (FAILED(((QueryInterface)vtable[0])(device, &IID_ID3D12Device, &same)) || same != device) return 12;
    UINT architecture[4] = {0};
    if (FAILED(((CheckFeature)vtable[13])(device, 1, architecture, sizeof(architecture))) || architecture[2] != 1) return 13;
    static const char message[] = "ORIGINAL_XBOX_ABI_ENTRY=PASS\r\n";
    DWORD written;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), message, sizeof(message) - 1, &written, NULL);
    return 0;
}
"""


@app.function(image=image, gpu="T4", timeout=100)
def check():
    work = prepare_runtime()
    (work / "original_xbox_probe.c").write_text(SOURCE)
    for dll, exports in {"xgameruntime": "XGameRuntimeInitialize\n",
                         "d3d12_xs": "D3D12XboxCreateDevice\nIID_ID3D12Device DATA\n"}.items():
        (work / f"{dll}.def").write_text(f"LIBRARY {dll}.dll\nEXPORTS\n" + exports)
        subprocess.run(["x86_64-w64-mingw32-dlltool", "-d", f"{dll}.def", "-l", f"lib{dll}.a"], cwd=work, check=True)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-nostdlib", "-fno-stack-protector", "-Wl,--entry,title_entry",
                    "-o", "original_xbox_probe.exe", "original_xbox_probe.c", "-L.", "-lxgameruntime",
                    "-ld3d12_xs", "-lkernel32"], cwd=work, check=True)
    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "960x540x24", "-nolisten", "tcp"])
    try:
        time.sleep(1)
        result = subprocess.run(["/opt/wine/bin/wine", str(work / "victory.exe"), "run",
                                 r"Z:\tmp\vi-cloud\original_xbox_probe.exe", "--execute"], cwd=work,
                                env=wine_environment(), capture_output=True, text=True, errors="replace", timeout=65)
        return result.returncode, result.stdout + result.stderr
    finally:
        xvfb.terminate()


@app.local_entrypoint()
def main():
    code, output = check.remote()
    dest = Path(ROOT) / "artifacts/game-validation/xbox-abi-probe.log"
    dest.write_text(output, encoding="utf-8")
    print(output)
    if code or "ORIGINAL_XBOX_ABI_ENTRY=PASS" not in output or "title exited with 0" not in output:
        raise RuntimeError("The original Xbox ABI fixture did not complete")
