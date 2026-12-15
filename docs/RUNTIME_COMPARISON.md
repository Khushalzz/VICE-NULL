# Runtime comparison

[Research overview](../README.md#research-pillars) · [Performance research](PERFORMANCE_RESEARCH.md)

VICE//NULL integrates independent runtime projects and compares their behavior under the same general cloud streaming architecture. It does not claim authorship of those runtimes or an independent console-to-PC port. All numerical results below are historical reports, not newly reproduced benchmarks.

| Runtime | Execution / graphics path | Farthest reported result | Open question |
| --- | --- | --- | --- |
| VIctory | Windows-compatible runtime, Wine, VKD3D-Proton/Vulkan | L40S live 3D, 1.3–3.7 rendered FPS | Submission overhead and later hang |
| Mandy / Leonida | Windows-compatible runtime, Wine, VKD3D-Proton/Vulkan | L40S baseline 3.2–3.8 FPS; experimental 4.9–5.9 FPS | Title-worker handoff, serial preparation, copyback |
| LarpCity | Windows-compatible alternative path | Account picker/loading; no reported live 3D in the recorded L40S trials | World-transition crash; startup cache optimization is not gameplay |
| nativ64 / VKX | Linux-native runtime and Vulkan graphics translation | 54–60 FPS in menus/loading after presentation fix | Repeated world-entry device loss; no validated 3D gameplay FPS |
| AME | Separate native Linux direction, source-level investigation | Host syscall-user-dispatch probe reportedly unavailable under tested gVisor | Build and execution feasibility not established |

## What belongs to this repository

- Integration and streaming host/client code, presentation and capture patch scripts, gVisor compatibility shim, probe fixtures and the Wine rbtree backport.
- Runtime launch and diagnostic plumbing plus experiments and historical results.
- External runtime source trees and binaries are not included. Mandy patches 01–08 still need recovery and provenance review; see [optimization history](OPTIMIZATION_HISTORY.md).

## Fair comparisons

Record exact runtime revision, GPU/CPU, driver, host, workload/scene, resolution, frame generation state, run length, rendered-frame counts and failures. Compare loading to loading and 3D to 3D. Decode rate, menu presents and frame-generated display cadence are not rendered gameplay FPS. Different scenes and revisions limit cross-run speedup claims.

The native track's loading cadence is an important integration result, but does not demonstrate that the Wine track's gameplay bottlenecks have been solved. [Release blockers](RELEASE_BLOCKERS.md) documents the unresolved fault and independent source-image validation gap.

## Evidence to recover

Original build manifests, versioned runtime logs, actual scene-matched traces, test configuration and crash reports with redistribution clearance. The current private README and [technical report](../research/TECHNICAL_REPORT.md) are the available historical summaries. Older release-blocker validation notes describe earlier runs and should not be treated as a new independent reproduction.
