# Performance :00 — separate fence delay from resource cleanup and caller time

Six reviewers, 61 known PRs checked. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`; older Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No live timings, code changes or benchmarks.

## Green: settle telemetry can count CPU reclamation after the fence returns

In [pinned host.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs), the non-relay late `settle` branch (relay returns through `relay_wait`) times from before fence registration until after `release_flown_tables` on the successful path. Its broad statistics and timeline scope can include CPU descriptor release; the pre-release marker still includes registration, so it is not a pure kernel-wait timer. Tag registration failure separately. Split registration, actual kernel sleep, fence-already-complete, early-reclaim count/time, and first eligible submission. An already-complete fence with and without flown table handles is a useful control. Check that early release is enabled; don't infer either mechanism from the shared reason label in #67.

## Orange: obtaining a ready closed list sometimes runs full close on the caller

In [pinned list.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list.rs), `fresh_closed` can take a prepared closed list; otherwise it acquires an open one or creates a host list and calls full close. Even without title commands, [full close](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) differs from `close_empty` and may execute epilogue/diagnostic bookkeeping. [Async job construction](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/queue/behind.rs) can detach before enqueue, so confirm caller TID and route rather than assigning it to the submit lane automatically. Compare closed hit, open hit plus close, true create plus close, and disabled closed pool separately. Require frame-critical overlap; do not substitute close paths without preserving state and diagnostics.

## Blue: check sampler placement parity before blaming cache warmth

[Pinned pipeline placement](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/pipeline/places.rs) already records static sampler order for its relevant NVIDIA path. The [old cache investigation](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) found driver-cache sensitivity to placement, not a reason to add another general prewarm step on Wine. Verify backend and sidecar identity, pipeline load/rejection and actual warmed gameplay overlap. If the mode differs or compilation is startup-only, drop this lead.

## Benchmark scope: a cgroup is not one game process

[VICE game metrics](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L94-L120) use the game PID for RSS, but read CPU counters from a cgroup shared with other processes when applicable. [Rate calculation](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L1316-L1324) uses wall time between usage samples. Keep wall labels but take a monotonic time beside the CPU read, report cgroup scope, and reject comparisons across a scope change or non-increasing sample time. A mock clock jump must not change rate for the same monotonic usage interval. This is not per-frame CPU attribution.
