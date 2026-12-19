# Performance :30 — prove the selected section, write, and upscale routes

Six native Dot reviews; 85 open PRs and closed search checked. VICE-NULL `e070c752fe785f789c555c4a5dd9e88d04c87204`; Mandy archive `60f7dcd904cfc5874a1da62c4297a14e62bca74a` is reference only. No runtime changes or benchmark.

## Orange: physical section splitting is bypassed by the Wine reference route

[Pinned xmem `section_pages`](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-hle/src/modules/xmem.rs) returns an effectively unsplit range under Wine regardless of the section-size setting; it can also decline if another mapping mode needs a contiguous section. [Historical Windows timings](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) on physical splits were not tests of the WC_HEAP section-backed allocation change used by VICE. Confirm staged branch and actual per-allocation section count before using the split-size setting in an A/B. If the backend does split, include map/unmap wall, first-required consumer, DirectStorage cross-section path and byte/output parity. Do not force a split or mix the two features.

## Green: distinct guarded blocks can share a store-beside allowance

[Pinned watch](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/watch.rs) indexes the store-beside counter by block modulo 8192. Different hot blocks can share the same entry, so a Full result can be due to another block rather than only the current block. Measure actual slot, backing blocks, overlap, result, protections and delay to a required submit; compare equally hot colliding and distinct slots. Reject if path inactive, same-block use explains fullness or no relevant wall delay. Preserve counter reset and alias/ordering semantics; don't increase quotas or bypass guards from source alone. Distinct from #10 cooldown, #78 claims and #84 write-watch range ownership.

## Blue: a written upscale output is not proof of the requested path or its consumers

[Pinned `upscale_now`](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list.rs) can fall back from DLSS to stretch and marks the target host-written on either successful route. Its sparse alias diagnostic lists relationships, not all bindless reads. [Historical evidence](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) notes that passes after upscale didn't name the output in their visible descriptor tables. Verify actual successful upscaler and later resolved texture incarnation with a known-color fixture and fixed attachment/resize/workload. Reject timings where the output, frame-generation reset phase, or consumer differs; measure instrumentation overhead separately. Distinct from #91 frame-generator stale resets or #88 native-vs-generated cadence.

## Client instrumentation: input ACK is enqueue-to-reply, not server time

[The client transport](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L97-L195) stamps at admission, writes later, then subtracts that stamp from local ACK receipt. Local queueing, server/daemon phases and reverse transport all contribute; the displayed scalar can survive a reconnect. Label this enqueue-to-ACK and clear or age evidence per attempt. Test a fake writer held 30 ms with unchanged server turnaround, plus reconnect with no new acknowledgement. Separately record local enqueue/write/receipt; don't subtract unsynchronized host clocks. This is distinct from #94 false acceptance and #54 clock offset.

## Adversarial: an internal pacing hold may smooth output without improving native FPS

[Pinned Mandy smoothing](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/smooth.rs) can deliberately wait before host Present, then sample after its return. [Historical standing tests](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) saw no clear native-frame gain, but do not resolve cadence or latency goals. Separate intended pacing, oversleep, Present wait, native interval and presentation-cadence tails; keep generated cadence separate. Don't misattribute a programmed hold to backend WSI (#64), submission admission (#41) or title sleep (#91). Disable nothing from an aggregate alone.

## Experiment: clean final comparisons can miss transient relay reads

[Pinned fetch check](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host/torn.rs) compares a final GPU piece hash with data fetched through the relay and can trigger refetches even when the final change comparison was clean. A piece can transition A→B→A while a fetch observes B; endpoint equality doesn't settle CPU readback correctness. Use controlled overlap and no-overlap fixtures, test bytes after landing and next refresh, and tag suspect origin, hashing and refetch volume. A hash mismatch need not be this race. Count only additional intervals demonstrably delaying a required consumer; preserve the check, and don't conflate it with #80 coverage or #88 merged-write guards.

Next: verify staged route activation before comparing any A/B, and keep clocks and useful work matched per #47/#48.
