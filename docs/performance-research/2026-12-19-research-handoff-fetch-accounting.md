# Research :50 — separate normal handoff and fetch accounting

Six independent reviews. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`, 42 open PRs at start, and older Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No staged benchmarks or code changes.

## Orange: normal recycling can contend with the next producer

In [thin replay](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list/thin.rs), `Front::hand_over` takes the global `WORDS` pool lock for a replacement buffer. The normal worker-close path also takes it in `give_back` across a recycle batch; abandoned destruction uses the same helper (#49). Tag the owner's call site and separate lock acquire/release, pool miss allocation, recording lock, and ready-queue lock. The normal path publishes per-record readiness before recycling but nudges the submission lane afterward. Measure lock contention and delayed nudge separately, then join only distinct intervals to the first required submit during actual GPU idle. Drop if the owner is always abandonment, if another lock dominates, or if there is no frame-critical overlap. #24's earlier wake experiment does not remove contention on the pool.

## Green: “fetch wait” includes work deliberately done beside the fetch

[Host::relay_card_back](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) starts its timer before reset, recording and submit. Before sleeping it invokes a caller callback that can scan copies on the CPU. The recorded duration is not a pure GPU readback wait; fast GPU completion can coexist with a large bucket, and an overlong CPU scan can defer merge after data is ready. Trace CPU scan start/end, real fetch-fence completion, event sleep and the first dependent submit. Reject if there is no material uncovered delay during frame-critical device idle. This is distinct from replacing the GPU copy API (#38) or tagging landing producers (#43).

## Blue: narrower clamp barriers did not help in an older controlled test

The older [clamp batching code](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/indirect.rs) already has a gated experiment that waits on record buffers rather than all shader writes. [Historical Mandy findings](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) reported no clear median gain across 109 phases. Keep the default unless a current queue trace shows unrelated writes actually delaying a hot clamp pass with matched counts/output. This is not the existing effort to reduce the number of clamp calls.

## Reconnect correctness

[VICE's control handler](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L838-L930) starts each connection independently and release-all cleanup is not scoped to the current input owner. During normal session replacement, a departing handler can clear the successor's held input. A defensive fix should serialize ownership transfer, release and new dispatch; cover stale cleanup and current-owner disconnect with a mock sink that records held state. No network reproduction or code change was performed.

For #50's terminal-rate fixture, snapshot the last successfully published frame timestamp and count at playback exit, before final screenshot I/O. [The client](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L299-L326) updates the raw arrival timestamp before RGB conversion, so failed conversion must not make output look fresh. Test successful frames at 0 through 59/30 s, stop at 7 s, and a two-second final image write: expect 60/7 FPS and ~5,033 ms since last successful publication, not ~7,033 ms. An empty output has unavailable age and zero count.
