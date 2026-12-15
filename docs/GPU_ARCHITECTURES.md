# GPU and systems architecture research

[Research overview](../README.md#research-pillars) · [Memory research](MEMORY_RESEARCH.md)

The hardware matrix distinguishes capability probes, observed runtime behavior and measured gameplay. A failure on one driver/runtime pair does not establish a hardware feature's absence.

| Device | Architecture | Historical investigation | Evidence status |
| --- | --- | --- | --- |
| Tesla T4 | Turing | EGL/VGL headless bring-up, Vulkan presentation limitations, initial decode and compatibility tests | README summary; gameplay rate not established for the early black/menu sample |
| A10 | Ampere | Mapped VRAM, roughly 30 FPS menu/loading sample with 11 draws/frame | README summary; no measured 3D rate |
| A100-80GB | Ampere | Reported SM 8.0 mesh probe, shader cache compilation, CPU H.264 encoding | README summary; no saved gameplay FPS artifact |
| L4 | Ada | Opening scene and CPU write-fault classification investigation | README summary; D3D12 harness rate is not title gameplay rate |
| L40S | Ada | Multiple runtime tracks, live 3D, detailed frame accounting, DMA and host-memory experiments | Principal historical dataset; raw traces pending |
| H100 | Hopper | Short experimental allocation in project history | Run details and results need recovery; no benchmark claim |
| RTX PRO 6000 | Blackwell | Reported mesh-stage fault on one driver/runtime combination | README summary; no general hardware incompatibility inferred |
| Intel UHD 630 | Gen9.5 integrated graphics | Local Windows playback with Quick Sync | Client configuration context; not a local title-rendering result |

## Host CPU research

Historical gVisor stress measurements reported 538.6–565.7 ms for 640 guarded-memory faults across eight threads on Xeon 8480+, compared with 237.5 ms on EPYC 7R13. The result is specific to those test conditions; scheduling, host load, CPU allocation and kernel behavior are potential confounders. Do not extrapolate it to bare-metal CPU performance. Host placement experiments sought newer Zen hosts, but do not establish a successful Zen 4/5 run.

## Why hardware capability is not throughput

- A Vulkan extension being exposed is different from correctness for a particular shader, descriptor or synchronization pattern.
- A GPU with higher compute throughput does not necessarily improve serialized CPU submission or page-fault costs.
- VRAM capacity, BAR aperture, host-visible memory properties, interconnect behavior and GPU engine availability describe different constraints.
- NVENC availability affects encoder selection; it does not determine graphics execution performance.

## Probe index

See [rendering probes](../experiments/README.md), including mesh draws, readback, section aliasing, reverse allocation, cross-page faults and their Modal runners. Before reporting a result, preserve device/driver identification, queried feature bits, actual test result, host CPU identity and relevant logs. Generated shader headers require provenance review before public distribution.

No GPU run was performed to prepare this document.
