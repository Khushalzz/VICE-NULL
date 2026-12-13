import base64
import os
import subprocess
import time
import modal

image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    .apt_install(
        "build-essential",
        "cmake",
        "ninja-build",
        "pkg-config",
        "git",
        "ca-certificates",
        "libdrm-dev",
        "libxcb1-dev",
        "libxcb-shm0-dev",
        "libxcb-sync-dev",
        "libxcb-dri3-dev",
        "libxcb-present-dev",
        "libxcb-randr0-dev",
        "libx11-dev",
        "libx11-xcb-dev",
        "libxrandr-dev",
        "libvulkan-dev",
        "vulkan-tools",
        "xvfb",
        "ffmpeg",
        "x11-apps",
        "python3-pil",
        "python3-numpy",
    )
    .run_commands(
        "git clone --depth 1 https://github.com/KhronosGroup/Vulkan-Headers.git /opt/vulkan-headers",
        "git clone --depth 1 https://github.com/ginkage/vulkan-wsi-layer.git /opt/vulkan-wsi-layer",
    )
    .add_local_file(
        r"artifacts\legacy\patch_wsi.py",
        "/tmp/patch_wsi.py",
        copy=True,
    )
    .run_commands(
        "python3 /tmp/patch_wsi.py",
        "cmake -S /opt/vulkan-wsi-layer -B /opt/vulkan-wsi-layer/build -G Ninja "
        "-DCMAKE_BUILD_TYPE=Debug "
        "-DVULKAN_CXX_INCLUDE=/opt/vulkan-headers/include "
        "-DBUILD_WSI_X11=ON "
        "-DBUILD_WSI_HEADLESS=OFF "
        "-DBUILD_WSI_WAYLAND=OFF "
        "-DBUILD_WSI_DISPLAY=OFF "
        "-DSELECT_EXTERNAL_ALLOCATOR=dma_buf_heaps",
        "cmake --build /opt/vulkan-wsi-layer/build -j$(nproc)",
        "cmake --install /opt/vulkan-wsi-layer/build --prefix /usr",
        "ldconfig",
        "python3 -c \""
        "import json; p='/usr/share/vulkan/implicit_layer.d/VkLayer_window_system_integration.json'; "
        "d=json.load(open(p)); "
        "keep_inst={'VK_KHR_xcb_surface','VK_KHR_xlib_surface','VK_KHR_surface','VK_KHR_get_surface_capabilities2'}; "
        "d['layer']['instance_extensions']=[e for e in d['layer']['instance_extensions'] if e['name'] in keep_inst]; "
        "d['layer']['api_version']='1.3.204'; "
        "json.dump(d, open(p,'w'), indent=4)\"",
    )
    .apt_install(
        "curl",
        "xz-utils",
        "zstd",
        "gcc-mingw-w64-x86-64",
        "libfreetype6",
        "libfontconfig1",
        "libxcursor1",
        "libxi6",
        "libxcomposite1",
        "libxrender1",
        "libxfixes3",
        "libxinerama1",
        "libxext6",
    )
    .run_commands(
        "mkdir -p /opt/wine /opt/dxvk /opt/vkd3d-proton",
        "curl -fsSL -o /tmp/wine.tar.xz https://github.com/Kron4ek/Wine-Builds/releases/download/proton-11.0-3/wine-proton-11.0-3-amd64.tar.xz",
        "tar -xf /tmp/wine.tar.xz -C /opt/wine --strip-components=1 && rm -f /tmp/wine.tar.xz",
        "curl -fsSL -o /tmp/dxvk.tar.gz https://github.com/doitsujin/dxvk/releases/download/v3.2/dxvk-3.2.tar.gz",
        "tar -xzf /tmp/dxvk.tar.gz -C /opt/dxvk --strip-components=1 && rm -f /tmp/dxvk.tar.gz",
        "curl -fsSL -o /tmp/vkd3d.tar.zst https://github.com/HansKristian-Work/vkd3d-proton/releases/download/v3.1/vkd3d-proton-3.1.tar.zst",
        "tar --zstd -xf /tmp/vkd3d.tar.zst -C /opt/vkd3d-proton --strip-components=1 && rm -f /tmp/vkd3d.tar.zst",
        "Xvfb :98 -screen 0 640x480x24 >/dev/null 2>&1 & sleep 1; "
        "DISPLAY=:98 WINEDLLOVERRIDES='mscoree,mshtml=' WINEPREFIX=/opt/wineprefix WINEDEBUG=-all "
        "timeout 25 /opt/wine/bin/wine wineboot --init || true; "
        "WINEPREFIX=/opt/wineprefix timeout 10 /opt/wine/bin/wineserver -w || true",
    )
)

app = modal.App("vi-cloud-phase1-2")

D3D12_RGB_SRC = r"""
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <dxgi1_4.h>
#undef FORCEINLINE
#define FORCEINLINE __inline__
#define WIDL_C_INLINE_WRAPPERS
#include <d3d12.h>
#include <stdio.h>

typedef HRESULT (WINAPI *PFN_D3D12CreateDevice)(IUnknown*, D3D_FEATURE_LEVEL, REFIID, void**);

static LRESULT CALLBACK WndProc(HWND hWnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(hWnd, msg, wParam, lParam);
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hPrev; (void)lpCmd; (void)nShow;
    WNDCLASSA wc = {0};
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInst;
    wc.lpszClassName = "D3D12RGBCls";
    RegisterClassA(&wc);
    HWND hwnd = CreateWindowExA(0, wc.lpszClassName, "D3D12 RGB Test", WS_POPUP | WS_VISIBLE,
                                0, 0, 960, 540, NULL, NULL, hInst, NULL);
    ShowWindow(hwnd, SW_SHOW);
    UpdateWindow(hwnd);

    HMODULE d3d12_mod = LoadLibraryA("d3d12.dll");
    if (!d3d12_mod) { fprintf(stderr, "LoadLibrary d3d12.dll failed\n"); return 1; }
    PFN_D3D12CreateDevice pCreateDev = (PFN_D3D12CreateDevice)GetProcAddress(d3d12_mod, "D3D12CreateDevice");

    IDXGIFactory4 *fac = NULL;
    HRESULT hr = CreateDXGIFactory1(&IID_IDXGIFactory4, (void**)&fac);
    if (FAILED(hr)) { fprintf(stderr, "CreateDXGIFactory1 failed: 0x%lx\n", hr); return 2; }

    ID3D12Device *dev = NULL;
    hr = pCreateDev(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void**)&dev);
    if (FAILED(hr)) { fprintf(stderr, "D3D12CreateDevice failed: 0x%lx\n", hr); return 3; }

    D3D12_COMMAND_QUEUE_DESC qd = {0};
    qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    ID3D12CommandQueue *queue = NULL;
    hr = ID3D12Device_CreateCommandQueue(dev, &qd, &IID_ID3D12CommandQueue, (void**)&queue);
    if (FAILED(hr)) { fprintf(stderr, "CreateCommandQueue failed: 0x%lx\n", hr); return 4; }

    DXGI_SWAP_CHAIN_DESC1 scd = {0};
    scd.Width = 960; scd.Height = 540;
    scd.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    scd.SampleDesc.Count = 1;
    scd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    scd.BufferCount = 2;
    scd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;

    IDXGISwapChain1 *sc1 = NULL;
    hr = IDXGIFactory4_CreateSwapChainForHwnd(fac, (IUnknown*)queue, hwnd, &scd, NULL, NULL, &sc1);
    if (FAILED(hr)) { fprintf(stderr, "CreateSwapChainForHwnd failed: 0x%lx\n", hr); return 5; }
    IDXGISwapChain3 *sc3 = NULL;
    IDXGISwapChain1_QueryInterface(sc1, &IID_IDXGISwapChain3, (void**)&sc3);

    D3D12_DESCRIPTOR_HEAP_DESC rtv_hd = {0};
    rtv_hd.NumDescriptors = 2;
    rtv_hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV;
    ID3D12DescriptorHeap *rtv_heap = NULL;
    ID3D12Device_CreateDescriptorHeap(dev, &rtv_hd, &IID_ID3D12DescriptorHeap, (void**)&rtv_heap);
    UINT rtv_inc = ID3D12Device_GetDescriptorHandleIncrementSize(dev, D3D12_DESCRIPTOR_HEAP_TYPE_RTV);

    ID3D12Resource *rt[2] = {NULL, NULL};
    D3D12_CPU_DESCRIPTOR_HANDLE rtv_start = ID3D12DescriptorHeap_GetCPUDescriptorHandleForHeapStart(rtv_heap);
    for (UINT i = 0; i < 2; i++) {
        IDXGISwapChain3_GetBuffer(sc3, i, &IID_ID3D12Resource, (void**)&rt[i]);
        D3D12_CPU_DESCRIPTOR_HANDLE h = { rtv_start.ptr + i * rtv_inc };
        ID3D12Device_CreateRenderTargetView(dev, rt[i], NULL, h);
    }

    ID3D12CommandAllocator *ca = NULL;
    ID3D12Device_CreateCommandAllocator(dev, D3D12_COMMAND_LIST_TYPE_DIRECT, &IID_ID3D12CommandAllocator, (void**)&ca);
    ID3D12GraphicsCommandList *cl = NULL;
    ID3D12Device_CreateCommandList(dev, 0, D3D12_COMMAND_LIST_TYPE_DIRECT, ca, NULL, &IID_ID3D12GraphicsCommandList, (void**)&cl);
    ID3D12GraphicsCommandList_Close(cl);

    ID3D12Fence *fence = NULL;
    ID3D12Device_CreateFence(dev, 0, D3D12_FENCE_FLAG_NONE, &IID_ID3D12Fence, (void**)&fence);
    HANDLE ev = CreateEventA(NULL, FALSE, FALSE, NULL);
    UINT64 fval = 0;

    MSG msg = {0};
    const int total_frames = 320;
    for (int f = 0; f < total_frames; f++) {
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg); DispatchMessageA(&msg);
        }
        UINT idx = IDXGISwapChain3_GetCurrentBackBufferIndex(sc3);
        ID3D12CommandAllocator_Reset(ca);
        ID3D12GraphicsCommandList_Reset(cl, ca, NULL);

        D3D12_RESOURCE_BARRIER b1 = {0};
        b1.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
        b1.Transition.pResource = rt[idx];
        b1.Transition.StateBefore = D3D12_RESOURCE_STATE_PRESENT;
        b1.Transition.StateAfter = D3D12_RESOURCE_STATE_RENDER_TARGET;
        b1.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
        ID3D12GraphicsCommandList_ResourceBarrier(cl, 1, &b1);

        D3D12_CPU_DESCRIPTOR_HANDLE rtv = { rtv_start.ptr + idx * rtv_inc };
        float rgb[3][4] = {
            {1.0f, 0.0f, 0.0f, 1.0f},
            {0.0f, 1.0f, 0.0f, 1.0f},
            {0.0f, 0.0f, 1.0f, 1.0f},
        };
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, rgb[f % 3], 0, NULL);

        // Also draw a white moving box so spatial changes are unmistakable
        LONG bx = (f * 3) % 860;
        LONG by = (f * 2) % 440;
        D3D12_RECT box = {bx, by, bx + 100, by + 100};
        float white[4] = {1.0f, 1.0f, 1.0f, 1.0f};
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, white, 1, &box);

        D3D12_RESOURCE_BARRIER b2 = b1;
        b2.Transition.StateBefore = D3D12_RESOURCE_STATE_RENDER_TARGET;
        b2.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;
        ID3D12GraphicsCommandList_ResourceBarrier(cl, 1, &b2);
        ID3D12GraphicsCommandList_Close(cl);

        ID3D12CommandList *lists[] = {(ID3D12CommandList*)cl};
        ID3D12CommandQueue_ExecuteCommandLists(queue, 1, lists);
        HRESULT phr = IDXGISwapChain3_Present(sc3, 0, 0);
        if (FAILED(phr)) { fprintf(stderr, "Present failed at frame %d: 0x%lx\n", f, phr); return 6; }

        fval++;
        ID3D12CommandQueue_Signal(queue, fence, fval);
        if (ID3D12Fence_GetCompletedValue(fence) < fval) {
            ID3D12Fence_SetEventOnCompletion(fence, fval, ev);
            WaitForSingleObject(ev, INFINITE);
        }
        if (f == 0 || f == 100 || f == 319) {
            fprintf(stderr, "D3D12_OK frame=%d\n", f);
            fflush(stderr);
        }
    }
    fprintf(stderr, "D3D12_COMPLETED_ALL %d\n", total_frames);
    fflush(stderr);
    return 0;
}
"""


@app.function(image=image, gpu="T4", timeout=90)
def run_phase1_2():
    os.makedirs("/tmp/dx12_rgb", exist_ok=True)
    os.makedirs("/tmp/wsi_dump", exist_ok=True)
    with open("/tmp/d3d12_rgb.c", "w") as f:
        f.write(D3D12_RGB_SRC)

    subprocess.run(
        ["x86_64-w64-mingw32-gcc", "/tmp/d3d12_rgb.c", "-o", "/tmp/dx12_rgb/d3d12_rgb.exe",
         "-ldxgi", "-ldxguid", "-luuid", "-lgdi32", "-luser32", "-mwindows"],
        check=True,
    )
    subprocess.run("cp /opt/dxvk/x64/dxgi.dll /tmp/dx12_rgb/", shell=True, check=True)
    subprocess.run("cp /opt/vkd3d-proton/x64/*.dll /tmp/dx12_rgb/", shell=True, check=True)

    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "960x540x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)

    env = os.environ.copy()
    env["PATH"] = "/opt/wine/bin:" + env.get("PATH", "")
    env["WINEPREFIX"] = "/opt/wineprefix"
    env["DISPLAY"] = ":99"
    env["VK_ICD_FILENAMES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    env["VK_DRIVER_FILES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    env["WSI_X11_FORCE_SHM"] = "1"
    env["WSI_NO_SYNC_FD"] = "1"
    env["WSI_FAKE_DRM_DEVICE"] = "0"
    env["WSI_EMULATE_DMABUF_EXPORT"] = "0"
    env["WSI_HIDE_LOW_LATENCY2"] = "1"
    env["VKD3D_DISABLE_EXTENSIONS"] = "VK_NV_low_latency2"
    env["DXVK_CONFIG"] = "dxvk.enableNvLowLatency2 = False; dxgi.enableNvLowLatency2 = False"
    env["WSI_DUMP_DIR"] = "/tmp/wsi_dump"
    env["WSI_CHECK_X11_ERRORS"] = "1"
    env["VULKAN_WSI_DEBUG_LEVEL"] = "3"
    env["WINEDLLOVERRIDES"] = "d3d12,d3d12core,dxgi=n;mscoree,mshtml="
    env["WINEDEBUG"] = "-all,err+vulkan"

    t0 = time.time()
    proc = subprocess.Popen(
        ["/opt/wine/bin/wine", "/tmp/dx12_rgb/d3d12_rgb.exe"],
        env=env,
        cwd="/tmp/dx12_rgb",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    # Grab one X11 frame mid-run (~2.5s in) to compare X11 vs staging dump
    time.sleep(2.5)
    x11_png = "/tmp/wsi_dump/x11_grab.png"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "x11grab", "-video_size", "960x540", "-i", ":99", "-frames:v", "1", x11_png],
        check=False,
    )
    try:
        out, _ = proc.communicate(timeout=35)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    elapsed = time.time() - t0
    subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    xvfb.terminate()

    files_b64 = {}
    for fn in sorted(os.listdir("/tmp/wsi_dump")):
        p = os.path.join("/tmp/wsi_dump", fn)
        with open(p, "rb") as f:
            files_b64[fn] = base64.b64encode(f.read()).decode("ascii")

    return {
        "exit_code": proc.returncode,
        "elapsed_s": elapsed,
        "output": out,
        "files_b64": files_b64,
    }


@app.local_entrypoint()
def main():
    res = run_phase1_2.remote()
    print(f"EXIT={res['exit_code']} ELAPSED={res['elapsed_s']:.2f}s")
    print("=== OUTPUT ===")
    print(res["output"])
    out_dir = r"artifacts\legacy\phase2_dumps"
    os.makedirs(out_dir, exist_ok=True)
    for fn, b64 in res["files_b64"].items():
        p = os.path.join(out_dir, fn)
        with open(p, "wb") as f:
            f.write(base64.b64decode(b64))
        print(f"Saved {p} ({os.path.getsize(p)} bytes)")
