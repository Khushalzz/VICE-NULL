#include <windows.h>
#include <d3d12.h>
#include <wrl/client.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>

using Microsoft::WRL::ComPtr;
using Clock = std::chrono::steady_clock;

static void check(HRESULT hr, const char *operation) {
    if (FAILED(hr)) {
        std::fprintf(stderr, "%s failed: 0x%08lx\n", operation, (unsigned long)hr);
        throw std::runtime_error(operation);
    }
}

static double us(Clock::time_point start) {
    return std::chrono::duration<double, std::micro>(Clock::now() - start).count();
}

static void report(const char *mode, size_t bytes, unsigned batch,
                   const char *stage, std::vector<double> values) {
    std::sort(values.begin(), values.end());
    std::printf("RESULT mode=%s bytes=%zu batch=%u stage=%s samples=%zu median_us=%.2f p95_us=%.2f max_us=%.2f\n",
                mode, bytes, batch, stage, values.size(), values[values.size()/2],
                values[(values.size()*95+99)/100-1], values.back());
}

static ComPtr<ID3D12Resource> buffer(ID3D12Device *device, size_t bytes,
                                   D3D12_HEAP_PROPERTIES heap, D3D12_RESOURCE_STATES state) {
    D3D12_RESOURCE_DESC desc{};
    desc.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    desc.Width = bytes;
    desc.Height = desc.DepthOrArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
    desc.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    ComPtr<ID3D12Resource> resource;
    check(device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc, state,
                                          nullptr, IID_PPV_ARGS(&resource)), "CreateCommittedResource");
    return resource;
}

static D3D12_HEAP_PROPERTIES heap(D3D12_HEAP_TYPE type) {
    D3D12_HEAP_PROPERTIES props{};
    props.Type = type;
    props.CreationNodeMask = props.VisibleNodeMask = 1;
    return props;
}

struct Queue {
    ComPtr<ID3D12CommandQueue> queue;
    ComPtr<ID3D12CommandAllocator> allocator;
    ComPtr<ID3D12GraphicsCommandList> list;
    ComPtr<ID3D12Fence> fence;
    HANDLE event = nullptr;
    UINT64 submitted = 0;

    Queue(ID3D12Device *device, D3D12_COMMAND_LIST_TYPE type) {
        D3D12_COMMAND_QUEUE_DESC desc{};
        desc.Type = type;
        check(device->CreateCommandQueue(&desc, IID_PPV_ARGS(&queue)), "CreateCommandQueue");
        check(device->CreateCommandAllocator(type, IID_PPV_ARGS(&allocator)), "CreateCommandAllocator");
        check(device->CreateCommandList(0, type, allocator.Get(), nullptr, IID_PPV_ARGS(&list)), "CreateCommandList");
        check(list->Close(), "initial Close");
        check(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)), "CreateFence");
        event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        if (!event) throw std::runtime_error("CreateEventW failed");
    }
    ~Queue() { CloseHandle(event); }

    void begin() {
        check(allocator->Reset(), "allocator Reset");
        check(list->Reset(allocator.Get(), nullptr), "list Reset");
    }
    double execute() {
        check(list->Close(), "Close");
        ID3D12CommandList *lists[] = {list.Get()};
        queue->ExecuteCommandLists(1, lists);
        check(queue->Signal(fence.Get(), ++submitted), "Signal");
        auto start = Clock::now();
        check(fence->SetEventOnCompletion(submitted, event), "SetEventOnCompletion");
        DWORD result = WaitForSingleObject(event, 3000);
        UINT64 completed = fence->GetCompletedValue();
        if (result != WAIT_OBJECT_0 || completed < submitted || completed == UINT64_MAX) {
            std::fprintf(stderr, "FENCE_FAILURE submitted=%llu completed=%llu wait_result=%lu\n",
                         (unsigned long long)submitted, (unsigned long long)completed, (unsigned long)result);
            throw std::runtime_error("fence did not complete");
        }
        return us(start);
    }
};

int main() {
    try {
        setvbuf(stdout, nullptr, _IONBF, 0);
        constexpr size_t capacity = 4u << 20;
        ComPtr<ID3D12Device> device;
        check(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&device)), "D3D12CreateDevice");
        Queue direct(device.Get(), D3D12_COMMAND_LIST_TYPE_DIRECT);
        Queue copy(device.Get(), D3D12_COMMAND_LIST_TYPE_COPY);
        auto upload = buffer(device.Get(), capacity, heap(D3D12_HEAP_TYPE_UPLOAD), D3D12_RESOURCE_STATE_GENERIC_READ);
        auto gpu = buffer(device.Get(), capacity, heap(D3D12_HEAP_TYPE_DEFAULT), D3D12_RESOURCE_STATE_COMMON);
        auto readback = buffer(device.Get(), capacity, heap(D3D12_HEAP_TYPE_READBACK), D3D12_RESOURCE_STATE_COPY_DEST);
        std::vector<unsigned char> expected(capacity), output(capacity);
        for (size_t i = 0; i < capacity; ++i) expected[i] = (unsigned char)((i ^ (i >> 9)) * 31);
        void *memory = nullptr;
        D3D12_RANGE no_read{0,0};
        check(upload->Map(0, &no_read, &memory), "upload Map");
        std::memcpy(memory, expected.data(), capacity);
        upload->Unmap(0, nullptr);
        copy.begin();
        copy.list->CopyBufferRegion(gpu.Get(), 0, upload.Get(), 0, capacity);
        copy.execute(); // Buffers decay to COMMON after queue execution.
        for (const size_t bytes : {size_t(32 << 10), size_t(256 << 10), capacity}) {
            std::printf("START bytes=%zu\n", bytes);
            D3D12_RANGE range{0, bytes};
            std::vector<double> visible;
            check(upload->Map(0, &range, &memory), "CPU-visible upload Map");
            for (int i = 0; i < 25; ++i) {
                auto start = Clock::now();
                std::memcpy(output.data(), memory, bytes);
                if (i >= 5) visible.push_back(us(start));
                if (std::memcmp(output.data(), expected.data(), bytes)) throw std::runtime_error("upload bytes mismatch");
            }
            upload->Unmap(0, &no_read);
            report("upload_cpu_visible", bytes, 0, "memcpy", visible);
            for (auto *queue : {&direct, &copy}) {
                const char *name = queue == &copy ? "copy_queue" : "direct_queue";
                for (unsigned batch : {1u, 8u}) {
                    std::vector<double> total, waits;
                    const size_t part = bytes / batch;
                    for (int i = 0; i < 25; ++i) {
                        auto start = Clock::now();
                        queue->begin();
                        for (unsigned j = 0; j < batch; ++j)
                            queue->list->CopyBufferRegion(readback.Get(), j*part, gpu.Get(), j*part, part);
                        const double wait = queue->execute();
                        check(readback->Map(0, &range, &memory), "readback Map");
                        std::memcpy(output.data(), memory, bytes);
                        readback->Unmap(0, &no_read);
                        if (i >= 5) {
                            total.push_back(us(start));
                            waits.push_back(wait);
                        }
                        if (std::memcmp(output.data(), expected.data(), bytes)) throw std::runtime_error("readback bytes mismatch");
                    }
                    report(name, bytes, batch, "total", total);
                    report(name, bytes, batch, "fence_wait", waits);
                    std::printf("FENCE mode=%s submitted=%llu completed=%llu\n", name,
                                (unsigned long long)queue->submitted, (unsigned long long)queue->fence->GetCompletedValue());
                }
            }
        }
        std::puts("READBACK_CORRECTNESS PASS");
        return 0;
    } catch (const std::exception &error) {
        std::fprintf(stderr, "READBACK_FAILURE %s\n", error.what());
        return 1;
    }
}
