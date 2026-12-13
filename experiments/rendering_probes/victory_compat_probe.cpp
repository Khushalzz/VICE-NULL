#define NOMINMAX
#include <windows.h>
#include <psapi.h>
#include <dxgi1_4.h>
#include <d3d12.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sm66_cs.h"
#include "sm66_ms.h"
#include "sm66_ps.h"

typedef HRESULT (WINAPI *PFN_D3D12CreateDevice)(IUnknown*, D3D_FEATURE_LEVEL, REFIID, void**);
typedef HRESULT (WINAPI *PFN_D3D12SerializeVersionedRootSignature)(const D3D12_VERSIONED_ROOT_SIGNATURE_DESC*, ID3DBlob**, ID3DBlob**);
typedef PVOID (WINAPI *PFN_VirtualAlloc2)(HANDLE, PVOID, SIZE_T, ULONG, ULONG, MEM_EXTENDED_PARAMETER*, ULONG);
typedef PVOID (WINAPI *PFN_MapViewOfFile3)(HANDLE, HANDLE, PVOID, ULONG64, SIZE_T, ULONG, ULONG, MEM_EXTENDED_PARAMETER*, ULONG);
typedef BOOL (WINAPI *PFN_WaitOnAddress)(volatile VOID*, PVOID, SIZE_T, DWORD);
typedef VOID (WINAPI *PFN_WakeByAddressSingle)(PVOID);

#ifndef MEM_RESERVE_PLACEHOLDER
#define MEM_RESERVE_PLACEHOLDER 0x00040000
#endif
#ifndef MEM_REPLACE_PLACEHOLDER
#define MEM_REPLACE_PLACEHOLDER 0x00004000
#endif
#ifndef MEM_PRESERVE_PLACEHOLDER
#define MEM_PRESERVE_PLACEHOLDER 0x00000002
#endif

static volatile LONG g_veh_ill_hits = 0;
static volatile ULONG_PTR g_last_clzero_ptr = 0;
static volatile LONG g_tls_thread_hits = 0;

static void NTAPI TlsCallback(PVOID, DWORD reason, PVOID) {
    if (reason == DLL_THREAD_ATTACH) {
        InterlockedIncrement(&g_tls_thread_hits);
    }
}
#ifdef _MSC_VER
#pragma comment(linker, "/INCLUDE:_tls_used")
#pragma comment(linker, "/INCLUDE:p_tls_callback")
#pragma const_seg(".CRT$XLB")
extern "C" const PIMAGE_TLS_CALLBACK p_tls_callback = TlsCallback;
#pragma const_seg()
#endif

static DWORD WINAPI DummyThread(LPVOID ctx) {
    PFN_WakeByAddressSingle pWake = (PFN_WakeByAddressSingle)GetProcAddress(GetModuleHandleA("kernelbase.dll"), "WakeByAddressSingle");
    volatile LONG *flag = (volatile LONG*)ctx;
    Sleep(20);
    InterlockedExchange(flag, 1);
    if (pWake) pWake((PVOID)flag);
    return 0;
}

static LONG CALLBACK ProbeVEH(PEXCEPTION_POINTERS ep) {
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    if (code == 0xC000001D) { // STATUS_ILLEGAL_INSTRUCTION
        unsigned char *ip = (unsigned char*)ep->ContextRecord->Rip;
        InterlockedIncrement(&g_veh_ill_hits);
        if (ip[0] == 0x0F && ip[1] == 0x0B) { // ud2
            ep->ContextRecord->Rip += 2;
            return EXCEPTION_CONTINUE_EXECUTION;
        }
        if (ip[0] == 0x0F && ip[1] == 0x01 && ip[2] == 0xFC) { // AMD clzero (zeros 64 bytes at RAX)
            g_last_clzero_ptr = (ULONG_PTR)ep->ContextRecord->Rax;
            memset((void*)ep->ContextRecord->Rax, 0, 64);
            ep->ContextRecord->Rip += 3;
            return EXCEPTION_CONTINUE_EXECUTION;
        }
        if (ip[0] == 0x0F && ip[1] == 0x01 && ip[2] == 0xFD) { // AMD rdpru -> returns 1234
            ep->ContextRecord->Rax = 0x1234;
            ep->ContextRecord->Rdx = 0;
            ep->ContextRecord->Rip += 3;
            return EXCEPTION_CONTINUE_EXECUTION;
        }
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

static void run_write_watch_probe() {
    __try {
        void *ww = VirtualAlloc(NULL, 65536, MEM_COMMIT | MEM_RESERVE | MEM_WRITE_WATCH, PAGE_READWRITE);
        if (!ww) {
            printf("[API] VirtualAlloc(MEM_WRITE_WATCH): FAIL gle=%lu\n", GetLastError());
            return;
        }
        ((volatile char*)ww)[4096] = 0x5A;
        void *addrs[8] = {};
        ULONG_PTR cnt = 8;
        ULONG gran = 0;
        UINT r = GetWriteWatch(WRITE_WATCH_FLAG_RESET, ww, 65536, addrs, &cnt, &gran);
        printf("[API] GetWriteWatch: res=%u count=%llu addr0=%p gran=%lu gle=%lu\n",
               r, (unsigned long long)cnt, cnt > 0 ? addrs[0] : NULL, gran, GetLastError());
        VirtualFree(ww, 0, MEM_RELEASE);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        printf("[API] GetWriteWatch SEH EXCEPTION: 0x%08lX\n", GetExceptionCode());
    }
}

static HRESULT create_root_sig_bindless(ID3D12Device *dev, PFN_D3D12SerializeVersionedRootSignature pSerVRS, ID3D12RootSignature **out_rs) {
    D3D12_VERSIONED_ROOT_SIGNATURE_DESC rsd = {};
    rsd.Version = D3D_ROOT_SIGNATURE_VERSION_1_1;
    rsd.Desc_1_1.Flags = D3D12_ROOT_SIGNATURE_FLAG_CBV_SRV_UAV_HEAP_DIRECTLY_INDEXED |
                         D3D12_ROOT_SIGNATURE_FLAG_SAMPLER_HEAP_DIRECTLY_INDEXED;
    ID3DBlob *blob = NULL, *err = NULL;
    HRESULT hr = pSerVRS(&rsd, &blob, &err);
    if (FAILED(hr)) {
        printf("[D3D12] SerializeVersionedRootSignature(1.1 directly_indexed) FAIL hr=0x%08lX: %s\n",
               hr, err ? (const char*)err->GetBufferPointer() : "");
        if (err) err->Release();
        return hr;
    }
    hr = dev->CreateRootSignature(0, blob->GetBufferPointer(), blob->GetBufferSize(), IID_PPV_ARGS(out_rs));
    blob->Release();
    return hr;
}

template<typename T>
struct alignas(void*) Subobj {
    D3D12_PIPELINE_STATE_SUBOBJECT_TYPE type;
    T value;
};

int main(void) {
    PROCESS_MEMORY_COUNTERS before = {sizeof(before)}, after = {sizeof(after)};
    const BOOL before_ok = K32GetProcessMemoryInfo(GetCurrentProcess(), &before, sizeof(before));
    const size_t diagnostic_size = 16u << 20;
    volatile char *pages = static_cast<char *>(VirtualAlloc(nullptr, diagnostic_size,
        MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    if (!pages) return 46;
    for (size_t offset = 0; offset < diagnostic_size; offset += 4096) pages[offset] = 1;
    MEMORY_BASIC_INFORMATION region = {};
    VirtualQuery(const_cast<char *>(pages), &region, sizeof(region));
    const BOOL after_ok = K32GetProcessMemoryInfo(GetCurrentProcess(), &after, sizeof(after));
    printf("PROCESS_MEMORY ok=%d/%d region_state=%lx region_size=%zu pagefile=%zu/%zu rss=%zu/%zu\n",
        before_ok, after_ok, region.State, region.RegionSize, before.PagefileUsage, after.PagefileUsage,
        before.WorkingSetSize, after.WorkingSetSize);
    VirtualFree(const_cast<char *>(pages), 0, MEM_RELEASE);
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    printf("=== VIctory-NVIDIA Comprehensive Wine/Proton & T4 Compatibility Probe ===\n");

    // 1. VEH + Zen 2 instruction emulation (ud2, clzero, rdpru)
    PVOID veh = AddVectoredExceptionHandler(1, ProbeVEH);
    unsigned char *code = (unsigned char*)VirtualAlloc(NULL, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    unsigned char clz_buf[64];
    memset(clz_buf, 0xAA, 64);

    // ud2; ret
    code[0] = 0x0F; code[1] = 0x0B; code[2] = 0xC3;
    ((void(*)(void))code)();

    // clzero on RAX arg (Win64 puts arg1 in RCX: mov rax, rcx; clzero; ret -> 48 89 C8 0F 01 FC C3)
    unsigned char clz_fn[] = { 0x48, 0x89, 0xC8, 0x0F, 0x01, 0xFC, 0xC3 };
    memcpy(code + 64, clz_fn, sizeof(clz_fn));
    ((void(*)(void*))(code + 64))(clz_buf);
    int all_zero = 1;
    for (int i = 0; i < 64; i++) if (clz_buf[i] != 0) all_zero = 0;

    // rdpru (xor ecx, ecx; rdpru; ret -> 31 C9 0F 01 FD C3)
    unsigned char rdp_fn[] = { 0x31, 0xC9, 0x0F, 0x01, 0xFD, 0xC3 };
    memcpy(code + 128, rdp_fn, sizeof(rdp_fn));
    uint32_t rdp = ((uint32_t(*)(void))(code + 128))();

    printf("[CPU/VEH] ill_hits=%ld clzero_ok=%d rdpru=0x%x\n", g_veh_ill_hits, all_zero, rdp);

    // 2. VirtualAlloc2 placeholder split/map + 32 GiB contiguous reserve
    HMODULE kbase = GetModuleHandleA("kernelbase.dll");
    PFN_VirtualAlloc2 pVA2 = (PFN_VirtualAlloc2)GetProcAddress(kbase, "VirtualAlloc2");
    PFN_MapViewOfFile3 pMV3 = (PFN_MapViewOfFile3)GetProcAddress(kbase, "MapViewOfFile3");
    if (pVA2 && pMV3) {
        SIZE_T sz = 2 * 1024 * 1024;
        void *base = pVA2(NULL, NULL, sz, MEM_RESERVE | MEM_RESERVE_PLACEHOLDER, PAGE_NOACCESS, NULL, 0);
        BOOL split = base ? VirtualFree(base, sz / 2, MEM_RELEASE | MEM_PRESERVE_PLACEHOLDER) : FALSE;
        HANDLE sec = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, (DWORD)(sz / 2), NULL);
        void *m = (base && split && sec) ? pMV3(sec, GetCurrentProcess(), base, 0, sz / 2, MEM_REPLACE_PLACEHOLDER, PAGE_READWRITE, NULL, 0) : NULL;
        printf("[MEM] 2MB Placeholder+Split+MapViewOfFile3: base=%p split=%d map=%p gle=%lu\n", base, split, m, GetLastError());
        if (m) UnmapViewOfFile(m);
        if (base) VirtualFree((char*)base + sz / 2, 0, MEM_RELEASE);
        if (sec) CloseHandle(sec);

        // 32 GiB contiguous virtual reservation (Xbox Scarlett memory space test)
        SIZE_T big_sz = (SIZE_T)32ULL << 30;
        void *big = pVA2(NULL, NULL, big_sz, MEM_RESERVE | MEM_RESERVE_PLACEHOLDER, PAGE_NOACCESS, NULL, 0);
        printf("[MEM] VirtualAlloc2(32 GiB MEM_RESERVE_PLACEHOLDER)=%p gle=%lu\n", big, GetLastError());
        if (big) VirtualFree(big, 0, MEM_RELEASE);
    }

    // 3. GetWriteWatch
    run_write_watch_probe();

    // 4. TLS callback + WaitOnAddress + QPC
    volatile LONG sync_flag = 0;
    LONG expected = 0;
    HANDLE th = CreateThread(NULL, 0, DummyThread, (LPVOID)&sync_flag, 0, NULL);
    PFN_WaitOnAddress pWait = (PFN_WaitOnAddress)GetProcAddress(kbase, "WaitOnAddress");
    BOOL w_ok = pWait ? pWait(&sync_flag, &expected, sizeof(sync_flag), 2000) : FALSE;
    WaitForSingleObject(th, 2000);
    CloseHandle(th);
    LARGE_INTEGER qpc0, qpc1, qpf;
    QueryPerformanceFrequency(&qpf);
    QueryPerformanceCounter(&qpc0);
    Sleep(1);
    QueryPerformanceCounter(&qpc1);
    printf("[SYS] TLS_hits=%ld WaitOnAddress=%d flag=%ld QPC_freq=%lld delta=%lld\n",
           g_tls_thread_hits, w_ok, sync_flag, qpf.QuadPart, qpc1.QuadPart - qpc0.QuadPart);

    // 5. D3D12 Device, SM 6.6+, Mesh Shader, 1M Descriptor Heap, RootSig 1.1, Dispatch CS_6_6 & PSO MS_6_6
    HMODULE d3d12 = LoadLibraryA("d3d12.dll");
    PFN_D3D12CreateDevice pCreateDev = d3d12 ? (PFN_D3D12CreateDevice)GetProcAddress(d3d12, "D3D12CreateDevice") : NULL;
    PFN_D3D12SerializeVersionedRootSignature pSerVRS = d3d12 ? (PFN_D3D12SerializeVersionedRootSignature)GetProcAddress(d3d12, "D3D12SerializeVersionedRootSignature") : NULL;
    if (!pCreateDev || !pSerVRS) {
        printf("[D3D12] LoadLibrary/GetProcAddress failed d3d12=%p\n", (void*)d3d12);
        if (veh) RemoveVectoredExceptionHandler(veh);
        return 10;
    }

    ID3D12Device *dev = NULL;
    HRESULT hr = pCreateDev(NULL, D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&dev));
    printf("[D3D12] D3D12CreateDevice(FL_12_0) hr=0x%08lX dev=%p\n", hr, (void*)dev);
    if (FAILED(hr) || !dev) return 11;

    D3D12_FEATURE_DATA_SHADER_MODEL sm = { (D3D_SHADER_MODEL)0x67 };
    hr = dev->CheckFeatureSupport(D3D12_FEATURE_SHADER_MODEL, &sm, sizeof(sm));
    printf("[D3D12] ShaderModel hr=0x%08lX highest=0x%X (SM6.6=0x66)\n", hr, sm.HighestShaderModel);

    D3D12_FEATURE_DATA_D3D12_OPTIONS opt0 = {};
    dev->CheckFeatureSupport(D3D12_FEATURE_D3D12_OPTIONS, &opt0, sizeof(opt0));
    D3D12_FEATURE_DATA_D3D12_OPTIONS1 opt1 = {};
    dev->CheckFeatureSupport(D3D12_FEATURE_D3D12_OPTIONS1, &opt1, sizeof(opt1));
    D3D12_FEATURE_DATA_D3D12_OPTIONS5 opt5 = {};
    dev->CheckFeatureSupport(D3D12_FEATURE_D3D12_OPTIONS5, &opt5, sizeof(opt5));
    D3D12_FEATURE_DATA_D3D12_OPTIONS7 opt7 = {};
    dev->CheckFeatureSupport(D3D12_FEATURE_D3D12_OPTIONS7, &opt7, sizeof(opt7));
    D3D12_FEATURE_DATA_D3D12_OPTIONS9 opt9 = {};
    dev->CheckFeatureSupport(D3D12_FEATURE_D3D12_OPTIONS9, &opt9, sizeof(opt9));
    printf("[D3D12] ROV=%d TypedUAV=%d BindingTier=%d HeapTier=%d WaveOps=%d WaveMin=%u Int64=%d RT_Tier=%d MeshTier=%d SamplerFeedback=%d Atomic64Typed=%d\n",
           opt0.ROVsSupported, opt0.TypedUAVLoadAdditionalFormats, opt0.ResourceBindingTier, opt0.ResourceHeapTier,
           opt1.WaveOps, opt1.WaveLaneCountMin, opt1.Int64ShaderOps,
           opt5.RaytracingTier, opt7.MeshShaderTier, opt7.SamplerFeedbackTier, opt9.AtomicInt64OnTypedResourceSupported);

    // 1,000,000 CBV_SRV_UAV descriptor heap (VIctory-NVIDIA PORTABLE_VIEWS)
    D3D12_DESCRIPTOR_HEAP_DESC hd = { D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 1000000, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0 };
    ID3D12DescriptorHeap *cbv_heap = NULL;
    hr = dev->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&cbv_heap));
    printf("[D3D12] CreateDescriptorHeap(1,000,000 CBV_SRV_UAV) hr=0x%08lX heap=%p\n", hr, (void*)cbv_heap);

    D3D12_DESCRIPTOR_HEAP_DESC sd = { D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, 2048, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0 };
    ID3D12DescriptorHeap *smp_heap = NULL;
    HRESULT hrs = dev->CreateDescriptorHeap(&sd, IID_PPV_ARGS(&smp_heap));
    printf("[D3D12] CreateDescriptorHeap(2,048 SAMPLER) hr=0x%08lX heap=%p\n", hrs, (void*)smp_heap);

    ID3D12RootSignature *rs = NULL;
    HRESULT hrrs = create_root_sig_bindless(dev, pSerVRS, &rs);
    printf("[D3D12] CreateRootSignature(1.1 DIRECTLY_INDEXED) hr=0x%08lX rs=%p\n", hrrs, (void*)rs);

    // Real SM 6.6 Compute Pipeline + Dispatch test (using ResourceDescriptorHeap[0], WaveActiveSum, uint64_t)
    if (cbv_heap && rs) {
        D3D12_COMPUTE_PIPELINE_STATE_DESC cpsod = {};
        cpsod.pRootSignature = rs;
        cpsod.CS.pShaderBytecode = g_sm66_cs;
        cpsod.CS.BytecodeLength = sizeof(g_sm66_cs);
        ID3D12PipelineState *cpso = NULL;
        HRESULT hrcp = dev->CreateComputePipelineState(&cpsod, IID_PPV_ARGS(&cpso));
        printf("[D3D12] CreateComputePipelineState(SM6.6 bindless+wave+i64) hr=0x%08lX pso=%p\n", hrcp, (void*)cpso);

        if (SUCCEEDED(hrcp) && cpso) {
            D3D12_COMMAND_QUEUE_DESC qd = {};
            qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
            ID3D12CommandQueue *q = NULL;
            dev->CreateCommandQueue(&qd, IID_PPV_ARGS(&q));
            ID3D12CommandAllocator *ca = NULL;
            dev->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&ca));
            ID3D12GraphicsCommandList *cl = NULL;
            dev->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, ca, cpso, IID_PPV_ARGS(&cl));

            D3D12_HEAP_PROPERTIES hp_def = { D3D12_HEAP_TYPE_DEFAULT, D3D12_CPU_PAGE_PROPERTY_UNKNOWN, D3D12_MEMORY_POOL_UNKNOWN, 1, 1 };
            D3D12_HEAP_PROPERTIES hp_rb  = { D3D12_HEAP_TYPE_READBACK, D3D12_CPU_PAGE_PROPERTY_UNKNOWN, D3D12_MEMORY_POOL_UNKNOWN, 1, 1 };
            D3D12_RESOURCE_DESC bd = { D3D12_RESOURCE_DIMENSION_BUFFER, 0, 64, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS };
            D3D12_RESOURCE_DESC rbd = bd; rbd.Flags = D3D12_RESOURCE_FLAG_NONE;
            ID3D12Resource *uav_buf = NULL, *rb_buf = NULL;
            dev->CreateCommittedResource(&hp_def, D3D12_HEAP_FLAG_NONE, &bd, D3D12_RESOURCE_STATE_COMMON, NULL, IID_PPV_ARGS(&uav_buf));
            dev->CreateCommittedResource(&hp_rb, D3D12_HEAP_FLAG_NONE, &rbd, D3D12_RESOURCE_STATE_COPY_DEST, NULL, IID_PPV_ARGS(&rb_buf));

            D3D12_UNORDERED_ACCESS_VIEW_DESC uavd = {};
            uavd.ViewDimension = D3D12_UAV_DIMENSION_BUFFER;
            uavd.Format = DXGI_FORMAT_R32_TYPELESS;
            uavd.Buffer.NumElements = 16;
            uavd.Buffer.Flags = D3D12_BUFFER_UAV_FLAG_RAW;
            // Structured buffer UAV at slot 0: Stride=4, Format=UNKNOWN
            uavd.Format = DXGI_FORMAT_UNKNOWN;
            uavd.Buffer.StructureByteStride = 4;
            uavd.Buffer.Flags = D3D12_BUFFER_UAV_FLAG_NONE;
            dev->CreateUnorderedAccessView(uav_buf, NULL, &uavd, cbv_heap->GetCPUDescriptorHandleForHeapStart());

            // Copy a bounded raw view and a null view from CPU-only staging to
            // the shader-visible heap, then test the GPU-visible semantics.
            auto staging_desc = cbv_heap->GetDesc();
            staging_desc.NumDescriptors = 2;
            staging_desc.Flags = D3D12_DESCRIPTOR_HEAP_FLAG_NONE;
            ID3D12DescriptorHeap *staging = nullptr;
            if (FAILED(dev->CreateDescriptorHeap(&staging_desc, IID_PPV_ARGS(&staging)))) return 41;
            const auto increment = dev->GetDescriptorHandleIncrementSize(staging_desc.Type);
            auto stage = staging->GetCPUDescriptorHandleForHeapStart();
            auto dest = cbv_heap->GetCPUDescriptorHandleForHeapStart();
            dest.ptr += increment;
            auto upload_desc = rbd;
            upload_desc.Width = 2048;
            auto hp_upload = hp_def;
            hp_upload.Type = D3D12_HEAP_TYPE_UPLOAD;
            ID3D12Resource *upload = nullptr;
            if (FAILED(dev->CreateCommittedResource(&hp_upload, D3D12_HEAP_FLAG_NONE, &upload_desc,
                    D3D12_RESOURCE_STATE_GENERIC_READ, nullptr, IID_PPV_ARGS(&upload)))) return 42;
            uint32_t *words = nullptr;
            if (FAILED(upload->Map(0, nullptr, reinterpret_cast<void **>(&words)))) return 43;
            words[16] = 0x13579bdf; // 64-byte view offset
            words[272] = 0xdeadbeef; // backing data just past the view
            upload->Unmap(0, nullptr);
            D3D12_SHADER_RESOURCE_VIEW_DESC raw = {};
            raw.Format = DXGI_FORMAT_R32_TYPELESS;
            raw.ViewDimension = D3D12_SRV_DIMENSION_BUFFER;
            raw.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
            raw.Buffer.FirstElement = 16;
            raw.Buffer.NumElements = 256;
            raw.Buffer.Flags = D3D12_BUFFER_SRV_FLAG_RAW;
            dev->CreateShaderResourceView(upload, &raw, stage);
            stage.ptr += increment;
            dev->CreateShaderResourceView(nullptr, &raw, stage);
            dev->CopyDescriptorsSimple(2, dest, staging->GetCPUDescriptorHandleForHeapStart(), staging_desc.Type);

            ID3D12DescriptorHeap *heaps[] = { cbv_heap, smp_heap };
            cl->SetDescriptorHeaps(smp_heap ? 2 : 1, heaps);
            cl->SetComputeRootSignature(rs);
            cl->Dispatch(1, 1, 1);

            D3D12_RESOURCE_BARRIER bar = {};
            bar.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
            bar.Transition.pResource = uav_buf;
            bar.Transition.StateBefore = D3D12_RESOURCE_STATE_UNORDERED_ACCESS;
            bar.Transition.StateAfter = D3D12_RESOURCE_STATE_COPY_SOURCE;
            bar.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
            cl->ResourceBarrier(1, &bar);
            cl->CopyBufferRegion(rb_buf, 0, uav_buf, 0, 24);
            cl->Close();

            ID3D12CommandList *lists[] = { cl };
            q->ExecuteCommandLists(1, lists);
            ID3D12Fence *f = NULL; dev->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&f));
            HANDLE ev = CreateEventA(NULL, FALSE, FALSE, NULL);
            q->Signal(f, 1);
            if (f->GetCompletedValue() < 1) {
                if (FAILED(f->SetEventOnCompletion(1, ev)) || WaitForSingleObject(ev, 5000) != WAIT_OBJECT_0) return 44;
            }

            uint32_t *out = NULL;
            rb_buf->Map(0, NULL, (void**)&out);
            uint64_t val64 = ((uint64_t)out[1] << 32) | out[0];
            // Wave width 32 on NVIDIA => sum(1..32)=528 => 528 * 1000003 = 528001584
            printf("[D3D12] SM6.6 Compute Dispatch Readback: val64=%llu wave_lanes=%u\n",
                   (unsigned long long)val64, out[2]);
            const bool descriptor_ok = out[3] == 0x13579bdf && out[4] == 0 && out[5] == 0;
            printf("DESCRIPTOR_COPY %s data=%08x out_of_bounds=%08x null=%08x\n",
                   descriptor_ok ? "PASS" : "FAIL", out[3], out[4], out[5]);
            rb_buf->Unmap(0, NULL);
            if (!descriptor_ok) return 45;
        }
    }

    // Mesh Shader PSO test (MS 6.6 + PS 6.6)
    ID3D12Device2 *dev2 = NULL;
    if (SUCCEEDED(dev->QueryInterface(IID_PPV_ARGS(&dev2))) && dev2 && rs) {
        struct {
            Subobj<ID3D12RootSignature*> rs;
            Subobj<D3D12_SHADER_BYTECODE> ms;
            Subobj<D3D12_SHADER_BYTECODE> ps;
            Subobj<D3D12_RT_FORMAT_ARRAY> rtv;
        } stream = {};
        stream.rs  = { D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_ROOT_SIGNATURE, rs };
        stream.ms  = { D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_MS, { g_sm66_ms, sizeof(g_sm66_ms) } };
        stream.ps  = { D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_PS, { g_sm66_ps, sizeof(g_sm66_ps) } };
        stream.rtv.type = D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_RENDER_TARGET_FORMATS;
        stream.rtv.value.NumRenderTargets = 1;
        stream.rtv.value.RTFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;

        D3D12_PIPELINE_STATE_STREAM_DESC sdesc = { sizeof(stream), &stream };
        ID3D12PipelineState *mpso = NULL;
        HRESULT hrm = dev2->CreatePipelineState(&sdesc, IID_PPV_ARGS(&mpso));
        printf("[D3D12] CreatePipelineState(SM6.6 MeshShader MS+PS) hr=0x%08lX mpso=%p\n", hrm, (void*)mpso);
    }

    if (veh) RemoveVectoredExceptionHandler(veh);
    printf("=== PROBE COMPLETE ===\n");
    return 0;
}
