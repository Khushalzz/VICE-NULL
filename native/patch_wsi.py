import pathlib

root = pathlib.Path("/opt/vulkan-wsi-layer")


def replace_exact(rel_path: str, old: str, new: str):
    p = root / rel_path
    text = p.read_text(encoding="utf-8")
    assert old in text, f"Target not found in {rel_path}:\n{old}"
    assert text.count(old) == 1, f"Multiple matches in {rel_path}:\n{old}"
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"Patched {rel_path}")


# 1. CMakeLists.txt: include external_memory sources when building X11-only
replace_exact(
    "CMakeLists.txt",
    "wsi/x11/present_wait_x11.cpp)",
    "wsi/x11/present_wait_x11.cpp wsi/image_backing_memory_external.cpp wsi/extensions/external_memory_extension.cpp)",
)

# 2. layer/private_data.hpp: add Buffer & CopyImageToBuffer & PipelineBarrier entrypoints
replace_exact(
    "layer/private_data.hpp",
    "   EP(GetBufferMemoryRequirements, \"\", VK_API_VERSION_1_0, true, )                                                          \\",
    "   EP(GetBufferMemoryRequirements, \"\", VK_API_VERSION_1_0, true, )                                                          \\\n"
    "   EP(CreateBuffer, \"\", VK_API_VERSION_1_0, true, )                                                                         \\\n"
    "   EP(DestroyBuffer, \"\", VK_API_VERSION_1_0, true, )                                                                        \\\n"
    "   EP(BindBufferMemory, \"\", VK_API_VERSION_1_0, true, )                                                                     \\\n"
    "   EP(CmdPipelineBarrier, \"\", VK_API_VERSION_1_0, true, )                                                                   \\\n"
    "   EP(CmdCopyImageToBuffer, \"\", VK_API_VERSION_1_0, true, )                                                                 \\",
)

# 3. wsi/image_backing_memory_device.cpp: prefer DEVICE_LOCAL memory type
replace_exact(
    "wsi/image_backing_memory_device.cpp",
    """   /* Find a memory type */
   size_t mem_type_idx = 0;
   for (; mem_type_idx < 8 * sizeof(memory_requirements.memoryTypeBits); ++mem_type_idx)
   {
      if (memory_requirements.memoryTypeBits & (1u << mem_type_idx))
      {
         break;
      }
   }""",
    """   /* Prefer DEVICE_LOCAL memory type, fall back to first compatible bit */
   VkPhysicalDeviceMemoryProperties2 mem_props = {};
   mem_props.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_PROPERTIES_2;
   m_device_data.instance_data.disp.GetPhysicalDeviceMemoryProperties2KHR(m_device_data.physical_device, &mem_props);

   size_t mem_type_idx = 8 * sizeof(memory_requirements.memoryTypeBits);
   size_t fallback_idx = mem_type_idx;
   for (uint32_t i = 0; i < mem_props.memoryProperties.memoryTypeCount; ++i)
   {
      if (memory_requirements.memoryTypeBits & (1u << i))
      {
         if (fallback_idx >= mem_props.memoryProperties.memoryTypeCount)
         {
            fallback_idx = i;
         }
         if ((mem_props.memoryProperties.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) != 0)
         {
            mem_type_idx = i;
            break;
         }
      }
   }
   if (mem_type_idx >= mem_props.memoryProperties.memoryTypeCount)
   {
      mem_type_idx = fallback_idx;
   }""",
)

# 4. wsi/synchronization.hpp & .cpp: support command_buffer_data + submission_pnext in fence_sync::set_payload
replace_exact(
    "wsi/synchronization.hpp",
    """   VkResult set_payload(VkQueue queue, const queue_submit_semaphores &semaphores,
                        const void *submission_pnext = nullptr);""",
    """   VkResult set_payload(VkQueue queue, const queue_submit_semaphores &semaphores,
                        const void *submission_pnext = nullptr,
                        const command_buffer_data *cmd_data = nullptr);""",
)

replace_exact(
    "wsi/synchronization.cpp",
    """VkResult fence_sync::set_payload(VkQueue queue, const queue_submit_semaphores &semaphores, const void *submission_pnext)
{
   VkResult result = dev->disp.ResetFences(dev->device, 1u, &fence);
   if (result != VK_SUCCESS)
   {
      WSI_LOG_ERROR("present fence: ResetFences failed (VkResult %d)", result);
      return result;
   }
   has_payload = false;

   result = sync_queue_submit(*dev, queue, fence, semaphores, submission_pnext);""",
    """VkResult fence_sync::set_payload(VkQueue queue, const queue_submit_semaphores &semaphores, const void *submission_pnext,
                                 const command_buffer_data *cmd_data)
{
   VkResult result = dev->disp.ResetFences(dev->device, 1u, &fence);
   if (result != VK_SUCCESS)
   {
      WSI_LOG_ERROR("present fence: ResetFences failed (VkResult %d)", result);
      return result;
   }
   has_payload = false;

   if (cmd_data != nullptr && cmd_data->m_command_buffer_count > 0)
   {
      result = sync_queue_submit(*dev, queue, fence, semaphores, *cmd_data);
   }
   else
   {
      result = sync_queue_submit(*dev, queue, fence, semaphores, submission_pnext);
   }""",
)

# Use ALL_COMMANDS wait stage when submitting command buffers so rendering finishes before transfer
replace_exact(
    "wsi/synchronization.cpp",
    """   std::fill(pipeline_stage_flags_vector.begin(), pipeline_stage_flags_vector.end(),
             VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT);""",
    """   std::fill(pipeline_stage_flags_vector.begin(), pipeline_stage_flags_vector.end(),
             VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);""",
)

# 5. wsi/swapchain_image.hpp & .cpp: pass optional cmd_data through set_present_payload
replace_exact(
    "wsi/swapchain_image.hpp",
    "   VkResult set_present_payload(VkQueue queue, const queue_submit_semaphores &semaphores, const void *submission_pnext);",
    "   VkResult set_present_payload(VkQueue queue, const queue_submit_semaphores &semaphores, const void *submission_pnext,\n"
    "                                const command_buffer_data *cmd_data = nullptr);",
)

replace_exact(
    "wsi/swapchain_image.cpp",
    """VkResult swapchain_image::set_present_payload(VkQueue queue, const queue_submit_semaphores &semaphores,
                                              const void *submission_pnext)
{
   if (!m_present_fence)
   {
      return sync_queue_submit(*m_device_data, queue, VK_NULL_HANDLE, semaphores, submission_pnext);
   }
   return m_present_fence->set_payload(queue, semaphores, submission_pnext);
}""",
    """VkResult swapchain_image::set_present_payload(VkQueue queue, const queue_submit_semaphores &semaphores,
                                              const void *submission_pnext,
                                              const command_buffer_data *cmd_data)
{
   if (!m_present_fence)
   {
      if (cmd_data != nullptr && cmd_data->m_command_buffer_count > 0)
      {
         return sync_queue_submit(*m_device_data, queue, VK_NULL_HANDLE, semaphores, *cmd_data);
      }
      return sync_queue_submit(*m_device_data, queue, VK_NULL_HANDLE, semaphores, submission_pnext);
   }
   return m_present_fence->set_payload(queue, semaphores, submission_pnext, cmd_data);
}""",
)

# 6. wsi/swapchain_base.hpp & .cpp: virtual hook for copy command buffer + WSI_NO_SYNC_FD fallback
replace_exact(
    "wsi/swapchain_base.hpp",
    "   virtual swapchain_image_factory &get_image_factory() = 0;",
    "   virtual swapchain_image_factory &get_image_factory() = 0;\n"
    "   virtual const command_buffer_data *get_present_copy_commands(uint32_t image_index) { UNUSED(image_index); return nullptr; }",
)

replace_exact(
    "wsi/swapchain_base.cpp",
    "   return device_data.disp.get_fn<PFN_vkImportFenceFdKHR>(\"vkImportFenceFdKHR\").has_value() &&",
    "   if (std::getenv(\"WSI_NO_SYNC_FD\") != nullptr) { return false; }\n"
    "   return device_data.disp.get_fn<PFN_vkImportFenceFdKHR>(\"vkImportFenceFdKHR\").has_value() &&",
)

replace_exact(
    "wsi/swapchain_base.cpp",
    """      VkResult payload_result = m_swapchain_images[submit_info.pending_present.image_index].set_present_payload(
         queue, semaphores, submission_pnext);""",
    """      const command_buffer_data *copy_cmds =
         get_present_copy_commands(submit_info.pending_present.image_index);
      VkResult payload_result = m_swapchain_images[submit_info.pending_present.image_index].set_present_payload(
         queue, semaphores, submission_pnext, copy_cmds);""",
)

# 7. wsi/x11/swapchain.hpp: add staging buffer & copy command resources to x11_image_data,
#    keep OPTIMAL tiling + TRANSFER_SRC_BIT, and override get_present_copy_commands
replace_exact(
    "wsi/x11/swapchain.hpp",
    """   VkDevice device = VK_NULL_HANDLE;
   layer::device_private_data *device_data = nullptr;
};

/**
 * @brief Image create-info extension that forces LINEAR tiling.
 *
 * The X11 SHM backend allocates host-visible memory and reads the rendered image on the CPU, so the
 * swapchain images must be linearly tiled.
 */
class linear_tiling_extension : public image_create_info_extension
{
public:
   VkResult extend_image_create_info(VkImageCreateInfo *image_create_info) override
   {
      image_create_info->tiling = VK_IMAGE_TILING_LINEAR;
      return VK_SUCCESS;
   }
};""",
    """   VkDevice device = VK_NULL_HANDLE;
   layer::device_private_data *device_data = nullptr;

   VkImage vk_image = VK_NULL_HANDLE;
   VkBuffer staging_buffer = VK_NULL_HANDLE;
   VkDeviceMemory staging_memory = VK_NULL_HANDLE;
   void *staging_mapped = nullptr;
   VkCommandPool copy_cmd_pool = VK_NULL_HANDLE;
   VkCommandBuffer copy_cmd = VK_NULL_HANDLE;
   command_buffer_data copy_cmd_data{ nullptr, 0 };
};

/**
 * @brief Image create-info extension for SHM staging copy.
 *
 * Keeps OPTIMAL tiling on the GPU swapchain image (required for NVIDIA rendering) and adds
 * TRANSFER_SRC_BIT so we can copy to a host-visible staging buffer.
 */
class linear_tiling_extension : public image_create_info_extension
{
public:
   VkResult extend_image_create_info(VkImageCreateInfo *image_create_info) override
   {
      image_create_info->usage |= VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
      return VK_SUCCESS;
   }
};""",
)

replace_exact(
    "wsi/x11/swapchain.hpp",
    "   swapchain_image_factory &get_image_factory() override;",
    "   swapchain_image_factory &get_image_factory() override;\n"
    "   const command_buffer_data *get_present_copy_commands(uint32_t image_index) override;",
)

# 8. wsi/x11/swapchain.cpp: release staging resources, allocate OPTIMAL image + staging buffer + pre-recorded copy cmd
replace_exact(
    "wsi/x11/swapchain.cpp",
    """   if (shm_addr_alt != nullptr && shm_addr_alt != (void *)-1)
   {
      if (shmdt(shm_addr_alt) != 0)
      {
         WSI_LOG_ERROR("Failed to detach alternate shared memory: errno=%d", errno);
      }
      shm_addr_alt = nullptr;
   }
}""",
    """   if (shm_addr_alt != nullptr && shm_addr_alt != (void *)-1)
   {
      if (shmdt(shm_addr_alt) != 0)
      {
         WSI_LOG_ERROR("Failed to detach alternate shared memory: errno=%d", errno);
      }
      shm_addr_alt = nullptr;
   }

   if (device_data != nullptr && device != VK_NULL_HANDLE)
   {
      if (copy_cmd_pool != VK_NULL_HANDLE)
      {
         device_data->disp.DestroyCommandPool(device, copy_cmd_pool, device_data->get_allocator().get_original_callbacks());
         copy_cmd_pool = VK_NULL_HANDLE;
         copy_cmd = VK_NULL_HANDLE;
      }
      if (staging_mapped != nullptr && staging_memory != VK_NULL_HANDLE)
      {
         device_data->disp.UnmapMemory(device, staging_memory);
         staging_mapped = nullptr;
      }
      if (staging_buffer != VK_NULL_HANDLE)
      {
         device_data->disp.DestroyBuffer(device, staging_buffer, device_data->get_allocator().get_original_callbacks());
         staging_buffer = VK_NULL_HANDLE;
      }
      if (staging_memory != VK_NULL_HANDLE)
      {
         device_data->disp.FreeMemory(device, staging_memory, device_data->get_allocator().get_original_callbacks());
         staging_memory = VK_NULL_HANDLE;
      }
   }
}""",
)

replace_exact(
    "wsi/x11/swapchain.cpp",
    """   else
   {
      /* SHM: allocate host-visible memory, bind it to the (linear) image, set up the SHM segments. */
      const VkMemoryPropertyFlags optimal = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT |
                                            VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
      const VkMemoryPropertyFlags required = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
      TRY_LOG_CALL(image_data->external_mem.configure_for_host_visible(image_create_info, required, optimal));
      TRY_LOG_CALL(image_data->external_mem.allocate_and_bind_image(image.get_image(), image_create_info));
      TRY_LOG(m_presenter->create_image_resources(image, image_data, width, height, depth),
              "Failed to create SHM image resources");
   }""",
    """   else
   {
      /* SHM: bind GPU-local memory to the OPTIMAL swapchain image, then create a host-visible staging
       * buffer and pre-record a vkCmdCopyImageToBuffer command buffer for presentation. */
      auto &backing = swapchain_image_factory::get_backing_memory_from_image<image_backing_memory_device>(image);
      TRY_LOG_CALL(backing.allocate_and_bind(image.get_image()));
      image_data->vk_image = image.get_image();

      const VkDeviceSize buf_size = static_cast<VkDeviceSize>(width) * static_cast<VkDeviceSize>(height) * 4u;
      VkBufferCreateInfo buf_info = {};
      buf_info.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
      buf_info.size = buf_size;
      buf_info.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
      buf_info.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
      TRY_LOG_CALL(m_device_data.disp.CreateBuffer(m_device, &buf_info, m_allocator.get_original_callbacks(),
                                                   &image_data->staging_buffer));

      VkMemoryRequirements buf_reqs = {};
      m_device_data.disp.GetBufferMemoryRequirements(m_device, image_data->staging_buffer, &buf_reqs);

      VkPhysicalDeviceMemoryProperties2 mem_props = {};
      mem_props.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_PROPERTIES_2;
      m_device_data.instance_data.disp.GetPhysicalDeviceMemoryProperties2KHR(m_device_data.physical_device, &mem_props);

      const VkMemoryPropertyFlags optimal_flags =
         VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT | VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
      const VkMemoryPropertyFlags required_flags =
         VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
      uint32_t mem_idx = UINT32_MAX;
      for (VkMemoryPropertyFlags want : { optimal_flags, required_flags })
      {
         for (uint32_t i = 0; i < mem_props.memoryProperties.memoryTypeCount; ++i)
         {
            if ((buf_reqs.memoryTypeBits & (1u << i)) &&
                (mem_props.memoryProperties.memoryTypes[i].propertyFlags & want) == want)
            {
               mem_idx = i;
               break;
            }
         }
         if (mem_idx != UINT32_MAX)
         {
            break;
         }
      }
      if (mem_idx == UINT32_MAX)
      {
         WSI_LOG_ERROR("No host-visible memory type for SHM staging buffer");
         return VK_ERROR_OUT_OF_HOST_MEMORY;
      }

      VkMemoryAllocateInfo alloc_info = {};
      alloc_info.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
      alloc_info.allocationSize = buf_reqs.size;
      alloc_info.memoryTypeIndex = mem_idx;
      TRY_LOG_CALL(m_device_data.disp.AllocateMemory(m_device, &alloc_info, m_allocator.get_original_callbacks(),
                                                     &image_data->staging_memory));
      TRY_LOG_CALL(m_device_data.disp.BindBufferMemory(m_device, image_data->staging_buffer, image_data->staging_memory, 0));
      TRY_LOG_CALL(m_device_data.disp.MapMemory(m_device, image_data->staging_memory, 0, VK_WHOLE_SIZE, 0,
                                                &image_data->staging_mapped));

      VkCommandPoolCreateInfo pool_info = {};
      pool_info.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
      pool_info.queueFamilyIndex = 0;
      TRY_LOG_CALL(m_device_data.disp.CreateCommandPool(m_device, &pool_info, m_allocator.get_original_callbacks(),
                                                        &image_data->copy_cmd_pool));

      VkCommandBufferAllocateInfo cmd_alloc = {};
      cmd_alloc.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
      cmd_alloc.commandPool = image_data->copy_cmd_pool;
      cmd_alloc.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
      cmd_alloc.commandBufferCount = 1;
      TRY_LOG_CALL(m_device_data.disp.AllocateCommandBuffers(m_device, &cmd_alloc, &image_data->copy_cmd));
      TRY_LOG_CALL(m_device_data.SetDeviceLoaderData(m_device, image_data->copy_cmd));

      VkCommandBufferBeginInfo begin_info = {};
      begin_info.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
      TRY_LOG_CALL(m_device_data.disp.BeginCommandBuffer(image_data->copy_cmd, &begin_info));

      VkImageMemoryBarrier to_src = {};
      to_src.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER;
      to_src.srcAccessMask = VK_ACCESS_MEMORY_READ_BIT | VK_ACCESS_MEMORY_WRITE_BIT;
      to_src.dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT;
      to_src.oldLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;
      to_src.newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
      to_src.srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
      to_src.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
      to_src.image = image.get_image();
      to_src.subresourceRange = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
      m_device_data.disp.CmdPipelineBarrier(image_data->copy_cmd, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                                            VK_PIPELINE_STAGE_TRANSFER_BIT, 0, 0, nullptr, 0, nullptr, 1, &to_src);

      VkBufferImageCopy copy_region = {};
      copy_region.bufferOffset = 0;
      copy_region.bufferRowLength = 0;
      copy_region.bufferImageHeight = 0;
      copy_region.imageSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };
      copy_region.imageOffset = { 0, 0, 0 };
      copy_region.imageExtent = { width, height, 1 };
      m_device_data.disp.CmdCopyImageToBuffer(image_data->copy_cmd, image.get_image(),
                                              VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, image_data->staging_buffer, 1,
                                              &copy_region);

      VkImageMemoryBarrier to_present = to_src;
      to_present.srcAccessMask = VK_ACCESS_TRANSFER_READ_BIT;
      to_present.dstAccessMask = VK_ACCESS_MEMORY_READ_BIT | VK_ACCESS_MEMORY_WRITE_BIT;
      to_present.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
      to_present.newLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;
      m_device_data.disp.CmdPipelineBarrier(image_data->copy_cmd, VK_PIPELINE_STAGE_TRANSFER_BIT,
                                            VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0, 0, nullptr, 0, nullptr, 1, &to_present);

      TRY_LOG_CALL(m_device_data.disp.EndCommandBuffer(image_data->copy_cmd));
      image_data->copy_cmd_data = command_buffer_data(&image_data->copy_cmd, 1);

      TRY_LOG(m_presenter->create_image_resources(image, image_data, width, height, depth),
              "Failed to create SHM image resources");
   }""",
)

replace_exact(
    "wsi/x11/swapchain.cpp",
    """swapchain_image_factory &swapchain::get_image_factory()
{
   return m_image_factory;
}""",
    """swapchain_image_factory &swapchain::get_image_factory()
{
   return m_image_factory;
}

const command_buffer_data *swapchain::get_present_copy_commands(uint32_t image_index)
{
   if (m_use_dri3 || image_index >= m_swapchain_images.size())
   {
      return nullptr;
   }
   auto *image_data = m_swapchain_images[image_index].get_data<x11_image_data>();
   if (image_data != nullptr && image_data->copy_cmd != VK_NULL_HANDLE)
   {
      return &image_data->copy_cmd_data;
   }
   return nullptr;
}""",
)

# 9. wsi/x11/shm_presenter.cpp: read from staging_mapped + Phase 2/3 instrumentation, dump, bypass, raw pipe
replace_exact(
    "wsi/x11/shm_presenter.cpp",
    """#include <unistd.h>
#include <cstring>""",
    """#include <unistd.h>
#include <fcntl.h>
#include <atomic>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>""",
)

replace_exact(
    "wsi/x11/shm_presenter.cpp",
    """   if (active_addr && image_data->shm_size > 0)
   {
      if (image_data->external_mem.is_host_visible())
      {
         void *mapped_memory = nullptr;
         if (image_data->external_mem.map_host_memory(&mapped_memory) == VK_SUCCESS && mapped_memory != nullptr)
         {
            const auto &vulkan_layout = image_data->external_mem.get_host_layout();
            size_t source_stride = vulkan_layout.rowPitch;
            size_t dest_stride = image_data->stride;
            size_t source_offset = vulkan_layout.offset;

            size_t bytes_per_pixel = dest_stride / image_data->width;
            size_t gpu_pixels_per_row = image_data->width;
            size_t display_pixels_per_row = image_data->width;

            char *src_base = (char *)mapped_memory + source_offset;

            if (gpu_pixels_per_row != display_pixels_per_row)
            {
               precompute_scaling_lut(static_cast<uint32_t>(gpu_pixels_per_row),
                                      static_cast<uint32_t>(display_pixels_per_row));
            }
            else
            {
               m_scaling_lut.clear();
            }

            char *dst_base = (char *)active_addr;

            if (bytes_per_pixel == 4)
            {
               uint32_t *src_pixels = (uint32_t *)src_base;
               uint32_t *dst_pixels = (uint32_t *)dst_base;
               uint32_t src_stride_pixels = static_cast<uint32_t>(source_stride / bytes_per_pixel);

               copy_pixels_optimized(src_pixels, dst_pixels, src_stride_pixels,
                                     static_cast<uint32_t>(display_pixels_per_row), image_data->height);
            }
            else
            {
               for (uint32_t row = 0; row < image_data->height; row++)
               {
                  char *src_row = src_base + (row * source_stride);
                  char *dst_row = dst_base + (row * dest_stride);
                  size_t copy_size = std::min(source_stride, dest_stride);
                  std::memcpy(dst_row, src_row, copy_size);
               }
            }
         }
         else
         {
            return VK_ERROR_UNKNOWN;
         }
      }
      else
      {
         WSI_LOG_ERROR("GPU memory not available for SHM presentation");
         return VK_ERROR_DEVICE_LOST;
      }
   }
   else
   {
      return VK_ERROR_UNKNOWN;
   }

   /* Checked, with the reply discarded: if the application has already destroyed the window, the error is
    * dropped instead of reaching its event queue, where Xlib's default error handler would exit. */
   xcb_discard_reply(
      m_connection,
      xcb_shm_put_image_checked(m_connection, m_window, m_gc, static_cast<uint16_t>(image_data->width),
                                static_cast<uint16_t>(image_data->height), 0, 0,
                                static_cast<uint16_t>(image_data->width), static_cast<uint16_t>(image_data->height), 0,
                                0, static_cast<uint8_t>(image_data->depth), XCB_IMAGE_FORMAT_Z_PIXMAP, 0, active_seg, 0)
         .sequence);""",
    """   static std::atomic<uint64_t> s_frame_idx{ 0 };
   const uint64_t fidx = s_frame_idx.fetch_add(1);
   const bool bypass_x11 = (std::getenv("WSI_BYPASS_X11") != nullptr);

   if ((bypass_x11 || (active_addr && image_data->shm_size > 0)))
   {
      if (image_data->staging_mapped != nullptr || image_data->external_mem.is_host_visible())
      {
         void *mapped_memory = image_data->staging_mapped;
         size_t source_stride = static_cast<size_t>(image_data->width) * 4u;
         size_t source_offset = 0;
         if (mapped_memory == nullptr &&
             image_data->external_mem.map_host_memory(&mapped_memory) == VK_SUCCESS && mapped_memory != nullptr)
         {
            const auto &vulkan_layout = image_data->external_mem.get_host_layout();
            source_stride = vulkan_layout.rowPitch;
            source_offset = vulkan_layout.offset;
         }
         if (mapped_memory != nullptr)
         {
            size_t dest_stride = image_data->stride;
            size_t bytes_per_pixel = dest_stride / image_data->width;
            size_t gpu_pixels_per_row = image_data->width;
            size_t display_pixels_per_row = image_data->width;

            char *src_base = (char *)mapped_memory + source_offset;

            if (const char *dump_dir = std::getenv("WSI_DUMP_DIR"))
            {
               const uint8_t *p0 = reinterpret_cast<const uint8_t *>(src_base);
               const uint32_t cx = image_data->width / 2u;
               const uint32_t cy = image_data->height / 2u;
               const uint8_t *pc = reinterpret_cast<const uint8_t *>(
                  src_base + static_cast<size_t>(cy) * source_stride + static_cast<size_t>(cx) * 4u);
               if (fidx < 10 || (fidx % 100) == 0)
               {
                  std::fprintf(stderr,
                               "WSI_STAGE frame=%llu size=%ux%u depth=%d stride=%zu "
                               "corner_rgba=(%u,%u,%u,%u) center_rgba=(%u,%u,%u,%u)\\n",
                               static_cast<unsigned long long>(fidx), image_data->width, image_data->height,
                               image_data->depth, source_stride, p0[2], p0[1], p0[0], p0[3], pc[2], pc[1], pc[0],
                               pc[3]);
                  std::fflush(stderr);
               }
               if (fidx < 6 || fidx == 150 || fidx == 300)
               {
                  char ppm_path[512];
                  std::snprintf(ppm_path, sizeof(ppm_path), "%s/stage_%llu.ppm", dump_dir,
                                static_cast<unsigned long long>(fidx));
                  if (FILE *fp = std::fopen(ppm_path, "wb"))
                  {
                     std::fprintf(fp, "P6\\n%u %u\\n255\\n", image_data->width, image_data->height);
                     std::vector<uint8_t> row_rgb(static_cast<size_t>(image_data->width) * 3u);
                     for (uint32_t r = 0; r < image_data->height; ++r)
                     {
                        const uint8_t *sr = reinterpret_cast<const uint8_t *>(src_base + r * source_stride);
                        for (uint32_t x = 0; x < image_data->width; ++x)
                        {
                           row_rgb[x * 3u + 0u] = sr[x * 4u + 2u];
                           row_rgb[x * 3u + 1u] = sr[x * 4u + 1u];
                           row_rgb[x * 3u + 2u] = sr[x * 4u + 0u];
                        }
                        std::fwrite(row_rgb.data(), 1, row_rgb.size(), fp);
                     }
                     std::fclose(fp);
                  }
               }
            }

            if (const char *pipe_path = std::getenv("WSI_RAW_PIPE"))
            {
               static int pipe_fd = -2;
               if (pipe_fd == -2)
               {
                  std::signal(SIGPIPE, SIG_IGN);
                  pipe_fd = open(pipe_path, O_WRONLY | O_CLOEXEC);
               }
               if (pipe_fd >= 0)
               {
                  const size_t row_bytes = static_cast<size_t>(image_data->width) * 4u;
                  bool write_ok = true;
                  for (uint32_t r = 0; r < image_data->height && write_ok; ++r)
                  {
                     const char *sr = src_base + r * source_stride;
                     size_t off = 0;
                     while (off < row_bytes)
                     {
                        ssize_t w = write(pipe_fd, sr + off, row_bytes - off);
                        if (w < 0 && errno == EINTR) continue;
                        if (w <= 0)
                        {
                           // Rawvideo cannot recover alignment after a partial frame.
                           close(pipe_fd);
                           pipe_fd = -1;
                           write_ok = false;
                           break;
                        }
                        off += static_cast<size_t>(w);
                     }
                  }
               }
            }

            if (!bypass_x11)
            {
               if (gpu_pixels_per_row != display_pixels_per_row)
               {
                  precompute_scaling_lut(static_cast<uint32_t>(gpu_pixels_per_row),
                                         static_cast<uint32_t>(display_pixels_per_row));
               }
               else
               {
                  m_scaling_lut.clear();
               }

               char *dst_base = (char *)active_addr;

               if (bytes_per_pixel == 4)
               {
                  uint32_t *src_pixels = (uint32_t *)src_base;
                  uint32_t *dst_pixels = (uint32_t *)dst_base;
                  uint32_t src_stride_pixels = static_cast<uint32_t>(source_stride / bytes_per_pixel);

                  copy_pixels_optimized(src_pixels, dst_pixels, src_stride_pixels,
                                        static_cast<uint32_t>(display_pixels_per_row), image_data->height);
               }
               else
               {
                  for (uint32_t row = 0; row < image_data->height; row++)
                  {
                     char *src_row = src_base + (row * source_stride);
                     char *dst_row = dst_base + (row * dest_stride);
                     size_t copy_size = std::min(source_stride, dest_stride);
                     std::memcpy(dst_row, src_row, copy_size);
                  }
               }
            }
         }
         else
         {
            return VK_ERROR_UNKNOWN;
         }
      }
      else
      {
         WSI_LOG_ERROR("GPU memory not available for SHM presentation");
         return VK_ERROR_DEVICE_LOST;
      }
   }
   else
   {
      return VK_ERROR_UNKNOWN;
   }

   if (!bypass_x11)
   {
      auto cookie = xcb_shm_put_image_checked(
         m_connection, m_window, m_gc, static_cast<uint16_t>(image_data->width),
         static_cast<uint16_t>(image_data->height), 0, 0, static_cast<uint16_t>(image_data->width),
         static_cast<uint16_t>(image_data->height), 0, 0, static_cast<uint8_t>(image_data->depth),
         XCB_IMAGE_FORMAT_Z_PIXMAP, 0, active_seg, 0);
      if (std::getenv("WSI_CHECK_X11_ERRORS") != nullptr && fidx < 3)
      {
         if (xcb_generic_error_t *err = xcb_request_check(m_connection, cookie))
         {
            std::fprintf(stderr, "WSI_X11_ERR frame=%llu error_code=%u major=%u minor=%u\\n",
                         static_cast<unsigned long long>(fidx), err->error_code, err->major_code, err->minor_code);
            std::fflush(stderr);
            free(err);
         }
         else
         {
            std::fprintf(stderr, "WSI_X11_OK frame=%llu depth=%d window=0x%x\\n",
                         static_cast<unsigned long long>(fidx), image_data->depth, m_window);
            std::fflush(stderr);
         }
      }
      else
      {
         xcb_discard_reply(m_connection, cookie.sequence);
      }
   }""",
    # Also allow WSI_TARGET_FPS override for clean pacing (e.g. 30 FPS)
)

replace_exact(
    "wsi/x11/shm_presenter.cpp",
    """   auto current_time = std::chrono::steady_clock::now();
   auto time_since_last = std::chrono::duration_cast<std::chrono::microseconds>(current_time - m_last_frame_time);""",
    """   static const auto target_interval = []() -> std::optional<std::chrono::microseconds> {
      if (const char *fps_env = std::getenv("WSI_TARGET_FPS"))
      {
         int fps = std::atoi(fps_env);
         if (fps > 0 && fps <= 240)
         {
            return std::chrono::microseconds(1000000 / fps);
         }
      }
      return std::nullopt;
   }();
   if (target_interval.has_value())
   {
      m_frame_interval = *target_interval;
   }
   auto current_time = std::chrono::steady_clock::now();
   auto time_since_last = std::chrono::duration_cast<std::chrono::microseconds>(current_time - m_last_frame_time);""",
)

# 10. layer/layer.cpp: allow hiding VK_NV_low_latency2 via WSI_HIDE_LOW_LATENCY2=1
replace_exact(
    "layer/layer.cpp",
    """#include <cstdio>
#include <cstring>""",
    """#include <cstdio>
#include <cstdlib>
#include <cstring>""",
)

replace_exact(
    "layer/layer.cpp",
    """   const bool hide_external_memory_host = ours && layer::low_address_map_enabled();
   const bool filter = hide_maintenance1 || hide_drm || hide_khr_maintenance1 || hide_external_memory_host;
   auto hidden = [&](const VkExtensionProperties &property) {
      return (hide_external_memory_host &&
              strcmp(property.extensionName, VK_EXT_EXTERNAL_MEMORY_HOST_EXTENSION_NAME) == 0) ||
             (hide_maintenance1 &&
              (layer::is_swapchain_maintenance1(property) || layer::is_swapchain_mutable_format(property))) ||
             (hide_drm && layer::is_physical_device_drm(property)) ||
             (hide_khr_maintenance1 &&
              strcmp(property.extensionName, VK_KHR_SWAPCHAIN_MAINTENANCE_1_EXTENSION_NAME) == 0);
   };""",
    """   const bool hide_external_memory_host = ours && layer::low_address_map_enabled();
   const bool hide_low_latency2 = ours && (std::getenv("WSI_HIDE_LOW_LATENCY2") != nullptr);
   const bool filter =
      hide_maintenance1 || hide_drm || hide_khr_maintenance1 || hide_external_memory_host || hide_low_latency2;
   auto hidden = [&](const VkExtensionProperties &property) {
      return (hide_low_latency2 && strcmp(property.extensionName, "VK_NV_low_latency2") == 0) ||
             (hide_external_memory_host &&
              strcmp(property.extensionName, VK_EXT_EXTERNAL_MEMORY_HOST_EXTENSION_NAME) == 0) ||
             (hide_maintenance1 &&
              (layer::is_swapchain_maintenance1(property) || layer::is_swapchain_mutable_format(property))) ||
             (hide_drm && layer::is_physical_device_drm(property)) ||
             (hide_khr_maintenance1 &&
              strcmp(property.extensionName, VK_KHR_SWAPCHAIN_MAINTENANCE_1_EXTENSION_NAME) == 0);
   };""",
)

print("ALL PATCHES APPLIED SUCCESSFULLY")
