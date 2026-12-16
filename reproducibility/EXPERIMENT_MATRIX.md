# Evidence by experiment

R0 means insufficient evidence. R1 means a historical observation. R2 needs the exact configuration and dependencies. R3 needs a reproducible build with authorized inputs. R4 requires independently validated execution and R5 independently validated results. Grades apply to the named scope only.

| Scope | Grade | Evidence and next control |
| --- | --- | --- |
| Offline packet framing | R3 | Python 3.11 standard library. Repeat on a separate machine with the same payload. |
| Readback arithmetic | R3 | [Ten samples](../results/historical/readback.csv) and [checker](../benchmarks/check_readback.py). Grade covers arithmetic only. |
| L40S GPU readback | R1 | Paired staged and mapped reads. Rebuild a standalone probe using the [protocol](../benchmarks/READBACK.md). |
| H100 and RTX PRO 6000 memory | R1 | CPU write, submit/wait and verification workload. Separate from staged DMA. |
| T4, L4, A10, A100 | R1 | [Device records](../docs/GPU_ARCHITECTURES.md). Distinguish display tests, opening scenes, menus and mesh capability probes. |
| Mandy and VIctory | R1 | Heavy 3D windows, CPU submission, protection faults, copyback and stalls. Missing per-run binary attestations and scene replay. |
| Wine view lookup and server synchronization | R1 | Historical timing and fallback observations. Repeat with independent process and mapping counts. |
| FSR generation and simulation pacing | R1 | Record real presents, generated presents, decoded frames and simulated seconds separately. |
| LarpCity and VKX | R1 | Startup, presentation and world entry failures. Loading rates exclude gameplay. |
| AME | R1 | Native initialization failure. Require a supported host before timing. |
| Donor-only proposals and unobserved toggles | R0 | No attributable local performance result. |

For future tests record immutable build identity, flags, CPU model and quota, RAM limit, driver, scene, warm-up, sample count, error state and latency percentiles. Keep failures. Never aggregate different workloads into one speedup.
