# Negative results and experimental case studies

These preliminary cases summarize historical findings from the [technical report](TECHNICAL_REPORT.md). Raw supporting logs have not yet been added. They are not independently reproduced conclusions.

| Investigation | Reported observation | Limitation / next evidence |
| --- | --- | --- |
| Wine synchronization acceleration | Fsync and ntsync did not engage in the tested gVisor environment. | Preserve syscall probes and startup logs; do not generalize to all hosts. |
| Direct CPU reads from mapped VRAM | Very slow CPU reads compared with cached system RAM in the tested configuration. | Preserve sizes, memory properties and timings; distinguish CPU reads from GPU DMA. |
| LarpCity pipeline cache | Small-file FUSE access stalled initialization; local archive staging helped startup. | World-transition failure remained; distinguish boot improvement from gameplay. |
| Coherent-set write filtering (patch 05) | Dropped writes and broke responsiveness. | Keep disabled; recover original patch and run evidence. |
| Native VKX presentation | Dedicated presentation queue improved menu/loading cadence, but 3D world entry still hit device loss. | Preserve fault logs and verify causal mechanism before proposing a fix. |
| Mandy performance | Optimized runs remained at `4.7–5.4 FPS` (`184.9–212.5 ms/frame`), well below the 30 FPS gameplay objective. | `TABLES_UNCHANGED` (~37% reuse) and `XMEM_SECTION_ALLOC=1` (`~2.2k–2.4k` `merge_beside` calls) reduced background worker load, while `settles` sat at `0.0 ms`; `4095 MiB` `0x98b400000` still failed section backing live under Wine (`2,853–3,031` `merge_direct` calls, `956 ms kernel + 1,042 ms user` CPU/frame), and frame time remained pinned by `85.5–108.6 ms` serial submit (`GetWriteWatch`, `flight_writes`, refresh flushes, `PASSES_AHEAD`) and `46.4–75.6 ms` title handoff. See [Dec 18 evaluation](../docs/RESIDENT_CONSUMER_AND_PERFEXP_EVALUATION.md). |
| Synchronous GPU consumer offload (`mandy-consumer-lab`) | Lifting `set_b_sample` to SM 6.6 DXIL compute elided `1.47 MB/frame` `WaterTarget` copyback, **but** regressed gameplay (`5.4 → 2.3 FPS` at `MIN_COUNT=1`, `3.2 FPS` at `MIN_COUNT=32`). | `375–391` synchronous `host.execute` fence round-trips/frame added `+266 ms`; `MIN_COUNT=32` hit `0` GPU launches and `11.4–120.3 ms` `ensure_cpu_readback()` stalls. Compute offload must be asynchronous and on the serial critical path. |

## Case-study template

For each experiment, preserve the hypothesis, implementation revision, test procedure, original evidence, result, rejected interpretations, safety/accuracy limitations and follow-up decision. A negative result is valuable when its tested conditions and measurement limits are clear.
