# Performance :00 — split cross-queue locking and speculative before-prune work

Six source reviewers. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204` (53 PRs checked); older public Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No current benchmarks or code changes.

## Orange: inline signal can extend a shared lock beyond its own queue

In [Lane::push_behind](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/queue/behind.rs), the lane mutex covers the same-queue scan and, when the queue is clear, the inline callback. That callback can enter [late_signal](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs), which takes the late-flight mutex in late mode, or run fence publication. Another queue may therefore wait on the global lane mutex, including while the inline signal is blocked in a nested lock. Separate acquisition, backlog scan, nested lock, publication, unlock and worker notify. An already-satisfied fence on an otherwise-empty queue uses the same push_behind lock/scan/notify with an empty callback, a clean control when unrelated backlog depth matches. Queued signals are a second control; an inline signal without late flights still isn't a zero-lock control. Pursue only held-lock time delaying a first eligible unrelated head during actual GPU idle, distinct from the fence fan-out measurement in #50. Preserve same-queue exclusion and signal ordering.

## Green: unchanged refreshes can be screened after serial watch work

[Batch::flush_all](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) prunes unchanged shadows early for smaller non-beside paths, but large/eligible beside paths can build ranges and call `ask_ahead` before workers discard unchanged refreshes. A high worker skip count does not prove the serial scan was cheap. Record mode, original vs. pruned ranges, actual kernel watch calls after journal decisions, unchanged skips, and first eligible submit while graphics is idle. Compare equivalent small non-beside and dirty-heavy cases. Reject if no kernel work is incurred or it isn't critical. Moving the cleanliness test is unsafe without equivalent watch/snapshot semantics; this is not #40's reset-gap side effect.

## Blue: current 1-D ticket cost is conditional, not historical census

[Pinned shader lowering](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-shader/src/emit/lower.rs) already selects a no-counter form for eligible 1-D workgroups; the separate ticket path also excludes 1-D. Before targeting entry synchronization, verify the staged hot shader IDs, group shapes, selected form, and final instructions. Do not disable tickets globally or assume a loop barrier is the same cost.

## Memory telemetry control

[Pinned host memory policy](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) queries DXGI segment budget and usage. Its idle timeout and keep policy use different bands; nominal physical memory or a missing/zero budget does not establish which path ran. Correlate measured local budget, the selected policy, identity of destroyed/recreated resources and reupload bytes with actual frame-critical work. The texture sweep also applies an independent app cap, which can select a finite target and sort idle candidates even when the DXGI budget looks healthy. Record both policy inputs, which won, and sweep cost separately from later same-resource recreation.
