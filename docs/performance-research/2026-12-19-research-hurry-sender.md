# Research :50 — distinguish queue scans and sender handoff delays

Six reviewers; 60 open PRs checked. VICE-NULL `e070c752fe785f789c555c4a5dd9e88d04c87204`; older Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No runtime changes or benchmarks.

## Orange: ready-queue scan overhead can outlive a hurry

[Pinned thin replay](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list/thin.rs) sets process-wide `EVER_HURRIED` once a hurry is requested. Later workers search for urgent entries under the same READY lock used by title enqueue. A nonempty queue with no urgent job can require a full search; front hits short-circuit and deep removal adds its own cost. Compare equal queue depth before first hurry, after it with no current hurry, and with a first-position hit. Tag title enqueue acquisition separately from the WORDS pool (#52) and require overlap with GPU idle on the first required list. This is not #46's delay *after* urgent enqueue. Don't reset the latch without preserving publication/wake races.

## Green: a wait on sender progress can still hold the submission lock

[Pinned host.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) waits for published-to-sent progress under the outer submission serialization lock. Condvar waiting releases the counter mutex, not the outer lock; the sender advances completion after actual published send work. Trace publication, sender pickup, host send completion, counter advance, waiting caller and any other blocked caller separately. Screen actual sender activation, equal counters and no frame-critical overlap. This is not the descriptor drain itself (#54) or result-buffer pressure (#67). Preserve serialization and ordering when designing any change.

## Blue: cross-buffer coherence work is not ordinary upload bandwidth

[Pinned cross-copy path](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host/cross.rs) copies necessary bytes to keep a GPU reader coherent with the last aliased writer. [Historical Mandy results](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) did not show a clear device-time loss despite extra submit CPU work. Start from existing copy/byte/submission counts; separate CPU writer lookup from execution of the cross list and require a necessary consumer dependency. Do not disable correctness to improve the metric.

## VICE audio output handle cleanup

[The audio launcher](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L246-L273) may create a RawOutputStream but fail to start it, losing the handle without explicit close. Normal teardown's stop may also raise before close. This is separate from TLS closure in #57. Mock successful construction then failing start, and separately failing stop; ensure exactly one attempted close per acquired handle and keep disabled-output behavior.

The [control receive loop](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L166-L190) can receive complete newline-delimited acknowledgements and then hit EOF before parsing them. Drain complete records first, then use the existing reconnect cleanup and discard any incomplete tail. Test one complete reply plus a partial line followed by EOF, with exactly one handler invocation. This is not ping expiration (#66) or the framed-video delimiter in #69.
