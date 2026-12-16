# GPU, CPU and memory architecture

| Area | Evidence and probes |
| --- | --- |
| GPU capability and hardware coverage | [GPU architecture matrix](../docs/GPU_ARCHITECTURES.md) |
| CPU submission and GPU starvation | [Performance research](../docs/PERFORMANCE_RESEARCH.md) |
| DMA, BAR mappings, host caching and copyback | [Memory research](../docs/MEMORY_RESEARCH.md) |
| Guarded-memory faults and synchronization | [Platform findings](../README.md#platform-findings-on-modal-gvisor-4190-gvisor) |
| Experimental harnesses | [Rendering probes](../experiments/rendering_probes/) and [Modal probes](../experiments/modal_probes/) |

![Historical single-frame timeline](../docs/figures/l40s-frame-breakdown.svg)

The timeline partitions a reported 185.0 ms sample into 23.8 ms GPU busy, 70.5 ms title handoff and 90.7 ms submission work during GPU idle. This is not a representative distribution or an independently reproduced result. See [benchmark evidence](../benchmarks/) for the distinction between historical observations and new reproducible tests.
