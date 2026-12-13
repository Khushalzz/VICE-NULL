import base64
import os
import subprocess
import time
import modal

wsi_base_image = (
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
        # Fetch Khronos Vulkan-Headers matching the layer's validated version (1.4.356+)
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
    )
)

app = modal.App("dxvk-vkd3d-wsi-test")

image = (
    wsi_base_image.apt_install(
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
        "mkdir -p /opt/wine /opt/dxvk /opt/vkd3d-proton /opt/samples",
        "curl -fsSL -o /tmp/wine.tar.xz https://github.com/Kron4ek/Wine-Builds/releases/download/proton-11.0-3/wine-proton-11.0-3-amd64.tar.xz",
        "tar -xf /tmp/wine.tar.xz -C /opt/wine --strip-components=1 && rm -f /tmp/wine.tar.xz",
        "curl -fsSL -o /tmp/dxvk.tar.gz https://github.com/doitsujin/dxvk/releases/download/v3.2/dxvk-3.2.tar.gz",
        "tar -xzf /tmp/dxvk.tar.gz -C /opt/dxvk --strip-components=1 && rm -f /tmp/dxvk.tar.gz",
        "curl -fsSL -o /tmp/vkd3d.tar.zst https://github.com/HansKristian-Work/vkd3d-proton/releases/download/v3.1/vkd3d-proton-3.1.tar.zst",
        "tar --zstd -xf /tmp/vkd3d.tar.zst -C /opt/vkd3d-proton --strip-components=1 && rm -f /tmp/vkd3d.tar.zst",
    )
    .run_commands(
        # Trim layer JSON instance_extensions to those supported by Ubuntu 22.04 Vulkan Loader 1.3.204
        "python3 -c \""
        "import json; p='/usr/share/vulkan/implicit_layer.d/VkLayer_window_system_integration.json'; "
        "d=json.load(open(p)); "
        "keep_inst={'VK_KHR_xcb_surface','VK_KHR_xlib_surface','VK_KHR_surface','VK_KHR_get_surface_capabilities2'}; "
        "d['layer']['instance_extensions']=[e for e in d['layer']['instance_extensions'] if e['name'] in keep_inst]; "
        "d['layer']['api_version']='1.3.204'; "
        "json.dump(d, open(p,'w'), indent=4)\"",
        # Pre-initialize Wine prefix on CPU builder so GPU container doesn't spend time booting Wine
        "Xvfb :98 -screen 0 640x480x24 >/dev/null 2>&1 & sleep 1; "
        "DISPLAY=:98 WINEDLLOVERRIDES='mscoree,mshtml=' WINEPREFIX=/opt/wineprefix WINEDEBUG=-all "
        "timeout 25 /opt/wine/bin/wine wineboot --init || true; "
        "WINEPREFIX=/opt/wineprefix timeout 10 /opt/wine/bin/wineserver -w || true",
    )
)

D3D11_SRC = r"""
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d11.h>
#include <dxgi.h>
#include <d3dcompiler.h>
#include <math.h>
#include <stdio.h>

typedef HRESULT (WINAPI *PFN_D3DCompile)(LPCVOID, SIZE_T, LPCSTR, const D3D_SHADER_MACRO*, ID3DInclude*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);

typedef struct { float x, y, z, r, g, b, a; } Vertex;

static const char *g_hlsl =
"struct VS_IN { float3 pos : POSITION; float4 col : COLOR; };\n"
"struct PS_IN { float4 pos : SV_POSITION; float4 col : COLOR; };\n"
"PS_IN VSMain(VS_IN input) { PS_IN o; o.pos = float4(input.pos, 1.0); o.col = input.col; return o; }\n"
"float4 PSMain(PS_IN input) : SV_TARGET { return input.col; }\n";

static LRESULT CALLBACK WndProc(HWND hWnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(hWnd, msg, wParam, lParam);
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hPrev; (void)lpCmd; (void)nShow;
    WNDCLASSA wc = {0};
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInst;
    wc.lpszClassName = "D3D11TestCls";
    RegisterClassA(&wc);
    HWND hwnd = CreateWindowExA(0, wc.lpszClassName, "DXVK D3D11 Test", WS_POPUP | WS_VISIBLE,
                                0, 0, 960, 540, NULL, NULL, hInst, NULL);
    ShowWindow(hwnd, SW_SHOW);
    UpdateWindow(hwnd);

    DXGI_SWAP_CHAIN_DESC scd = {0};
    scd.BufferCount = 2;
    scd.BufferDesc.Width = 960;
    scd.BufferDesc.Height = 540;
    scd.BufferDesc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    scd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    scd.OutputWindow = hwnd;
    scd.SampleDesc.Count = 1;
    scd.Windowed = TRUE;
    scd.SwapEffect = DXGI_SWAP_EFFECT_DISCARD;

    IDXGISwapChain *sc = NULL;
    ID3D11Device *dev = NULL;
    ID3D11DeviceContext *ctx = NULL;
    D3D_FEATURE_LEVEL fl;
    HRESULT hr = D3D11CreateDeviceAndSwapChain(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0,
                                               D3D11_SDK_VERSION, &scd, &sc, &dev, &fl, &ctx);
    if (FAILED(hr)) { fprintf(stderr, "D3D11CreateDeviceAndSwapChain failed: 0x%lx\n", hr); return 1; }

    ID3D11Texture2D *bb = NULL;
    IDXGISwapChain_GetBuffer(sc, 0, &IID_ID3D11Texture2D, (void**)&bb);
    ID3D11RenderTargetView *rtv = NULL;
    ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource*)bb, NULL, &rtv);
    ID3D11Texture2D_Release(bb);

    HMODULE d3dc = LoadLibraryA("d3dcompiler_47.dll");
    PFN_D3DCompile pCompile = d3dc ? (PFN_D3DCompile)GetProcAddress(d3dc, "D3DCompile") : NULL;
    ID3DBlob *vsb = NULL, *psb = NULL, *errb = NULL;
    ID3D11VertexShader *vs = NULL;
    ID3D11PixelShader *ps = NULL;
    ID3D11InputLayout *il = NULL;
    ID3D11Buffer *vb = NULL;
    if (pCompile) {
        pCompile(g_hlsl, strlen(g_hlsl), NULL, NULL, NULL, "VSMain", "vs_4_0", 0, 0, &vsb, &errb);
        pCompile(g_hlsl, strlen(g_hlsl), NULL, NULL, NULL, "PSMain", "ps_4_0", 0, 0, &psb, &errb);
        if (vsb && psb) {
            ID3D11Device_CreateVertexShader(dev, ID3D10Blob_GetBufferPointer(vsb), ID3D10Blob_GetBufferSize(vsb), NULL, &vs);
            ID3D11Device_CreatePixelShader(dev, ID3D10Blob_GetBufferPointer(psb), ID3D10Blob_GetBufferSize(psb), NULL, &ps);
            D3D11_INPUT_ELEMENT_DESC ied[] = {
                {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0},
                {"COLOR", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 12, D3D11_INPUT_PER_VERTEX_DATA, 0},
            };
            ID3D11Device_CreateInputLayout(dev, ied, 2, ID3D10Blob_GetBufferPointer(vsb), ID3D10Blob_GetBufferSize(vsb), &il);
        }
    }
    D3D11_BUFFER_DESC bd = {0};
    bd.ByteWidth = sizeof(Vertex) * 3;
    bd.Usage = D3D11_USAGE_DYNAMIC;
    bd.BindFlags = D3D11_BIND_VERTEX_BUFFER;
    bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    ID3D11Device_CreateBuffer(dev, &bd, NULL, &vb);

    D3D11_VIEWPORT vp = {0, 0, 960.0f, 540.0f, 0.0f, 1.0f};
    DWORD start = GetTickCount();
    MSG msg = {0};
    int frames = 0;
    while (GetTickCount() - start < 8000) {
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            if (msg.message == WM_QUIT) break;
            TranslateMessage(&msg); DispatchMessageA(&msg);
        }
        float t = (GetTickCount() - start) * 0.003f;
        float clr[4] = {0.08f, 0.10f, 0.14f, 1.0f};
        ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &rtv, NULL);
        ID3D11DeviceContext_RSSetViewports(ctx, 1, &vp);
        ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, clr);
        if (vs && ps && il && vb) {
            D3D11_MAPPED_SUBRESOURCE ms;
            if (SUCCEEDED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource*)vb, 0, D3D11_MAP_WRITE_DISCARD, 0, &ms))) {
                Vertex *v = (Vertex*)ms.pData;
                float a0 = t, a1 = t + 2.0944f, a2 = t + 4.1888f;
                v[0] = (Vertex){0.6f * cosf(a0), 0.6f * sinf(a0), 0.0f, 1, 0.2f, 0.2f, 1};
                v[1] = (Vertex){0.6f * cosf(a1), 0.6f * sinf(a1), 0.0f, 0.2f, 1, 0.2f, 1};
                v[2] = (Vertex){0.6f * cosf(a2), 0.6f * sinf(a2), 0.0f, 0.2f, 0.5f, 1, 1};
                ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource*)vb, 0);
            }
            UINT stride = sizeof(Vertex), offset = 0;
            ID3D11DeviceContext_IASetInputLayout(ctx, il);
            ID3D11DeviceContext_IASetVertexBuffers(ctx, 0, 1, &vb, &stride, &offset);
            ID3D11DeviceContext_IASetPrimitiveTopology(ctx, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            ID3D11DeviceContext_VSSetShader(ctx, vs, NULL, 0);
            ID3D11DeviceContext_PSSetShader(ctx, ps, NULL, 0);
            ID3D11DeviceContext_Draw(ctx, 3, 0);
        }
        HRESULT phr = IDXGISwapChain_Present(sc, 1, 0);
        if (frames == 0 || frames == 5 || frames == 20) { fprintf(stderr, "D3D11 Present#%d hr=0x%lx\n", frames, phr); fflush(stderr); }
        frames++;
    }
    return 0;
}
"""

D3D12_SRC = r"""
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <dxgi1_4.h>
#include <d3dcompiler.h>
#undef FORCEINLINE
#define FORCEINLINE __inline__
#define WIDL_C_INLINE_WRAPPERS
#include <d3d12.h>
#include <math.h>
#include <stdio.h>

typedef HRESULT (WINAPI *PFN_D3D12CreateDevice)(IUnknown*, D3D_FEATURE_LEVEL, REFIID, void**);
typedef HRESULT (WINAPI *PFN_D3D12SerializeRootSignature)(const D3D12_ROOT_SIGNATURE_DESC*, D3D_ROOT_SIGNATURE_VERSION, ID3DBlob**, ID3DBlob**);
typedef HRESULT (WINAPI *PFN_D3DCompile)(LPCVOID, SIZE_T, LPCSTR, const D3D_SHADER_MACRO*, ID3DInclude*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);

typedef struct { float x, y, z, r, g, b, a; } Vertex;

static const char *g_hlsl =
"struct VS_IN { float3 pos : POSITION; float4 col : COLOR; };\n"
"struct PS_IN { float4 pos : SV_POSITION; float4 col : COLOR; };\n"
"PS_IN VSMain(VS_IN input) { PS_IN o; o.pos = float4(input.pos, 1.0); o.col = input.col; return o; }\n"
"float4 PSMain(PS_IN input) : SV_TARGET { return input.col; }\n";

static LRESULT CALLBACK WndProc(HWND hWnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(hWnd, msg, wParam, lParam);
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hPrev; (void)lpCmd; (void)nShow;
    WNDCLASSA wc = {0};
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInst;
    wc.lpszClassName = "D3D12TestCls";
    RegisterClassA(&wc);
    HWND hwnd = CreateWindowExA(0, wc.lpszClassName, "VKD3D-Proton D3D12 Test", WS_POPUP | WS_VISIBLE,
                                0, 0, 960, 540, NULL, NULL, hInst, NULL);
    ShowWindow(hwnd, SW_SHOW);
    UpdateWindow(hwnd);

    HMODULE d3d12_mod = LoadLibraryA("d3d12.dll");
    if (!d3d12_mod) { fprintf(stderr, "LoadLibrary d3d12.dll failed\n"); return 1; }
    PFN_D3D12CreateDevice pCreateDev = (PFN_D3D12CreateDevice)GetProcAddress(d3d12_mod, "D3D12CreateDevice");
    PFN_D3D12SerializeRootSignature pSerRS = (PFN_D3D12SerializeRootSignature)GetProcAddress(d3d12_mod, "D3D12SerializeRootSignature");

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

    // Optional PSO + VB for rotating triangle via d3dcompiler_47.dll
    ID3D12RootSignature *rs = NULL;
    ID3D12PipelineState *pso = NULL;
    ID3D12Resource *vb = NULL;
    D3D12_VERTEX_BUFFER_VIEW vbv = {0};
    void *vb_ptr = NULL;

    HMODULE d3dc = LoadLibraryA("d3dcompiler_47.dll");
    PFN_D3DCompile pCompile = d3dc ? (PFN_D3DCompile)GetProcAddress(d3dc, "D3DCompile") : NULL;
    if (pCompile && pSerRS) {
        D3D12_ROOT_SIGNATURE_DESC rsd = {0};
        rsd.Flags = D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT;
        ID3DBlob *rsb = NULL, *errb = NULL, *vsb = NULL, *psb = NULL;
        pSerRS(&rsd, D3D_ROOT_SIGNATURE_VERSION_1, &rsb, &errb);
        if (rsb) ID3D12Device_CreateRootSignature(dev, 0, ID3D10Blob_GetBufferPointer(rsb), ID3D10Blob_GetBufferSize(rsb), &IID_ID3D12RootSignature, (void**)&rs);
        pCompile(g_hlsl, strlen(g_hlsl), NULL, NULL, NULL, "VSMain", "vs_5_0", 0, 0, &vsb, &errb);
        pCompile(g_hlsl, strlen(g_hlsl), NULL, NULL, NULL, "PSMain", "ps_5_0", 0, 0, &psb, &errb);
        if (rs && vsb && psb) {
            D3D12_INPUT_ELEMENT_DESC ied[] = {
                {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
                {"COLOR", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 12, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
            };
            D3D12_GRAPHICS_PIPELINE_STATE_DESC pso_d = {0};
            pso_d.pRootSignature = rs;
            pso_d.VS = (D3D12_SHADER_BYTECODE){ ID3D10Blob_GetBufferPointer(vsb), ID3D10Blob_GetBufferSize(vsb) };
            pso_d.PS = (D3D12_SHADER_BYTECODE){ ID3D10Blob_GetBufferPointer(psb), ID3D10Blob_GetBufferSize(psb) };
            pso_d.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
            pso_d.SampleMask = UINT_MAX;
            pso_d.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
            pso_d.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
            pso_d.InputLayout = (D3D12_INPUT_LAYOUT_DESC){ ied, 2 };
            pso_d.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
            pso_d.NumRenderTargets = 1;
            pso_d.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
            pso_d.SampleDesc.Count = 1;
            ID3D12Device_CreateGraphicsPipelineState(dev, &pso_d, &IID_ID3D12PipelineState, (void**)&pso);

            D3D12_HEAP_PROPERTIES hp = { D3D12_HEAP_TYPE_UPLOAD, 0, 0, 1, 1 };
            D3D12_RESOURCE_DESC rd = { D3D12_RESOURCE_DIMENSION_BUFFER, 0, sizeof(Vertex)*3, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1,0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, 0 };
            ID3D12Device_CreateCommittedResource(dev, &hp, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_GENERIC_READ, NULL, &IID_ID3D12Resource, (void**)&vb);
            if (vb) {
                ID3D12Resource_Map(vb, 0, NULL, &vb_ptr);
                vbv.BufferLocation = ID3D12Resource_GetGPUVirtualAddress(vb);
                vbv.StrideInBytes = sizeof(Vertex);
                vbv.SizeInBytes = sizeof(Vertex) * 3;
            }
        }
    }

    D3D12_VIEWPORT vp = {0, 0, 960.0f, 540.0f, 0.0f, 1.0f};
    D3D12_RECT sr = {0, 0, 960, 540};
    DWORD start = GetTickCount();
    MSG msg = {0};
    int frames = 0;
    while (GetTickCount() - start < 8000) {
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            if (msg.message == WM_QUIT) break;
            TranslateMessage(&msg); DispatchMessageA(&msg);
        }
        UINT idx = IDXGISwapChain3_GetCurrentBackBufferIndex(sc3);
        ID3D12CommandAllocator_Reset(ca);
        ID3D12GraphicsCommandList_Reset(cl, ca, pso);

        D3D12_RESOURCE_BARRIER b1 = {0};
        b1.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
        b1.Transition.pResource = rt[idx];
        b1.Transition.StateBefore = D3D12_RESOURCE_STATE_PRESENT;
        b1.Transition.StateAfter = D3D12_RESOURCE_STATE_RENDER_TARGET;
        b1.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
        ID3D12GraphicsCommandList_ResourceBarrier(cl, 1, &b1);

        D3D12_CPU_DESCRIPTOR_HANDLE rtv = { rtv_start.ptr + idx * rtv_inc };
        float clr[4] = {0.10f, 0.06f, 0.14f, 1.0f};
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, clr, 0, NULL);

        float t = (GetTickCount() - start) * 0.003f;
        if (pso && vb_ptr) {
            Vertex *v = (Vertex*)vb_ptr;
            float a0 = t, a1 = t + 2.0944f, a2 = t + 4.1888f;
            v[0] = (Vertex){0.6f * cosf(a0), 0.6f * sinf(a0), 0.0f, 1, 0.8f, 0.1f, 1};
            v[1] = (Vertex){0.6f * cosf(a1), 0.6f * sinf(a1), 0.0f, 0.1f, 1, 0.8f, 1};
            v[2] = (Vertex){0.6f * cosf(a2), 0.6f * sinf(a2), 0.0f, 0.8f, 0.2f, 1, 1};
            ID3D12GraphicsCommandList_SetGraphicsRootSignature(cl, rs);
            ID3D12GraphicsCommandList_RSSetViewports(cl, 1, &vp);
            ID3D12GraphicsCommandList_RSSetScissorRects(cl, 1, &sr);
            ID3D12GraphicsCommandList_OMSetRenderTargets(cl, 1, &rtv, FALSE, NULL);
            ID3D12GraphicsCommandList_IASetPrimitiveTopology(cl, D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            ID3D12GraphicsCommandList_IASetVertexBuffers(cl, 0, 1, &vbv);
            ID3D12GraphicsCommandList_DrawInstanced(cl, 3, 1, 0, 0);
        } else {
            LONG cx = (LONG)(480 + 250 * cosf(t));
            LONG cy = (LONG)(270 + 150 * sinf(t));
            D3D12_RECT r2 = {cx - 60, cy - 60, cx + 60, cy + 60};
            float box_clr[4] = {0.2f, 0.9f, 0.4f, 1.0f};
            ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, box_clr, 1, &r2);
        }

        D3D12_RESOURCE_BARRIER b2 = b1;
        b2.Transition.StateBefore = D3D12_RESOURCE_STATE_RENDER_TARGET;
        b2.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;
        ID3D12GraphicsCommandList_ResourceBarrier(cl, 1, &b2);
        ID3D12GraphicsCommandList_Close(cl);

        ID3D12CommandList *lists[] = {(ID3D12CommandList*)cl};
        ID3D12CommandQueue_ExecuteCommandLists(queue, 1, lists);
        HRESULT phr = IDXGISwapChain3_Present(sc3, 1, 0);
        if (frames == 0 || frames == 5 || frames == 20) { fprintf(stderr, "D3D12 Present#%d hr=0x%lx\n", frames, phr); fflush(stderr); }
        frames++;

        fval++;
        ID3D12CommandQueue_Signal(queue, fence, fval);
        if (ID3D12Fence_GetCompletedValue(fence) < fval) {
            ID3D12Fence_SetEventOnCompletion(fence, fval, ev);
            WaitForSingleObject(ev, INFINITE);
        }
    }
    return 0;
}
"""


@app.function(image=image, gpu="T4", timeout=90)
def run_dx_tests():
    print("Step 1: Compiling D3D11/D3D12 samples...", flush=True)
    # Write and compile both samples inside /opt/samples
    with open("/tmp/d3d11_sample.c", "w") as f:
        f.write(D3D11_SRC)
    with open("/tmp/d3d12_sample.c", "w") as f:
        f.write(D3D12_SRC)

    os.makedirs("/tmp/dx11", exist_ok=True)
    os.makedirs("/tmp/dx12", exist_ok=True)

    subprocess.run(
        ["x86_64-w64-mingw32-gcc", "/tmp/d3d11_sample.c", "-o", "/tmp/dx11/d3d11_sample.exe",
         "-ld3d11", "-ldxgi", "-ldxguid", "-luuid", "-lgdi32", "-luser32", "-lm", "-mwindows"],
        check=True,
    )
    subprocess.run(
        ["x86_64-w64-mingw32-gcc", "/tmp/d3d12_sample.c", "-o", "/tmp/dx12/d3d12_sample.exe",
         "-ldxgi", "-ldxguid", "-luuid", "-lgdi32", "-luser32", "-lm", "-mwindows"],
        check=True,
    )

    # Copy DXVK + VKD3D-Proton DLLs beside the test executables
    subprocess.run("cp /opt/dxvk/x64/*.dll /tmp/dx11/", shell=True, check=True)
    subprocess.run("cp /opt/dxvk/x64/dxgi.dll /tmp/dx12/", shell=True, check=True)
    subprocess.run("cp /opt/vkd3d-proton/x64/*.dll /tmp/dx12/", shell=True, check=True)

    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "960x540x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)

    base_env = os.environ.copy()
    base_env["PATH"] = "/opt/wine/bin:" + base_env.get("PATH", "")
    base_env["WINEPREFIX"] = "/opt/wineprefix"
    base_env["DISPLAY"] = ":99"
    base_env["VK_ICD_FILENAMES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    base_env["VK_DRIVER_FILES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    base_env["WSI_X11_FORCE_SHM"] = "1"
    base_env["WSI_NO_SYNC_FD"] = "1"
    base_env["WSI_FAKE_DRM_DEVICE"] = "0"
    base_env["WSI_EMULATE_DMABUF_EXPORT"] = "0"
    base_env["VULKAN_WSI_DEBUG_LEVEL"] = "3"
    base_env["WINEDEBUG"] = "-all,err+vulkan"

    wine_bin = "/opt/wine/bin/wine64" if os.path.exists("/opt/wine/bin/wine64") else "/opt/wine/bin/wine"
    wineserver_bin = "/opt/wine/bin/wineserver"

    # Quick prefix copy/ensure without long wineboot wait
    if not os.path.exists("/opt/wineprefix/system.reg"):
        print(f"Step 2: wineboot --init using {wine_bin}...", flush=True)
        boot_env = base_env.copy()
        boot_env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
        try:
            subprocess.run([wine_bin, "wineboot", "--init"], env=boot_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15)
        except subprocess.TimeoutExpired:
            print("wineboot timed out after 15s, continuing...", flush=True)
    else:
        print("Step 2: Using pre-initialized /opt/wineprefix", flush=True)

    def run_sample(name: str, exe: str, extra_env: dict):
        print(f"Step 3: Running {name}...", flush=True)
        env = base_env.copy()
        env.update(extra_env)
        env["WINEDLLOVERRIDES"] = env.get("WINEDLLOVERRIDES", "") + ";mscoree,mshtml="
        log_path = f"/tmp/{name}.log"
        log_f = open(log_path, "w")
        proc = subprocess.Popen([wine_bin, exe], env=env, cwd=os.path.dirname(exe), stdout=log_f, stderr=subprocess.STDOUT)
        for _ in range(25):
            if proc.poll() is not None:
                break
            with open(log_path, "r", errors="replace") as lf:
                if "Present#5" in lf.read():
                    break
            time.sleep(0.3)
        time.sleep(0.3)
        alive = proc.poll() is None
        frames = {}
        for i in (1, 2):
            png = f"/tmp/{name}_frame_{i}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "x11grab", "-video_size", "960x540", "-i", ":99", "-frames:v", "1", png],
                check=False,
                timeout=5,
            )
            if os.path.exists(png):
                with open(png, "rb") as f:
                    frames[f"{name}_frame_{i}.png"] = base64.b64encode(f.read()).decode("ascii")
            time.sleep(0.8)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        subprocess.run([wineserver_bin, "-k"], env=base_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        log_f.close()
        with open(log_path, "r", errors="replace") as f:
            log_text = f.read()
        print(f"Finished {name}: alive_at_2.5s={alive} exit={proc.returncode}", flush=True)
        return {"alive_at_2s": alive, "exit_code": proc.returncode, "log": log_text, "frames": frames}

    dx11_res = run_sample(
        "dxvk_d3d11",
        "/tmp/dx11/d3d11_sample.exe",
        {
            "WINEDLLOVERRIDES": "d3d11,dxgi=n",
            "DXVK_HUD": "devinfo,fps",
            "DXVK_LOG_LEVEL": "info",
            "DXVK_LOG_PATH": "/tmp/dx11",
        },
    )

    dx12_res = run_sample(
        "vkd3d_d3d12",
        "/tmp/dx12/d3d12_sample.exe",
        {
            "WINEDLLOVERRIDES": "d3d12,d3d12core,dxgi=n",
            "DXVK_HUD": "devinfo,fps",
            "VKD3D_DEBUG": "warn",
        },
    )

    xvfb.terminate()
    dxvk_logs = ""
    for fn in os.listdir("/tmp/dx11"):
        if fn.endswith(".log"):
            with open(os.path.join("/tmp/dx11", fn), "r", errors="replace") as f:
                dxvk_logs += f"\n--- {fn} ---\n" + f.read()

    return {"dx11": dx11_res, "dx12": dx12_res, "dxvk_logs": dxvk_logs}


@app.local_entrypoint()
def main():
    res = run_dx_tests.remote()
    out_dir = r"artifacts\legacy\frames"
    os.makedirs(out_dir, exist_ok=True)
    for tag in ("dx11", "dx12"):
        r = res[tag]
        print(f"=== {tag.upper()} alive_at_2s={r['alive_at_2s']} exit={r['exit_code']} ===")
        print(r["log"][-4000:])
        for name, b64 in r["frames"].items():
            path = os.path.join(out_dir, name)
            with open(path, "wb") as f:
                f.write(base64.b64decode(b64))
            print(f"Saved {path}")
    print("=== DXVK FILE LOGS ===")
    print(res["dxvk_logs"][-4000:])
