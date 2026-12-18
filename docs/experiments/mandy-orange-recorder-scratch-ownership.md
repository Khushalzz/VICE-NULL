# Orange experiment: keep descriptor scratch across recording switches

Status: source-backed experiment, not a fix or a measured performance result.

**Question:** How much time does the last recording blocking first submit lose to eviction of descriptor scratch when its chunks move between workers?

**Source:** [Descriptor worker scratch](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/descriptor/host.rs) flushes and clears worker-local views/cast stamps on a recording switch. [Thin recording](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list/thin.rs) can put later chunks back on the shared ready queue. This differs from caching pure resource-resolution plans in #15.

**Measure:** Count cross-worker resumes, evicted entries and reconstructed views per recording. Join these events to the last recording ready and first native submit for each frame. Zero reconstruction on the blocking recording falsifies the hypothesis even if total bind CPU falls.

**Try only on a positive trace:** Own a bounded CPU-only scratch bundle by recording, or use a soft worker preference when that worker is free. Preserve cast/resource versions, flush ordering, cancellation, Reset, abandonment and lifetime; do not retain native GPU-visible slots. Compare tail recording and Orange wall time on a matched replay.
