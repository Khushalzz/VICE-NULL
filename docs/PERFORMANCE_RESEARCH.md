# Performance research

[Research overview](../README.md#research-pillars) · [Memory research](MEMORY_RESEARCH.md)

## L40S: a single-frame accounting example

![L40S frame breakdown](figures/l40s-frame-breakdown.svg)

| Quantity | Time |
| --- | ---: |
| Frame interval | 185.0 ms |
| GPU busy | 23.8 ms |
| GPU idle | 161.2 ms |
| Title handoff during GPU idle | 70.5 ms |
| Submission work during GPU idle | 90.7 ms |

The partition is 23.8 + 70.5 + 90.7 = 185.0 ms. GPU busy fraction is 23.8 / 185.0 = 12.86%; reciprocal frame interval is 5.41 FPS. Total submit-thread work was separately reported as 106.7 ms, including 16.0 ms overlapping GPU work. That overlapping time must not be added to the partition. Copyback work on other threads was reported at roughly 88 ms; it likewise cannot be added without a dependency/overlap analysis.

Source: historical project profiling summary, raw trace not yet in this repository. The values are not the same sample as the 185.1 ms screenshot in the README. The figure represents time attribution, not event ordering.

## Budget analysis

A 30 FPS cadence has a 33.33 ms frame budget. In isolation the measured 23.8 ms GPU service time corresponds to approximately 42 frames/s; no such gameplay rate was demonstrated. If that GPU time were unchanged and all components remained serialized, only 9.53 ms would remain for all other frame work. This conditional arithmetic motivates investigating the critical path and overlap rather than increasing GPU size alone.

Historical Mandy results: baseline 264.3–301 ms (3.2–3.8 FPS reported); experimental 169.1–202.3 ms (4.9–5.9 FPS). Workloads/scene complexity differ, so these are observed ranges, not a controlled A/B speedup. A reported 6.0 FPS sample is not a sustained rate.

## Measurement protocol

- Record the code/runtime revisions, GPU, CPU, driver, container, workload, resolution and all settings.
- Disable frame generation for actual rendered-rate comparisons; separately label decode and display cadence.
- Capture CPU submission, queue waits, GPU busy intervals, fence completion and copyback activity on a correlated timeline.
- Report sample size, warmup, median and tail frame times, failures and scene comparability.
- Classify disjoint time intervals separately from overlapping work. Do not treat the sum of all thread times as frame latency.
- Preserve raw sanitized traces and a repeatable extraction method. Use authorized or synthetic workloads.

Current status: historical summary and derived arithmetic only. No new measurement, profiler run or independently reproduced result was made in this documentation update.
