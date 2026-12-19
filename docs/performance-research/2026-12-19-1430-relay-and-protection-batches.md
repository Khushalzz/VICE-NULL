# 14:30 IST Performance Lab: relay batching and page protection

VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`; checked the connector's 100 open results, closed and targeted searches, and prior source drafts. Six independent reviewers launched. No code, benchmark or runtime tests. Mandy references are pinned, not a staged L40S source snapshot.

## Orange: an awaited guest fence can be behind a completed landing suffix

[Normal relay selection](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs#L5230-5261) can take several completed flights; the opt-in per-signal route truncates at the first signal marker, not the first actual waiter. [Normal grouped landing](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs#L6917-7013) can finish merged work from those flights before guest signals; verify early signaling separately. The earlier GPU-heavy comparison did not show a gain. Record the exact CPU waiter and fence value, completed GPU flights, landing suffix, guest signal, and first dependent submit. Reject if there is no unrelated completed suffix before a real waiter or if causing extra landing batches offsets gains. Distinct from #110 literal writes and #109 per-buffer mapping.

## Green: batching unguard calls requires homogeneous protection

[The run opener](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/watch.rs#L3256-3386) groups adjacent blocks for one protection call, with per-block fallback on failure. The original protection recorded by a bulk call covers the first block; other blocks in the same view can differ. Compare actual eligible contiguity, fallback count, originating route, correct interior protection, and first-required submit overlap. Restrict any test to proven homogeneous views with alias and dirty-publication parity, not disabling guard safety based on aggregate kernel time. Reject for sparse or noncritical runs.

## Blue: 4 KiB filtering is already implemented, and still scans data

[The landed-subrange route](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/shadow.rs#L5840-5855) defaults to 4 KiB filtering for eligible previously held GPU-backed buffers, unless per-copy/global dword routes apply. [The comparison](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/shadow.rs#L5803-5833) reads candidate CPU memory even when the upload can be skipped. [Historical results](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md#L1596-1603) show fewer transfer bytes and roughly 1.7 ms median gain for that older setup. Measure staged eligibility, candidate/transfer bytes, copy count and critical CPU/device time before proposing a second generic hybrid; if already active and off the critical path, drop it. Extends the dword comparison in #109; maintain alias and data parity.

## Instrumentation: reported video lag includes time waiting to report, not capture-to-display

[Frame metadata is stamped after encoder output and assembly](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L798-L811). [The decoder associates its current AU metadata with returned pictures](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L403-L415), which need not be the picture emitted by buffered decoding, and [summary lag uses report time](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L880-L888), not frame publication. Fixture: feed AU B to a fake decoder that returns earlier picture A, then delay report while keeping publication fixed. A frame-matched measurement should not move. Measure encoded-to-publication using a matched frame ID, and only claim end-to-end with a capture timestamp. Distinct from byte accounting #107 and capture cadence #105.

## Experiment: isolate the actual block upload policy

For the Blue route above, group known GPU-backed samples by shadow identity and phase, distinguish landing echo even with block mode off, and isolate per-copy/global dword treatment. Compare CPU candidate scan, upload time, required-submit time and output parity under pending overlapping GPU writes and same-value CPU stores. If eligible hot ranges already use the block route or timing is negligible, rule out another granularity pass.

**Next:** use the existing no-frame-generation stable control and scope each suspected delay to a specific required guest fence or first submit. These timing observations are not additive and no runtime change is proposed here.
