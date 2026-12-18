# Negative results and experimental case studies

These preliminary cases summarize historical findings from the [technical report](TECHNICAL_REPORT.md). Raw supporting logs have not yet been added. They are not independently reproduced conclusions.

| Investigation | Reported observation | Limitation / next evidence |
| --- | --- | --- |
| Wine synchronization acceleration | Fsync and ntsync did not engage in the tested gVisor environment. | Preserve syscall probes and startup logs; do not generalize to all hosts. |
| Direct CPU reads from mapped VRAM | Very slow CPU reads compared with cached system RAM in the tested configuration. | Preserve sizes, memory properties and timings; distinguish CPU reads from GPU DMA. |
| LarpCity pipeline cache | Small-file FUSE access stalled initialization; local archive staging helped startup. | World-transition failure remained; distinguish boot improvement from gameplay. |
| Coherent-set write filtering (patch 05) | Dropped writes and broke responsiveness. | Keep disabled; recover original patch and run evidence. |
| Native VKX presentation | Dedicated presentation queue improved menu/loading cadence, but 3D world entry still hit device loss. | Preserve fault logs and verify causal mechanism before proposing a fix. |
| Mandy performance | Pre-fix runs sat at `4.7–5.6 FPS` (`171–213 ms/frame`); fixing `WC_HEAP` section-backing (`Dec 18`) cut `merge_direct` (`295 ms → 0.00 ms`) and lifted L40S native gameplay to **`9.5–13.9 FPS` (`72.0–104.9 ms` median; `25.0 FG FPS` sampled with FSR3 FG)**, still below `30 FPS`. | Root cause of the `4095 MiB` `0x98b400000` miss was `XMemVirtualAlloc` skipping `try_section_alloc()` whenever `LEONIDA_EVENT_MEMORY=1` armed `wcdemand` (not a Wine 2 GiB cap; a production Wine probe passed `4095 MiB` `SEC_RESERVE`/`SEC_COMMIT`). Remaining `30 FPS` gap sits in `list::thin` + `bind` (`162–418 ms` thread sum), `VirtualProtect` (`38–61 ms`), and `~25–48 ms` title handoff. See [Dec 18 evaluation](../docs/RESIDENT_CONSUMER_AND_PERFEXP_EVALUATION.md). |
| Synchronous GPU consumer offload (`mandy-consumer-lab`) | Lifting `set_b_sample` to SM 6.6 DXIL compute elided `1.47 MB/frame` `WaterTarget` copyback, **but** regressed gameplay (`5.4 → 2.3 FPS` at `MIN_COUNT=1`, `3.2 FPS` at `MIN_COUNT=32`). | `375–391` synchronous `host.execute` fence round-trips/frame added `+266 ms`; `MIN_COUNT=32` hit `0` GPU launches and `11.4–120.3 ms` `ensure_cpu_readback()` stalls. Compute offload must be asynchronous and on the serial critical path. |

## Case-study template

For each experiment, preserve the hypothesis, implementation revision, test procedure, original evidence, result, rejected interpretations, safety/accuracy limitations and follow-up decision. A negative result is valuable when its tested conditions and measurement limits are clear.
