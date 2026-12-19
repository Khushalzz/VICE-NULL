# Research :50 — separate legacy settles and real GPU barrier coverage

Six native Dot reviews checked 87 open PRs, closed search and prior ledger. VICE-NULL `e070c752fe785f789c555c4a5dd9e88d04c87204`; older public Mandy archive `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. Docs only; no real workload run or benchmark.

## Orange: two legacy Present settles report the same diagnostic reason

[Pinned PresentX](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/queue.rs) on the non-async, late non-free path can settle, release ready work, settle again, then use the fallback force policy. [Pinned host](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) tags both settles with the same reason and only some forced memory passes are individually logged. Separate old/new flight IDs, first and second settle, genuinely ready and forced counts by wait type and observed work/output parity. Confirm active route, and reject a timing gain if wait semantics or emitted work changed. Don't change force policy to improve an FPS number. Extends legacy release attribution in #84 rather than repeating the lock proposal.

## Green: a named buffer barrier can become a global UAV wait

[Pinned host-list barrier](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list.rs) may expand named buffer barriers to global waits because host copies can alias. [Pinned draw state](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/draw.rs), `wait_for_writes`, can merge repeated global waits only if no possible intervening UAV writer; list boundaries reset the proof. Historical comparisons did not show a clear wall gain. Count actual named-source→native emissions, skipped waits, possible writers and cuts before comparing required device intervals. Keep texture/depth-stencil twin synchronization and alias parity. Distinct from #77 clamp source scope, #68 backend split barriers and #81 compare list boundary.

## Blue: shared-reduction initialization is a correctness requirement

[Pinned LDS hoist](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-shader/src/emit/lds_init.rs) only transforms provable identity writes and matching atomics. [Historical water fixture](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) shows early return can skip the only initialization otherwise, causing stale/uninitialized data. The emitted group barrier protects the valid hoist; removing it is not a generic optimization. Bin exact warm shader hashes, exercise early-return and all-active cases on the relevant reduction, and include output and temporal parity; only attribute matched device intervals. Separate from #85 NaN guards, #81 bulk paired lowering and #94 mesh counts.

## VICE: a frozen compilation banner should not keep certifying progress

[Victory callback and probe loop](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L998-L1077) debounce positive compilation frames but only update/clear the active state as frames arrive. Frozen video after one positive banner can continue spending compilation extension and inhibit input. Treat fresh positive, fresh negative, and stale/unknown as distinct; cap extensions on recent monotonic evidence and don't send automatic input solely because stale evidence expired. Fixture freeze after one banner, continuously positive frames, and a valid negative after debounce. This is separate from #53 terminal age and #65 server early exit.

## Adversarial: reusing submission scratch need not move frame time

[Pinned `batch_kept`](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) already shares span walking and reuses empty batch capacity per thread. [Historical standing A/B](https://gitlab.com/FermataRest/mandy/-/raw/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) found no clear median improvement despite lower allocator work. Verify keeper hit/miss, producer thread, span counts and exact ranges, and measure only work overlapping the next required submit. Distinct from #23 range subtraction or #31 descriptor scratch. Do not extrapolate allocator samples into native frame savings.

## VICE: required encoder exit is not polled in both engine modes

[The server lifecycle loop](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L1295-L1328) polls child failures under the VKX branch. In ordinary Wine/Mandy, an exited FFmpeg can leave the game and outer loop alive without video until game exit or deadline. Check required encoder exit in both routes and report its return code while preserving normal requested-stop/already-ending precedence. Leave other child policies unchanged unless their contracts are established. Fake an active game and an encoder exiting nonzero in each mode; require a prompt failure rather than sleeping until deadline, and verify requested stop is still normal. Distinct from #49 video EOF parsing and #65 client early server exit.

Next: validate stage activation and emitted work with matched warmed traces; run client/server regression fixtures only when permitted.
