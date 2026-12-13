"""Keep the raw FIFO format stable when a swapchain changes size."""

from pathlib import Path

path = Path("/opt/vulkan-wsi-layer/wsi/x11/shm_presenter.cpp")
source = path.read_text(encoding="utf-8")
original = """                  const size_t row_bytes = static_cast<size_t>(image_data->width) * 4u;
                  bool write_ok = true;
                  for (uint32_t r = 0; r < image_data->height && write_ok; ++r)
                  {
                     const char *sr = src_base + r * source_stride;
                     size_t off = 0;"""
replacement = """                  const auto output_size = [](const char *name, uint32_t fallback) -> uint32_t {
                     const char *value = std::getenv(name);
                     if (!value) return fallback;
                     const auto parsed = std::strtoul(value, nullptr, 10);
                     return parsed >= 2 && parsed <= 4096 ? static_cast<uint32_t>(parsed) : fallback;
                  };
                  const uint32_t width = output_size("WSI_PIPE_WIDTH", image_data->width);
                  const uint32_t height = output_size("WSI_PIPE_HEIGHT", image_data->height);
                  const size_t row_bytes = static_cast<size_t>(width) * 4u;
                  std::vector<char> scaled_row;
                  if (width != image_data->width) scaled_row.resize(row_bytes);
                  bool write_ok = true;
                  for (uint32_t r = 0; r < height && write_ok; ++r)
                  {
                     const auto source_row = static_cast<size_t>(r) * image_data->height / height;
                     const char *sr = src_base + source_row * source_stride;
                     if (!scaled_row.empty())
                     {
                        for (uint32_t x = 0; x < width; ++x)
                        {
                           const auto source_x = static_cast<size_t>(x) * image_data->width / width;
                           std::memcpy(scaled_row.data() + x * 4u, sr + source_x * 4u, 4u);
                        }
                        sr = scaled_row.data();
                     }
                     size_t off = 0;"""
if source.count(original) != 1:
    raise RuntimeError("The pinned WSI raw capture block did not match")
path.write_text(source.replace(original, replacement, 1), encoding="utf-8")
