# Green experiment: reuse valid closed fronts in mixed submissions

Status: source-backed experiment, not a fix or a measured performance result.

**Question:** How often does a submission with mostly valid cached fronts fall back to rebuilding all lists because one front is missing?

**Source:** [Host refresh_front](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) takes front entries while collecting an Option; a miss drops already-taken fronts and triggers fallback.

**Measure:** Record first missing index, cached-prefix size, missing generations, reused/repeated pointers and fallback wall time. Record fresh-close preparation separately. Zero or cheap mixed fallback is a stop condition.

**If positive:** Reuse entries only for the verified same closed generation; rebuild truly missing fronts with the existing rules. Detect duplicated list pointers, changed ownership and concurrent reset; fall back for the entire ambiguous case. Compare ordered steps, drop/keep lifetime and refresh bytes, not just time.
