# VICE//NULL

**Virtualized Interactive Cloud Execution**

*Beyond native execution boundaries.*

VICE//NULL is an independent experimental research project investigating interactive graphics execution, runtime compatibility and low-latency cloud gaming on virtualized GPU infrastructure.

Grand Theft Auto VI is the project's primary compatibility research workload. The broader objective is to understand and reduce the overhead of executing demanding graphics workloads outside their original platform, particularly inside constrained cloud containers.

> **Research preview:** Not a finished game port or a standalone emulator. The target is stable **30 real rendered FPS**; this has not yet been achieved in 3D gameplay. The repository does not distribute the game, proprietary runtime binaries or keys.

## Research objectives

- Enable interactive headless graphics execution on Modal GPU containers.
- Measure CPU submission, memory synchronization, GPU execution and presentation independently.
- Investigate compatibility limitations in Wine, gVisor and native Linux runtime paths.
- Preserve reproducible experiments, including failed approaches and negative results.
- Deliver low-latency video, audio and input to a Windows client.

## Progress

Historical measurements reported by the project on NVIDIA L40S:

| Runtime | Workload | Reported result |
| --- | --- | --- |
| VIctory | 3D gameplay, 960×540 | 1.3–3.7 FPS |
| Mandy / Leonida baseline | 3D gameplay | 3.2–3.8 FPS |
| Mandy / Leonida experimental | 3D gameplay, 1080p | 4.9–5.9 FPS |
| Native Linux nativ64 / VKX | Menus and loading, 1080p | 54–60 FPS; world entry blocked |

These runs are not controlled same-scene comparisons. Menu, decode and generated-frame rates must not be interpreted as actual gameplay rendering rates. Raw supporting logs are not yet included.

## Engineering findings

- **CPU-bound submission:** Mandy profiling reported approximately 25–36 ms of GPU work per frame, despite substantially longer total frame times.
- **Memory synchronization:** gVisor limits several kernel interfaces used by Wine; write-watch and copyback overhead remain significant.
- **Headless rendering:** Custom Vulkan WSI patches provide frame capture without a physical display or DMA-BUF presentation path.
- **Native execution:** A dedicated Vulkan presentation queue reduced observed VKX menu/presentation stalls. A device-loss fault at world entry remains unresolved.
- **Streaming:** A Windows client supports H.264 hardware decoding where available, stereo audio and keyboard/raw mouse forwarding.

See the [technical research record](research/TECHNICAL_REPORT.md) for the detailed measurements, nine optimization experiments, platform findings, screenshots and configuration reference.

## Architecture

```mermaid
flowchart LR
    A[External Windows runtime] --> B[Wine / VKD3D-Proton]
    C[External native Linux runtime] --> D[VKX]
    B --> E[Vulkan GPU execution]
    D --> E
    E --> F[Patched WSI capture]
    F --> G[H.264 encoding]
    G --> H[Windows streaming client]
    H -->|Keyboard and mouse| I[Input daemon]
    I --> A
    I --> C
```

The Wine-based and native Linux paths share the cloud streaming infrastructure. External runtime implementations are not bundled.

## Getting started

The intended first validation is an asset-free D3D12 smoke test, not a game launch. You need a Windows client, Python, a Modal account and available GPU compute. Cloud execution can incur charges.

From PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
modal token new
modal volume create victory-game-assets
$env:VI_CLOUD_BASE_IMAGE = "source"
$env:VI_CLOUD_PLAY_GPU = "T4"
$env:VI_CLOUD_ENCODER = "nvenc"
modal run stream_server.py --app-kind d3d12 --mode verify --duration 120 --frames 360
```

The source-built baseline image has not been independently validated since repository sanitization. See [release blockers](docs/RELEASE_BLOCKERS.md) before running. Existing `VI_CLOUD_*` settings, `vi-cloud-*` resource names and internal paths are intentionally retained for compatibility.

## Repository guide

| Location | Purpose |
| --- | --- |
| [research/](research/) | Technical findings and historical research record |
| [native/](native/) | WSI, Wine, gVisor and input integration |
| [vkx/](vkx/) | Experimental native Linux runtime integration |
| [experiments/](experiments/) | Rendering probes, cloud benchmarks and legacy experiments |
| [config/](config/) | Runtime manifests and environment configuration |
| [stream_server.py](stream_server.py) | Modal host and streaming server |
| [stream_client.py](stream_client.py) | Windows playback and input client |
| [stream_protocol.py](stream_protocol.py) | Streaming and authentication protocol |
| [docs/](docs/) | Release blockers, third-party notices and historical captures |

## Release status and roadmap

- [x] Cloud streaming infrastructure and compatibility patches archived
- [x] Historical benchmark summary and native runtime integration documented
- [ ] Recover and review original Mandy patches 01–08
- [ ] Publish sanitized benchmark evidence and experiment chronology
- [ ] Validate clean installation and automated smoke tests
- [ ] Complete licensing, security and redistribution review
- [ ] Reach stable 30 real rendered FPS in interactive 3D gameplay

## License and independence

Original project code is licensed under the [MIT License](LICENSE), subject to the separate terms of upstream components described in [third-party notices](docs/THIRD_PARTY_NOTICES.md). No affiliation with Rockstar Games, Take-Two Interactive, Microsoft, NVIDIA or Modal is implied.

Use only workloads and runtime components that you are authorized to possess and execute. Game assets, proprietary binaries, saves and credentials are not part of the project. Historical captures and third-party materials remain subject to redistribution review before public release.
