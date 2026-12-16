# Optimization history

[Research overview](../README.md#research-pillars) · [Negative results](../research/NEGATIVE_RESULTS.md)

This is an indexed reconstruction of historical experiments. The original detailed patch table remains in the README. An experiment being described as built or enabled does not mean it improved performance; the recovered 01–08 diffs are now in the [private Mandy archive](../patches/mandy/README.md), separate from Wine patch 09.

| ID | Area | Historical result / limitation |
| --- | --- | --- |
| Pre | Changed-page texture writeback | Reported 771 → 152 ms cumulative copy_mapped over ten frames |
| 01 | ReBAR upload | Large buffers used mapped VRAM with fallback; observed activation, not isolated speedup |
| 02 | Skip redundant settle re-ask | Benchmark-only path did not trigger in the reported scene |
| 03 | Texture subresource partial writeback | Reported local unit tests passed; no relevant linear texture hits in the reported title run |
| 04 | Placed-buffer refresh | Avoid no-op refresh; independent performance effect not established |
| 05 | Coherent-set filtering | Incorrectly dropped writes; broken responsiveness, keep disabled |
| 06 | CPU-set affinity | Added mapping to host thread affinity; build feature-gating correction reported |
| 07 | Asynchronous audio processing | Reported bounded worker queue deadlock correction; isolate effect before claiming frame improvement |
| 08 | libdeflate fast path | Reported compiled integration with fallback; isolated speedup not established |
| 09 | Wine view-tree backport | Actual [patch](../native/wineserver-view-tree.patch) present; upstream commit 3217449b1f, applicable license and attribution retained |

## Repository-owned integration work

Presentation/capture changes, dedicated native WSI queue, gVisor fault classification, input forwarding, launcher wiring and manifest integrity changes are described in the main README and linked source files. Preserve upstream attribution and separate integration work from runtime authorship.

## Evidence recovery workflow

Recovered all eight numbered diffs and the later 06 relocation. [Provenance](../patches/mandy/PROVENANCE.md) records the source fingerprints, apply checks, historical evidence and unresolved upstream ancestry. For each patch distinguish implementation, activation, correctness, isolated performance and combined-run results. Do not publish materials with unresolved redistribution rights. See [audit](SECURITY_AND_REDISTRIBUTION_AUDIT.md) and [issue #8](https://github.com/Khushalzz/mandy-cloud/issues/8).

The history remains incomplete. This recovery did static apply checks only; no runtime switches were enabled, no new binaries were compiled, and no runs were launched.
