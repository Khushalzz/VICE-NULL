# Green experiment: measure stale waits caused by refresh hull gaps

Status: source-backed experiment, not a fix or a measured performance result.

**Question:** Do bounding hulls classify unrequested bytes as stale enough to block the serial lane?

**Source:** [Host refresh planning](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) builds a per-shadow bounding span; [shadow pending logic](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/shadow.rs) checks that range against in-flight writes. Later copy coalescing can really touch a gap, so replacing only the predicate would be unsafe.

**Measure:** Both old hull and exact surviving ranges in a shadow comparison. Count gap-only conflicts separately from real later copies through gaps; record serial wait duration. A previous post-fix sample reported zero settles, so drop the idea if a matched timeline finds no critical gap waits.

**If positive:** Carry exact intervals through refresh planning, not just the early check. Fall back to the old hull when downstream copies include unknown boundaries. Compare actual copy bytes and stale data across adjacent/disjoint/overlapping aliased spans.
