// Reuse the bounded D3D12 queue and fence from the readback fixture.
#define main readback_fixture_main
#include "readback_probe.cpp"
#undef main

int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "file") && strcmp(argv[1], "address"))) {
        fputs("Usage: section_alias_probe.exe file|address\n", stderr);
        return 1;
    }
    const bool from_file = strcmp(argv[1], "file") == 0;
    constexpr size_t bytes = 8 * 1024 * 1024;
    constexpr size_t start = 64 * 1024 + 64;
    constexpr size_t length = 1024;
    try {
        ComPtr<ID3D12Device> device;
        check(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)), "D3D12CreateDevice");
        ComPtr<ID3D12Device3> importer;
        check(device.As(&importer), "ID3D12Device3");
        HANDLE section = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, bytes, nullptr);
        if (!section) throw std::runtime_error("CreateFileMappingW failed");
        auto *first = static_cast<unsigned char *>(MapViewOfFile(section, FILE_MAP_WRITE, 0, 0, bytes));
        auto *second = static_cast<unsigned char *>(MapViewOfFile(section, FILE_MAP_WRITE, 0, 0, bytes));
        if (!first || !second || first == second) throw std::runtime_error("two distinct CPU views required");
        memset(first, 0xa5, bytes);

        ComPtr<ID3D12Heap> shared;
        if (from_file)
            check(importer->OpenExistingHeapFromFileMapping(section, IID_PPV_ARGS(&shared)), "OpenExistingHeapFromFileMapping");
        else
            check(importer->OpenExistingHeapFromAddress(first, IID_PPV_ARGS(&shared)), "OpenExistingHeapFromAddress");
        printf("SECTION_IMPORT_OK method=%s\n", argv[1]);
        fflush(stdout);
        D3D12_RESOURCE_DESC desc{};
        desc.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
        desc.Width = bytes;
        desc.Height = desc.DepthOrArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
        desc.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
        desc.Flags = D3D12_RESOURCE_FLAG_ALLOW_CROSS_ADAPTER | D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS;
        ComPtr<ID3D12Resource> dest;
        check(device->CreatePlacedResource(shared.Get(), 0, &desc, D3D12_RESOURCE_STATE_COMMON,
              nullptr, IID_PPV_ARGS(&dest)), "CreatePlacedResource");
        auto source = buffer(device.Get(), bytes, heap(D3D12_HEAP_TYPE_UPLOAD), D3D12_RESOURCE_STATE_GENERIC_READ);
        void *mapped = nullptr;
        D3D12_RANGE no_reads{0, 0};
        check(source->Map(0, &no_reads, &mapped), "Map upload");
        memset(mapped, 0x3c, bytes);
        source->Unmap(0, nullptr);
        Queue copy(device.Get(), D3D12_COMMAND_LIST_TYPE_COPY);
        copy.begin();
        copy.list->CopyBufferRegion(dest.Get(), start, source.Get(), 0, length);
        copy.execute();
        // Use a separate copy and fence so CPU alias reads can be checked
        // independently of the later readback from the D3D12 resource.
        size_t first_bad = 0, second_bad = 0, guard_bad = 0;
        for (size_t i = 0; i < bytes; ++i) {
            const bool written = i >= start && i < start + length;
            const unsigned char expected = written ? 0x3c : 0xa5;
            if (written) {
                first_bad += first[i] != expected;
                second_bad += second[i] != expected;
            } else {
                guard_bad += first[i] != expected || second[i] != expected;
            }
        }
        auto readback = buffer(device.Get(), length, heap(D3D12_HEAP_TYPE_READBACK), D3D12_RESOURCE_STATE_COPY_DEST);
        copy.begin();
        copy.list->CopyBufferRegion(readback.Get(), 0, dest.Get(), start, length);
        copy.execute();
        D3D12_RANGE read_range{0, length};
        void *read_data = nullptr;
        check(readback->Map(0, &read_range, &read_data), "Map independent readback");
        auto *gpu_bytes = static_cast<const unsigned char *>(read_data);
        size_t gpu_bad = std::count_if(gpu_bytes, gpu_bytes + length, [](unsigned char b) { return b != 0x3c; });
        printf("PARTIAL_ALIAS method=%s gpu_bad=%zu first_bad=%zu second_bad=%zu guard_bad=%zu guard_bytes=%zu "
               "gpu_first=%02x alias1_first=%02x alias2_first=%02x\n",
               argv[1], gpu_bad, first_bad, second_bad, guard_bad, bytes - length,
               (unsigned)gpu_bytes[0], (unsigned)first[start], (unsigned)second[start]);
        readback->Unmap(0, &no_reads);
        if (gpu_bad || first_bad || second_bad || guard_bad) return 2;
        puts("PARTIAL_ALIAS_PASS");
        fflush(stdout);

        constexpr size_t total = 4 * 1024 * 1024;
        for (unsigned count : {1u, 64u, 1024u, 4096u}) {
            std::vector<double> recording, waiting, full;
            const size_t region = total / count;
            memset(first, 0xa5, bytes);
            for (int sample = -3; sample < 12; ++sample) {
                auto begin = Clock::now();
                copy.begin();
                for (unsigned i = 0; i < count; ++i)
                    copy.list->CopyBufferRegion(dest.Get(), i * region * 2, source.Get(), i * region, region);
                double record = us(begin);
                double fence = copy.execute();
                if (sample >= 0) {
                    recording.push_back(record);
                    waiting.push_back(fence);
                    full.push_back(us(begin));
                }
            }
            for (size_t i = 0; i < bytes; ++i) {
                unsigned char expected = (i / region) % 2 == 0 ? 0x3c : 0xa5;
                if (first[i] != expected || second[i] != expected)
                    throw std::runtime_error("sparse bytes or guards differ");
            }
            report("alias", total, count, "record", recording);
            report("alias", total, count, "fence_wait", waiting);
            report("alias", total, count, "end_to_end", full);
        }
        dest.Reset();
        shared.Reset();
        UnmapViewOfFile(second);
        UnmapViewOfFile(first);
        CloseHandle(section);
        return 0;
    } catch (const std::exception &e) {
        fprintf(stderr, "ALIAS_PROBE_FAILED: %s\n", e.what());
        return 1;
    }
}

