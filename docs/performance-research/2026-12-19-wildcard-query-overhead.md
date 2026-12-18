# Wildcard: Does timestamp resolution skew the Blue measurement?

**Status:** Source-backed measurement hypothesis, not a known bottleneck or native FPS fix. No benchmark was run.

In the [older Mandy host source](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs), diagnostics at `HostList::close` insert a tail timestamp and then resolve the list's query range into a readback buffer before closing. This makes the profiling path itself add a resolve to an instrumented list. [PR #32](https://github.com/Khushalzz/VICE-NULL/pull/32) addresses profiling without changing the relay/submission path, not the potential cost of that resolve.

[Microsoft's CPU timeline query-resolution spec](https://microsoft.github.io/DirectX-Specs/d3d/D3D12CpuTimelineQueryResolution.html) describes resolving on the CPU after completion. It does not remove the completion requirement and can fall back to GPU work. Do not assume native support on Wine/VKD3D or adopt the API solely because the interface exists.

## Falsification

- On a matched scene, hold submission mode, staged binary provenance, workload, and capture settings fixed. Compare the current diagnostics with sparse sampling of complete host lists while retaining independent frame/queue timing in both variants.
- Count instrumented lists and resolved timestamps; compare queue idle and native median/p95 frame time across repeated windows. If reducing query resolves does not change independent timing beyond normal variance, drop this lead.
- Only if the delta is material, evaluate deferred CPU resolution when truly supported. Use the existing completion point rather than inserting a new queue wait, and do not let a query heap be recycled until its sample has been read. Keep current guest-visible behavior unchanged.
