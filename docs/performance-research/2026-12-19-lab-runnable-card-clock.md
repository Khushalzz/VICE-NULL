# Performance :30 — distinguish scheduling delay from device starvation

Six reviewers; VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`, 34 PRs checked, older Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No benchmark or runtime change. The older source is not verified as the staged build.

## P430-I1: the older card clock cannot directly measure Orange or device utilization

The [older card clock](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) starts an idle interval when its CPU watcher wakes, acquires the lock and observes the latest private queue fence. A new submit can precede that observation and erase a short empty interval. It closes the interval after the CPU sends work, not at the next GPU instruction. A queue blocked on a dependency can also have work queued while the device is idle. The reported title bucket is the residual after subtracting submission work from this observed interval, not measured title CPU. This is a different issue from the tail stamp in [#41](https://github.com/Khushalzz/VICE-NULL/pull/41).

In one matched trace, align last actual GPU execution, fence notification/CPU observation, next eligible host submit, dependency release and next actual GPU execution. Classify an empty queue separately from a queued-but-blocked queue, and do not treat unclassified time as title CPU. First verify the staged build uses this estimator.

## P430-O1: runnable delay vs. blocked or on-core title work

[Thin worker code](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/list/thin.rs) contains an off-default replay-worker parking mechanism explicitly intended to test historical title wake-to-run delay. Current affinity or Wine priority mapping cannot be inferred from flags. Record title-producer and submission-lane thread IDs, [scheduler wake and switch records](https://docs.kernel.org/trace/events.html), on-core service, worker residency on eligible CPUs and any observed cgroup throttling. Join them to first in-order eligible submit and real device idle. Count runnable while off-CPU separately from lock/fence sleep, and do not add overlapping worker time. Only test an effective parking change if the runnable loss is material; drop it if recording-ready latency replaces the gain or native median/p95 fails to move.

## P430-G1: an unresolved bake gate is not necessarily an actual GPU wait

[Host execution](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) can submit a bake producer, let a helper wait for device completion, execute a CPU callback and then signal a gate that the next list depends on. The existing gate timer starts after the helper fence wait, and an unresolved gate at CPU submission can still resolve before the device reaches it. [The pinned feature](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/draw.rs) is off by default and older experiments did not show a material median gain. Check actual bake/gate activity first; then correlate producer fence completion, callback, signal and dependent native wait. Reject if inactive or confined to warmup. Preserve slot lifetimes and ordering.

## P430-B1: whole transfers may dominate even with delta uploads implemented

In [shadow.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/shadow.rs), eligibility guards route some transfers to 4 KiB delta logic and others to whole copies or a different diff path. Measure bytes by eligibility outcome and copy-plus-hash GPU execution time before proposing a change. If delta already dominates or no transfer work blocks the frame, drop it. First-use and coherence rules are not optional.

## Review guard for #43

The [null-event fence path](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/fence.rs) starts a finite deadline after pre-drain and settlement. Deleting pre-drain could move legitimate producer time inside that deadline and return failure, even if dependencies remain correctly ordered. Test a delayed same-queue producer and signal plus a truly unrelated negative control; prove cross-queue independence from fence lineage, not queue ID alone.
