#define NOMINMAX
#include <windows.h>
#include <d3d12.h>
#include <stdint.h>
#include <stdio.h>
#include "sm66_ms.h"
#include "sm66_ps.h"

#define HR(expr) do { HRESULT h = (expr); if (FAILED(h)) { \
    printf("FAIL line=%d hr=0x%08lX %s\n", __LINE__, h, #expr); return 1; } } while (0)

template<typename T> struct alignas(void*) Subobject {
    D3D12_PIPELINE_STATE_SUBOBJECT_TYPE type;
    T value;
};

int main() {
    setvbuf(stdout, NULL, _IONBF, 0);
    ID3D12Device2* dev = nullptr;
    HR(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&dev)));
    D3D12_ROOT_SIGNATURE_DESC desc = {};
    ID3DBlob* blob = nullptr;
    ID3DBlob* error = nullptr;
    HR(D3D12SerializeRootSignature(&desc, D3D_ROOT_SIGNATURE_VERSION_1, &blob, &error));
    ID3D12RootSignature* root = nullptr;
    HR(dev->CreateRootSignature(0, blob->GetBufferPointer(), blob->GetBufferSize(), IID_PPV_ARGS(&root)));
    struct {
        Subobject<ID3D12RootSignature*> root;
        Subobject<D3D12_SHADER_BYTECODE> ms, ps;
        Subobject<D3D12_RT_FORMAT_ARRAY> targets;
        Subobject<D3D12_RASTERIZER_DESC> raster;
        Subobject<D3D12_DEPTH_STENCIL_DESC> depth;
        Subobject<D3D12_BLEND_DESC> blend;
    } pipeline = {};
    pipeline.root = { D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_ROOT_SIGNATURE, root };
    pipeline.ms = { D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_MS, {g_sm66_ms, sizeof(g_sm66_ms)} };
    pipeline.ps = { D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_PS, {g_sm66_ps, sizeof(g_sm66_ps)} };
    pipeline.targets.type = D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_RENDER_TARGET_FORMATS;
    pipeline.targets.value.NumRenderTargets = 1;
    pipeline.targets.value.RTFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
    pipeline.raster.type = D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_RASTERIZER;
    pipeline.raster.value.FillMode = D3D12_FILL_MODE_SOLID;
    pipeline.raster.value.CullMode = D3D12_CULL_MODE_NONE;
    pipeline.raster.value.DepthClipEnable = TRUE;
    pipeline.depth.type = D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_DEPTH_STENCIL;
    pipeline.blend.type = D3D12_PIPELINE_STATE_SUBOBJECT_TYPE_BLEND;
    pipeline.blend.value.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    D3D12_PIPELINE_STATE_STREAM_DESC stream = { sizeof(pipeline), &pipeline };
    ID3D12PipelineState* pso = nullptr;
    HR(dev->CreatePipelineState(&stream, IID_PPV_ARGS(&pso)));

    D3D12_HEAP_PROPERTIES gpu = {}; gpu.Type = D3D12_HEAP_TYPE_DEFAULT;
    D3D12_RESOURCE_DESC texture_desc = {};
    texture_desc.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
    texture_desc.Width = 64; texture_desc.Height = 64;
    texture_desc.DepthOrArraySize = 1; texture_desc.MipLevels = 1;
    texture_desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    texture_desc.SampleDesc.Count = 1;
    texture_desc.Flags = D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;
    ID3D12Resource* texture = nullptr;
    HR(dev->CreateCommittedResource(&gpu, D3D12_HEAP_FLAG_NONE, &texture_desc,
       D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&texture)));
    D3D12_DESCRIPTOR_HEAP_DESC rtv_desc = { D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1 };
    ID3D12DescriptorHeap* rtv_heap = nullptr;
    HR(dev->CreateDescriptorHeap(&rtv_desc, IID_PPV_ARGS(&rtv_heap)));
    auto rtv = rtv_heap->GetCPUDescriptorHandleForHeapStart();
    dev->CreateRenderTargetView(texture, nullptr, rtv);

    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint = {};
    UINT64 size = 0;
    dev->GetCopyableFootprints(&texture_desc, 0, 1, 0, &footprint, nullptr, nullptr, &size);
    D3D12_HEAP_PROPERTIES cpu = {}; cpu.Type = D3D12_HEAP_TYPE_READBACK;
    D3D12_RESOURCE_DESC buffer = {};
    buffer.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    buffer.Width = size; buffer.Height = 1;
    buffer.DepthOrArraySize = 1; buffer.MipLevels = 1;
    buffer.SampleDesc.Count = 1; buffer.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    ID3D12Resource* readback = nullptr;
    HR(dev->CreateCommittedResource(&cpu, D3D12_HEAP_FLAG_NONE, &buffer,
       D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&readback)));

    ID3D12CommandQueue* queue = nullptr;
    D3D12_COMMAND_QUEUE_DESC qd = {};
    HR(dev->CreateCommandQueue(&qd, IID_PPV_ARGS(&queue)));
    ID3D12CommandAllocator* allocator = nullptr;
    HR(dev->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
    ID3D12GraphicsCommandList6* list = nullptr;
    HR(dev->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator, pso, IID_PPV_ARGS(&list)));
    list->SetGraphicsRootSignature(root);
    D3D12_VIEWPORT vp = {0, 0, 64, 64, 0, 1};
    D3D12_RECT rect = {0, 0, 64, 64};
    list->RSSetViewports(1, &vp); list->RSSetScissorRects(1, &rect);
    float black[] = {0, 0, 0, 1};
    list->ClearRenderTargetView(rtv, black, 0, nullptr);
    list->OMSetRenderTargets(1, &rtv, FALSE, nullptr);
    list->DispatchMesh(1, 1, 1);
    D3D12_RESOURCE_BARRIER barrier = {};
    barrier.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    barrier.Transition = { texture, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES,
                          D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE };
    list->ResourceBarrier(1, &barrier);
    D3D12_TEXTURE_COPY_LOCATION src = {}, dst = {};
    src.pResource = texture; src.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
    dst.pResource = readback; dst.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
    dst.PlacedFootprint = footprint;
    list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    HR(list->Close());
    ID3D12CommandList* lists[] = {list};
    queue->ExecuteCommandLists(1, lists);
    ID3D12Fence* fence = nullptr;
    HR(dev->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
    HANDLE event = CreateEventA(nullptr, FALSE, FALSE, nullptr);
    HR(queue->Signal(fence, 1));
    HR(fence->SetEventOnCompletion(1, event));
    if (WaitForSingleObject(event, 10000) != WAIT_OBJECT_0) {
        printf("FAIL mesh GPU completion timeout\n"); return 2;
    }
    HR(dev->GetDeviceRemovedReason());
    uint8_t* pixels = nullptr;
    HR(readback->Map(0, nullptr, (void**)&pixels));
    unsigned colored = 0;
    for (unsigned y=0; y<64; ++y) for (unsigned x=0; x<64; ++x) {
        auto p = pixels + footprint.Offset + y*footprint.Footprint.RowPitch + x*4;
        if (p[0] || p[1] || p[2]) ++colored;
    }
    auto center = pixels + footprint.Offset + 32*footprint.Footprint.RowPitch + 32*4;
    bool ok = colored >= 400 && colored <= 650 && center[0]>30 && center[1]>30 && center[2]>30;
    printf("MESH_DRAW colored_pixels=%u center_rgba=%u,%u,%u,%u result=%s\n",
           colored, center[0], center[1], center[2], center[3], ok ? "PASS" : "FAIL");
    readback->Unmap(0, nullptr);
    return ok ? 0 : 3;
}
