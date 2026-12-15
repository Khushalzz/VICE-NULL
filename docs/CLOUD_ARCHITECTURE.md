# Cloud gaming architecture

[Research overview](../README.md#research-pillars) · [Runtime comparison](RUNTIME_COMPARISON.md)

The architecture separates runtime integration, headless capture, media transport and local interaction. The full existing architecture diagram and layer-by-layer implementation details remain in the [README](../README.md#architecture).

```mermaid
flowchart LR
  W["Authorized workload"] --> R["External runtime / D3D12 or Vulkan"]
  R --> G["NVIDIA GPU"]
  G --> C["Patched Vulkan WSI / capture"]
  C --> E["H.264 encoder"]
  E --> T["TLS transport"]
  T --> D["Windows decoder / display"]
  A["PulseAudio monitor"] --> T
  I["Windows keyboard / raw mouse"] --> U["Authenticated input transport"]
  U --> X["XTest daemon"]
  X --> R
```

| Layer | Implementation and constraint |
| --- | --- |
| Cloud image and provisioning | cloud_runtime.py, native/build_modal_runtime.sh, manifest pins and Modal GPU allocation |
| Runtime integration | Wine/VKD3D-Proton route or native Linux nativ64/VKX route; external runtime builds required |
| Headless WSI | Patched presentation/capture path; no /dev/dri or DMA-BUF in reported tested environments |
| Video | BGR0 FIFO into FFmpeg H.264, NVENC when available or x264 |
| Audio | PulseAudio monitor, stereo PCM transport and client buffering |
| Control | PyQt6/Win32 raw input, TLS transport, XTest injection |
| Client | PyAV decode with Quick Sync where supported and software fallback |
| Storage | Modal volumes and resumable uploads; pipeline cache staging to local storage improved reported startup |

## Observed engineering constraints

The project reports a native VKX queue-contention fix improving menu/loading presentation from 0.84 FPS to 54–60 FPS; it did not resolve world entry. A historical LarpCity test observed substantial small-file FUSE startup overhead; local archive staging reduced warm startup to 16.35–24.69 seconds. These are distinct measurements from different tests.

## Validation boundaries

Asset-free D3D12 and Vulkan smoke paths exist in source. The exported baseline image has not been independently validated in this documentation update. No production latency, security or availability guarantees are made. Gamepad forwarding and WebRTC media transport are not implemented according to current historical documentation.

See [security audit](SECURITY_AND_REDISTRIBUTION_AUDIT.md), [release blockers](RELEASE_BLOCKERS.md), [third-party notices](THIRD_PARTY_NOTICES.md) and [contribution guidelines](../CONTRIBUTING.md). Test only authorized workloads and cloud resources. No live cloud job was launched for this update.
