# 13:50 IST research: producer write visibility and texture landing

VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`; at least 100 open PRs in the connector's 100-result page, plus closed and targeted searches and the recent Activity/PR record. Six independent workers launched. Mandy is the pinned public reference, not verified as the deployed build. No runtime tests or benchmark runs.

## Orange: a completion write can be delayed by the rest of its host list

[Pinned Mandy list.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list.rs#L2673-2742) delays literal bottom-of-pipe writes to part completion. The source documents a same-frame depth-pyramid wait feeding meshlet culling; a later host-list command can delay this consumer even when no explicit guest fence wait appears in the sampled interval. The opt-in cut route requires queue cuts and a new list, then replays state: do not enable globally. Tag the exact write address/value/generation and corresponding wait, separately time the producer prefix, part end, actual visibility, first required compute list and GPU idle. Reject if only whole-list timing changes without earlier dependent work or if output parity fails; consider a targeted cut only when the gap is material.

## Green: offloading texture landing does not remove its mapping hold

[Pinned texback.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/texback.rs#L286-503) clones mapped readback bytes before handing them to the async writer. That writer still holds [the title-memory mapping read guard](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/watch.rs#L3932-4008) through tiling and ticket-checked write, while remap can take the write side; a separate worker does not remove that dependency. Queue replacement after cloning does not reduce the foreground clone. Trace clone bytes/time, writer route/fallback, lock holds and remap waits against the first required GPU submission on the same texture epoch. If the mapping wait overlaps, evaluate the existing overlapping-range guard only after proving alias coverage and ticket/range lifetime. Test disjoint, overlapping and invalidated ticket cases. Earlier lock waits were on different hardware; not a current FPS number. Distinct from generic readback buffer mapping #109.

## Blue: GPU breadcrumbs can move the reported GPU percentage without a clear frame gain

[Pinned Mandy DRED modes](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs#L2258-2285) distinguish breadcrumb and fault reporting. [Historical standing pairs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md#L974-978) had higher reported GPU busy with lightweight breadcrumbs than with fault-only diagnostics, but comparable mean frame times. [VKD3D-Proton also documents a separate backend breadcrumb mode](https://github.com/HansKristian-Work/vkd3d-proton/blob/master/README.md#breadcrumbs-debugging). Do not equate them or assume the deployed route. Verify which markers are actually emitted first; if active, compare a matched FG-off control with equal workload, split diagnostic GPU-pass time from required-submit time, and retain fault diagnostics when debugging instability. If treatment is inactive or pass parity shows no material timing change, drop it as a steady optimization.

## Adversarial: a known literal can bypass the CPU settle, not the flight ordering

[Pinned host.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs#L4728-4774) special-cases a pending literal with matching address, sufficient width and passing condition. Its consumer still queues behind that flight. An unknown overlapping write instead can settle and reread. Classify literal and unresolved cases before interpreting `WHY_VALUE`; no CPU settle is not proof of no GPU over-ordering. If the known-literal queue never has a meaningful delayed consumer behind an independent suffix, reject the cut hypothesis.

## Cross: separate benchmark logs can overwrite or merge

[Log collection](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L1393-L1399) gives two source directories the same basename-derived key; when both contain `play.log`, the later source can overwrite the first before packaging. [Client reconstruction](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_server.py#L1554-L1559) can also collapse distinct paths when replacing slashes with underscores. No evidence this happened in a real benchmark; make a source-namespaced or reversible encoding and test two same-basename sources and two slash/underscore collision paths across multiple chunks. Preserve per-stream ordering and avoid changing runtime log collection policy. No runtime patch is included.

## Patch review

Stale audio on reconnect was rechecked and is already recorded in #104 and #107. Clear the failed attempt's queued PCM and buffer depth only under the existing lock; a block already handed out cannot be recalled. Keep this as an atomic future code candidate rather than another report.

**Next:** use #47 with exact producer/consumer dependency identity; separate list suffix cost, CPU settling and queue readiness. Do not combine experimental switches before proving which stage accounts for the idle gap.
