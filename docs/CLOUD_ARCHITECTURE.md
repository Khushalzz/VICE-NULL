# Cloud gaming architecture

[Research overview](../README.md#research-pillars) · [Runtime comparison](RUNTIME_COMPARISON.md)

**Two execution paths, one shared delivery stack.** The diagrams below are the same fixed-layout SVGs used in the [README](../README.md#architecture), so they do not depend on Mermaid's automatic layout.

## Execution architecture

![Dual execution architecture](figures/execution-architecture.svg)

| Path | Runtime | Host compatibility | Graphics |
| --- | --- | --- | --- |
| Windows translation | Mandy / Leonida, VIctory or LarpCity | Wine / Proton, gVisor fault shim, optional wineserver backport | VKD3D-Proton for D3D12; DXVK for applicable older APIs; Vulkan |
| Native Linux x86-64 | nativ64-run / XMem | Native host path; no Wine | VKX / Vulkan |

The runtime and API translation layers are external components. VICE//NULL provides integration, capture, diagnostics and cloud transport; it does not claim authorship of these runtime projects.

## Shared delivery architecture

![Three independent transport channels](figures/cloud-delivery.svg)

Video and audio move from the cloud container to the client. Keyboard and relative mouse events move back to the active workload over a separate control channel. Video uses H.264, audio uses 48 kHz stereo PCM, and all three streaming channels use TLS transport with session-token authentication. The current native path's 54–60 FPS result refers to menus/loading, not world gameplay.

## Implementation map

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
