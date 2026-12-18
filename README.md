# VICE//NULL — GTA VI Direct Cloud GPU Execution Research

[Reproduce the offline checks](reproducibility/README.md) | [Source and distribution review](docs/SOURCE_PROVENANCE.md)

**Virtualized Interactive Cloud Execution**

*Beyond native execution boundaries.*

![VICE//NULL project banner](docs/branding/vice-null.svg)

<p align="center">
  <a href="#research-pillars">Research</a> &nbsp;·&nbsp;
  <a href="#performance-research-showcase">Performance</a> &nbsp;·&nbsp;
  <a href="#architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#quick-start">Quick start</a> &nbsp;·&nbsp;
  <a href="docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md">Release audit</a>
</p>

![Historical progress: 6 FPS live 3D, 54–60 FPS menus/loading only, and unachieved 30 FPS real-rendered target](docs/figures/research-status.svg)

## Can GTA VI run on cloud infrastructure?

VICE//NULL investigates the technical feasibility of GTA VI (GTA 6) cloud execution, including runtime compatibility, GPU performance, memory synchronization and low-latency streaming. It is experimental research, not an available consumer cloud gaming service.

> [!WARNING]
> **EXPERIMENTAL RESEARCH — NOT A PLAYABLE CLOUD GAMING SERVICE**
>
> **Can I play GTA 6 on the cloud using VICE//NULL?** Not as a ready-to-use cloud gaming service. Historical experiments demonstrated limited 3D rendering below the 30 FPS target; they do not establish stable, independently reproducible gameplay. External runtime dependencies require authorized access and remain subject to the [security and redistribution audit](docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md).

## Project mission

VICE//NULL began with one question: **can unconventional execution be made possible?** It combines GTA VI compatibility research, cloud gaming infrastructure and low-level runtime engineering. Stable 30 real rendered FPS is a milestone, not the endpoint. The project will continue exploring execution, synchronization, graphics translation and performance boundaries.

**Research preview:** gameplay remains below the 30 FPS target; native VKX menu/loading results are not gameplay results. Measurements below are historical project-reported observations pending publication of their sanitized supporting logs. Public release is planned after a documentation, security and redistribution audit, not contingent on reaching 30 FPS.


Cloud gaming stack, Wine/gVisor compatibility shims, and dual-runtime launcher
for streaming **Grand Theft Auto VI (Xbox Series S/X)** and Direct3D 12 /
Vulkan workloads on **Modal GPU containers** to a low-latency Windows player
(NVENC/x264 H.264 video, PulseAudio stereo audio, XTest keyboard and raw mouse).

You supply your own legally obtained game assets, runtime binaries, and Modal
account. This repository contains the host launcher, Windows client, streaming
protocol, WSI/gVisor/wineserver native patches, and `nativ64`/`vkx`
integration — **no game executables, archives, keys, or proprietary DLLs**.


> Compatibility note: Existing `VI_CLOUD_*` environment variables, `vi-cloud-*` Modal resource names, and internal runtime paths are retained so existing configurations, volumes, and caches continue to work.

---

- [Measured GTA VI Results Across Runtimes & GPUs](#measured-gta-vi-results-across-runtimes--gpus)
- [Architecture](#architecture)
- [Platform Findings on Modal gVisor (`4.19.0-gvisor`)](#platform-findings-on-modal-gvisor-4190-gvisor)
- [Engineering Milestones & Patches (01–09)](#engineering-milestones--patches-0109)
- [Open Bottlenecks (L40S 30 FPS Gap)](#open-bottlenecks-l40s-30-fps-gap)
- [Quick Start](#quick-start)
- [Modes & Runtimes](#modes--runtimes)
- [Configuration & Toggle Reference](#configuration--toggle-reference)
- [Troubleshooting & Repository Layout](#troubleshooting--repository-layout)
- [Research history and contributions](#research-history-and-contributions)
- [License & Legal](#license--legal)

---

## Research repository map

| Directory | Scope |
| --- | --- |
| [`compatibility/`](compatibility/) | Runtime interoperability research and clearance boundaries |
| [`cloud/`](cloud/) | Cloud streaming infrastructure and component map |
| [`architecture/`](architecture/) | GPU, CPU, memory and synchronization research |
| [`benchmarks/`](benchmarks/) | Reproducible synthetic tests and historical evidence |
| [`patches/`](patches/) | Patch registry and license-verification requirements |
| [`research/`](research/) | Findings, methodology, development history and negative results |
| [`docs/`](docs/) | Technical documentation, diagrams and audit records |
| [`tests/`](tests/) | Independent offline automated validation |

This is an incremental organization of the private research archive, not a public-release sign-off. Existing source locations, launcher commands, screenshots and figures remain intact. The public export must contain only reviewed materials; see the [security and redistribution audit](docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md).

## Research pillars

![Three research pillars: runtime interoperability, interactive cloud streaming, and GPU/CPU/memory architecture](docs/figures/research-overview.svg)

| 01 / GTA VI compatibility | 02 / Cloud gaming | 03 / GPU & systems architecture |
| :--- | :--- | :--- |
| Console-runtime compatibility, Windows and native Linux execution paths, graphics API translation and fault diagnosis. | Headless GPU rendering, custom Vulkan presentation/capture, video and audio transport, low-latency playback and remote input. | CPU/GPU scheduling, DMA and ReBAR, memory coherence, page faults, synchronization and frame-time instrumentation. |
| [Runtime comparison](docs/RUNTIME_COMPARISON.md) | [Cloud architecture](docs/CLOUD_ARCHITECTURE.md) | [GPU architecture research](docs/GPU_ARCHITECTURES.md) |

This is an integration and experimental research project, not an independently authored GTA VI port. The external runtimes retain their own authorship. The project uses GTA VI as its flagship workload while investigating execution and performance constraints relevant to other graphics workloads.

## Performance research showcase

### Single-frame profiling — NVIDIA L40S

![Frame-time breakdown: 185.0 ms total, 23.8 ms GPU busy, 70.5 ms title handoff, 90.7 ms submission work during GPU idle](docs/figures/l40s-frame-breakdown.svg)

| Metric | Historical measured value |
| --- | ---: |
| Total frame time | 185.0 ms |
| GPU busy | 23.8 ms |
| GPU idle | 161.2 ms |
| Title handoff during GPU idle | 70.5 ms |
| Submission work during GPU idle | 90.7 ms |
| GPU busy fraction | 12.9% |
| Equivalent throughput for this frame | 5.4 FPS |

The three colored segments partition the reported frame interval without double-counting. GPU execution alone corresponds to approximately 42 frames/s if that service time were sustained without other overhead; this is **not** measured gameplay throughput or a validated achievable target. At 30 FPS the entire frame budget is 33.3 ms. CPU-side work and synchronization dominated the measured frame, so a faster GPU by itself would not resolve this observation.

### Memory research — reducing redundant copyback

![Reported copy_mapped total across ten frames fell from 771 ms to 152 ms after changed-page texture writeback](docs/figures/copyback-reduction.svg)

Changed-page writeback reduced the reported ten-frame cumulative copy_mapped time by **80.3%** (5.07× less time in that measured operation). This is not an end-to-end FPS improvement. Other experiments investigate GPU DMA, mapped VRAM, cached system RAM, page guards and producer/consumer synchronization.

> Evidence status: these are historical project-reported measurements. The 185.0 ms timeline is a distinct profiling sample, not the 185.1 ms screenshot row below. Raw traces and controlled repeat runs are pending recovery. No new runtime or GPU measurements were performed for these figures.

[Performance research](docs/PERFORMANCE_RESEARCH.md) · [Memory research](docs/MEMORY_RESEARCH.md) · [Optimization history](docs/OPTIMIZATION_HISTORY.md)

### Hardware coverage

| Hardware | Research focus / evidence |
| --- | --- |
| NVIDIA T4 · Turing | Headless rendering, early runtime bring-up and fault diagnosis. |
| NVIDIA A10 · Ampere | Mapped VRAM, menu/loading observations and memory placement. |
| NVIDIA A100 · Ampere | Mesh/compute probe, shader-cache build and CPU encoding trial; no saved gameplay FPS artifact. |
| NVIDIA L4 · Ada | Compatibility and opening-scene bring-up. |
| NVIDIA L40S · Ada | Main gameplay, CPU/GPU timeline, memory and presentation experiments. |
| NVIDIA H100 · Hopper | Short reported experimental allocation; primary trace pending recovery. |
| NVIDIA RTX PRO 6000 · Blackwell | Reported mesh-path GPU fault; not a general verdict on hardware capabilities. |
| Intel UHD 630 | Local Quick Sync client decoding context; not a successful local GTA VI renderer. |
| Intel Xeon / AMD EPYC | Host CPU placement, guarded-memory faults and synchronization. |

[Detailed hardware matrix and limitations](docs/GPU_ARCHITECTURES.md)

### Runtime coverage

| External runtime | Historical outcome |
| --- | --- |
| VIctory | Reached live 3D on L40S. |
| Mandy / Leonida | Reached live 3D; extensive submission and memory profiling. |
| LarpCity | Loading/cache improvements; world transition remained blocked. |
| nativ64 / VKX | 54–60 FPS menus/loading after WSI queue change; world-entry device loss unresolved. |
| AME | Source-level investigation and host capability probe; no validated gameplay run. |

[Compare runtime paths and current blockers](docs/RUNTIME_COMPARISON.md)

---

## Measured GTA VI Results Across Runtimes & GPUs

All gameplay runs below targeted Xbox Series S assets
(`game_scarlett_master.exe`) on Modal containers (`4.19.0-gvisor`). Compare
runtimes by **real rendered FPS / frame time** with frame generation **off** —
FSR Frame Generation and DLSS-G only multiply displayed frames.

| Runtime Track | GPU & Profile | Farthest Scene Reached | Rendered FPS / Frame Time | Key Finding / Status |
| --- | --- | --- | --- | --- |
| **VIctory** (`victory`) | `T4` (15 GiB, 960×540) | `Game Init` / Navigation UI | `16.9–18.1 FPS` decode (black/menu) | Caught missing AVX `0x7E` write classification in `gvisor_sigsegv_fix.c`; later hit System Init null abort under slow FUSE init. |
| **VIctory** (`victory`) | `L4` (32 GiB, 960×540) | Opening real-time scene (`5m 56s`) | Interactive boot; D3D12 harness `29.74 FPS` | Root-caused AMD `clzero` (`0f 01 fc`) misclassified as read fault under `watch` write-guards. |
| **VIctory** (`victory`) | `L40S` (45 GiB, 960×540) | **Live 3D prison scene** (`41.2 min`, `7,091` frames, `0` crashes) | **`1.3–3.7 FPS`** (`18,091 MiB` peak VRAM) | Dominated by `VICTORY_THIN` (`315.9 ms`) and `preparing` (`282.5–446.8 ms`); hung at frame `7,091` (`100%` GPU util). |
| **LarpCity** (`larp` `rc.3` / `main`) | `L40S` (64 GiB, 960×540) | Account picker / loading (`77,767 / 88,496` pipelines in `main`) | `25–30 FPS` overlay (`0` 3D frames) | Solved Modal FUSE `.bin` stall (`60k+` files → `/tmp/larp_local_cache` + tar) and DXR Tier 1.2 (`762 MB`); `rc.3` crashed at world transition (`Frame 967/1059`). |
| **Mandy** (`leonida` `play` thin-LTO) | `L40S` (64 GiB, 960×540 / `1080p`) | **Live 3D prison cell** (`5,558–5,670` draws/frame) & Diner cutscene | **`3.2–3.8 FPS`** (`264.3–301 ms` frame) | Proved **L40S GPU itself takes `25.0–36.1 ms`** (`~11–13%` busy) while CPU prep leaves the card idle `227–250 ms/frame`. |
| **Mandy** (`leonida` `perfexp`/`biggain`) | `L40S` (32–64 GiB, `1080p`, `24–32` vCPU) | **Live 3D prison & Gambit Bay waterfront** | **`9.5–13.9 FPS` native** (`72.0–104.9 ms` median; `25.0 FG FPS` sampled; up from `4.9–5.6 FPS`) | **2× breakthrough (`Dec 18`):** Fixed `XMemVirtualAlloc` skipping `try_section_alloc()` when `wcdemand` armed `WC_HEAP` (`4095 MiB`, verified via Wine probe): `merge_direct` dropped `4,148 calls (294.9 ms) → 0`, `GetWriteWatch` `82 ms → 0.3–0.7 ms`, `texback` `292 ms → 3.6 ms`, `landing` `113–124 ms → 8.9–19.6 ms`. Clean `256.8 s` (`1,680` frames, `0` stalls) at `24` vCPU/`32 GiB` (`FSR_FG=0`); remaining ceiling is `list::thin`+`bind`, `VirtualProtect`, and title handoff. See [Dec 18 evaluation](docs/RESIDENT_CONSUMER_AND_PERFEXP_EVALUATION.md). |
| **Mandy** (`consumer-lab`, `RESIDENT_GPU=1`) | `L40S` (64 GiB, `1080p`, `24–32` vCPU) | **Live 3D Gambit Bay waterfront** | **`2.3–3.2 FPS`** (`317–468 ms` frame) | SM 6.6 DXIL `set_b_sample` (`322–447` launches/frame) elided `1.47 MB/frame` `WaterTarget` readback, **but** `375–391` synchronous `host.execute` fence round-trips/frame added `+266 ms` (`MIN_COUNT=32` hit `120 ms` readback fallbacks). See [Dec 18 evaluation](docs/RESIDENT_CONSUMER_AND_PERFEXP_EVALUATION.md). |
| **`nativ64` / `vkx`** (v1.6.1 AppImage) | `L40S` (16–64 GiB, **`1080p60`**) | Menus & loading (`f31671`, `Shaders 3,578`, clean exit) | **`54–60 FPS`** (`17.2–18.6 ms`, `57.98 fps` at exit) | `NATIV64_VKX_PROVEN_PATHS=on` cleared `Xid 32`; `patch_vkx_queue.py` fixed `2.5–5.1 s` WSI stalls. **Open blocker:** world entry hits `gpu.device_lost` at `rec=34757` (see [blockers](docs/RELEASE_BLOCKERS.md#9-experimental-nativ64--vkx-path-world-entry-gpudevice_lost-open)). |

### Secondary Modal GPUs Tested

| GPU | Observed Result |
| --- | --- |
| **`A10`** (`32 GiB`) | Mapped VRAM verified with the Wine/VKD3D stack; `~30 FPS` sampled in menu/loading (`11` draws/frame). 3D gameplay FPS unmeasured. |
| **`A100-80GB`** (`32 vCPU`, `libx264`) | SM 8.0 mesh probe passed; Mandy compiled `144.2 MB` cold shader cache (`171.15` uncapped menu presents/s); no gameplay FPS artifact saved. Dual-GPU / NVLink does not accelerate Mandy's single-lane serial submitter. |
| **`RTX-PRO-6000`** (Blackwell, driver `620.70.10`) | Supports `VK_EXT_mesh_shader` and DLSS-G, but Mandy hits `Graphics Exception: Class 0000cec0` (`Xid 13` MMU fault) / `100%` GPU hang on `first bind stage="mesh"`. |

### Verified Progression Captures (`docs/screenshots/`)

All captures below are direct decoded frames streamed from Modal L40S containers (metadata stripped, zero host desktop chrome):

#### 1. VIctory (`victory`) 3D Boot

![VIctory 3D L40S](docs/screenshots/victory-3d-l40s.png)

**2.5 FPS** (`960×540`), opening scene (`41.2 min` session, `0` crashes before frame `7,091` after `clzero` write-fault fix)

#### 2. Mandy (`leonida`) Baseline 3D

![Mandy baseline prison](docs/screenshots/mandy-baseline-3d-prison.png)

**3.4 FPS** (`291.7 ms` frame, `5,614` draws, `GPU BUSY 31.3 ms`, `IDLE BEHIND US 227.5 ms`)

#### 3. Mandy (`perfexp` + `biggain`) 1080p

![Mandy 1080p waterfront](docs/screenshots/mandy-biggain-1080p-dock.png)

**5.4 FPS** (`185.1 ms`, `8,759` draws, `GPU busy 30.4 ms`, `VRAM 8.3 / 43.0 GB`, `Shaders ready`)

#### 4. Mandy 1080p Outdoor Gameplay

![Mandy 1080p 6 FPS](docs/screenshots/mandy-1080p-6fps-street.png)

**6.0 FPS** (`167.0 ms`, `7,373` draws, `GPU busy 26.3 ms`, `VRAM 8.1 / 42.9 GB`)

#### 5. `nativ64` / `vkx` Linux Native (`1080p60`)

![VKX 55 FPS 1080p](docs/screenshots/vkx-1080p-55fps-loading.png)

**55 FPS** (`18.2 ms`, `VRAM 5.09 / 43.7 GB`, `Shaders 1,128`, `L40S · 620.70.10`, menus & loading; world entry hits open `rec=34757` fault)

---

## Architecture

**Dual execution paths. Unified cloud delivery.**

VICE//NULL integrates two runtime approaches inside a headless Modal GPU container. The Windows-compatible route uses Wine/Proton and graphics API translation; the native Linux x86-64 route uses nativ64/VKX without Wine. Both reuse the project's presentation, frame capture, streaming and input infrastructure.

### Execution architecture

![Two execution paths: Xbox Series workload to Mandy / Wine / VKD3D-Proton or native Linux nativ64 / VKX, then Vulkan GPU and shared WSI capture](docs/figures/execution-architecture.svg)

**Path 01 — Windows runtime translation**

`Xbox Series workload → Mandy / Leonida (or VIctory / LarpCity) → Wine / Proton + VKD3D-Proton / DXVK → Vulkan → NVIDIA GPU`

Wine supplies Windows API and host services; VKD3D-Proton translates D3D12 graphics commands, while DXVK covers applicable older Direct3D APIs. They are complementary layers, not sequential graphics translators. The gVisor fault shim and optional wineserver backport address compatibility and synchronization overhead on this track.

**Path 02 — Native Linux x86-64**

`Xbox Series workload → nativ64-run / XMem → VKX → Vulkan → NVIDIA GPU`

This route avoids Wine, VKD3D-Proton and DXVK. The native WSI acquire-queue modification improved historical menu/loading cadence to 54–60 FPS, but 3D world entry still encounters device loss. It is not a validated gameplay port.

### Shared streaming and input architecture

![Separate video, audio and input transport channels between Modal and the Windows client](docs/figures/cloud-delivery.svg)

| Channel | Container → client / client → container |
| --- | --- |
| Video | Patched WSI → BGR0 FIFO → FFmpeg H.264 (NVENC / x264) → TLS :9100 → PyAV / Quick Sync or software decode |
| Audio | PulseAudio monitor → parec → 48 kHz stereo PCM → TLS :9101 → sounddevice (80 ms buffer cap) |
| Input | PyQt6 / Win32 RAWINPUT → TLS :9102 (TCP_NODELAY) → stream_server.py → persistent XTest daemon → active workload |

The diagrams describe architectural relationships rather than a literal call stack. Audio and input are independent of the video encoding pipeline. See [cloud architecture and component map](docs/CLOUD_ARCHITECTURE.md) for source locations and validation boundaries.

### How Each Layer Solves a Modal Container Constraint

1. **No `/dev/dri`, No `dma_buf`, No Real Monitor (`native/patch_wsi.py`, `patch_wsi_capture_size.py`):**
   - Probes confirmed `VK_EXT_external_memory_dma_buf = 0` across `T4`, `A10`, `L4`, `L40S`, and `RTX-PRO-6000`.
   - `patch_wsi.py` modifies `ginkage/vulkan-wsi-layer` (`cb898f87`) to render into `VK_IMAGE_TILING_OPTIMAL` swapchain images, copy out via host-visible staging, and write BGR0 frames directly to `WSI_RAW_PIPE` with `WSI_BYPASS_X11=1` (skipping redundant `XShmPutImage` + `XSync` round-trips into `Xvfb`).
2. **Eliminating `vkx` Queue Lock Contention (`native/patch_vkx_queue.py`):**
   - `vkx` does not expose `VK_KHR_external_semaphore_fd` (`WSI_NO_SYNC_FD=1`), so stock `wsi/swapchain_base.cpp` fell back to `GetDeviceQueue(device, 0, 0, &m_queue)` — submitting acquire fences onto `vkx`'s unsynchronized `queues_[0]` (`vk_submitter`) from the `gfx_present` thread, causing **2.5–5.1 s stalls** (`0.84 FPS`) and frame-97 deadlocks.
   - `WSI_VKX_PRESENT_QUEUE=1` reserves a spare family-0 queue index (`device_data.acquire_queue_index`) at `vkCreateDevice` time for WSI acquire signaling, raising `nativ64/vkx` menu/loading cadence to **54–60 FPS**.
3. **Fixing gVisor `SIGSEGV` Trap Misclassification (`native/gvisor_sigsegv_fix.c`):**
   - Under Modal `4.19.0-gvisor`, `SIGSEGV` arrives with `REG_TRAPNO == 0` and incomplete `REG_ERR`, breaking Wine's structured exception write-watch handler (`GetWriteWatch`) when `mprotect(PROT_READ)` pages fault.
   - Our `LD_PRELOAD` shim sets `REG_TRAPNO = 14` (`TRAP_x86_PAGEFLT`), reconstructs `REG_CR2`/`REG_ERR`, and decodes x86/VEX/EVEX store opcodes including AMD **`clzero` (`0F 01 FC`)**, `VEX 0x7E` (`vmovd`/`vmovq`), `VMASKMOV*`/`VPMASKMOV*`, `MASKMOVQ`/`MASKMOVDQU`, `CMPXCHG8B/16B`, `XSAVEC`/`XSAVES`, and `POP`.
4. **Rbtree `wineserver` (`native/wineserver-view-tree.patch`, `VI_WINESERVER_TREE=1`):**
   - Backports upstream Wine commit `3217449b1f` (Wine 11.23) onto Valve Proton `wine-11.0-g957ac7cfa4f` (`server/mapping.c`, `server/process.c`, `server/process.h`) to store per-process memory views in a red-black tree instead of a linear linked list, compiled alongside stock `wineserver` as `/opt/wine/bin/wineserver-tree`.
5. **Input Latency (`native/vi_input_daemon.c`, `stream_client.py`, `stream_server.py`):**
   - Uses a persistent XTest C daemon (`vi_input_daemon`), Win32 `WM_INPUT` raw relative mouse capture (`F8` / Right `Alt`), `TCP_NODELAY` on both ends of control TLS (`9102`), `1 ms` `select()` polling, `2 ms` client delta coalescing, and raised server delta bounds (`±4000 / ±2500`).

---

## Platform Findings on Modal gVisor (`4.19.0-gvisor`)

Verified by CPU-only and single-capability probes before spending GPU runs:

- **Wine Sync (`WINEFSYNC` / `WINEESYNC` / `WINENTSYNC`) Does Not Engage:** `__NR_futex_waitv` (`449`) returns `ENOSYS` and `/dev/ntsync` does not exist (`ENOENT`). Wine silently falls back to `wineserver: using server-side synchronization.` (~60–75 µs/roundtrip).
- **Kernel Write-Watch Unavailable:** `userfaultfd` (`ENOSYS`), `/dev/userfaultfd` (`ENOENT`), and `/proc/self/pagemap` (`ENOENT`) are unavailable; Wine uses `mprotect` + `SIGSEGV` (`16.8–52.4 µs` measured per fault).
- **gVisor `mm` Contention:** Synthetic multi-threaded `GetWriteWatch` + guard-merge stress (`640` faults across 8 threads) spikes to `538.6–565.7 ms` on Xeon 8480+ (vs `237.5 ms` on EPYC 7R13), while `10,250` dirty pages across `1.332 GiB` take `478.82 ms` (`450.38 ms` faults + `28.45 ms` `GetWriteWatch(RESET)`).
- **Syscall User Dispatch (AME):** `prctl(PR_SET_SYSCALL_USER_DISPATCH)` fails (`ENOSYS`) under gVisor.
- **PCIe / BAR1 Behavior:** `L40S` exposes `64 GiB` BAR1 (`nvidia-smi -q`), **however** CPU reads from `HOST_VISIBLE | DEVICE_LOCAL` VRAM over gVisor cost **`767.9–804.5 ms` for 4 MiB** vs **`0.66–0.88 ms`** in `HOST_CACHED` system RAM. Copyback readback must stage through `HOST_CACHED` RAM, not direct VRAM CPU reads.
- **Modal FUSE vs Local `/tmp` Cache:** Reading `60,627` small pipeline `.bin` files directly from Modal's FUSE mount stalled LarpCity (`45.18 s` directory walk, `106.8 s` frame 1). Restoring a single `.tar` into container `/tmp` cut warm startup to `16.35–24.69 s`.

---

## Engineering Milestones & Patches (01–09)

In addition to the launcher/streaming infrastructure in this repo, nine
experimental patches (`01–09`) plus changed-page `texback` (`LEONIDA_TEXBACK_PARTIAL`)
were prototyped on top of Mandy (`mandy-perfexp` / `mandy-biggain-exp`)
and Wine. Activation and validation vary. See the [private patch archive](patches/mandy/README.md) for original diffs, exact preimages and release blockers:

| ID | File / Area | Switch | Engineering Change & Measured Outcome |
| --- | --- | --- | --- |
| **Pre** | `leonida-gpu/texback.rs` | `LEONIDA_TEXBACK_PARTIAL` (default on) | Snapshots pre-tile title bytes and writes back only modified 4 KiB page runs instead of the whole `524 KiB` texture. Cut 10-frame `copy_mapped` sum **`771 ms → 152 ms`** (`4–224 KiB` landings). |
| **01** | `01-rebar-upload.patch` | `LEONIDA_REBAR_UPLOAD=1` | Places upload buffers ≥1 MiB directly in mapped `D3D12_HEAP_TYPE_GPU_UPLOAD` VRAM with RAM fallback (`≥1,920` buffers / `12–33 MiB` engaged in `run-1m7iepwa`). |
| **02** | `02-bench-skip-settle-reask.patch` | `LEONIDA_BENCH_SKIP_SETTLE_REASK=1` | Benchmark-only toggle skipping whole-range `settle_stale` re-asks (never triggered in tested `run-1m7iepwa` scene). |
| **03** | `03-texback-subpartial.patch` | `LEONIDA_TEXBACK_SUBPARTIAL=1` | Restricts linear-texture diff/writeback to producer-named subresource row ranges (`10/10` local `texback` unit tests pass; `0` linear hits on GTA VI textures). |
| **04** | `04-placed-no-refresh.patch` | `LEONIDA_PLACED_NO_REFRESH=1` | Omits redundant no-op refresh steps for in-place title copies. |
| **05** | `05-land-coherent.patch` | `LEONIDA_LAND_COHERENT=1` | Experimental coherent-set filter. **Keep OFF:** skips merges outside the 64 KiB coherent set by dropping writes rather than deferring (`57,216` dropped pieces in `run-7hoz87t0`, broke responsiveness). |
| **06** | `06-cpusets-affinity.patch` | `LEONIDA_CPUSETS_AFFINITY=1` | Translates Windows `SetThreadSelectedCpuSets` / `SetProcessDefaultCpuSets` (no-ops under Wine) into affinity masks. The original was feature-gated out of the play build; the later `kernel.rs` relocation was source-only at recovery. |
| **07** | `07-apu-async.patch` | `LEONIDA_APU_ASYNC=1` | Moves Opus decode + conversion off the title mixer thread into a bounded sharded pool (`try_send` fix eliminated a `State`-lock `SyncSender::send` queue deadlock found in Build 1). |
| **08** | `08-libdeflate-inflate.patch` | `LEONIDA_INFLATE_LIBDEFLATE=1` | Adds `libdeflate` fast-path inflate with `zlib-rs` fallback in `dstorage.rs` (after Darner PR-1005 audit; confirmed in binaries). |
| **09** | `native/wineserver-view-tree.patch` | `VI_WINESERVER_TREE=1` | **Built in this repo:** backports Wine `3217449b1f` per-process view rbtree onto Proton `wine-11.0-g957ac7cfa4f` (`native/build_modal_runtime.sh`). |

Additional launcher fixes landed directly in VICE//NULL:
- **Mandy Wine fixes & thread defaults:** `LEONIDA_PAGE_ASK=0` eliminates `30.1 ms` `K32QueryWorkingSetEx` walks; `VI_CLOUD_DRIVER_CACHE_TRIM=0` (default) skips 5× `~3,000`-call `VirtualQuery` sweeps (`73–132 ms` stalls) on 32–64 GiB containers; `VI_CLOUD_SUBRENDER_WORKERS=5` (default) preserves native async compute; `LARP` launcher bug (`leonida_console` `NameError`) and `LEONIDA_STREAMLINE_DIR` wiring fixed.
- **Streamline DLSS-G staging:** Conditional `/opt/vi-cloud/streamline` mount in `cloud_runtime.py` + `LEONIDA_FRAME_GEN=2..6` support (NVIDIA SDK DLLs never committed).
- **Manifest integrity fix:** Synced `runtime_manifest*.json` SHA-256 hashes for `native/build_modal_runtime.sh`, `native/gvisor_sigsegv_fix.c`, and `native/memory_fault_probe.c` after `fingerprint()` mismatch detection.

---

## Open Bottlenecks (L40S 30 FPS Gap)

- **Why Mandy caps around `4.9–5.9 FPS` (`169–202 ms`) on Modal L40S:**
  - **~70.5–87.7 ms pure title CPU/handoff gap:** Timeline tracing (`run-b8c3pvnd`) proved the submit thread (`608`) waits on title worker chains (`584 -> 580 -> 292 -> 844/852`), including `98–126 ms` unspanned stretches inside game workers `844`/`852` before submission begins. Even deleting the entire submission lane still hits an `~105–150 ms` ceiling (`<2×` speedup).
  - **Serial submission (`queue::behind`) & copyback relay (`~98–114 ms`):** `~3,548 / 4,220` refreshes copy nothing; `~14.5k` descriptor tables re-hash (`TABLES_UNCHANGED` judging stopped after untracked heap writes); `5,251 / 5,380` landed copyback pieces fault through guarded title views vs `129` via fast alias (`run-7lrw0lj_`).
- **Why `nativ64 / vkx` stops at world entry (`54–60 FPS` menus → `gpu.device_lost`):**
  - Eliminating Wine removes all Wine/gVisor `GetWriteWatch`/submission tax, pushing menus and loading to `54–60 FPS`, **but** entering 3D world hits `VK_EXT_device_fault` `INSTRUCTION_POINTER_FAULT` + `READ_INVALID` at `rec=34757` (`op[36..38] DrawInstanced`). See full diagnostic details in [docs/RELEASE_BLOCKERS.md](docs/RELEASE_BLOCKERS.md#9-experimental-nativ64--vkx-path-world-entry-gpudevice_lost-open).

---

## Quick Start

### One-command local setup

From the repository root with Python 3.11+ (Python 3.12 x64 recommended for Windows):

```sh
python scripts/setup_environment.py
```

This creates or reuses `.venv`, runs offline tests, checks historical readback arithmetic, and lists the runtime catalog. No package downloads, Modal account, GPU, game assets or external runtimes are required. On Linux/macOS use `python3` if necessary and install your distribution's Python venv support if missing.

For the Windows launcher/player dependencies, explicitly opt in to downloads:

```powershell
python scripts/setup_environment.py --client
```

The client option installs pinned top-level dependencies from PyPI using wheels, checks dependency consistency and imports, but does not authenticate or launch a workload. Missing wheels or failed checks stop setup. Transitive dependencies are not fully locked. See [environment setup](docs/ENVIRONMENT_SETUP.md) for details and limitations.

### Optional cloud smoke test (may incur charges)

On Windows 10 or 11, after client setup, run the following separately only if you intend to authenticate and start resources in your own Modal account:

```powershell
.\.venv\Scripts\Activate.ps1

modal token new
modal volume create victory-game-assets

$env:PYTHONUTF8 = "1"
$env:VI_CLOUD_BASE_IMAGE = "source"
$env:VI_CLOUD_PLAY_GPU = "T4"
$env:VI_CLOUD_ENCODER = "nvenc"

modal run stream_server.py --app-kind d3d12 --mode play --fullscreen
```

The first run builds the baseline image in your own Modal account (`cuda:12.4.1`
+ `native/build_modal_runtime.sh`). If `--app-kind d3d12` streams and responds
to keyboard/mouse input, the full host → encoder → TLS → player path works.

---

## Modes & Runtimes

`--app-kind` selects the target inside the container:

| Mode | Runtime Stack | Game Assets Required? |
| --- | --- | --- |
| `d3d12` | Embedded interactive D3D12 smoke test (`stream_server.py`) | No |
| `vkcube` | Native Vulkan smoke test | No |
| `victory` | VIctory runtime (`VIctory-NVIDIA/target/release/victory.exe`) | Yes — your build + game in `victory-game-assets` |
| `leonida` | Mandy runtime (`d3d12/target/play\|diag\|release/leonida.exe`, selected by `VI_CLOUD_MANDY_CHANNEL`) | Yes — your build + game in `victory-game-assets` |
| `larp` | LarpCity runtime (`larp-main-bin` or `larp-rc3`, `VI_CLOUD_LARP_CHANNEL`) | Yes — your folder + game in `victory-game-assets` |
| `nativ64` | Linux-native `vkx` via `.\vkx\Play-VKX.ps1` | Yes — `nativ64-linux-1.6.1-x86_64.AppImage` (`vi-cloud-nativ64-app`), saves (`vi-cloud-play-state`), game in `victory-game-assets` |

`--mode` selects execution style: `play` (interactive PyQt6 window), `verify`
(headless `d3d12`/`vkcube` capture), or `victory-check` (headless capture +
metrics/logs under `artifacts/`). Pass `--record-play` with `play` to save
screenshots, `server-metrics.json`, and runtime logs.

### Launch Commands

**Smoke test (`d3d12`):**

```powershell
modal run stream_server.py --app-kind d3d12 --mode verify --duration 120 --frames 360
```

**Mandy (`leonida`) on Modal L40S (`1080p`, Streamline optional):**

```powershell
$env:PYTHONUTF8 = "1"
$env:VI_CLOUD_PLAY_GPU = "L40S"
$env:VI_CLOUD_MANDY_CHANNEL = "perfexp"
$env:VI_WINESERVER_TREE = "1"
modal run stream_server.py --app-kind leonida --mode play --record-play --width 1920 --height 1080 --fps 30 --bitrate-kbps 16000 --duration 1800
```

**Linux-native `nativ64 / vkx` (`1080p60`):**

```powershell
.\vkx\Play-VKX.ps1 -Check                 # Offline preflight only (no GPU started)
.\vkx\Play-VKX.ps1 -Fullscreen            # Launch nativ64/vkx player on L40S
.\vkx\Play-VKX.ps1 -GuardDescriptors      # Toggle NATIV64_VKX_DESCRIPTOR_GUARD=on
```

Use `-Prepare58` on `vkx/Play-VKX.ps1` to pre-compile shaders (`vkx/prepare_vkx.py`)
into the `vi-cloud-vkx-shaders` volume before starting `play`, and pass `-VkxSet`
for comma-separated `NATIV64_VKX_*` diagnostic flags.

**Standalone Windows Player & Controls:**

- `F11`: toggle fullscreen · `F8` or Right `Alt`: lock/unlock raw mouse · `Esc`: unlock + `release_all` · `F9`: toggle HUD (Mandy runtime also binds `F1` settings, `F3` stats overlay, `F4` trainer).
- Keyboard & mouse only (no gamepad forwarding). Standalone connect: `$env:VI_CLOUD_STREAM_TOKEN="<token>"; python stream_client.py --video HOST:9100 --audio HOST:9101 --input HOST:9102 --mode play --fullscreen`.

---

## Configuration & Toggle Reference

See [config/vi-cloud.env.example](config/vi-cloud.env.example) for a template.

### GPU Presets (`VI_CLOUD_PLAY_GPU`)

| GPU | Default vCPU (`VI_CLOUD_PLAY_CPU`) | Default RAM (`VI_CLOUD_PLAY_MEMORY`) | Timeout | Recommended Encoder (`VI_CLOUD_ENCODER`) |
| --- | --- | --- | --- | --- |
| `T4` (default; `L40S` in VKX mode) | 8 | 32 GiB | 1200 s | `nvenc` |
| `A10` | 16 | 32 GiB | 3900 s | `nvenc` |
| `L4` | 32 | 32 GiB | 3900 s | `nvenc` |
| `L40S` | 24 | 64 GiB | 3900 s | `nvenc` |
| `RTX-PRO-6000` | 32 | 64 GiB | 3900 s | `nvenc` |
| `A100-80GB` | 32 | 64 GiB | 3900 s | `x264` (`A100` lacks NVENC) |

### Environment Variables

| Variable | Effect |
| --- | --- |
| `VI_CLOUD_BASE_IMAGE` | `source` (default, builds from `native/build_modal_runtime.sh`) or your own prebuilt Modal image ID |
| `VI_CLOUD_ASSET_PARENT` | Parent folder holding `VIctory-NVIDIA/`, `mandy-*/`, `larp-*/`, `artifacts/bin/` |
| `VI_CLOUD_REGION` | Comma-separated Modal region selector (e.g., `ap-south`, `us-east`) |
| `VI_CLOUD_ENCODER`, `VI_CLOUD_LAVAPIPE`, `VI_CLOUD_STALL_TRACE` | Video encoder (`nvenc`/`x264`), Mesa Lavapipe CPU fallback (`1`), or WSI stall tracing (`1`) |
| `VI_CLOUD_MANDY_CHANNEL`, `VI_CLOUD_LEONIDA_EXE`, `VI_CLOUD_LARP_CHANNEL` | Select `leonida.exe` (`next`/`exp`/`perfexp`/`consumer`/`prev`, or explicit exe path override) or `larp` (`main`/`rc3`) channel |
| `VI_WINESERVER_TREE` | `1` switches to `/opt/wine/bin/wineserver-tree` (rbtree view patch) |
| `VI_CLOUD_CONSOLE`, `VI_CLOUD_RESOLUTION`, `VI_CLOUD_RENDER_SCALE`, `VI_CLOUD_OWN_UPSCALER` | Console target (`series-s`/`series-x`), internal resolution, scale (`1` default), title upscaler (`0`/`1`) |
| `VI_CLOUD_LAND_THREADS`, `VI_CLOUD_THIN_THREADS`, `VI_CLOUD_SUBRENDER_WORKERS`, `VI_CLOUD_DRIVER_CACHE_TRIM`, `VI_CLOUD_ASK_EARLY` | Mandy thread & memory-trim tuning (`VI_CLOUD_SUBRENDER_WORKERS=5`, `VI_CLOUD_DRIVER_CACHE_TRIM=0` by default) |
| `VI_CLOUD_VKX`, `VI_CLOUD_VKX_BASE_IMAGE`, `VI_CLOUD_VKX_SRC_ZIP`, `VI_VKX_DESCRIPTOR_GUARD`, `VI_VKX_SET` | Linux-native `nativ64/vkx` launcher, base image/source rebuild (`vkx/build_vkx32.py`), and `NATIV64_VKX_*` overrides |

> **Frame generation note:** `LEONIDA_FSR_FRAMEGEN=1` (paired with `LEONIDA_FIDELITYFX_DIR=Z:\opt\vi-cloud\larp\bin\fsr`) and NVIDIA DLSS-G (`LEONIDA_FRAME_GEN=2..6`, requiring RTX 40-series+ and user-supplied SDK DLLs in git-ignored `streamline/`) are **mutually exclusive**.

---

## Troubleshooting & Repository Layout

| Path | Role |
| --- | --- |
| `stream_server.py` | Modal launcher & in-container video/audio/input streamer (`d3d12`, `vkcube`, `victory`, `leonida`, `larp`, `nativ64`). |
| `stream_client.py`, `stream_protocol.py` | PyQt6/PyAV/sounddevice Windows player (`h264_qsv` decode, raw mouse, Annex-B TLS framing). |
| `cloud_runtime.py`, `config/runtime_manifest*.json` | Wine/VKD3D Modal image assembly, checksums, and Wine environment setup. |
| `vkx/` | Linux-native `nativ64 / vkx` runner (`Play-VKX.ps1`, `vkx_runtime.py`, `prepare_vkx.py`, `build_vkx32.py`, `vkx_preflight.py`). |
| `native/` | Image build script (`build_modal_runtime.sh`), WSI capture/queue patches (`patch_wsi.py`, `patch_vkx_queue.py`, `patch_wsi_capture_size.py`), `gvisor_sigsegv_fix.c`, `wineserver-view-tree.patch`, `vi_input_daemon.c`, `memory_fault_probe.c`. |
| `scripts/` | Resumable Modal rsync game uploader (`upload-game-to-modal.ps1`) and VS probe builder (`build_probes.ps1`). |
| `experiments/` | Archived v1 harnesses, rendering probes, and Modal gVisor/GPU microbenchmarks (reference only). |
| `docs/` | [RELEASE_BLOCKERS.md](docs/RELEASE_BLOCKERS.md), [RESIDENT_CONSUMER_AND_PERFEXP_EVALUATION.md](docs/RESIDENT_CONSUMER_AND_PERFEXP_EVALUATION.md), [THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md), and sanitized progression captures (`docs/screenshots/`). |

- **No video / checksum error:** Confirm `STREAM_READY` and `TUNNELS` appear; check `config/runtime_manifest.json` pins (`VI_CLOUD_OPTIONAL_MISSING` warnings are expected when external runtimes are absent).
- **Audio or input issues:** Confirm `INPUT_DAEMON_READY` in host output; press `F8` (or Right `Alt`) to capture raw mouse; `Esc` / unfocus sends `release_all`.

---

## Research history and contributions

**Project creator & AI-assisted developer:** [Khushalzz](https://github.com/Khushalzz).

This project was developed with substantial AI assistance. ChatGPT, Antigravity, Muse Ember, Codex and a ChatGPT dot have been involved in discussions, implementation workflows, debugging, analysis or documentation. The [AI contribution record](docs/AI_CONTRIBUTIONS.md) identifies reported roles and separates confirmed repository work from attribution still awaiting evidence.

The project intends to publish its complete sanitized research history, including unsuccessful experiments. See the [development journal](research/DEVELOPMENT_JOURNAL.md), [negative results and case studies](research/NEGATIVE_RESULTS.md) and [technical record](research/TECHNICAL_REPORT.md).

External contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for scope, evidence requirements and disclosure guidelines.

## License & Legal

Own code in this repository is licensed under the MIT License ([LICENSE](LICENSE)).
Third-party builds fetched into Modal images (`Wine`, `wineserver` rbtree patch,
`DXVK`, `VKD3D-Proton`, `vulkan-wsi-layer`, `Vulkan-Headers`, CUDA base image,
FFmpeg/PulseAudio) retain their upstream licences — see
[docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md) and
[docs/RELEASE_BLOCKERS.md](docs/RELEASE_BLOCKERS.md) before redistributing built images.

## Source integration

[Variant catalog and offline workflow](runtimes/README.md) · [Public inclusion boundary](runtimes/public-inclusion.json)

**Source integrated — compilation and execution not independently validated.** This status applies to the separate private workspace. The public checkout contains the integration tools and metadata. Runtime implementations require separately authorized inputs. [Existing distribution concerns](docs/SOURCE_PROVENANCE.md) remain open for the historical patches and images.
