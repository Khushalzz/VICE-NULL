# Development journal

This is a preliminary chronological reconstruction, not a complete dated laboratory notebook. Entries are based on available project history and the [technical report](TECHNICAL_REPORT.md). Exact dates, run IDs and raw measurements must be reconciled with the creator's local archive.

| Phase | Investigation | Outcome |
| --- | --- | --- |
| 1 | Initial Xbox runtime compatibility exploration | Evaluated existing runtime approaches; set a 30 real rendered FPS target. |
| 2 | Cloud GPU bring-up | Investigated headless OpenGL/Vulkan and presentation constraints on Modal. |
| 3 | Streaming | Developed WSI frame capture, H.264 video, audio and keyboard/raw mouse transport. |
| 4 | Runtime initialization | Investigated gVisor fault classification and an asset integrity failure. |
| 5 | Runtime comparison | Evaluated VIctory, Mandy and LarpCity; reached 3D scenes in some runs. |
| 6 | Performance profiling | Identified CPU submission and memory synchronization as major reported costs. |
| 7 | Optimization experiments | Tested memory placement, readback, batching, affinity, audio, decompression and Wine changes. Patches 01–08 are not included yet. |
| 8 | Native Linux integration | Investigated nativ64/VKX; a dedicated presentation queue improved menu/loading cadence. |
| 9 | Current unresolved research | World-entry device loss in native VKX and slow actual gameplay in Mandy. |

## Archive plan

The complete sanitized history is intended for publication, including unsuccessful tests. Each future entry should record the date, code revision, hardware, workload/scene, configuration, hypothesis, measurement method, outcome, evidence path and limitations. Mark unverified recollections separately from recorded experiments.

The private development repository will remain the historical source archive. A fresh public repository is planned after the documentation, security and redistribution review. The public research journal is separate from the public Git commit history.
