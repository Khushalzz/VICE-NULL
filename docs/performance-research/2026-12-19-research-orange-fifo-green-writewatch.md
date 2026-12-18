# Research Loop :50 — a late recorder, collateral page resets, and runtime parity

Reviewed VICE-NULL `main` at `e070c752fe785f789c555c4a5dd9e88d04c87204` (30 open PRs at start) and Mandy's older public `60f7dcd904cfc5874a1da62c4297a14e62bca74a` source. Six independent reviews. Findings are untested on the deployed runtime; no code was changed and no timings were measured.

## Orange: identify what makes the first in-order list late

In [the aside helper](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host/aside.rs), one helper consumes jobs in enqueue order. Bindless refreshes can be issued through `Draw::heap_buffers`, but [the host list](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) drains the result at close or before replacing the pending job. Queue residence from another eligible scan can therefore show up as title-handoff wait. This is upstream of [#38](https://github.com/Khushalzz/VICE-NULL/pull/38)'s all-recorders gate.

Eligibility guards may remove repeat uses, already-ahead work, or repeated heap work in the same frame. A lone job can still be late simply because its scan takes time; synchronous fallback is another alternative. Tag list, heap and frame, measure enqueue-to-start, scan execution, and realized drain wait separately, and mark close vs. replacement. Attribute only wait that leaves the first in-order executable list unavailable while the GPU is idle. If the queue part is negligible, do not parallelize or reorder refreshes.

## Green: coalescing may move cost from submission to title writes

In [watch.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/watch.rs), `ask_ahead` coalesces nearby ranges and `kernel_written` resets the coalesced write-watch range, including gap pages. A later title write to a gap page can fault even though the page was not one of the original requested ranges. The journal can skip later flush asks, but `ask_once` itself can still call submission-wide `ask_ahead`. This is not the stale GPU hazard wait analyzed in [#29](https://github.com/Khushalzz/VICE-NULL/pull/29).

First verify real coalescing on the active build. Correlate extra reset pages, title faults while the GPU is idle, and wall-clock submission cost in a matched run. A smaller gap is not an improvement if it merely shifts the cost back to submission. Do not change reset semantics.

## Blue: verify that the staged build already has the clamp batching optimization

[Mandy's historical notes](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) document an existing heap-read allowance for indirect clamp batching. The VICE-NULL [launcher](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L1072) selects batch mode 4 but does not explicitly set that particular allowance. First confirm staged binary provenance, effective settings, clamp count, and unknown-store breaks in a matching trace. If the optimization is active or those breaks are scarce, close the hypothesis rather than rebuilding it. Preserve the true unknown-store rejection path; historical gains do not predict current savings.

## Cross-checks

- **Rejected:** framed decoder fallback does not leave its keyframe gate latched. [The exact client source](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L416-L425) resets the gate after either fallback branch.
- **Follow-up, client telemetry only:** the same [client](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L304-L415) credits bitrate payload bytes at decoded output, not at network ingress. AUs received but dropped before decode are excluded; a packet with multiple outputs can be credited more than once. Account for each framed payload once at ingress, compare complete intervals, and leave MPEG-TS unavailable until measured. Use synthetic packet, output and timestamp sequences to verify. This is not a native FPS optimization.
