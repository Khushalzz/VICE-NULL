# Performance :30 — measure descriptor exhaustion, fence wakes, and terminal freezes

Six reviewers, 40 PRs checked. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`; older public Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No compiled changes or staged benchmarks.

## Green: descriptor capacity can put a global settle in front of a ready submit

[Pinned host.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) `table_slots` tries allocation, GPU-completed reclaim, then `wait_for_slots`. The fallback can settle submitted flights under the submission lock. This is different from descriptor construction (#14/#15) or a title directly requesting a synchronous fence wait (#43). First check that diagnostics are active and that `dynamic_wait_line` shows real exhaustion and global settles. Correlate those waits with lock ownership, an otherwise-ready submission, and real device idle. Treat successful immediate or early reclaim as controls. Do not disable the settle as a performance workaround: this can reject a table and drop draws. Historical device timings do not transfer.

## Orange: the fence log marks entry, not publication

In [fence.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/fence.rs), `set` emits the timeline marker before acquiring its waiter lock and before release-storing the new value. Satisfied event handles are signaled under the lock; the address wake follows. A null-event address waiter can also observe the new value via its bounded wait/poll without the final wake. Split entry-to-lock, lock-to-store, satisfied-event fanout, address wake, and title runnable-to-running, then join to the next blocked submit. Compare zero event waiters, the same number of unsatisfied and satisfied waiters, and lock-free value reads. This is not evidence that the entire entry-to-wake span delays the title.

## Blue: match crash-diagnostic instrumentation across comparisons

[Pinned Mandy](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) can enable DRED breadcrumbs or fault information, and [vkd3d-proton](https://github.com/HansKristian-Work/vkd3d-proton/blob/v3.2/README.md#debugging-device-lost) documents its separate marker path. Do not infer one from the other. Record effective mode, observed markers and build in the matched trace before comparing GPU work. Reject as an explanation if the modes match or markers are inactive. Keep crash diagnostics unless intentionally isolating the observer cost in a separate agreed profiling run.

## Client FPS output can conceal a final freeze

[The decoder](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L299-L318) updates rolling FPS and frame-gap counters only when another frame arrives. [The HUD](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L695-L722) hides stale rate, but the [stored play metrics](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L787-L795) and other verification writers can still report the old rate without a final gap. A synthetic test of 60 frames at 30 Hz followed by five seconds of silence and stop can show HUD zero while JSON still says about 30 and records no intervening long arrival gap. Keep timestamped last-active decode rate if useful, and add terminal frame age plus decoded count divided by the full measurement interval. These are not guest-native or display FPS.

## Another timing guard: “passes-ahead wait” includes inline recording

In [queue.rs::ahead_of_frame](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/queue.rs), the timer starts before examining state. A not-started state can run list recording on the submission lane; only an in-progress state waits on the condition variable. The historical “wait” bucket is not proof the lane slept. Split inline record, actual condition-variable sleep, and fast-ready cases on one matched trace, then link each to the first required send and actual execution. Mandy's submission-room threshold likewise counts its software lane, not native driver queue fullness. Count a frame gap once and leave ambiguous intervals unassigned.
