# Performance :30 — tell a full result buffer from too many in-flight lists

Six reviewers; 57 PRs checked. VICE-NULL main `e070c752fe785f789c555c4a5dd9e88d04c87204`, older Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`. No live measurements or runtime changes.

## Green: same wait label, different limiter

[Pinned host.rs](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/host.rs) has two `WHY_MOST` call sites. One enforces a limit on in-flight lists and can use exact relay waiting until the count is below the cap. The other checks `card_results_low` in late relay mode after prior send handling and calls settle when the packed compare-result cursor crosses its threshold. This is a low-water policy, not proof storage is exhausted. Cursor reset in relay depends on outstanding card plans reaching zero. Distinguish trigger, cursor units/capacity, in-flight plans and lists, previous handoff wait, actual settle, and eligibility/device idle. Compare similar list depth with little output-buffer pressure and high cursor occupancy below list cap. The check uses a strict greater-than; exact half is a negative edge case. Count sequential overlapping reasons once. Do not adjust thresholds or reuse unread result storage from a shared label alone. Distinct from #50 descriptor slots and #52 fetch accounting.

## Orange: budget accounting is not caller wall time

[Pinned pipeline wait](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/pipeline/make.rs) acquires its budget mutex before starting the timer and reacquires it after measuring. Charged elapsed is clipped to the budget, so the statistic is not a bound on a recorder's total wait. Capture reserve/refund, async promotion/ready wait, full caller time and first needed list. Compare already-made and denied/empty budget cases. Keep this separate from #66's masked variant that bypasses ordinary wait policy.

## Blue: do not infer a BAR gain from physical-window placement alone

[Title memory windows](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/crates/leonida-gpu/src/shadow.rs) have a separate optional GPU-visible placement path from #45's constant scratch. Historical [Mandy A/B](https://gitlab.com/FermataRest/mandy/-/blob/60f7dcd904cfc5874a1da62c4297a14e62bca74a/d3d12/docs/findings.md) showed no clean frame-time gain. Verify supported mode, actual placed windows, active reads and CPU fill cost before a new comparison; drop the lead if hot reads aren't host-backed or improvements shift cost to CPU/budget pressure.

## Verification: dimension changes can masquerade as decode failure

[Victory's frame callback](https://github.com/Khushalzz/VICE-NULL/blob/e070c752fe785f789c555c4a5dd9e88d04c87204/stream_client.py#L962-L1019) compares current arrays against old motion, banner, pending-input and saved-image baselines without requiring equal dimensions. A size change can raise before the new frame is published into probe state, and the outer read loop can treat that as reconnect or gap. Reset comparison state on a dimension change but publish the first new frame and preserve prior proof artifacts. Test different followed by stable dimensions and old-sample invalidation. This is separate from #59's narrow camera snapshot check.
