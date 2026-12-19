# Research :50 — verify which work is actually performed

Six reviewers; 52 open PRs checked. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204` and older public Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No staged runtime changes or benchmarks.

## Orange: an authoritative descriptor miss is not a lock fallback

[Pinned descriptor publication](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/descriptor.rs) is fast by default. An absent page, stale generation or format rejection can return an authoritative miss without locking. An index outside publication or exhausted retries can request the locked path. The old 8,192-place limit belongs to a different, legacy per-thread cache. Count the outcomes separately and attribute only actual lock delay on a recorder that gates device work. This is read-side publication, not the global mirror backlog in #54; drop the proposal to remove locks broadly.

## Green: separate lazy prelude creation from valid submission work

[HostList::prelude](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) skips no-work cases but may lazily create a host allocator and command list on first use, then reset, encode and close it on the submit path. The broad split combines these activities. Compare no-op, warm cached and first-use preludes, and record allocations or trims separately from state-dependent command recording. Require a warmed frame-critical delay before prewarming or changing object reuse; don't move state-sensitive barriers earlier.

## Blue: verify that a faster build did not silently drop a dispatch

[Historical Mandy findings](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) describe apparently plausible water output after a costly dispatch was omitted because its host pipeline wasn't created. [The pinned indirect path](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/draw.rs) records the failure then returns without executing. In a matched A/B, verify console/render resolution, shader ID, attempted/dropped/executed counts, pipeline failure reasons and output before comparing timings. If the deployed build never runs that shader, drop it as a hot target. Older water timings are not current L40S results.

## Benchmark validity: normal early server exit differs from timeout

[Victory's probe loop](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L1035-L1044) can ignore a successful `server_call.get(timeout=0)`, then keep sampling the disconnected stream or sending inputs until its deadline. Report normal server exit with a distinct reason, preserve artifacts, and stop probe actions. A mock should distinguish pending, successful early return and exception. This is not #53's decode-tail reporting or #59's camera frame freshness.

The [synthetic verifier](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L817-L881) also probes fixed frame coordinates. A 640×480 decoded frame makes some NumPy regions empty and can turn an incompatible fixture into an unexplained timeout. Fail explicitly on incompatible actual decoded dimensions and retain the current valid fixture. Do not scale only the pixel probes while leaving input/server coordinates fixed.
