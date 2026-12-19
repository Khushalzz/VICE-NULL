# Performance :00 — separate unmeasured phases from apparent idle

Six native Dot reviews; 81 open PRs and closed search checked. VICE-NULL `e070c752fe785f789c555c4a5dd9e88d04c87204`; older Mandy public pin `60f7dcd904cfc5874a1da62c4297a14e62bca74a` is reference only. No runtime changes or benchmarks.

## Orange: requested sleep, wake overshoot, and scheduling queue are different

[Reference Wine synchronization](https://github.com/wine-mirror/wine/blob/master/dlls/ntdll/unix/sync.c#L2240-L2287) routes zero-time yields differently from finite relative sleeps and alertable waits. [Historical Mandy](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) measured programmed title sleeps and ready-not-running intervals separately, not current L40S metrics. Check the [VICE runtime fingerprint](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/cloud_runtime.py#L234-L247) and trace actual API/call stack, requested deadline, wake return and scheduler path around the first required GPU submission. Changing worker priority (#90) cannot remove a deliberate sleep. Don't shorten sleeps blindly or infer CPU waste from the wall interval.

## Green: a texture sweep can sort candidates before its measured span

[Pinned `let_go_idle`](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/resource.rs) builds and ranks candidates before recording the measured sweep in certain finite VRAM-budget trim paths; the calm long-age route can process incrementally. [Host sweep](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) can run on the submit side. Measure lookup, sort, retire and later recreation separately, tagging raw and adjusted budget, policy, and candidate count. Check against a short whole-function span before deciding which phase explains tail latency. Reject if inactive, cheap or not limiting a necessary submit. This is distinct from #85's optional system commit floor, #90's prefetch cap and #77's scratch cache.

## Blue: active frame-generation setting does not mean equal generated work

[Pinned Streamline path](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/fg.rs), `reset_stale_on`, can reset generation when attachments change or fresh G-buffer data are missing. [Historical evidence](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) showed resets largely removed generated frames in menus even though sweeps were similar. Compare fixed gameplay native frame IDs, actual generated counts and reset reasons within equivalent scenes and inputs. Hold motion/depth and output parity; don't mix menu transitions or assume L40S FSR uses this DLSS route. Distinct from #88's startup gate and native denominator.

## Client instrumentation: decode arrival is not RGB-ready publication

[VICE publishes](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L304-L331) arrival/gap stats before conversion and updates the drawable sequence after conversion. A slow or failed RGB conversion can make image-age telemetry look fresh while Qt still paints an old frame. Retain explicit decode-return stats; reuse #53's publication timestamp for picture freshness, under the same lock as sequence and pixels. Test a fake held conversion and a failed conversion before a successful frame. Verify wall impact, if any, by separating decode, conversion, publish and paint. Distinct from #75 paint counts and #77 source identity.

## Adversarial: do not rely on implicit decay inside one native submit

[Historical Mandy notes](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) document a placed-copy destination staying in COPY_DEST within one native execute call before a later shader root-view read. This is not #81's boundary between two calls. Validate a known-pattern copy followed by a shader read in the same call against the fallback, with state validation plus actual readback/output. The older pin records a prior fix; this is a parity test for proposed batching, not a current bug.

## Experiment: one texture skip counter covers two causes

[Pinned texture prelude](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/texture.rs), `PreludeUpload::claim`, can count a clean/already claimed upload or a deliberate skip that preserves a newer host GPU write under the same bucket. Split the counters by reason and texture incarnation, then map producer and consumer order to the first critical send. In a fixture, record a consumer prelude, submit a known-pattern producer write first and confirm that the later consumer reads the producer's pattern; recreate the texture as an identity negative control. Keep the guard. Do not infer eliminated upload work or a wall gain from an aggregate skip count. Distinct from #75's duplicate upload and #80's clean recheck.

Next: retain these attribution controls in #47/#48 short warmed captures. No staged route or new timing verified.
