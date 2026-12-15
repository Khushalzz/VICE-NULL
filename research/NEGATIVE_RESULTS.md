# Negative results and experimental case studies

These preliminary cases summarize historical findings from the [technical report](TECHNICAL_REPORT.md). Raw supporting logs have not yet been added. They are not independently reproduced conclusions.

| Investigation | Reported observation | Limitation / next evidence |
| --- | --- | --- |
| Wine synchronization acceleration | Fsync and ntsync did not engage in the tested gVisor environment. | Preserve syscall probes and startup logs; do not generalize to all hosts. |
| Direct CPU reads from mapped VRAM | Very slow CPU reads compared with cached system RAM in the tested configuration. | Preserve sizes, memory properties and timings; distinguish CPU reads from GPU DMA. |
| LarpCity pipeline cache | Small-file FUSE access stalled initialization; local archive staging helped startup. | World-transition failure remained; distinguish boot improvement from gameplay. |
| Coherent-set write filtering (patch 05) | Dropped writes and broke responsiveness. | Keep disabled; recover original patch and run evidence. |
| Native VKX presentation | Dedicated presentation queue improved menu/loading cadence, but 3D world entry still hit device loss. | Preserve fault logs and verify causal mechanism before proposing a fix. |
| Mandy performance | Optimized runs remained below the 30 FPS gameplay objective. | Different scenes confound direct comparison; gather controlled frame traces. |

## Case-study template

For each experiment, preserve the hypothesis, implementation revision, test procedure, original evidence, result, rejected interpretations, safety/accuracy limitations and follow-up decision. A negative result is valuable when its tested conditions and measurement limits are clear.
