# Performance :00 — measure actual reclamation, treatment and capture time

Six native Dot reviewers checked 95 open PRs and closed search. VICE-NULL `e070c752fe785f789c555c4a5dd9e88d04c87204`; older public Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`; no runtime changes or new benchmark.

## Orange: zero-copy placement can retain expensive CPU readers

[Pinned constant heap port](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/port.rs) can map a second view of the same physical pages for eligible placed buffers, avoiding upload/compare work; that is not a promise of faster CPU access or proof the game directly reads VRAM. [One historical run](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) was slow and still had many CPU fills. Confirm actual same-backing activation and separate flagged replacement/fallback, CPU fill sites and required read bytes, GPU reads and first-needed send. Match contents, fences and output; do not infer causality from a single run. Distinct from #45 GPU-only scratch placement and #78 BAR GPU reads.

## Green: timer around the pool mutex misses destruction after detaching

[Pinned host pressure sweep](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs), `trim_spare_chunks` and `trim_spare_backs`, releases mutex ownership before dropping whole spare vectors synchronously. The submit path can still pay destruction and later reallocation; the regular readback return-overflow counter is not the periodic trim count. Tag pressure, detached vectors and bytes, destructor wall and next warm misses by kind before first-required work. Compare genuinely similar warmed pressure states, not just allocation capacity. Reject if spare pools empty, purges rare or cost off critical path. This is distinct from #91 texture ranking, #90 prefetch gating and #77 card scratch budget.

## Blue: unset and explicit 1 aren't two different shader treatments

[Pinned wave-loop selection](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-shader/src/emit/mod.rs) can choose the same route for unset and explicit 1 on an eligible shader; setting 2 broadens scope, and translation can keep the original if proof/applicability fails. Verify actual wave widths, effective hot hash and emitted branch on independently warmed 0/1 arms. Separate compile effects and keep matched output. No credit for flag-only comparisons or theoretical instruction count without a different critical device interval. Historical selected shaders did not show a clear frame gain. Not #81 pairing, #97 LDS initialization or #102 exact arithmetic.

## Instrumentation: luma sample indices are not elapsed capture seconds

[VICE's FFmpeg command](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L744-L767) feeds raw frames at a nominal rate and selects every Nth frame for luma logging. [FFmpeg rawvideo](https://github.com/FFmpeg/FFmpeg/blob/n7.1/libavformat/rawvideodec.c#L61-L121) derives PTS from input position at that configured rate. A FIFO stall can leave PTS/sample index spacing intact while wall cadence stalls. Test equal frames with a controlled gap; record monotonic capture sequence/time and wall gaps alongside luma. Bound observer overhead because branches share the graph. Don't infer real-time sampling, or show identical luma as proof of smooth playback. Distinct from #98 native Present observer or #74 progress records.

## Adversarial: in-place format casts can help GPU time without moving native frame time

[Historical Mandy alias-cast A/B](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) reported a shorter device interval in some warmed comparisons but small/inconsistent end-to-end frame differences. [Pinned texture](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/texture.rs) already has the eligible alias-cast path for this format pair. This is measured context for #73, not another implementation proposal. Verify actual view backing and fallback at equal output; count only critical path savings, not time moved out of a GPU slice that wasn't limiting the frame.

## Additional negative: lower title settings can still produce incomparable work

[Original contributor correction](https://git.qilk.de/mirror/Leonida/commit/eb96d2570f17845f20dc6a0ae2643abbfd9a1343) retracted an apparent draw reduction after discovering different camera/scene conditions. Same-save measurements didn't establish a speedup and pipeline-drop counts differed. Fingerprint effective settings, match trajectories and assets, separately warm variants and reject throughput comparisons with different intended work or missing pipelines. This is not a backend optimization.

## Experiment: split CBV shader ABI and in-place reading treatment

[Pinned CBV port](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/port_cbv.rs) translates the CBV route as raw reads, and separately gates in-place use for eligible alignment and mapping. Keep shader ABI and constant mapping fixed; verify matched in-place versus fallback decisions with exact bytes/counters and corresponding first-needed send. Test aligned, unaligned, unmapped and legal fence-ordered ring reuse. Bound potential gain by nonoverlapping fill/submit delay removed minus measured extra read or ordering cost; not a byte count or a claim about the user's build. Distinct from #45 scratch placement and #30 invalidation.

Next: confirm effective routes and critical intervals before implementing changes. No actual runtime executed.
