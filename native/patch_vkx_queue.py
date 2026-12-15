import pathlib

root = pathlib.Path("/opt/vulkan-wsi-layer")


def patch_present_queue():
    # Reserve a queue beyond the application's requested range for acquire signals.
    replace_exact("layer/private_data.hpp", "   const VkDevice device;",
                  "   const VkDevice device;\n   uint32_t acquire_queue_index = 0;")
    anchor = "   auto *cleared_polygon_mode = clear_unsupported_polygon_mode(inst_data, physicalDevice, modified_info.pNext);"
    replace_exact("layer/layer.cpp", anchor, r"""
   uint32_t acquire_index = 0;
   util::vector<VkDeviceQueueCreateInfo> acquire_infos{ allocator };
   util::vector<float> acquire_priorities{ allocator };
   const char *dedicated = std::getenv("WSI_VKX_PRESENT_QUEUE");
   if (dedicated && std::strcmp(dedicated, "1") == 0)
   {
      const auto families = inst_data.get_queue_family_properties(physicalDevice);
      if (families.empty() || !acquire_infos.try_resize(modified_info.queueCreateInfoCount))
         return VK_ERROR_OUT_OF_HOST_MEMORY;
      for (uint32_t i = 0; i < modified_info.queueCreateInfoCount; ++i)
      {
         auto &q = acquire_infos[i];
         q = modified_info.pQueueCreateInfos[i];
         if (q.queueFamilyIndex != 0 || q.flags != 0) continue;
         const uint32_t capacity = families[0].queueFamilyProperties.queueCount;
         if (q.queueCount >= capacity) break;
         acquire_index = q.queueCount;
         if (!acquire_priorities.try_resize(q.queueCount + 1)) return VK_ERROR_OUT_OF_HOST_MEMORY;
         for (uint32_t j = 0; j < q.queueCount; ++j) acquire_priorities[j] = q.pQueuePriorities[j];
         acquire_priorities[q.queueCount++] = 1.0f;
         q.pQueuePriorities = acquire_priorities.data();
         std::fprintf(stderr, "WSI_VKX dedicated acquire index=%u capacity=%u\n", acquire_index, capacity);
      }
      if (!acquire_index)
      {
         WSI_LOG_ERROR("WSI_VKX no spare family 0 queue");
         return VK_ERROR_INITIALIZATION_FAILED;
      }
      modified_info.pQueueCreateInfos = acquire_infos.data();
   }
""" + anchor)
    anchor = "   auto &device_data = layer::device_private_data::get(*pDevice);"
    replace_exact("layer/layer.cpp", anchor, anchor + "\n   device_data.acquire_queue_index = acquire_index;")
    replace_exact("wsi/swapchain_base.cpp",
                  "GetDeviceQueue(m_device, 0u, 0u, &m_queue);",
                  "GetDeviceQueue(m_device, 0u, m_device_data.acquire_queue_index, &m_queue);")


def replace_exact(rel_path: str, old: str, new: str):
    p = root / rel_path
    text = p.read_text(encoding="utf-8")
    assert old in text, f"Target not found in {rel_path}:\n{old}"
    assert text.count(old) == 1, f"Multiple matches in {rel_path}:\n{old}"
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"Patched {rel_path}")


patch_present_queue()
