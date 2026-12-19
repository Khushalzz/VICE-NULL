# 14:20 IST research: first-touch texture retry and clamp flushes

VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`; checked the 100-result open PR page, closed and targeted searches, and recent research drafts. Six independent reviewers launched. Pinned Mandy is reference source, not the verified deployed binary. No runtime changes or tests.

## Orange: texture queue marking skips unchanged queue work, not mutations

[Texture queue mark gates](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/descriptor/host.rs#L1395-1438) and [entry points](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/descriptor/host.rs#L3516-3595) skip some lock acquisitions for unchanged work; actual mutations still acquire the queue mutex. [Historical combined A/B](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md#L989-998) cut roughly 20 million lock takes without a median win. Split fast skips and lock-held mutations, then join actual owning-thread waits to the first dependent list and GPU idle; reject if not critical. Distinct from alias memoization in #104.

## Green: an uninitialized texture can retry while a warm one preserves its pixels

[Pinned texture refresh](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/texture.rs#L2342-2409) can retain old staging on a short timed read when staging was initialized. First fill can retry and wait for a mapping change, then mark a short read. [The first-fill comments](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/texture.rs#L915-930) explain why simply disabling it risks leaving one-shot textures at initial zeros. [The change-over loop](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/watch.rs#L3782-3795) can spin for about 2 ms per actually unresolved odd remap generation; the retry budget is not measured frame wall. Count first-fill vs warm, attempts, map wait and actual texture first use in matched streaming and standing phases. If absent or not delaying required submission, reject; preserve remap and byte parity. More specific than the #77 fallback.

## Blue: mode 4 already keeps clamp batches open across many bindless reads

[Draw-side route](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/draw.rs#L793-843) defaults to allowing these reads in mode 4, but retains boundaries for unknown writes or detected overlap. [Historical RTX 4060 Ti data](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md#L1506-1522) reports roughly 928 down to 175–186 clamps per frame and a median frame improvement about 2.1 ms. Verify actual route and flush reason before comparing; if active and remaining boundaries are genuine dependencies or GPU time is negligible, do not propose the same flag or weaken synchronization. Historical result is not an L40S gain.

## Adversarial: fresh descriptor data cannot always be published immediately

[The reference's later-publication guard](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/descriptor/host.rs#L411-464) covers even some resolved or cast views, independent from upload deferral. [The queue path](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/descriptor/host.rs#L4563-4602) checks prior flights, preserves an old or neutral descriptor when needed, and schedules a fence-qualified flip. A persistent descriptor table still needs old-flight identity. Trace exact old/new consumer IDs and flip readiness; if no delayed flip affects the required submit, reject this as a current delay but keep legal lifetimes.

## Cross: clean encoder EOF can leave the last framed picture buffered

[The sender breaks on encoder EOF](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L798-L811) without finalizing [the Annex B assembler](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_protocol.py#L137-L176), which can retain a terminal NAL and pending picture until another start code/access-unit boundary. This can omit a final picture on a clean finite stream, distinct from #69's live chunk split. Before implementing finalization, prove clean encoder EOF versus termination or truncated output. Fixture: terminal multi-slice picture split across reads, no final slice, repeated finalization, flags/sequence continuity. Do not flush a suspected truncated picture or claim a steady-FPS issue.

## Patch review

The cgroup-rate elapsed clock is already identified in [#71](https://github.com/Khushalzz/VICE-NULL/pull/71). A minimal future fix samples monotonic time next to each successful CPU counter read, keeps wall time as the display timestamp, and omits a rate on missing/negative/nonincreasing samples. Test a wall-clock jump, counter reset and recovery; do not leak helper timestamps into the payload. Not covered by #106's stream-duration change.

**Next:** instrument exact pre-submit causes independently in the stable run and keep output parity. No measured speedup.
