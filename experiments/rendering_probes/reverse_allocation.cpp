#include <vulkan/vulkan.h>
#include <sys/mman.h>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>

using Clock = std::chrono::steady_clock;
constexpr VkDeviceSize bytes = 8 * 1024 * 1024;
constexpr uint32_t sentinel = 0xa5a5a5a5, pattern = 0x3c29f17b;
static void ck(VkResult result, const char *operation) {
    if (result != VK_SUCCESS) {
        std::fprintf(stderr, "VK_ERROR operation=%s result=%d\n", operation, result);
        throw std::runtime_error(operation);
    }
}
static double us(Clock::time_point from, Clock::time_point to) {
    return std::chrono::duration<double, std::micro>(to - from).count();
}

int main() try {
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ic{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ic.pApplicationInfo = &app;
    VkInstance instance;
    ck(vkCreateInstance(&ic, nullptr, &instance), "vkCreateInstance");
    uint32_t count = 0;
    ck(vkEnumeratePhysicalDevices(instance, &count, nullptr), "enumerate devices");
    std::vector<VkPhysicalDevice> devices(count);
    ck(vkEnumeratePhysicalDevices(instance, &count, devices.data()), "list devices");
    if (count != 1) throw std::runtime_error("Expected one device from NVIDIA ICD");
    auto physical = devices.front();
    VkPhysicalDeviceProperties properties;
    vkGetPhysicalDeviceProperties(physical, &properties);
    std::printf("DEVICE name=%s api=%u.%u.%u timestamp_period_ns=%.3f atom_size=%llu\n",
        properties.deviceName, VK_API_VERSION_MAJOR(properties.apiVersion), VK_API_VERSION_MINOR(properties.apiVersion),
        VK_API_VERSION_PATCH(properties.apiVersion), properties.limits.timestampPeriod,
        (unsigned long long)properties.limits.nonCoherentAtomSize);

    ck(vkEnumerateDeviceExtensionProperties(physical, nullptr, &count, nullptr), "enumerate extensions");
    std::vector<VkExtensionProperties> extensions(count);
    ck(vkEnumerateDeviceExtensionProperties(physical, nullptr, &count, extensions.data()), "list extensions");
    auto has = [&](const char *name) {
        return std::any_of(extensions.begin(), extensions.end(), [&](auto const &e) { return !strcmp(name, e.extensionName); });
    };
    VkPhysicalDeviceMapMemoryPlacedFeaturesEXT placed{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MAP_MEMORY_PLACED_FEATURES_EXT};
    VkPhysicalDeviceMapMemoryPlacedPropertiesEXT placement{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MAP_MEMORY_PLACED_PROPERTIES_EXT};
    const bool extension = has(VK_EXT_MAP_MEMORY_PLACED_EXTENSION_NAME);
    const bool map2 = has(VK_KHR_MAP_MEMORY_2_EXTENSION_NAME);
    if (extension) {
        VkPhysicalDeviceFeatures2 f{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, &placed};
        vkGetPhysicalDeviceFeatures2(physical, &f);
        VkPhysicalDeviceProperties2 p{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2, &placement};
        vkGetPhysicalDeviceProperties2(physical, &p);
    }
    std::printf("PLACED extension=%d map_memory2_khr=%d memoryMapPlaced=%u memoryMapRangePlaced=%u memoryUnmapReserve=%u alignment=%llu\n",
        extension, map2, placed.memoryMapPlaced, placed.memoryMapRangePlaced, placed.memoryUnmapReserve,
        (unsigned long long)placement.minPlacedMemoryMapAlignment);
    const bool can_place = extension && map2 && placed.memoryMapPlaced;
    placed.memoryMapRangePlaced = placed.memoryUnmapReserve = VK_FALSE;
    const char *enabled[] = {VK_KHR_MAP_MEMORY_2_EXTENSION_NAME, VK_EXT_MAP_MEMORY_PLACED_EXTENSION_NAME};

    VkPhysicalDeviceMemoryProperties memory;
    vkGetPhysicalDeviceMemoryProperties(physical, &memory);
    for (uint32_t i = 0; i < memory.memoryHeapCount; ++i)
        std::printf("HEAP index=%u size=%llu flags=%#x\n", i, (unsigned long long)memory.memoryHeaps[i].size, memory.memoryHeaps[i].flags);
    for (uint32_t i = 0; i < memory.memoryTypeCount; ++i) {
        auto t = memory.memoryTypes[i];
        std::printf("TYPE index=%u heap=%u flags=%#x\n", i, t.heapIndex, t.propertyFlags);
    }
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, nullptr);
    std::vector<VkQueueFamilyProperties> families(count);
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, families.data());
    uint32_t family = 0;
    while (family < count && (!(families[family].queueFlags & VK_QUEUE_GRAPHICS_BIT) || !families[family].timestampValidBits)) ++family;
    if (family == count) throw std::runtime_error("No graphics queue with timestamps");
    float priority = 1;
    VkDeviceQueueCreateInfo qc{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qc.queueFamilyIndex = family;
    qc.queueCount = 1;
    qc.pQueuePriorities = &priority;
    VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dc.queueCreateInfoCount = 1;
    dc.pQueueCreateInfos = &qc;
    if (can_place) {
        dc.pNext = &placed;
        dc.enabledExtensionCount = 2;
        dc.ppEnabledExtensionNames = enabled;
    }
    VkDevice device;
    ck(vkCreateDevice(physical, &dc, nullptr, &device), "vkCreateDevice");
    VkQueue queue;
    vkGetDeviceQueue(device, family, 0, &queue);
    struct Buffer { VkBuffer buffer; VkDeviceMemory memory; VkDeviceSize size; VkMemoryPropertyFlags flags; };
    auto make = [&](bool host) {
        Buffer b{};
        VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        ci.size = bytes;
        ci.usage = VK_BUFFER_USAGE_TRANSFER_SRC_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT;
        ck(vkCreateBuffer(device, &ci, nullptr, &b.buffer), "vkCreateBuffer");
        VkMemoryRequirements req;
        vkGetBufferMemoryRequirements(device, b.buffer, &req);
        uint32_t index = memory.memoryTypeCount;
        for (uint32_t i = 0; i < memory.memoryTypeCount; ++i) {
            if (!(req.memoryTypeBits & (1u << i))) continue;
            auto t = memory.memoryTypes[i];
            auto f = t.propertyFlags;
            const auto wanted = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
            bool local = (f & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) || (memory.memoryHeaps[t.heapIndex].flags & VK_MEMORY_HEAP_DEVICE_LOCAL_BIT);
            if (host ? ((f & wanted) != wanted || local) : (!(f & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) || (f & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT))) continue;
            if (index == memory.memoryTypeCount || (host && (f & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT))) index = i;
            if (!host || (f & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)) break;
        }
        if (index == memory.memoryTypeCount) throw std::runtime_error(host ? "No compatible cached, visible, non-local memory" : "No compatible VRAM-only memory");
        b.size = req.size;
        b.flags = memory.memoryTypes[index].propertyFlags;
        VkMemoryAllocateInfo alloc{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, nullptr, req.size, index};
        ck(vkAllocateMemory(device, &alloc, nullptr, &b.memory), "vkAllocateMemory");
        ck(vkBindBufferMemory(device, b.buffer, b.memory, 0), "vkBindBufferMemory");
        std::printf("ALLOCATION role=%s size=%llu type=%u flags=%#x type_mask=%#x\n",
            host ? "host" : "vram", (unsigned long long)b.size, index, b.flags, req.memoryTypeBits);
        return b;
    };
    auto host = make(true), local = make(false), scratch = make(false);
    VkCommandPoolCreateInfo pc{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    pc.queueFamilyIndex = family;
    pc.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    VkCommandPool pool;
    ck(vkCreateCommandPool(device, &pc, nullptr, &pool), "create command pool");
    VkCommandBufferAllocateInfo ca{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, nullptr, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cmd;
    ck(vkAllocateCommandBuffers(device, &ca, &cmd), "allocate command buffer");
    VkFenceCreateInfo fc{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VkFence fence;
    ck(vkCreateFence(device, &fc, nullptr, &fence), "create fence");
    VkQueryPoolCreateInfo qcinfo{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};
    qcinfo.queryType = VK_QUERY_TYPE_TIMESTAMP;
    qcinfo.queryCount = 3;
    VkQueryPool queries;
    ck(vkCreateQueryPool(device, &qcinfo, nullptr, &queries), "create timestamp pool");
    auto barrier = [&](VkPipelineStageFlags src, VkAccessFlags sa, VkPipelineStageFlags dst, VkAccessFlags da) {
        VkMemoryBarrier b{VK_STRUCTURE_TYPE_MEMORY_BARRIER, nullptr, sa, da};
        vkCmdPipelineBarrier(cmd, src, dst, 0, 1, &b, 0, nullptr, 0, nullptr);
    };
    auto copy = [&](Buffer a, Buffer b, VkDeviceSize offset, VkDeviceSize size) {
        VkBufferCopy region{offset, offset, size};
        vkCmdCopyBuffer(cmd, a.buffer, b.buffer, 1, &region);
    };
    auto sync_cache = [&](bool flush) {
        if (host.flags & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT) return;
        VkMappedMemoryRange r{VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE, nullptr, host.memory, 0, VK_WHOLE_SIZE};
        ck(flush ? vkFlushMappedMemoryRanges(device, 1, &r) : vkInvalidateMappedMemoryRanges(device, 1, &r),
           flush ? "flush" : "invalidate");
    };
    struct Times { double record, submit, wait, transfer, stage; };
    auto run = [&](auto first, auto second) {
        auto begin = Clock::now();
        ck(vkResetFences(device, 1, &fence), "reset fence");
        ck(vkResetCommandBuffer(cmd, 0), "reset commands");
        VkCommandBufferBeginInfo cb{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        cb.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
        ck(vkBeginCommandBuffer(cmd, &cb), "begin commands");
        vkCmdResetQueryPool(cmd, queries, 0, 3);
        barrier(VK_PIPELINE_STAGE_HOST_BIT | VK_PIPELINE_STAGE_TRANSFER_BIT, VK_ACCESS_HOST_WRITE_BIT | VK_ACCESS_TRANSFER_WRITE_BIT,
                VK_PIPELINE_STAGE_TRANSFER_BIT, VK_ACCESS_TRANSFER_READ_BIT | VK_ACCESS_TRANSFER_WRITE_BIT);
        vkCmdWriteTimestamp(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, queries, 0);
        first();
        vkCmdWriteTimestamp(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, queries, 1);
        barrier(VK_PIPELINE_STAGE_TRANSFER_BIT, VK_ACCESS_TRANSFER_WRITE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_ACCESS_TRANSFER_READ_BIT | VK_ACCESS_TRANSFER_WRITE_BIT);
        second();
        vkCmdWriteTimestamp(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, queries, 2);
        barrier(VK_PIPELINE_STAGE_TRANSFER_BIT, VK_ACCESS_TRANSFER_WRITE_BIT, VK_PIPELINE_STAGE_HOST_BIT, VK_ACCESS_HOST_READ_BIT);
        ck(vkEndCommandBuffer(cmd), "end commands");
        VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        si.commandBufferCount = 1;
        si.pCommandBuffers = &cmd;
        auto recorded = Clock::now();
        ck(vkQueueSubmit(queue, 1, &si, fence), "queue submit");
        auto sent = Clock::now();
        ck(vkWaitForFences(device, 1, &fence, VK_TRUE, 5000000000ULL), "wait fence");
        auto done = Clock::now();
        uint64_t ts[3]{};
        ck(vkGetQueryPoolResults(device, queries, 0, 3, sizeof(ts), ts, 8, VK_QUERY_RESULT_64_BIT), "read timestamps");
        auto bits = families[family].timestampValidBits;
        uint64_t mask = bits == 64 ? UINT64_MAX : ((1ULL << bits) - 1);
        auto interval = [&](int a, int b) { return ((ts[b] - ts[a]) & mask) * properties.limits.timestampPeriod / 1000.0; };
        return Times{us(begin, recorded), us(recorded, sent), us(sent, done), interval(0, 1), interval(1, 2)};
    };
    constexpr VkDeviceSize offset = 65536, length = 4096;
    auto verify = [&](void *pointer, const char *mapping) {
        auto p = static_cast<uint32_t *>(pointer);
        std::fill(p, p + bytes / 4, sentinel);
        std::fill(p + offset / 4, p + (offset + length) / 4, pattern);
        sync_cache(true);
        run([&]{ copy(host, local, offset, length); }, []{});
        std::fill(p + offset / 4, p + (offset + length) / 4, 0);
        sync_cache(true);
        run([&]{ copy(local, host, offset, length); }, []{});
        sync_cache(false);
        unsigned bad = 0, guards = 0;
        for (size_t i = 0; i < bytes / 4; ++i) {
            bool touched = i >= offset / 4 && i < (offset + length) / 4;
            if (touched) bad += p[i] != pattern;
            else guards += p[i] != sentinel;
        }
        std::printf("VERIFY mapping=%s cpu_gpu_cpu_bad_words=%u guard_bad_words=%u guard_bytes=%llu\n",
            mapping, bad, guards, (unsigned long long)(bytes - length));
        if (bad || guards) throw std::runtime_error("Round-trip correctness failed");
    };
    void *pointer = nullptr;
    ck(vkMapMemory(device, host.memory, 0, VK_WHOLE_SIZE, 0, &pointer), "vkMapMemory");
    verify(pointer, "ordinary");
    for (VkDeviceSize size : {4096ULL, 65536ULL, 1048576ULL, 4194304ULL}) {
        // Same consumer in both arms: copy the input into a VRAM destination.
        // The staged arm first uploads to local memory, then consumes from VRAM.
        std::fill_n(static_cast<uint32_t *>(pointer), size / 4, pattern);
        sync_cache(true);
        for (bool staged : {false, true}) {
            for (int i = -4; i < 24; ++i) {
                auto t = run([&]{ copy(host, staged ? local : scratch, 0, size); },
                    [&]{ if (staged) copy(local, scratch, 0, size); });
                if (i >= 0) std::printf("SAMPLE mode=%s bytes=%llu index=%d record_us=%.3f submit_us=%.3f fence_us=%.3f first_gpu_us=%.3f second_gpu_us=%.3f\n",
                    staged ? "staged" : "direct", (unsigned long long)size, i, t.record, t.submit, t.wait, t.transfer, t.stage);
            }
            // Verify the entire output after timing, with no timing contamination.
            run([&]{ vkCmdFillBuffer(cmd, host.buffer, 0, size, 0); },
                [&]{ copy(scratch, host, 0, size); });
            sync_cache(false);
            auto p = static_cast<uint32_t *>(pointer);
            auto bad = std::count_if(p, p + size / 4, [](uint32_t v){ return v != pattern; });
            std::printf("BENCH_VERIFY mode=%s bytes=%llu bad_words=%lld\n", staged ? "staged" : "direct",
                (unsigned long long)size, (long long)bad);
            if (bad) throw std::runtime_error("Benchmark output mismatch");
        }
    }
    vkUnmapMemory(device, host.memory);
    if (can_place) {
        auto map = reinterpret_cast<PFN_vkMapMemory2KHR>(vkGetDeviceProcAddr(device, "vkMapMemory2KHR"));
        auto alignment = placement.minPlacedMemoryMapAlignment;
        if (!map || !alignment) throw std::runtime_error("Missing placed mapping entry point or alignment");
        size_t span = host.size + alignment;
        void *reserve = mmap(nullptr, span, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (reserve == MAP_FAILED) throw std::runtime_error("Address reservation failed");
        auto base = reinterpret_cast<uintptr_t>(reserve);
        auto aligned = (base + alignment - 1) / alignment * alignment;
        VkMemoryMapPlacedInfoEXT pi{VK_STRUCTURE_TYPE_MEMORY_MAP_PLACED_INFO_EXT, nullptr, reinterpret_cast<void *>(aligned)};
        VkMemoryMapInfoKHR mi{VK_STRUCTURE_TYPE_MEMORY_MAP_INFO_KHR, &pi, VK_MEMORY_MAP_PLACED_BIT_EXT, host.memory, 0, VK_WHOLE_SIZE};
        auto result = map(device, &mi, &pointer);
        std::printf("PLACED_MAP result=%d requested=%p actual=%p\n", result, pi.pPlacedAddress, result == VK_SUCCESS ? pointer : nullptr);
        if (result == VK_SUCCESS) {
            if (pointer != pi.pPlacedAddress) throw std::runtime_error("Incorrect placed address");
            verify(pointer, "placed");
            vkUnmapMemory(device, host.memory);
        }
        munmap(reserve, span);
    } else {
        puts("PLACED_MAP skipped=unsupported_or_map2_unavailable");
    }
    vkDestroyQueryPool(device, queries, nullptr);
    vkDestroyFence(device, fence, nullptr);
    vkDestroyCommandPool(device, pool, nullptr);
    for (auto b : {host, local, scratch}) {
        vkDestroyBuffer(device, b.buffer, nullptr);
        vkFreeMemory(device, b.memory, nullptr);
    }
    vkDestroyDevice(device, nullptr);
    vkDestroyInstance(instance, nullptr);
    puts("REVERSE_ALLOCATION_DONE");
    return 0;
} catch (const std::exception &e) {
    std::fprintf(stderr, "PROBE_FAILED %s\n", e.what());
    return 1;
}
