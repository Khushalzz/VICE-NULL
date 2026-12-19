# Research :20 — identify work withheld before the submission queue

Six reviewers; 46 open PRs reviewed. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`, older public Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No live runtime, benchmark or code changes.

## Orange: a sub-threshold list may not reach idle replay workers until Close

[Pinned thin replay](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list/thin.rs) hands off at 1,024 buffered words or at Close. A short critical list can therefore miss overlap with free workers, independently of urgent queue selection (#46) and shared pool contention (#52). Close itself appends an opcode that can hit the threshold; classify a handoff triggered during Close as Close-triggered, regardless of word count. Split first op to handoff, worker pickup, backend acquisition, and translation: first acquisition happens before the translation timer. Reject if the staged thin path is inactive, withheld tails are cheap, or there is no productive overlap before the first required submit. Preserve complete op/blob boundaries, single-recording ownership and replay order.

## Green: a saturated reaper can return cached-front destruction to the submission caller

In [pinned host.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs), the lean cached-front path calls `fronts_let_go` before `refresh_spans`. The shared reaper can decline a handoff or be absent; cleanup can then run inline. Count cached-front items separately from other reaped objects, measure queue backlog and caller fallback duration, and compare async-accepted fronts. Require overlap with the earliest ready submit and actual GPU idle. General reaper fallback counters do not identify front items; this is not #33's mixed-cache coverage or #46's wide-work helping.

## Blue: prove legacy multiplication cost and semantics before specializing

[Pinned lowering](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-shader/src/emit/lower.rs) implements legacy multiply with explicit zero behavior on some paths and offers an existing off-by-default shortcut. Confirm relevant operations survive driver optimization in the actual hot staged shaders; instruction count alone does not establish timing. Require exact output for signed zero, NaN/Inf and subnormal inputs where observable, and reject if optimization can't preserve that behavior. No global shortcut recommendation.

## VICE audio reconnect housekeeping

[The audio client](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L254-L273) doesn't explicitly close each established TLS connection when the read loop ends. An old socket can remain referenced during backoff and repeated failed reconnects. Scope an acquired connection to one attempt and close before sleeping or redialing. A mock test should cover EOF, repeated dial failure and normal worker exit; this is cleanup correctness, not a native-FPS fix.

The [camera probe](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L1078-L1112) also needs a distinct freshness check: image difference zero can mean either a fresh identical frame or the same stale frame sampled twice. Snapshot count and image together at both boundaries; treat missing newer output as unavailable, not zero. Test stale-identical, fresh-identical, and fresh-changed separately. A fresh observation is still not proof of input causality.
