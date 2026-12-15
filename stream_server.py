import csv
import hashlib
import hmac
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import zipfile
import modal

VKX_MODE = os.environ.get("VI_CLOUD_VKX") == "1"
if VKX_MODE:
    from vkx_runtime import NativeSession, build_image, BASE
    image = build_image()
else:
    from cloud_runtime import ASSET_PARENT, MANIFEST, fingerprint, image, prepare_runtime, wine_environment
from stream_protocol import (
    FLAG_HAS_CONFIG,
    FLAG_KEYFRAME,
    MAGIC_AUDIO,
    MAGIC_VIDEO,
    AnnexBFrameAssembler,
    now_us,
    pack_packet,
)

app = modal.App("vi-cloud-v2")
assets = modal.Volume.from_name("victory-game-assets").with_mount_options(read_only=True)
ASSET_ROOT = Path("/game_assets")
RUNTIME = Path("/tmp/vi_cloud_v2")
GAME_STATE = Path("/tmp/vi_cloud_v2_game")
PLAY_GPU = os.environ.get("VI_CLOUD_PLAY_GPU", "L40S" if VKX_MODE else "T4")
PLAY_CPU, PLAY_MEMORY, PLAY_TIMEOUT = {
    "T4": (8, 32768, 1200),
    "A10": (16, 32768, 3900),
    "L4": (32, 32768, 3900),
    "L40S": (24, 65536, 3900),
    "RTX-PRO-6000": (32, 65536, 3900),
    "A100-80GB": (32, 65536, 3900),
}[PLAY_GPU]
PLAY_CPU = int(os.environ.get("VI_CLOUD_PLAY_CPU", str(PLAY_CPU)))
if PLAY_CPU < 1:
    raise ValueError("VI_CLOUD_PLAY_CPU must be a positive integer")
PLAY_MEMORY = int(os.environ.get("VI_CLOUD_PLAY_MEMORY", str(PLAY_MEMORY)))
if PLAY_MEMORY < 1024:
    raise ValueError("VI_CLOUD_PLAY_MEMORY must be at least 1024 MiB")
REGION_SPEC = [r.strip() for r in os.environ.get("VI_CLOUD_REGION", "").split(",") if r.strip()] or None
LAVAPIPE = os.environ.get("VI_CLOUD_LAVAPIPE") == "1"
if VKX_MODE and LAVAPIPE:
    raise ValueError("vkx requires the NVIDIA driver")
PLAY_STATE_VOLUME = modal.Volume.from_name(
    "vi-cloud-lavapipe-state" if LAVAPIPE else "vi-cloud-play-state", create_if_missing=not VKX_MODE
)
STREAM_VOLUMES = {str(ASSET_ROOT): assets, str(GAME_STATE): PLAY_STATE_VOLUME}

if VKX_MODE:
    STREAM_VOLUMES = {ASSET_ROOT.as_posix(): assets, GAME_STATE.as_posix(): PLAY_STATE_VOLUME.with_mount_options(read_only=True)}
    VKX_CACHE = modal.Volume.from_name("vi-cloud-vkx-shaders", create_if_missing=True)
    STREAM_VOLUMES["/vkx_cache"] = VKX_CACHE
    STREAM_VOLUMES["/nativ64_app"] = modal.Volume.from_name("vi-cloud-nativ64-app").with_mount_options(read_only=True)

KEY = re.compile(
    r"(?:[A-Za-z0-9]|F(?:[1-9]|1[0-2])|space|Return|Escape|Tab|BackSpace|"
    r"Shift_[LR]|Control_[LR]|Alt_[LR]|Left|Right|Up|Down|"
    r"KP_(?:[0-9]|Enter|Add|Subtract|Multiply|Divide|Decimal)|"
    r"minus|equal|bracketleft|bracketright|backslash|comma|period|slash|semicolon|"
    r"apostrophe|grave|Caps_Lock|Insert|Delete|Home|End|Page_Up|Page_Down)\Z"
)

TIAMAT_ARCHIVE = "tiamat-0.4.2-x86_64-pc-windows-msvc.zip"
TIAMAT_SHA256 = "0022d7ce3bef00fb1dab2bf54cbd7244104baa6d540091de572a44ebf45e8413"
TIAMAT_URL = "https://github.com/IridesiumResearch/Tiamat-Voxel-Game/releases/download/v0.4.2/" + TIAMAT_ARCHIVE


def stage_tiamat():
    archive = RUNTIME / TIAMAT_ARCHIVE
    subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "75", "-o", str(archive), TIAMAT_URL], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != TIAMAT_SHA256:
        raise RuntimeError("Tiamat release checksum mismatch")
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(RUNTIME)
    work = RUNTIME / archive.stem / "current"
    (work / "client.toml").write_text("menu = false\nview_distance = 4\nvertical_view_distance = 5\nvsync = true\n")
    for name in ("d3d12.dll", "d3d12core.dll", "dxgi.dll", "dxil.dll", "dxcompiler.dll"):
        shutil.copy2(RUNTIME / name, work / name)
    return work


def stage_newguy(package_url, expected_hash):
    from urllib.parse import urlparse

    host = urlparse(package_url)
    if host.scheme != "https" or not host.hostname or not host.hostname.endswith(".r2.cloudflarestorage.com"):
        raise ValueError("Expected the itch.io release download URL")
    archive = RUNTIME / "newguy.zip"
    status = subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "180", "-o", str(archive), package_url])
    if status.returncode:
        raise RuntimeError(f"Official New Guy download failed with curl exit {status.returncode}")
    with archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected_hash:
            raise RuntimeError("New Guy download disagrees with the local official package hash")
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(RUNTIME / "newguy")
    candidates = list((RUNTIME / "newguy").rglob("MiniJam223-Win64-Shipping.exe"))
    if len(candidates) != 1:
        raise RuntimeError("The official game package did not contain the expected shipping executable")
    executable = candidates[0]
    for name in ("d3d12.dll", "d3d12core.dll", "dxgi.dll"):
        shutil.copy2(RUNTIME / name, executable.parent / name)
    print("GAME_PACKAGE sha256=" + expected_hash, flush=True)
    return executable


def game_executable(relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or rel.name.lower() != "game_scarlett_master.exe":
        raise ValueError(f"Expected a path to game_scarlett_master.exe inside victory-game-assets, got {relative!r}")
    target = ASSET_ROOT / rel
    if not target.is_file():
        raise FileNotFoundError(f"Authorized game executable is required at {target}")
    return target


def game_metrics(pid, progress):
    gpu = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
        text=True,
    ).strip().splitlines()[0]
    used, total, util = map(int, gpu.split(","))
    reading = {"unix": time.time(), "gpu_used_mib": used, "gpu_total_mib": total, "gpu_util_pct": util}
    status = Path(f"/proc/{pid}/status")
    if status.exists():
        rss = re.search(r"^VmRSS:\s+(\d+) kB", status.read_text(), re.MULTILINE)
        if rss:
            reading["game_rss_kib"] = int(rss[1])
    for path in (Path("/sys/fs/cgroup/memory.current"), Path("/sys/fs/cgroup/memory/memory.usage_in_bytes")):
        if path.is_file():
            value = path.read_text().strip()
            if value.isdigit():
                reading["cgroup_memory_bytes"] = int(value)
                break
    if progress.exists():
        fields = dict(line.split("=", 1) for line in progress.read_text().splitlines() if "=" in line)
        reading["encoder"] = {key: fields[key].strip() for key in ("frame", "fps", "drop_frames", "dup_frames") if key in fields}
    cpu_stat = Path("/sys/fs/cgroup/cpu.stat")
    if cpu_stat.is_file():
        usage = re.search(r"^usage_usec (\d+)$", cpu_stat.read_text(), re.MULTILINE)
        if usage:
            reading["cgroup_cpu_usage_usec"] = int(usage[1])
    return reading


def validation_window(xenv, app_kind):
    if app_kind in ("victory", "leonida", "larp", "nativ64"):
        name = "nativ64|vkx|LarpCity|larp|Leonida|Grand Theft Auto|VIctory|game_scarlett"
        found = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", name], env=xenv, capture_output=True, text=True)
        if not found.stdout.strip():
            found = subprocess.run(["xdotool", "search", "--onlyvisible", "--classname", "."], env=xenv, capture_output=True, text=True)
    elif app_kind.startswith("tiamat"):
        found = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "^Tiamat$"], env=xenv, capture_output=True, text=True)
    elif app_kind == "newguy":
        found = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "MiniJam223|New Guy"], env=xenv, capture_output=True, text=True)
    else:
        found = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "VI-Cloud"], env=xenv, capture_output=True, text=True)
    windows = []
    for identifier in found.stdout.split():
        query = subprocess.run(["xdotool", "getwindowgeometry", "--shell", identifier], env=xenv, capture_output=True, text=True)
        sizes = dict(re.findall(r"^(WIDTH|HEIGHT)=(\d+)$", query.stdout, re.MULTILINE))
        if len(sizes) == 2:
            w, h = int(sizes["WIDTH"]), int(sizes["HEIGHT"])
            if w >= 640 and h >= 400:
                windows.append((abs(w / h - 16 / 9), identifier, w, h))
    return min(windows)[1:] if windows else None


def authorize(conn, token):
    deadline = time.monotonic() + 3
    supplied = bytearray()
    try:
        while len(supplied) < 65:
            conn.settimeout(max(0.001, deadline - time.monotonic()))
            char = conn.recv(1)
            if not char or time.monotonic() >= deadline:
                return False
            supplied.extend(char)
            if char == b"\n":
                break
        if not hmac.compare_digest(supplied, (token + "\n").encode("ascii")):
            return False
        conn.sendall(b"OK\n")
        return True
    except OSError:
        return False


D3D12_INTERACTIVE_SRC = r"""
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <mmsystem.h>
#include <dxgi1_4.h>
#include <d3dcompiler.h>
#undef FORCEINLINE
#define FORCEINLINE __inline__
#define WIDL_C_INLINE_WRAPPERS
#include <d3d12.h>
#include <math.h>
#include <stdio.h>
#include <stdint.h>

typedef HRESULT (WINAPI *PFN_D3D12CreateDevice)(IUnknown*, D3D_FEATURE_LEVEL, REFIID, void**);
typedef HRESULT (WINAPI *PFN_D3D12SerializeRootSignature)(const D3D12_ROOT_SIGNATURE_DESC*, D3D_ROOT_SIGNATURE_VERSION, ID3DBlob**, ID3DBlob**);
typedef HRESULT (WINAPI *PFN_D3DCompile)(LPCVOID, SIZE_T, LPCSTR, const D3D_SHADER_MACRO*, ID3DInclude*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);

typedef struct { float x, y, z, r, g, b, a; } Vertex;

static const char *g_hlsl =
"struct VS_IN { float3 pos : POSITION; float4 col : COLOR; };\n"
"struct PS_IN { float4 pos : SV_POSITION; float4 col : COLOR; };\n"
"PS_IN VSMain(VS_IN input) { PS_IN o; o.pos = float4(input.pos, 1.0); o.col = input.col; return o; }\n"
"float4 PSMain(PS_IN input) : SV_TARGET { return input.col; }\n";

static volatile int g_mouse_x = 480;
static volatile int g_mouse_y = 270;
static volatile int g_bg_mode = 0;
static volatile int g_clicked = 0;
static volatile int g_running = 1;
static volatile int g_forward_held = 0;
static volatile int g_strafe_held = 0;
static volatile LONG g_tone_trigger = 1;

static DWORD WINAPI AudioThread(LPVOID param) {
    (void)param;
    WAVEFORMATEX wfx = { WAVE_FORMAT_PCM, 2, 48000, 48000 * 4, 4, 16, 0 };
    HWAVEOUT hwo = NULL;
    if (waveOutOpen(&hwo, WAVE_MAPPER, &wfx, 0, 0, CALLBACK_NULL) != MMSYSERR_NOERROR) {
        fprintf(stderr, "D3D12_AUDIO waveOutOpen failed\n");
        return 0;
    }
    fprintf(stderr, "D3D12_AUDIO waveOutOpen OK\n");
    static int16_t pcm[2][960 * 2]; // 20 ms buffers
    WAVEHDR hdr[2] = {0};
    double phase = 0.0;
    for (int i = 0; i < 2; i++) {
        hdr[i].lpData = (LPSTR)pcm[i];
        hdr[i].dwBufferLength = sizeof(pcm[i]);
        waveOutPrepareHeader(hwo, &hdr[i], sizeof(WAVEHDR));
        waveOutWrite(hwo, &hdr[i], sizeof(WAVEHDR));
    }
    int cur = 0;
    while (g_running) {
        while (!(hdr[cur].dwFlags & WHDR_DONE) && g_running) Sleep(4);
        if (!g_running) break;
        double freq = g_tone_trigger ? 440.0 : (g_clicked ? 660.0 : 0.0);
        if (g_tone_trigger > 0) InterlockedDecrement(&g_tone_trigger);
        for (int s = 0; s < 960; s++) {
            int16_t v = 0;
            if (freq > 0.0) {
                v = (int16_t)(sin(phase) * 5000.0);
                phase += 2.0 * 3.14159265358979 * freq / 48000.0;
                if (phase > 6.283185307) phase -= 6.283185307;
            }
            pcm[cur][s * 2] = v;
            pcm[cur][s * 2 + 1] = v;
        }
        waveOutWrite(hwo, &hdr[cur], sizeof(WAVEHDR));
        cur ^= 1;
    }
    waveOutReset(hwo);
    waveOutClose(hwo);
    return 0;
}

static LRESULT CALLBACK WndProc(HWND hWnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    switch (msg) {
    case WM_MOUSEMOVE:
        g_mouse_x = (int)(short)LOWORD(lParam);
        g_mouse_y = (int)(short)HIWORD(lParam);
        return 0;
    case WM_LBUTTONDOWN:
        g_clicked = !g_clicked;
        InterlockedExchange(&g_tone_trigger, 12);
        g_mouse_x = (int)(short)LOWORD(lParam);
        g_mouse_y = (int)(short)HIWORD(lParam);
        return 0;
    case WM_KEYDOWN:
        if (wParam == 'W') g_forward_held = 1;
        if (wParam == 'D') g_strafe_held = 1;
        if (wParam == 'R') g_bg_mode = 2;
        else if (wParam == 'G') g_bg_mode = 1;
        else if (wParam == 'B') g_bg_mode = 0;
        else if (wParam == VK_SPACE) g_bg_mode = (g_bg_mode + 1) % 4;
        return 0;
    case WM_KEYUP:
        if (wParam == 'W') g_forward_held = 0;
        if (wParam == 'D') g_strafe_held = 0;
        return 0;
    case WM_DESTROY:
        g_running = 0;
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcA(hWnd, msg, wParam, lParam);
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hPrev; (void)lpCmd; (void)nShow;
    WNDCLASSA wc = {0};
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInst;
    wc.lpszClassName = "D3D12StreamCls";
    RegisterClassA(&wc);
    HWND hwnd = CreateWindowExA(0, wc.lpszClassName, "VI-Cloud D3D12 Stream", WS_POPUP | WS_VISIBLE,
                                0, 0, 960, 540, NULL, NULL, hInst, NULL);
    ShowWindow(hwnd, SW_SHOW);
    UpdateWindow(hwnd);
    SetFocus(hwnd);

    CreateThread(NULL, 0, AudioThread, NULL, 0, NULL);

    HMODULE d3d12_mod = LoadLibraryA("d3d12.dll");
    if (!d3d12_mod) return 1;
    PFN_D3D12CreateDevice pCreateDev = (PFN_D3D12CreateDevice)GetProcAddress(d3d12_mod, "D3D12CreateDevice");
    PFN_D3D12SerializeRootSignature pSerRS = (PFN_D3D12SerializeRootSignature)GetProcAddress(d3d12_mod, "D3D12SerializeRootSignature");

    IDXGIFactory4 *fac = NULL;
    if (FAILED(CreateDXGIFactory1(&IID_IDXGIFactory4, (void**)&fac))) return 2;
    ID3D12Device *dev = NULL;
    if (FAILED(pCreateDev(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void**)&dev))) return 3;

    D3D12_COMMAND_QUEUE_DESC qd = {0};
    qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    ID3D12CommandQueue *queue = NULL;
    if (FAILED(ID3D12Device_CreateCommandQueue(dev, &qd, &IID_ID3D12CommandQueue, (void**)&queue))) return 4;

    DXGI_SWAP_CHAIN_DESC1 scd = {0};
    scd.Width = 960; scd.Height = 540;
    scd.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    scd.SampleDesc.Count = 1;
    scd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    scd.BufferCount = 2;
    scd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;

    IDXGISwapChain1 *sc1 = NULL;
    if (FAILED(IDXGIFactory4_CreateSwapChainForHwnd(fac, (IUnknown*)queue, hwnd, &scd, NULL, NULL, &sc1))) return 5;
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
    while (g_running) {
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            if (msg.message == WM_QUIT) g_running = 0;
            TranslateMessage(&msg); DispatchMessageA(&msg);
        }
        if (!g_running) break;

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
        float bg_palette[4][4] = {
            {0.05f, 0.08f, 0.25f, 1.0f},
            {0.05f, 0.35f, 0.10f, 1.0f},
            {0.40f, 0.06f, 0.06f, 1.0f},
            {0.28f, 0.08f, 0.35f, 1.0f},
        };
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, bg_palette[g_bg_mode % 4], 0, NULL);

        float t = (GetTickCount() - start) * (g_clicked ? 0.008f : 0.0025f);
        if (pso && vb_ptr) {
            Vertex *v = (Vertex*)vb_ptr;
            float a0 = t, a1 = t + 2.0944f, a2 = t + 4.1888f;
            v[0] = (Vertex){0.55f * cosf(a0), 0.55f * sinf(a0), 0.0f, 1, 0.85f, 0.1f, 1};
            v[1] = (Vertex){0.55f * cosf(a1), 0.55f * sinf(a1), 0.0f, 0.1f, 1, 0.85f, 1};
            v[2] = (Vertex){0.55f * cosf(a2), 0.55f * sinf(a2), 0.0f, 0.85f, 0.2f, 1, 1};
            ID3D12GraphicsCommandList_SetGraphicsRootSignature(cl, rs);
            ID3D12GraphicsCommandList_RSSetViewports(cl, 1, &vp);
            ID3D12GraphicsCommandList_RSSetScissorRects(cl, 1, &sr);
            ID3D12GraphicsCommandList_OMSetRenderTargets(cl, 1, &rtv, FALSE, NULL);
            ID3D12GraphicsCommandList_IASetPrimitiveTopology(cl, D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            ID3D12GraphicsCommandList_IASetVertexBuffers(cl, 0, 1, &vbv);
            ID3D12GraphicsCommandList_DrawInstanced(cl, 3, 1, 0, 0);
        }

        LONG mx = g_mouse_x < 20 ? 20 : (g_mouse_x > 940 ? 940 : g_mouse_x);
        LONG my = g_mouse_y < 20 ? 20 : (g_mouse_y > 520 ? 520 : g_mouse_y);
        D3D12_RECT cur = {mx - 20, my - 20, mx + 20, my + 20};
        float cur_clr[4] = {g_clicked ? 1.0f : 0.95f, g_clicked ? 0.2f : 0.95f, g_clicked ? 0.2f : 0.1f, 1.0f};
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, cur_clr, 1, &cur);

        D3D12_RECT held_bar = {0, 0, 200, 20};
        float held_color[4] = {g_forward_held ? 1.0f : 0.0f, g_forward_held ? 1.0f : 0.0f, g_forward_held ? 1.0f : 0.0f, 1.0f};
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, held_color, 1, &held_bar);

        D3D12_RECT strafe_bar = {210, 0, 410, 20};
        float strafe_color[4] = {g_strafe_held ? 0.2f : 0.0f, g_strafe_held ? 1.0f : 0.0f, g_strafe_held ? 1.0f : 0.0f, 1.0f};
        ID3D12GraphicsCommandList_ClearRenderTargetView(cl, rtv, strafe_color, 1, &strafe_bar);

        D3D12_RESOURCE_BARRIER b2 = b1;
        b2.Transition.StateBefore = D3D12_RESOURCE_STATE_RENDER_TARGET;
        b2.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;
        ID3D12GraphicsCommandList_ResourceBarrier(cl, 1, &b2);
        ID3D12GraphicsCommandList_Close(cl);

        ID3D12CommandList *lists[] = {(ID3D12CommandList*)cl};
        ID3D12CommandQueue_ExecuteCommandLists(queue, 1, lists);
        if (FAILED(IDXGISwapChain3_Present(sc3, 0, 0))) break;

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


class ClientSlot:
    """Dedicated non-blocking sender thread per connected client with bounded queue."""

    def __init__(self, conn: socket.socket, *, is_video: bool):
        self.conn = conn
        self.is_video = is_video
        self.q: queue.Queue = queue.Queue(maxsize=4 if is_video else 4)
        self.alive = True
        self.dropped_to_idr = is_video
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def push(self, payload: bytes, *, is_keyframe: bool = False):
        if not self.alive:
            return
        if self.is_video and self.dropped_to_idr:
            if not is_keyframe:
                return
            self.dropped_to_idr = False
        try:
            self.q.put_nowait(payload)
        except queue.Full:
            if self.is_video:
                # Drain stale frames and wait for next IDR keyframe so reference chain stays clean
                while not self.q.empty():
                    try:
                        self.q.get_nowait()
                    except queue.Empty:
                        break
                if is_keyframe:
                    try:
                        self.q.put_nowait(payload)
                    except queue.Full:
                        self.dropped_to_idr = True
                else:
                    self.dropped_to_idr = True
            else:
                # Audio: drop oldest chunk cleanly to cap audio lag
                try:
                    self.q.get_nowait()
                    self.q.put_nowait(payload)
                except queue.Empty:
                    pass

    def _loop(self):
        try:
            while self.alive:
                data = self.q.get()
                if data is None:
                    break
                self.conn.sendall(data)
        except OSError:
            pass
        finally:
            self.alive = False
            try:
                self.conn.close()
            except OSError:
                pass

    def close(self):
        self.alive = False
        try:
            self.q.put_nowait(None)
        except queue.Full:
            pass


def _stage_local_cache(tar_path: Path, legacy_dir: Path | None, local_dir: Path, label: str):
    """Restore a persistent tar cache (or migrate legacy FUSE dir once) into fast container-local storage."""
    import concurrent.futures

    local_dir.mkdir(parents=True, exist_ok=True)
    t_cache = time.monotonic()
    if tar_path.is_file():
        subprocess.run(["tar", "-xf", str(tar_path), "-C", str(local_dir.parent)], check=True)
        print(f"{label}_RESTORED from_tar elapsed={time.monotonic() - t_cache:.2f}s", flush=True)
    elif legacy_dir is not None and legacy_dir.is_dir():
        copy_jobs = []
        for root_dir, _dirnames, filenames in os.walk(legacy_dir):
            rel = Path(root_dir).relative_to(legacy_dir)
            (local_dir / rel).mkdir(parents=True, exist_ok=True)
            for fn in filenames:
                copy_jobs.append((Path(root_dir) / fn, local_dir / rel / fn))

        def _copy_cache_file(pair):
            try:
                shutil.copy2(pair[0], pair[1])
                return 1
            except OSError:
                return 0

        with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
            copied = sum(pool.map(_copy_cache_file, copy_jobs))
        print(f"{label}_MIGRATED files={copied}/{len(copy_jobs)} elapsed={time.monotonic() - t_cache:.2f}s", flush=True)


def _pack_local_cache(local_dir: Path, tar_path: Path, label: str):
    """Atomically pack container-local cache directory back to the persistent volume."""
    if not local_dir.is_dir():
        return
    try:
        t_pack = time.monotonic()
        tmp_tar = tar_path.parent / f".{tar_path.name}.tmp"
        subprocess.run(["tar", "-cf", str(tmp_tar), "-C", str(local_dir.parent), local_dir.name], check=True)
        shutil.move(str(tmp_tar), str(tar_path))
        print(f"{label}_PACKED elapsed={time.monotonic() - t_pack:.2f}s", flush=True)
    except Exception as err:
        print(f"{label}_PACK_WARN: {err}", flush=True)


@app.function(
    image=image.add_local_python_source("stream_protocol", "tiamat_loopback"),
    env={"VI_CLOUD_PLAY_GPU": PLAY_GPU, "VI_CLOUD_VKX": "1" if VKX_MODE else "0",
         "VI_VKX_DESCRIPTOR_GUARD": os.environ.get("VI_VKX_DESCRIPTOR_GUARD", "0"),
         "VI_CLOUD_LAVAPIPE": "1" if LAVAPIPE else "0",
         "VI_CLOUD_ENCODER": os.environ.get("VI_CLOUD_ENCODER", "nvenc"),
         "VI_CLOUD_STALL_TRACE": os.environ.get("VI_CLOUD_STALL_TRACE", "0"),
         "VI_WINESERVER_TREE": os.environ.get("VI_WINESERVER_TREE", "0")},
    gpu=PLAY_GPU,
    cpu=PLAY_CPU,
    memory=PLAY_MEMORY,
    region=REGION_SPEC,
    timeout=PLAY_TIMEOUT,
    volumes=STREAM_VOLUMES,
)
def run_stream_server(
    app_kind,
    duration_seconds,
    token,
    endpoints,
    width,
    height,
    fps=30,
    bitrate_kbps=4000,
    transport="tcp-framed",
    package_url="",
    package_hash="",
    game_path="GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe",
    victory_extra_args=None,
    live_metrics=False,
):
    target = game_executable(game_path) if app_kind in ("victory", "leonida", "larp", "nativ64") else None
    if VKX_MODE != (app_kind == "nativ64"):
        raise ValueError("Use Play-VKX.ps1 for nativ64")
    if VKX_MODE:
        RUNTIME.mkdir(parents=True, exist_ok=True)
    else:
        prepare_runtime(str(RUNTIME))
    validation = app_kind in ("tiamat", "tiamat-loopback", "newguy", "victory", "leonida", "larp", "nativ64")
    work = stage_tiamat() if app_kind.startswith("tiamat") else RUNTIME
    newguy = stage_newguy(package_url, package_hash) if app_kind == "newguy" else None
    runtime = {"engine": "vkx", "base": BASE, "gpu": PLAY_GPU, "fps_target": fps} if VKX_MODE else fingerprint(RUNTIME)
    print("RUNTIME=" + json.dumps(runtime, sort_keys=True), flush=True)
    print(f"MODAL_REGION {os.environ.get('MODAL_REGION', 'unknown')}", flush=True)

    fifo_path = str(RUNTIME / "raw_video.pipe")
    if os.path.exists(fifo_path):
        os.unlink(fifo_path)
    os.mkfifo(fifo_path)

    if not VKX_MODE:
        with open("/tmp/d3d12_interactive.c", "w") as f:
            f.write(D3D12_INTERACTIVE_SRC)
        subprocess.run(
            ["x86_64-w64-mingw32-gcc", "/tmp/d3d12_interactive.c", "-o", str(RUNTIME / "d3d12_interactive.exe"),
             "-ldxgi", "-ldxguid", "-luuid", "-lgdi32", "-luser32", "-lwinmm", "-lm", "-mwindows"],
            check=True,
        )

    display_size = (
        f"{width}x{height}x24"
        if app_kind in ("d3d12", "imgui", "vkcube")
        else f"{max(width, 1360)}x{max(height, 800)}x24"
    )
    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", display_size, "-nolisten", "tcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    xenv = {"DISPLAY": ":99", "PATH": os.environ["PATH"]}
    wm = subprocess.Popen(["openbox"], env=xenv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.4)

    # Start persistent XTest input daemon (sub-ms key & relative mouse injection)
    input_daemon = subprocess.Popen(
        ["/usr/local/bin/vi_input_daemon"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=xenv,
        text=True,
        bufsize=1,
    )
    ready_line = input_daemon.stdout.readline().strip()
    print(ready_line, flush=True)
    daemon_lock = threading.Lock()

    def send_xtest(cmd: str):
        with daemon_lock:
            if input_daemon.poll() is None:
                input_daemon.stdin.write(cmd + "\n")
                input_daemon.stdin.flush()

    # Start PulseAudio null sink for zero-dependency Wine game audio capture
    pa_conf = RUNTIME / "pa.conf"
    pa_conf.write_text(
        "load-module module-null-sink sink_name=vi_audio sink_properties=device.description=VI_Audio\n"
        "load-module module-native-protocol-unix\n"
        "set-default-sink vi_audio\n"
    )
    pa_env = os.environ.copy()
    if VKX_MODE:
        pa_env["PULSE_COOKIE"] = str(RUNTIME / "pulse-cookie")
    pa_env["PULSE_RUNTIME_PATH"] = str(RUNTIME / "pulse")
    os.makedirs(pa_env["PULSE_RUNTIME_PATH"], exist_ok=True)
    pa_proc = subprocess.Popen(
        ["pulseaudio", "--daemonize=no", "--exit-idle-time=-1", "--disallow-exit", "-n", "-F", str(pa_conf)],
        env=pa_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(0.5)
    parec_proc = subprocess.Popen(
        ["parec", "-d", "vi_audio.monitor", "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=10"],
        env=pa_env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )

    stop_event = threading.Event()
    video_slots: list[ClientSlot] = []
    audio_slots: list[ClientSlot] = []
    slots_lock = threading.Lock()

    def accept_loop(port: int, slot_list: list[ClientSlot], *, is_video: bool):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", port))
        srv.listen(8)
        srv.settimeout(0.5)
        while not stop_event.is_set():
            try:
                conn, _ = srv.accept()
                if not authorize(conn, token):
                    conn.close()
                    continue
                conn.settimeout(1.0 if is_video and transport == "tcp-framed" else 5.0)
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                if is_video and transport == "tcp-framed":
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
                slot = ClientSlot(conn, is_video=is_video and transport == "tcp-framed")
                with slots_lock:
                    slot_list[:] = [s for s in slot_list if s.alive]
                    slot_list.append(slot)
            except socket.timeout:
                continue
            except Exception:
                break
        srv.close()

    # Configure FFmpeg encoder: NVENC by default; opt-in libx264 for GPUs without NVENC (e.g. A100).
    encoder_name = os.environ.get("VI_CLOUD_ENCODER", "nvenc").strip().lower()
    if encoder_name == "x264":
        encoders = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"],
                                  capture_output=True, text=True, timeout=15).stdout
        if "libx264" not in encoders:
            raise RuntimeError(
                "VI_CLOUD_ENCODER=x264 requested but libx264 is missing from ffmpeg in this image. "
                "Install an ffmpeg build with libx264, or use VI_CLOUD_ENCODER=nvenc on a GPU with NVENC.")
        encoder_args = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency"]
    elif encoder_name == "nvenc":
        encoder_args = ["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull", "-zerolatency", "1", "-rc", "cbr"]
    else:
        raise ValueError(f"VI_CLOUD_ENCODER must be 'nvenc' or 'x264', got {encoder_name!r}")
    print(f"ENCODER={encoder_name}", flush=True)
    bufsize_k = max(256, bitrate_kbps // 4)
    ff_cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel", "warning",
        "-fflags", "nobuffer",
        "-flags", "low_delay",
        "-f", "rawvideo",
        "-pix_fmt", "bgr0",
        "-s", f"{width}x{height}",
        "-framerate", str(fps),
        "-i", fifo_path,
        *encoder_args,
        "-b:v", f"{bitrate_kbps}k",
        "-maxrate", f"{bitrate_kbps}k",
        "-bufsize", f"{bufsize_k}k",
        "-g", str(max(1, fps // 4) if transport == "tcp-framed" else max(15, fps // 2)),
        "-bf", "0",
        "-flush_packets", "1",
    ]
    source_stats = RUNTIME / "source-luma.log"
    if app_kind in ("victory", "leonida", "larp", "nativ64"):
        source_stats.unlink(missing_ok=True)
        # Sample the BGR capture before the encoder without filtering its video branch.
        graph = (
            f"[0:v]split=2[video][sample];"
            f"[sample]select='not(mod(n,{fps}))',format=yuv444p,signalstats,"
            f"metadata=mode=print:file={source_stats}:direct=1,nullsink"
        )
        encoder_index = ff_cmd.index("-c:v")
        ff_cmd[encoder_index:encoder_index] = ["-filter_complex", graph, "-map", "[video]"]
    if transport == "tcp-framed":
        ff_cmd.extend(["-aud", "1", "-f", "h264", "pipe:1"])
    else:
        ff_cmd.extend(["-pat_period", "0.1", "-f", "mpegts", "pipe:1"])

    progress = RUNTIME / "encoder.progress"
    if validation:
        ff_cmd[1:1] = ["-progress", str(progress), "-stats_period", "2"]
    ff_log = open("/tmp/ffmpeg_stream.log", "w")
    ff_proc = subprocess.Popen(ff_cmd, stdout=subprocess.PIPE, stderr=ff_log)

    def broadcast(slot_list: list[ClientSlot], payload: bytes, *, is_keyframe: bool = False):
        with slots_lock:
            alive = []
            for s in slot_list:
                if s.alive:
                    s.push(payload, is_keyframe=is_keyframe)
                    alive.append(s)
            slot_list[:] = alive

    def video_pump_loop():
        fd = ff_proc.stdout.fileno()
        if transport != "tcp-framed":
            while not stop_event.is_set():
                chunk = os.read(fd, 8192)
                if not chunk:
                    break
                broadcast(video_slots, chunk)
            return

        assembler = AnnexBFrameAssembler()
        seq = 0
        trace = os.environ.get("VI_CLOUD_STALL_TRACE") == "1"
        while not stop_event.is_set():
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            for au, is_idr, has_cfg in assembler.feed(chunk):
                flags = (FLAG_KEYFRAME if is_idr else 0) | (FLAG_HAS_CONFIG if has_cfg else 0)
                pkt = pack_packet(MAGIC_VIDEO, flags, width, height, seq, now_us(), au)
                if trace:
                    print(f"STALL_TRACE mono_ns={time.monotonic_ns()} encoded_seq={seq} stage=encoder_au", flush=True)
                seq += 1
                broadcast(video_slots, pkt, is_keyframe=is_idr)

    def audio_pump_loop():
        fd = parec_proc.stdout.fileno()
        seq = 0
        # 20 ms at 48kHz stereo s16le = 3840 bytes
        buf = bytearray()
        while not stop_event.is_set():
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            buf.extend(chunk)
            while len(buf) >= 3840:
                frame_pcm = bytes(buf[:3840])
                del buf[:3840]
                pkt = pack_packet(MAGIC_AUDIO, 0, 48, 2, seq, now_us(), frame_pcm)
                seq += 1
                broadcast(audio_slots, pkt)

    def input_server_loop():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", 9102))
        srv.listen(8)
        srv.settimeout(0.5)

        def handle_conn(conn):
            buf = b""
            send_lock = threading.Lock()

            def reply_json(obj):
                raw = (json.dumps(obj) + "\n").encode("utf-8")
                with send_lock:
                    conn.sendall(raw)

            with conn:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.settimeout(0.5)
                while not stop_event.is_set():
                    try:
                        data = conn.recv(8192)
                        if not data:
                            break
                        buf += data
                        if len(buf) > 16384:
                            break
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            if not line.strip():
                                continue
                            ev = json.loads(line.decode("utf-8"))
                            t = ev.get("type")
                            if t == "ping":
                                reply_json({
                                    "type": "pong",
                                    "id": ev.get("id"),
                                    "client_ts_us": ev.get("client_ts_us", 0),
                                    "server_ts_us": now_us(),
                                })
                                continue
                            if t == "release_all":
                                send_xtest("U")
                                continue
                            if t in ("key_press", "key_down", "key_up") and not KEY.fullmatch(str(ev.get("key", ""))):
                                continue
                            if t in ("mouse_down", "mouse_up", "mouse_click") and ev.get("btn", 1) not in (1, 2, 3):
                                continue
                            if t == "mouse_move":
                                x = max(0, min(width - 1, int(ev["x"])))
                                y = max(0, min(height - 1, int(ev["y"])))
                                send_xtest(f"P {x} {y} {width} {height}")
                            elif t == "mouse_relative":
                                # Bound single-step deltas within 1920x1080 center margin so Xvfb edge never clips before SetCursorPos
                                dx = max(-4000, min(4000, int(ev["dx"])))
                                dy = max(-2500, min(2500, int(ev["dy"])))
                                send_xtest(f"R {dx} {dy}")
                            elif t == "mouse_wheel":
                                btn = 4 if int(ev.get("delta", 0)) > 0 else 5
                                send_xtest(f"B 1 {btn}\nB 0 {btn}")
                            elif t == "mouse_down":
                                send_xtest(f"B 1 {int(ev.get('btn', 1))}")
                            elif t == "mouse_up":
                                send_xtest(f"B 0 {int(ev.get('btn', 1))}")
                            elif t == "mouse_click":
                                x = max(0, min(width - 1, int(ev["x"])))
                                y = max(0, min(height - 1, int(ev["y"])))
                                b = int(ev.get("btn", 1))
                                send_xtest(f"P {x} {y} {width} {height}\nB 1 {b}\nB 0 {b}")
                            elif t == "key_press":
                                k = str(ev["key"])
                                send_xtest(f"K 1 {k}\nK 0 {k}")
                            elif t == "key_down":
                                send_xtest(f"K 1 {str(ev['key'])}")
                            elif t == "key_up":
                                send_xtest(f"K 0 {str(ev['key'])}")
                            if t in ("key_down", "key_up", "mouse_down", "mouse_up"):
                                input_time = ev.get("client_input_us")
                                if isinstance(input_time, int):
                                    reply_json({"type": "input_ack", "client_input_us": input_time,
                                                "server_dispatch_us": now_us()})
                            if t in ("focus_window", "capture_mouse"):
                                if window := validation_window(xenv, app_kind):
                                    subprocess.run(["xdotool", "windowactivate", "--sync", window[0]], env=xenv, timeout=2)
                                if t == "capture_mouse":
                                    # Wine/Mandy gameinput waits for a left click inside the client rect before enabling mouse look/triggers
                                    send_xtest(f"P {width // 2} {height // 2} {width} {height}\nB 1 1\nB 0 1")
                            elif validation and t == "resize_game":
                                w, h = int(ev["width"]), int(ev["height"])
                                if (w, h) in ((960, 540), (800, 450)) and (window := validation_window(xenv, app_kind)):
                                    subprocess.run(["xdotool", "windowsize", "--sync", window[0], str(w), str(h)], env=xenv, timeout=3)
                            elif validation and t == "game_click":
                                if window := validation_window(xenv, app_kind):
                                    ident, gw, gh = window
                                    x, y = (max(0, min(1000, int(ev[axis]))) for axis in ("x", "y"))
                                    subprocess.run(
                                        ["xdotool", "windowactivate", "--sync", ident, "mousemove", "--window", ident,
                                         str(x * (gw - 1) // 1000), str(y * (gh - 1) // 1000), "click", "1"],
                                        env=xenv, timeout=3,
                                    )
                    except (socket.timeout, subprocess.TimeoutExpired):
                        continue
                    except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
                        print(f"INPUT_ERR: {e}", flush=True)
                        break
            send_xtest("U")

        while not stop_event.is_set():
            try:
                conn, _ = srv.accept()
                if not authorize(conn, token):
                    conn.close()
                    continue
                threading.Thread(target=handle_conn, args=(conn,), daemon=True).start()
            except socket.timeout:
                continue
            except Exception:
                break
        srv.close()

    threading.Thread(target=accept_loop, args=(9100, video_slots), kwargs={"is_video": True}, daemon=True).start()
    threading.Thread(target=accept_loop, args=(9101, audio_slots), kwargs={"is_video": False}, daemon=True).start()
    threading.Thread(target=video_pump_loop, daemon=True).start()
    threading.Thread(target=audio_pump_loop, daemon=True).start()
    threading.Thread(target=input_server_loop, daemon=True).start()

    if VKX_MODE:
        app_env = os.environ.copy()
        app_env["PULSE_COOKIE"] = pa_env["PULSE_COOKIE"]
    else:
        app_env = wine_environment(str(RUNTIME))
        # Wineserver selection: VI_WINESERVER_TREE=1 picks the rbtree-patched
        # wineserver built into the image next to the stock one (see
        # native/wineserver-view-tree.patch); unset/0 keeps the stock binary.
        # Any wineserver already serving this prefix is stopped first, so a
        # switch can never mix binaries with a live prefix. The WINESERVER
        # env var is what Wine client libraries use to find the server.
        if os.environ.get("VI_WINESERVER_TREE") == "1":
            wineserver_bin = "/opt/wine/bin/wineserver-tree"
            if not os.path.isfile(wineserver_bin):
                raise RuntimeError("VI_WINESERVER_TREE=1 but wineserver-tree is missing from the image")
            app_env["WINESERVER"] = wineserver_bin
        else:
            wineserver_bin = "/opt/wine/bin/wineserver"
        for _ws_bin in ("/opt/wine/bin/wineserver", "/opt/wine/bin/wineserver-tree"):
            if os.path.exists(_ws_bin):
                subprocess.run([_ws_bin, "-k"], env=app_env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10)
        print(f"WINESERVER_BIN {wineserver_bin}", flush=True)
        if LAVAPIPE:
            icd = Path("/usr/share/vulkan/icd.d/lvp_icd.x86_64.json")
            if not icd.is_file():
                raise RuntimeError(f"Lavapipe ICD is missing: {icd}")
            app_env.update(VK_ICD_FILENAMES=str(icd), VK_DRIVER_FILES=str(icd), VKD3D_DEBUG="info")
            subprocess.run(["vulkaninfo", "--summary"], env=app_env, check=True, timeout=30)
    app_env["PULSE_RUNTIME_PATH"] = pa_env["PULSE_RUNTIME_PATH"]
    app_env["PULSE_SERVER"] = f"unix:{pa_env['PULSE_RUNTIME_PATH']}/native"
    app_env["PULSE_SINK"] = "vi_audio"
    app_env["WSI_RAW_PIPE"] = fifo_path
    app_env["WSI_TARGET_FPS"] = str(fps)
    app_env["WSI_PIPE_WIDTH"] = str(width)
    app_env["WSI_PIPE_HEIGHT"] = str(height)
    if os.environ.get("VI_CLOUD_STALL_TRACE") == "1":
        app_env["WSI_STALL_TRACE"] = "1"

    victory_out_f = None
    leonida_host_cache_tar = GAME_STATE / f"host_shader_cache_{PLAY_GPU.lower()}.tar"
    leonida_cache_tar = GAME_STATE / "leonida_cache.tar"
    host_cache = Path("/tmp/leonida_host_cache")
    leonida_cache = Path("/tmp/leonida_local_cache")
    leonida_console = os.environ.get("VI_CLOUD_CONSOLE", "series-s").strip().lower() or "series-s"
    if app_kind in ("leonida", "larp") and leonida_console not in ("series-s", "series-x"):
        raise ValueError(f"VI_CLOUD_CONSOLE must be 'series-s' or 'series-x', got {leonida_console!r}")
    if VKX_MODE:
        app_proc = NativeSession(
            app_env, target.parent, GAME_STATE, duration_seconds,
            gpu=PLAY_GPU, extra_args=victory_extra_args,
        )
    elif app_kind == "leonida" and target is not None:
        win_path = "Z:" + str(target).replace("/", "\\")
        GAME_STATE.mkdir(parents=True, exist_ok=True)
        leonida_data = GAME_STATE / "data"
        leonida_data.mkdir(parents=True, exist_ok=True)
        # Keep shader/pipeline caches on fast local /tmp (atomic tar persist) and isolate host GPU caches per GPU model.
        _stage_local_cache(leonida_host_cache_tar, GAME_STATE / "host_shader_cache" if PLAY_GPU == "L40S" else None, host_cache, "HOST_SHADER_CACHE")
        _stage_local_cache(leonida_cache_tar, GAME_STATE / "leonida_cache", leonida_cache, "LEONIDA_CACHE")
        leonida_resolution = os.environ.get("VI_CLOUD_RESOLUTION", "1920x1080").strip() or "1920x1080"
        render_scale = os.environ.get("VI_CLOUD_RENDER_SCALE", "1")
        own_upscaler = os.environ.get("VI_CLOUD_OWN_UPSCALER", "0")
        land_threads = str(int(os.environ.get("VI_CLOUD_LAND_THREADS", str(min(16, max(8, (PLAY_CPU * 3) // 4))))))
        thin_threads = str(int(os.environ.get("VI_CLOUD_THIN_THREADS", str(min(16, max(8, (PLAY_CPU * 3) // 4))))))
        subrender_workers = os.environ.get("VI_CLOUD_SUBRENDER_WORKERS", "5").strip() or "5"
        driver_cache_trim = os.environ.get("VI_CLOUD_DRIVER_CACHE_TRIM", "0").strip() or "0"
        app_env.update(
            LEONIDA_GAME_DIR="Z:" + str(target.parent).replace("/", "\\"),
            LEONIDA_CACHE_DIR="Z:" + str(leonida_cache).replace("/", "\\"),
            LEONIDA_DATA_DIR="Z:" + str(leonida_data).replace("/", "\\"),
            LEONIDA_PC_DXC=app_env["VICTORY_PC_DXC"],
            LEONIDA_WINDOWS_BUILD="22621",
            XDG_CACHE_HOME=str(host_cache),
            VKD3D_SHADER_CACHE_PATH="Z:" + str(host_cache).replace("/", "\\"),
            __GL_SHADER_DISK_CACHE_PATH=str(host_cache),
            __GL_SHADER_DISK_CACHE_SIZE="2147483648",
            # Output resolution & frame-gen settings
            LEONIDA_RESOLUTION=leonida_resolution,
            LEONIDA_RENDER_SCALE=render_scale,
            LEONIDA_RENDER_SCALE_MIN=render_scale,
            LEONIDA_OWN_UPSCALER=own_upscaler,
            LEONIDA_UPSCALE="stretch",
            LEONIDA_FRAME_GEN="",
            LEONIDA_FSR_FRAMEGEN="",
            LEONIDA_MENU_FRAMEGEN="",
            LEONIDA_MENU_SMOOTH_MOTION="0",
            LEONIDA_BVH_MISS="1",
            # Reverted Run 3 overrides (8192/4096/RESERVE_BUDGETS/GUARD_HOT/GUARD_REST) to safe Run 2 baseline
            LEONIDA_CARD_BUFFERS="1",
            LEONIDA_CARD_BUFFERS_MIN_MB="1",
            LEONIDA_CARD_BUFFERS_MIN_KB="64",
            LEONIDA_CARD_BUFFERS_MB="1536",
            # Copyback reduction (scale landing workers, fetch dirty 4 KiB sub-blocks, skip unchanged pieces)
            LEONIDA_LAND_THREADS=land_threads,
            LEONIDA_FETCH_PARTS="1",
            LEONIDA_LAND_SKIP="1",
            # Wine fix + Dec 6-10 memory-management & CPU list-translation improvements
            LEONIDA_PAGE_ASK="0",
            LEONIDA_EVENT_MEMORY="1",
            LEONIDA_HOLES_KEPT="all",
            LEONIDA_HOLES_LOOK_EVERY="8",
            LEONIDA_WATCH_OPEN_FAST="1",
            LEONIDA_ALLOCATOR_TRIM="0",
            LEONIDA_WAIT_RESIDENT="0",
            LEONIDA_NONCOHERENT_NO_BACK="1",
            LEONIDA_TABLES_UNCHANGED="1",
            LEONIDA_FAST_BIND="1",
            LEONIDA_DRIVER_CACHE_TRIM=driver_cache_trim,
            LEONIDA_ASYNC_PRELUDES="1",
            LEONIDA_COPY_RANGE_SEARCH="1",
            LEONIDA_REMAP_SKIP_SAME="1",
            LEONIDA_TEXBACK_RANGE_LOCK="1",
            LEONIDA_QUEUE_SUSPEND="1",
            LEONIDA_HWRT_BLAS_DIRECT="1",
            LEONIDA_DSTORAGE_ALIAS_REFRESH="1",
            LEONIDA_HWRT_FREED_GATHERED_SCATTER="1",
            LEONIDA_TITLE_AFFINITY_FREE="1",
            LEONIDA_TITLE_PRIORITY_MAX="0",
            LEONIDA_SUBRENDER_WORKERS=subrender_workers,
            LEONIDA_PIPELINE_PREFETCH="1",
            LEONIDA_SCREEN_EARLY="1",
            LEONIDA_PIPELINE_SIBLINGS="1",
            LEONIDA_PIPELINE_BOOK="1",
            LEONIDA_FIRST_START_TRIED="1",
            LEONIDA_REFLEX="0",
            LEONIDA_TEXTURE_STAGE_MS="24",
            LEONIDA_TEXTURE_FRAME_MS="8",
            LEONIDA_INDEX_HEAP_SPANS="1",
            LEONIDA_INDIRECT_BATCH="4",
            LEONIDA_STORE_BESIDE="1",
            LEONIDA_ALIAS_DIRECT="1",
            LEONIDA_PORT_GUARD="1",
            LEONIDA_PORT_DESCRIPTORS="1",
            LEONIDA_COPY_SCOPED="1",
            LEONIDA_COPY_BACK="1",
            LEONIDA_WIDE_BACK="1",
            LEONIDA_CARD_STEPS="2",
            LEONIDA_RELAY="2",
            LEONIDA_RELAY_COPY="1",
            LEONIDA_CARD_AWAKE="0",
            LEONIDA_CARD_REHASH_RUNS="1",
            LEONIDA_JOIN_COPIES="1",
            LEONIDA_INDIRECT_WINDOW="1",
            LEONIDA_FETCH_CHECK="1",
            LEONIDA_QUICK_FIND_WINDOWS="1",
            LEONIDA_THIN="1",
            LEONIDA_JOIN_PARTS="8",
            LEONIDA_UPLOAD_AHEAD="1",
            LEONIDA_THIN_THREADS=thin_threads,
            LEONIDA_AHEAD_SPLIT="1",
            LEONIDA_MWAITX_WAIT="2",
            LEONIDA_BASE_LEVEL_MEMO="1",
            LEONIDA_HEAP_SYNC_COALESCE="1",
            LEONIDA_VALUE_BOOK_LAZY="1",
            LEONIDA_BARRIER_MERGE="1",
            LEONIDA_SKIP_MASKED_OUT="1",
            LEONIDA_TEXTURE_HASH_BACKOFF="1",
            LEONIDA_TEXTURE_NO_WAIT="1",
            # Stay inside 1,000,000 host view-heap cap (524288 overflowed 245,184 views to null slots)
            LEONIDA_DYNAMIC_SLOTS="393216",
            # Enable 1:1 mouse camera look hook (falls back to right-stick look if build hash differs; F2 frees pointer)
            LEONIDA_KEYBOARD="1",
            # Map X key on foot to Xbox X button (PUT DOWN (X)) and Q to RB on foot & in vehicle
            LEONIDA_KBM_BINDS="foot:X=X;both:Q=RB",
            LEONIDA_PIPELINE_WAIT_MS="10000",
            LEONIDA_SECTION_MB="16",
            LEONIDA_FILL_TITLE="1",
            LEONIDA_PLACED_TITLE="1",
            LEONIDA_WC_NO_BACK="1",
            LEONIDA_MEMORY_MAP="0",
            LEONIDA_COMPOSE="1",
            LEONIDA_NAN_SCRUB="1",
            LEONIDA_AMBIENT="0.8",
            LEONIDA_AMBIENT_AIR="1.5",
            LEONIDA_AMBIENT_MOST="2",
            LEONIDA_AMBIENT_ALPHA="4",
            LEONIDA_REFLECT_MOST="0.5",
            LEONIDA_SAMPLE_MASK="1",
            LEONIDA_LDS_BOUNDS="1",
            LEONIDA_MESH_LOOP_EXITS="1",
            LEONIDA_PICKED_WRITES="1",
            LEONIDA_PARTIAL_WRITTEN="1",
            LEONIDA_PAINTED_EVERY="8",
            LEONIDA_UPLOAD_GUARD="1",
            LEONIDA_EARLY_DEPTH="1",
            LEONIDA_STATIC_SAMPLERS_LINEAR="PS_Composite",
            LEONIDA_PAIRED_FOR=(
                "ae0deeafe219c15c,407eca669212d400,18d957e62926ed3e,5e3dd99e0f067aee,"
                "57f1b81de55c2842,02384a60fda6f2d0,339d476c267c03c7,39998898c90889b2,"
                "c042a10ed3428758,c85cb6bc1cd8e2ad,c80d02ddc38ef279,be6ce5d849d51127,"
                "922e1d0ee1e19a85,1f1fbd86759b3da2,0ffd3b911e35e7d0,71883e40620a567a,"
                "3c9d23fa83d63d43,4031c6c05fa7ec48,bc76c37f9fa3672b,0a5ecfee6b79e13b,"
                "d3e5b737ea7cc150,55d2bce91ec9abcc,f8f712930c606707,40bc5fd052acfdf4,"
                "294e7cdd91ebd1f1,b7953a05b189dfc1,a53a7977fe762268,be14e72d86362031,"
                "0a5d4f9047b3dce4,8dd8d739047fe557,12b0005a30bc18a9,2620618869072a85,"
                "eb9a057a81d18c42,89ed0b981f99573c,b2711644ca5566cc,0903802745985664,"
                "ce2378e5e8711aad,136986812880cead,3c196d81eca7ff15,acf14a70f37fb012,"
                "f79824724d8e2daf,f0aa2b1e79275592,c4183d3cbee28e8e,2e92491c2ae5472b"
            ),
            LEONIDA_WINDOWS_BAR_MB="0",
            LEONIDA_FPS_CAP="0",
            LEONIDA_PANEL="1",
            LEONIDA_SKIP_BINK="1",
        )
        if ask_early := os.environ.get("VI_CLOUD_ASK_EARLY", "").strip():
            app_env["LEONIDA_ASK_EARLY"] = ask_early
        if os.path.isdir("/opt/vi-cloud/streamline"):
            app_env.setdefault("LEONIDA_STREAMLINE_DIR", "/opt/vi-cloud/streamline")
            app_env.setdefault("LEONIDA_DLSS_DIR", "/opt/vi-cloud/streamline")
        for item in (victory_extra_args or []):
            if item != "--set" and "=" in item:
                k, v = item.split("=", 1)
                app_env[k.strip()] = v.strip()
        leonida_cmd = [
            "/opt/wine/bin/wine",
            str(RUNTIME / "leonida.exe"),
            "run",
            win_path,
            "--execute",
            "--console",
            leonida_console,
        ]
        victory_out_f = open(RUNTIME / "victory_stdout.log", "w", encoding="utf-8", errors="replace")
        app_proc = subprocess.Popen(
            leonida_cmd,
            env=app_env,
            cwd=RUNTIME,
            stdout=victory_out_f,
            stderr=subprocess.STDOUT,
        )
    elif app_kind == "larp" and target is not None:
        import shutil
        win_path = "Z:" + str(target).replace("/", "\\")
        GAME_STATE.mkdir(parents=True, exist_ok=True)
        host_cache = GAME_STATE / "host_shader_cache"
        larp_cache = Path("/tmp/larp_local_cache")
        larp_cache_tar = GAME_STATE / "larp_cache.tar"
        larp_data = GAME_STATE / "larp_data"
        host_cache.mkdir(parents=True, exist_ok=True)
        larp_data.mkdir(parents=True, exist_ok=True)
        # Keep Larp's ~60k per-pipeline blob files on fast container storage instead of Modal FUSE.
        _stage_local_cache(larp_cache_tar, GAME_STATE / "larp_cache", larp_cache, "LARP_CACHE")
        # Isolate saves & storage; seed only saves/storage from compatible state (never settings.ini or temp/).
        src_profile = GAME_STATE / "data" / "7952987A"
        dst_profile = larp_data / "7952987A"
        if src_profile.is_dir() and not (dst_profile / "saves").exists():
            for sub in ("saves", "storage"):
                if (src_profile / sub).exists():
                    shutil.copytree(src_profile / sub, dst_profile / sub, dirs_exist_ok=True)
        larp_bin_dst = RUNTIME / "larp_bin"
        if larp_bin_dst.exists():
            shutil.rmtree(larp_bin_dst)
        shutil.copytree("/opt/vi-cloud/larp/bin", larp_bin_dst)
        for dll in ("d3d12.dll", "d3d12core.dll", "dxgi.dll", "d3dcompiler_47.dll"):
            src_dll = RUNTIME / dll
            if src_dll.is_file():
                shutil.copy2(src_dll, larp_bin_dst / dll)
        app_env.update(
            PROTON_FORCE_NVAPI="1",
            VKD3D_FILTER_DEVICE_NAME="NVIDIA",
            DXVK_FILTER_DEVICE_NAME="NVIDIA",
            VKD3D_CONFIG="pipeline_library_app_cache",
            VKD3D_DISABLE_EXTENSIONS="VK_NV_low_latency2",
            XDG_CACHE_HOME=str(host_cache),
            VKD3D_SHADER_CACHE_PATH="Z:" + str(host_cache).replace("/", "\\"),
            __GL_SHADER_DISK_CACHE="1",
            __GL_SHADER_DISK_CACHE_SKIP_CLEANUP="1",
            __GL_SHADER_DISK_CACHE_PATH=str(host_cache),
            __GL_SHADER_DISK_CACHE_SIZE="2147483648",
            LARP_GAME_DIR="Z:" + str(target.parent).replace("/", "\\"),
            LARP_CACHE_DIR="Z:" + str(larp_cache).replace("/", "\\"),
            LARP_DATA_DIR="Z:" + str(larp_data).replace("/", "\\"),
            LARP_SHADER_REPLACE="Z:" + str(larp_bin_dst / "shader-replace").replace("/", "\\"),
            LARP_FRAME_RATE="60",
            LARP_RESOLUTION="720p",
            LARP_UPSCALER="fsr",
            LARP_UPSCALER_SCALE="0.75",
            LARP_FRAME_GENERATION="off",
            LARP_REFLEX="on",
            LARP_PERF_OVERLAY="1",
            LARP_SKIP_INTRO="1",
            LARP_SKIP_BINK="1",
            LARP_KEEP_GRAPHICS_PIPELINES="1",
            LARP_DSTORAGE_WORKERS="16",
            LARP_DSTORAGE_STAGING_MB="128",
            LARP_LOG="info",
        )
        for item in (victory_extra_args or []):
            if item != "--set" and "=" in item:
                k, v = item.split("=", 1)
                app_env[k.strip()] = v.strip()
        larp_cmd = [
            "/opt/wine/bin/wine",
            str(larp_bin_dst / "larp.exe"),
            "run",
            win_path,
            "--execute",
            "--console",
            leonida_console,
        ]
        victory_out_f = open(RUNTIME / "victory_stdout.log", "w", encoding="utf-8", errors="replace")
        app_proc = subprocess.Popen(
            larp_cmd,
            env=app_env,
            cwd=larp_bin_dst,
            stdout=victory_out_f,
            stderr=subprocess.STDOUT,
        )
    elif target is not None:
        win_path = "Z:" + str(target).replace("/", "\\")
        GAME_STATE.mkdir(parents=True, exist_ok=True)
        host_cache = GAME_STATE / "host_shader_cache"
        host_cache.mkdir(parents=True, exist_ok=True)
        app_env["VICTORY_HOME"] = "Z:" + str(GAME_STATE).replace("/", "\\")
        app_env["XDG_CACHE_HOME"] = str(host_cache)
        app_env["VKD3D_SHADER_CACHE_PATH"] = "Z:" + str(host_cache).replace("/", "\\")
        app_env["__GL_SHADER_DISK_CACHE_PATH"] = str(host_cache)
        app_env["__GL_SHADER_DISK_CACHE_SIZE"] = "2147483648"
        app_env["VICTORY_WINDOWS_BUILD"] = "22621"
        # Optional user-supplied Streamline DLLs in the image (see
        # cloud_runtime.local_image): point Leonida at them unless the run
        # already set dirs via --set/victory-set.
        if os.path.isdir("/opt/vi-cloud/streamline"):
            app_env.setdefault("LEONIDA_STREAMLINE_DIR", "/opt/vi-cloud/streamline")
            app_env.setdefault("LEONIDA_DLSS_DIR", "/opt/vi-cloud/streamline")
        victory_cmd = [
            "/opt/wine/bin/wine",
            str(RUNTIME / "victory.exe"),
            "play",
            win_path,
            "--series-s",
            "--dlss", "off",
            "--no-framegen-ready",
            "--fps", str(fps),
            "--set", "VICTORY_WARMUP_RESTART=0",
        ]
        for extra in (victory_extra_args or []):
            victory_cmd.append(extra)
        victory_out_f = open(RUNTIME / "victory_stdout.log", "w", encoding="utf-8", errors="replace")
        app_proc = subprocess.Popen(
            victory_cmd,
            env=app_env,
            cwd=RUNTIME,
            stdout=victory_out_f,
            stderr=subprocess.STDOUT,
        )
    elif newguy:
        stage = RUNTIME / "wsi-stage"
        stage.mkdir(exist_ok=True)
        app_env["WSI_DUMP_DIR"] = str(stage)
        app_proc = subprocess.Popen(
            ["/opt/wine/bin/wine", str(newguy), "-dx12", "-windowed",
             f"-ResX={width}", f"-ResY={height}", "-nosplash", f"-ExecCmds=t.MaxFPS {fps}"],
            env=app_env, cwd=newguy.parent,
        )
    elif validation:
        stage = RUNTIME / "wsi-stage"
        stage.mkdir(exist_ok=True)
        app_env.update(
            TIAMAT_LAUNCHED="1",
            TIAMAT_TRACE_FRAMES=r"Z:\tmp\vi_cloud_v2\tiamat-frames.csv",
            TIAMAT_TRACE_PHYSICS=r"Z:\tmp\vi_cloud_v2\tiamat-physics.csv",
            WSI_DUMP_DIR=str(stage),
        )
        app_env["WINEDLLOVERRIDES"] += ";vulkan-1="
        executable = work / "client.exe"
        app_proc = subprocess.Popen(["/opt/wine/bin/wine", str(executable)], env=app_env, cwd=work)
    elif app_kind == "vkcube":
        app_proc = subprocess.Popen(["vkcube", "--width", str(width), "--height", str(height)], env=app_env)
    else:
        executable = "imgui_dx12.exe" if app_kind == "imgui" else "d3d12_interactive.exe"
        app_proc = subprocess.Popen(["/opt/wine/bin/wine", str(RUNTIME / executable)], env=app_env, cwd=RUNTIME)

    try:
        with modal.forward(9100) as v_tun, modal.forward(9101) as a_tun, modal.forward(9102) as i_tun:
            endpoints.put((v_tun.tls_socket, a_tun.tls_socket, i_tun.tls_socket, runtime))
            print(f"STREAM_READY app={app_kind} transport={transport} {width}x{height}@{fps} duration={duration_seconds}s", flush=True)
            t_end = time.time() + duration_seconds
            next_metric = 0.0
            previous = None
            while time.time() < t_end:
                try:
                    cmd_msg = endpoints.get(timeout=0, partition="cmd")
                    if cmd_msg and cmd_msg.get("stop"):
                        print("STOP_REQUESTED_BY_CLIENT", flush=True)
                        break
                except queue.Empty:
                    pass
                if VKX_MODE:
                    for name, proc in (("encoder", ff_proc), ("audio", parec_proc), ("input", input_daemon)):
                        if proc.poll() is not None:
                            raise RuntimeError(f"{name} exited with {proc.returncode}")
                if app_proc.poll() is not None:
                    raise RuntimeError(f"Stream application exited with code {app_proc.returncode}")
                if validation and time.monotonic() >= next_metric:
                    next_metric = time.monotonic() + 5
                    reading = game_metrics(app_proc.pid, progress)
                    if previous and "cgroup_cpu_usage_usec" in reading and "cgroup_cpu_usage_usec" in previous:
                        elapsed = reading["unix"] - previous["unix"]
                        if elapsed > 0:
                            usage = reading["cgroup_cpu_usage_usec"] - previous["cgroup_cpu_usage_usec"]
                            reading["cpu_used_vcpu"] = round(usage / (elapsed * 1_000_000), 2)
                    previous = reading
                    endpoints.put(reading, partition="metrics")
                    if live_metrics:
                        print("SERVER_METRICS " + json.dumps(reading), flush=True)
                time.sleep(0.5)
    finally:
        stop_event.set()
        for s in video_slots + audio_slots:
            s.close()
        for proc in (app_proc, input_daemon, ff_proc, parec_proc, pa_proc):
            try:
                proc.terminate()
            except Exception:
                pass
        ff_log.close()
        if os.path.exists("/tmp/ffmpeg_stream.log"):
            with open("/tmp/ffmpeg_stream.log") as f:
                print("=== FFMPEG LOG ===\n" + f.read()[-2000:], flush=True)
        if not VKX_MODE:
            for _ws_bin in ("/opt/wine/bin/wineserver", "/opt/wine/bin/wineserver-tree"):
                if os.path.exists(_ws_bin):
                    subprocess.run([_ws_bin, "-k"], env=app_env, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=10)
        if victory_out_f is not None:
            victory_out_f.close()
        if app_kind == "leonida":
            _pack_local_cache(host_cache, leonida_host_cache_tar, "HOST_SHADER_CACHE")
            _pack_local_cache(leonida_cache, leonida_cache_tar, "LEONIDA_CACHE")
        if app_kind == "larp":
            _pack_local_cache(Path("/tmp/larp_local_cache"), GAME_STATE / "larp_cache.tar", "LARP_CACHE")
        if VKX_MODE:
            try:
                app_proc.save_caches(VKX_CACHE)
            except Exception as exc:
                print(f"VKX_CACHE_SAVE_FAILED {exc}", flush=True)
            tail = app_proc.tail(131072)
            print("VKX_LOG " + tail[-2000:], flush=True)
            if app_proc.log.is_file():
                with app_proc.log.open(encoding="utf-8", errors="replace") as src:
                    while chunk := src.read(131072):
                        endpoints.put({"title.log": chunk}, partition="logs")
        elif target is not None:
            try:
                PLAY_STATE_VOLUME.commit()
                print("PLAY_STATE_COMMITTED", flush=True)
            except Exception as err:
                print(f"STATE_COMMIT_WARN: {err}", flush=True)
            log_bundle = {}
            if source_stats.is_file():
                log_bundle[source_stats.name] = source_stats.read_text(encoding="utf-8")
            storage_path = RUNTIME / "dstorage.tsv"
            if storage_path.is_file():
                storage_text = storage_path.read_text(encoding="utf-8", errors="replace")
                log_bundle[storage_path.name] = storage_text
                requests = [line for line in storage_text.splitlines() if line.startswith("R\t")]
                failed = [line for line in requests if line.rsplit("\t", 1)[-1] != "0"]
                print(f"DSTORAGE_SUMMARY requests={len(requests)} failed={len(failed)}", flush=True)
                for line in failed[-12:]:
                    print(f"DSTORAGE_FAILED {line}", flush=True)
            stdout_path = RUNTIME / "victory_stdout.log"
            if stdout_path.is_file():
                text = stdout_path.read_text(encoding="utf-8", errors="replace")
                log_bundle["victory_stdout.log"] = text
                print("=== VICTORY STDOUT/STDERR ===\n" + text[-12000:], flush=True)
            logs = sorted((GAME_STATE / "logs").glob("*.log"), key=lambda path: path.stat().st_mtime) if (GAME_STATE / "logs").is_dir() else []
            if logs:
                text = logs[-1].read_text(encoding="utf-8", errors="replace")
                log_bundle[logs[-1].name] = text
                print(f"=== VICTORY LOG TAIL ({logs[-1].name}) ===\n" + text[-12000:], flush=True)
            for extra_log in (
                sorted(GAME_STATE.glob("larp_data/play.log"))
                + sorted((RUNTIME / "larp_bin/logs").glob("*.log"))
            ):
                text = extra_log.read_text(encoding="utf-8", errors="replace")
                log_bundle[f"larp_{extra_log.name}"] = text
                print(f"=== LARP LOG TAIL ({extra_log.name}) ===\n" + text[-12000:], flush=True)
            for crash_file in (
                sorted(GAME_STATE.glob("data/*/crashes.log"))
                + sorted(GAME_STATE.glob("data/*/temp/*.crash.log"), key=lambda path: path.stat().st_mtime)[-2:]
                + sorted(GAME_STATE.glob("larp_data/*/crashes.log"))
                + sorted(GAME_STATE.glob("larp_data/*/temp/*.crash.log"), key=lambda path: path.stat().st_mtime)[-2:]
            ):
                text = crash_file.read_text(encoding="utf-8", errors="replace")
                log_bundle[str(crash_file.relative_to(GAME_STATE))] = text
                print(f"=== VICTORY CRASH ({crash_file.name}) ===\n" + text[-8000:], flush=True)
            for name, text in log_bundle.items():
                # Stay below Modal's 1 MiB per-item limit even for four-byte UTF-8.
                for start in range(0, max(1, len(text)), 131072):
                    endpoints.put({name: text[start:start + 131072]}, partition="logs")
        wm.terminate()
        xvfb.terminate()


def request_graceful_stop(call, endpoints):
    """Give the server time to commit save data before hard cancellation."""
    try:
        endpoints.put({"stop": True}, partition="cmd")
    except Exception as err:
        print(f"SERVER_STOP_REQUEST_WARN: {err}", flush=True)
    try:
        call.get(timeout=180)
    except Exception as err:
        print(f"SERVER_EXIT_INFO: {err}", flush=True)


@app.local_entrypoint()
def main(
    app_kind: str = "d3d12",
    duration: int = 180,
    mode: str = "play",
    frames: int = 300,
    width: int = 0,
    height: int = 0,
    fps: int = 0,
    bitrate_kbps: int = 4000,
    transport: str = "tcp-framed",
    play_seconds: int = 60,
    init_seconds: int = 0,
    fullscreen: bool = False,
    game_path: str = "GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe",
    victory_set: str = "",
    victory_manual_confirm: bool = False,
    record_play: bool = False,
):
    import stream_client

    if VKX_MODE != (app_kind == "nativ64"):
        raise ValueError("Use Play-VKX.ps1 or set VI_CLOUD_VKX=1 with --app-kind nativ64")
    if VKX_MODE:
        if mode != "play" or (width or 1920, height or 1080, fps or 60) != (1920, 1080, 60):
            raise ValueError("Native player requires play mode at 1920x1080 and 60 FPS")
        width, height, fps = 1920, 1080, 60
        if not 1 <= duration <= 3300:
            raise ValueError("Native session duration must be 1 to 3300 seconds")

    if app_kind not in ("d3d12", "imgui", "vkcube", "newguy", "tiamat", "victory", "leonida", "larp", "nativ64"):
        raise ValueError("Unsupported app_kind")
    if mode not in ("verify", "play", "game-check", "victory-check"):
        raise ValueError("Unsupported mode")
    if record_play and (mode != "play" or app_kind not in ("victory", "leonida", "larp", "nativ64")):
        raise ValueError("--record-play requires --mode play and --app-kind victory, leonida, larp, or nativ64")
    if transport not in ("tcp-framed", "tcp-mpegts"):
        raise ValueError("Unsupported transport")
    width = width or (1920 if app_kind == "leonida" else 1280 if app_kind == "newguy" else 960)
    height = height or (1080 if app_kind == "leonida" else 720 if app_kind == "newguy" else 540)
    fps = fps or (60 if app_kind == "d3d12" else 30)
    if init_seconds > 0 and mode == "victory-check":
        duration = max(duration, init_seconds + play_seconds + 180)

    victory_extra_args = []
    mandy_channel = os.environ.get("VI_CLOUD_MANDY_CHANNEL", "next")
    if app_kind == "leonida" and mandy_channel in ("exp", "perfexp"):
        victory_extra_args.extend([
            "--set", "LEONIDA_RELAY_RING=1",
            "--set", "LEONIDA_GPU_COMPACT=1",
            "--set", "LEONIDA_BATCH_COPIES=1",
            "--set", "LEONIDA_ASK_COALESCE=1",
            "--set", "LEONIDA_FETCH_CHECK=0",
            "--set", "LEONIDA_LAND_THREADS=4",
            "--set", "LEONIDA_THIN_THREADS=8",
        ])
        if mandy_channel == "exp":
            # Perfexp defaults HOT_TRACK off in-binary; exp keeps its proven preset.
            victory_extra_args.extend(["--set", "LEONIDA_HOT_TRACK=1"])
    if victory_set:
        for item in victory_set.split(","):
            item = item.strip()
            if item:
                victory_extra_args.extend(["--set", item])

    token = secrets.token_hex(32)
    package_url = package_hash = ""
    if app_kind == "newguy":
        from urllib.request import Request, urlopen

        local_zip = ASSET_PARENT / "artifacts/game-validation/NewGuy-DX12.zip"
        with local_zip.open("rb") as archive:
            package_hash = hashlib.file_digest(archive, "sha256").hexdigest()
        request = Request(
            "https://stevecherry.itch.io/new-guy/file/20384127",
            data=b"",
            headers={"Referer": "https://stevecherry.itch.io/new-guy", "X-Requested-With": "XMLHttpRequest"},
        )
        with urlopen(request, timeout=20) as response:
            package_url = json.load(response)["url"]

    print(f"MODAL_REQUEST gpu={PLAY_GPU} cpu_physical={PLAY_CPU} memory_mib={PLAY_MEMORY}", flush=True)

    with modal.Queue.ephemeral() as endpoints:
        call = run_stream_server.spawn(
            app_kind, duration, token, endpoints, width, height, fps, bitrate_kbps, transport,
            package_url, package_hash, game_path, victory_extra_args, PLAY_GPU != "T4",
        )
        print(f"MODAL_CALL {call.object_id}", flush=True)
        try:
            ready_deadline = time.monotonic() + (540 if VKX_MODE else 300)
            while time.monotonic() < ready_deadline:
                try:
                    video, audio, control, runtime = endpoints.get(timeout=2)
                    break
                except queue.Empty:
                    try:
                        call.get(timeout=0)
                    except TimeoutError:
                        continue
                    raise RuntimeError("Stream closed before its endpoints became ready")
            else:
                raise TimeoutError("Modal stream readiness timeout")

            print(f"TUNNELS video={video} audio={audio} control={control}", flush=True)
            if mode == "verify":
                verify_root = Path(__file__).resolve().parent / "artifacts/verify-v2"
                verify_root.mkdir(parents=True, exist_ok=True)
                out_dir = Path(tempfile.mkdtemp(prefix="run-", dir=verify_root))
                print(f"Verification artifacts: {out_dir}", flush=True)
                (out_dir / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
                stream_client.run_verify(video, audio, control, token, out_dir, target_frames=frames, transport=transport)
            elif mode == "game-check":
                out_dir = Path(__file__).resolve().parent / "artifacts/game-check-v2"
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
                stream_client.run_game_check(video, audio, control, token, out_dir, play_seconds=play_seconds, transport=transport)
            elif mode == "victory-check" or record_play:
                prefix = app_kind if app_kind in ("leonida", "larp", "nativ64") else "victory"
                category = f"{prefix}-play" if record_play else f"{prefix}-check"
                artifact_root = Path(__file__).resolve().parent / "artifacts" / category
                artifact_root.mkdir(parents=True, exist_ok=True)
                out_dir = Path(tempfile.mkdtemp(prefix="run-", dir=artifact_root))
                print(f"{app_kind} launch artifacts: {out_dir}", flush=True)
                (out_dir / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
                try:
                    if record_play:
                        stream_client.run_play(
                            video, audio, control, token=token, transport=transport, fullscreen=fullscreen,
                            width=width, height=height, evidence_dir=out_dir, duration=duration,
                            wait_for_server=call.get,
                        )
                    else:
                        stream_client.run_victory_check(
                            video, audio, control, token, out_dir, play_seconds=play_seconds, transport=transport,
                            server_call=call, manual_confirm=victory_manual_confirm, init_seconds=init_seconds,
                        )
                finally:
                    request_graceful_stop(call, endpoints)
                    readings = []
                    while batch := endpoints.get_many(100, block=False, partition="metrics"):
                        readings.extend(batch)
                    (out_dir / "server-metrics.json").write_text(json.dumps(readings, indent=2), encoding="utf-8")
                    logs_dir = out_dir / "logs"
                    logs_dir.mkdir(parents=True, exist_ok=True)
                    while batch := endpoints.get_many(20, block=False, partition="logs"):
                        for bundle in batch:
                            for rel_name, text in bundle.items():
                                dst = logs_dir / rel_name.replace("/", "_")
                                with dst.open("a", encoding="utf-8", errors="replace") as output:
                                    output.write(text)
                                print(f"SAVED_LOG {dst}", flush=True)
            else:
                try:
                    stream_client.run_play(
                        video, audio, control, token=token, transport=transport,
                        fullscreen=fullscreen, width=width, height=height, wait_for_server=call.get,
                    )
                finally:
                    if app_kind in ("victory", "leonida", "larp", "nativ64"):
                        request_graceful_stop(call, endpoints)
        finally:
            call.cancel(terminate_containers=True)
