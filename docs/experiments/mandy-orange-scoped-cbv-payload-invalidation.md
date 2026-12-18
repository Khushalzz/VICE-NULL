# Orange experiment: keep CBV fills across proven disjoint writes

Status: source-backed experiment, not a fix or a measured performance result.

**Question:** Does clearing the recording-side constant-fill cache on disjoint copies recreate expensive uploads on the critical list?

**Source:** [Host deferred copy and constant fills](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) clear the recording cache on title writes. Existing exact-fill reuse remains the baseline; this is not the submission-side alias shortcut in #13.

**Measure:** For each clear, count evicted byte ranges and subsequent refills of the same source on the same recording. Separate exact overlapping copies, disjoint copies, unknown aliases and remaps. Measure first-submit delay and uploaded bytes, not cache hits alone.

**Try only on a positive trace:** Narrow invalidation for proven stable pinned backing only. Keep full flush for unknown mappings, aliasing or ordering; preserve destination offsets, slot ownership and the existing deferred step order. Test adjacent ranges, alias through a separate VA, remap/reuse and a still-in-flight reader.
