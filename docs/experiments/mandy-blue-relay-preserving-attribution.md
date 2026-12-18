# Blue experiment: profile hot passes without changing submission mode

Status: source-backed experiment, not a fix or a measured performance result.

**Question:** What actually fills the post-fix Blue wall time on the L40S?

**Source:** [Host timing and relay](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) routes late submission differently when LEONIDA_GPU_TIMING is present in the pinned snapshot, even with a textual zero. Timing-only profiles therefore cannot stand in for the normal throughput baseline until the current tree is checked.

**Measure:** Keep the normal relay configuration, sample a bounded GPU timestamp query ring at pass boundaries, and read sample pages only after the native fence completes. Skip samples on ring exhaustion instead of waiting. Compare actual render resolution, translated mesh/compute, internal passes and copy overlap; do not add overlapping buckets.

**Falsifiers:** If total Blue falls with actual render extent, prioritize pixel/mesh workload metrics. If Blue stays fixed but sent-to-start grows, investigate queue dependency or metric classification. Use warmed identical scenes and prove sampling does not move native frame time.
