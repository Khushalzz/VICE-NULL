# Memory, DMA and synchronization research

[Research overview](../README.md#research-pillars) · [Performance research](PERFORMANCE_RESEARCH.md)

## Changed-page writeback

![Copyback reduction](figures/copyback-reduction.svg)

The historical README reports a ten-frame cumulative copy_mapped reduction from 771 ms to 152 ms after changed-page texture writeback. This is 619 ms less cumulative time, or 80.29% reduction in this operation (771 / 152 = 5.07). It is not an equivalent end-to-end improvement; timing can overlap other threads and scene behavior can vary.

A separate historical copyback observation covered 5,616 pages, with 5,600 flagged changed, approximately 21.9 MB covered and 0.84 MB of actual changed bytes reported. The distinction between touched pages and changed bytes motivates fine-grained diffing, but scan cost, coherence, ordering and correct visibility to CPU readers must be accounted for.

## Transfer and memory placement

| Path | Historical observation / question |
| --- | --- |
| CPU reads of mapped device-local VRAM | Reported 767.9–804.5 ms for 4 MiB in tested L40S/gVisor conditions |
| CPU reads of host-cached system RAM | Reported 0.66–0.88 ms for 4 MiB in the comparison probe |
| GPU DMA to staging + CPU merge | Separate project-reported 5,600-page microbenchmark: 4.63 ms transfer, 5.77 ms CPU merge, 11.69 ms total including overhead |
| GPU upload / ReBAR | Historical large-buffer upload experiment engaged mapped VRAM with a fallback; no universal throughput improvement established |
| Coherent-set filtering | Patch 05 reportedly dropped writes and broke responsiveness; correctness failure, not an optimization to enable |

Raw traces for these reported results are not included. The microbenchmark does not establish the same timings inside the game or show that its protected-memory and synchronization semantics are equivalent.

## Correctness constraints

A CPU write guard, GPU completion fence, cache property and memory alias are different mechanisms. Any copyback deferral or omission must preserve the consumer's required memory visibility and ordering. Measure readback, change detection, merge and synchronization separately; avoid assuming that GPU DMA is interchangeable with CPU loads from BAR-mapped memory.

## gVisor interaction

The historical host reported missing futex_waitv, /dev/ntsync and userfaultfd support, with Wine server-side synchronization and mprotect/SIGSEGV write-watch costs. The repository's signal shim addresses reported trap classification problems; it is not a general replacement for a kernel memory-tracking facility.

Related code: [memory fault probe](../native/memory_fault_probe.c), [readback probe](../experiments/rendering_probes/readback_probe.cpp), [section alias probe](../experiments/rendering_probes/section_alias_probe.cpp), [signal shim](../native/gvisor_sigsegv_fix.c). Test provenance and redistribution clearance remain pending. No new experiments were run.
