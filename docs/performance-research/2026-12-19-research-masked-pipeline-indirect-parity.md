# Research :20 — masked pipeline misses and partial indirect work

Six independent reviewers; 56 open PRs checked. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204` and older Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No current measurements or runtime changes.

## Orange: ordinary pipeline readiness doesn't cover a first masked draw

[Pinned draw selection](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/draw.rs) tries a masked variant when a sample mask omits pixels. [`masked_for`](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/pipeline/make.rs) can directly run a pending make when that variant isn't ready, unlike the normal readiness wait budget. If another thread wins initialization, a recorder can instead wait for that same result. Trace pipeline identity, target formats, mask, missing-stage vs active variant, cached hit, building thread and waiter; check that the stalled recorder gates the first eligible list while the device is idle. Warm ordinary PSOs are not sufficient as a control; use warmed identical masked variants too. Reject warmup-only or noncritical activity; do not substitute an unmasked pipeline.

## Green: clamp pool misses are not global-lock allocation

[Pinned host scratch](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) drops the global spare-pool lock before making a UAV buffer on miss, but `batch_place` still uses a per-list mutex. Compare pool hits, global lock duration, per-list lock wait and new allocation separately; first check existing batch scratch counts. Do not apply #17's general chunk-pool reasoning to this separate allocator. Drop the lead if warm misses or frame-path waits are negligible.

## Blue: equal dispatch counts do not guarantee equal indirect work

[Pinned indirect execution](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/indirect.rs) probes capability and can cap X groups at 65,535 when wide indirect runs aren't supported. Older notes describe an apparently faster dispatch that clipped work and produced blocky output. Extend #62's attempted/dropped/executed call check with requested versus effective group counts for the same signature and pass, runtime cap/probe outcome, and image output. If neither side reaches the cap or both do equivalent work, drop this explanation. Do not force unsupported dispatch sizes.

## Control telemetry lifecycle

[The VICE client](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L140-L189) keeps outstanding ping IDs until a matching reply or reconnect. A delayed result from an old still-pending ping can change reported RTT/offset; a silent connection can retain one entry per ping. Bound sample age and pending records, ignore expired IDs, and verify a fresh sample still updates metrics using a fake clock and fake peer. This is distinct from midpoint asymmetry (#54) and input ownership (#52).

**Different from #49's clean EOF case:** in the [incremental Annex-B parser](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_protocol.py#L137-L175), a chunk split between a trailing AUD start code and its header can take the single-start-code early return even after the header arrives. The preceding complete frame then waits for a later NAL. Mock splits immediately before and after the header; require one early emission without consuming the next AUD or duplicating the frame later. No claim about typical split frequency.
