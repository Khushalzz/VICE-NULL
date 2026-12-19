# Research :50 — confirm actual readers, wait evidence and input bounds

Six native Dot reviewers checked 94 open PRs, closed search and prior findings. VICE-NULL `e070c752fe785f789c555c4a5dd9e88d04c87204`; older public Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a` as reference. Docs only; no runtime measurements or tests.

## Orange: present write declarations differ from old landing history

[Pinned host](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs), `placed_is_titles`, screens the host placed-copy shortcut with actual parent mode, size, current writer declaration and older landing marks. A small reused ring destination may have stale history without a current write declaration; that is not equivalent to true in-flight overwrite. [Historical findings](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) report a substantial change in an older constant-buffer workload, not the current build. Verify actual gate, source and alias/order readiness, same-list consumer and writer declaration. Split current hazard from older history in the trace, then check real overlapping waits and byte parity, including genuine first-write control. Don't bypass a declared writer. Distinct from #88 general copy merge under writes.

## Green: no observed CPU reader doesn't prove GPU-only output

[Pinned copy-back elision](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/shadow/elide.rs) is opt-in and conservative for *observed* host list reads/aliases/uploads, but its comment explicitly cannot see arbitrary title CPU reads. Missing evidence isn't permission to drop landing. Stage-check actual use; a late first CPU reader and alias/post-demotion controls must match full landing before any claim. Historical pre-fix copy-back wall is not elision savings and not the current stable baseline. Keep this off pending correctness evidence. Distinct from #16 GPU-only fence waits, #80 comparison coverage and #95 concurrent fetch checks.

## Blue: synthetic visibility can affect the amount of GPU work

[Pinned list query emulation](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list.rs) synthesizes visible occlusion results for the applicable guest path. This is not a native query and not #77 synthetic *timestamp* feedback or #99 native profiling resets. Verify that the current title uses such a query result in an actual consumer before blaming extra draws; match poses, occluders, visibility, draw/dispatch/mesh counts and first-required device interval. Reject absence of the query path, no dependent consumer, or same emitted work. Never alter visibility merely to cull more in a benchmark.

## VICE: client coalescing can cross the server's movement bounds

[Client enqueue](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L98-L121) combines adjacent relative deltas, while [the server](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L880-L886) caps each resulting message. Two independently valid deltas can get clipped after merging. Only coalesce if the combined values remain within existing bounds and preserve ordering and overflow policy. Test a paused writer accumulating two 2,300-pixel horizontal deltas; both should reach the server without losing 600 from the sum. Distinct from #87 trailing GUI motion and #92 button release. Not an FPS fix.

## Adversarial: a negative texture alias cache isn't a general lookup speedup

[Pinned `alias_of`](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/resource.rs) can memoize negative lookups per thread, expiring on texture-table mutation. [Historical warmed comparisons](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) did not show a clear frame gain. Verify actual repeated negative lookups, invalidation, same-thread route and lookup-lock time that blocks the first required submit. Test an overlapping allocation inserted after a cached miss to preserve immediate discovery. Distinct from #13 empty general alias lookup and #98 loose-window cache.

## VICE: stale PCM can survive an audio reconnect

[Audio receiver and callback](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L218-L270) share a bounded PCM deque across attempts. Normally the callback can drain it during backoff; if output is paused or late, old-attempt bytes can precede new ones. Clear abandoned PCM under the queue lock and reset local depth without clearing ingress statistics. Use an event-controlled callback pause across EOF/reconnect and distinguishable old/new PCM, plus ordinary steady callback behavior. This is distinct from #57 socket closure and #102 queue-depth labeling, not a claim about measured audio latency.

Next: prioritize proven first-consumer waits, not speculative copy-back omission. No current performance or correctness fixtures were run.
