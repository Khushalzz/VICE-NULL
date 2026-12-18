# Experiments index

These files are shareable reference material from the internal tree. The main
setup in the repository root does not depend on anything here. Read
`../docs/RELEASE_BLOCKERS.md` first: several probes still contain placeholder
Modal image IDs (`im-REPLACE-WITH-YOUR-IMAGE-ID`), placeholder profile names
(`your-modal-profile`), or volume and folder constants you must point at your
own Modal account before running them.

Validation key: **Internal** means the author ran it on their own Modal
account and recorded the result in internal reports that are not included
here. **Not re-run** means this public copy was not executed on Modal during
preparation (launching jobs was out of scope). Python files here pass
`py_compile`; C/C++ probes were not compiled during preparation.

## Rendering probes (`rendering_probes/`)

Windows/D3D12 or Vulkan micro-probes for the compatibility questions behind
the streamer. Build the two marked MSVC probes with
`../scripts/build_probes.ps1` on Windows.

| File | What it tests | Needs | Validated |
| --- | --- | --- | --- |
| `victory_compat_probe.cpp` (+ `sm66_cs.h`, `sm66_ms.h`, `sm66_ps.h`) | SM6.6 D3D12 feature behaviour for the VIctory runtime path | MSVC, Windows SDK D3D12; run under Wine/VKD3D in Modal | Internal only; not re-run |
| `mesh_draw_probe.cpp` (+ `sm66_ms.h`, `sm66_ps.h`) | Mesh-shader draw path | MSVC; built by `build_probes.ps1` into `../artifacts/bin/` | Internal only; not re-run |
| `sm66_compute.hlsl`, `sm66_mesh.hlsl` | Shader sources for the precompiled `sm66_*.h` headers | DirectX shader compiler toolchain (not in this repo) | Reference only; provenance check owed (see blockers) |
| `readback_probe.cpp` | D3D12 readback timing/statistics fixture | MSVC | Internal only; not re-run |
| `section_alias_probe.cpp` | File-backed vs address-aliased section behaviour; includes `readback_probe.cpp` | MSVC `cl`; keep both files in this folder | Internal only; not re-run |
| `reverse_allocation.cpp` | Vulkan allocation reversal behaviour on Linux | Linux Vulkan headers/runtime (run in Modal) | Internal only; not re-run |
| `cross_page_fault_probe.c` | Page-boundary fault handling (Windows SEH and POSIX variants in one source) | MSVC or gcc, per target | Internal only; not re-run |

## Modal probes and benchmarks (`modal_probes/`)

Each is a standalone `modal run` entrypoint or helper. Running any of them
uses your Modal compute. Replace placeholder image IDs and profile names
first, and check the constants at the top of each file.

| File | What it tests | Needs | Validated |
| --- | --- | --- | --- |
| `probe_gpu_gaming.py` | Early GPU/Vulkan/ffmpeg/Wine capability check on a CUDA base image | Your Modal account | Internal only; superseded by the v2 launcher |
| `probe_x11_nvidia.py` | X11 dummy-driver display on NVIDIA Modal GPUs | Your Modal account | Internal only; superseded |
| `probe_sunshine_vulkan.py` | Sunshine-style Vulkan capture feasibility | Your Modal account | Internal only; superseded |
| `probe_egl_vgl.py` | EGL/VGL (VirtualGL) display path | Your Modal account | Internal only; superseded |
| `webrtc_probe.py` | Modal UDP/NAT reachability and audio capabilities for a possible WebRTC path. Conclusion recorded internally: forwards here are TCP/TLS only, so WebRTC needs an external TURN server. | Your Modal account; own baseline image ID | Internal only; media path not implemented |
| `xbox_probe.py` | Loads a self-built PE fixture through the VIctory console import resolver | VIctory runtime build + baseline image (uses `../cloud_runtime.py`) | Internal only; not re-run |
| `modal_l40s_vulkan_probe.py` | NVIDIA Vulkan driver query on one L40S | Your Modal account; own baseline image ID | Internal only; not re-run |
| `check_modal_image.py` | Prints the VKD3D-Proton commit baked into a baseline image | Your Modal account; own baseline image ID | Internal only; not re-run |
| `modal_bound_ssh.py`, `modal_relay_probe.py` | Small SSH/relay reachability checks used while building the rsync uploader | Your Modal account | Internal only; superseded by `../scripts/` |
| `modal_rsync_benchmark.py` | Compares one vs two SSH streams for volume uploads | `../scripts/modal_rsync_upload.py`, WSL rsync/ssh, your volumes | Internal only; not re-run |
| `modal_verified_volume_copy.py` | Verified file-by-file copy inside the `victory-game-assets` volume | Two Modal profiles you own; game volume | Internal only; handle with care |
| `modal_copy_mandy_state.py` | Copies play-state (caches, saves) between Modal workspaces | Two Modal profiles you own; play-state volume | Internal only; handle with care |
| `modal_build_mandy_perfexp.py` | Modal CPU (`cargo-xwin`) build of `mandy-perfexp` (`--profile play`); stages `artifacts/leonida-perfexp.exe` and `mandy-perfexp/d3d12/target/play/leonida.exe` | Separate Mandy source tree (`VI_CLOUD_ASSET_PARENT`) and `vi-cloud-rust-cache` | Internal only; not re-run |
| `modal_build_mandy_consumer.py` | Modal CPU (`cargo-xwin`) build of `mandy-consumer-lab` (`--profile play`) into `mandy-consumer-lab/target/play/leonida.exe` | Separate `mandy-consumer-lab` tree (`VI_CLOUD_ASSET_PARENT`) and `vi-cloud-rust-cache` | Tested Dec 18 (`8m 10s`, `30.96 MB` `play` exe) |
| `cross_page_modal_probe.py`, `readback_modal_probe.py`, `section_alias_modal_probe.py`, `reverse_allocation_modal.py`, `mesh_a100_probe.py`, `relay_batch_modal.py` | Modal runners for the matching `rendering_probes/` fixtures (fault, readback, section alias, reverse allocation, mesh draw on A100, relay batching) | Your Modal account; own baseline image ID; probe binaries from `rendering_probes/` | Internal only; not re-run |
| `mandy_a100_trial.py` | Bounded Leonida trial on A100-80GB (no NVENC, Xvfb present only), settings matched to an L40S run | Separate Leonida build + game volume; `VI_CLOUD_ENCODER=x264` path | Internal only; not re-run |
| `windows_warp_probe.py` | Runs Leonida on the WARP CPU D3D12 adapter in a bounded Modal sandbox | Separate Leonida build + game volume | Internal only; not re-run |

## Legacy v1 entry points (`legacy_v1/`)

The first-generation launcher and its phase tests. Kept for reference; the
v2 launcher in the repository root supersedes them. Internal validation
summary from the same period: the New Guy DX12 menu decoded through
VKD3D-Proton/WSI/NVENC, while Tiamat stopped before rendering at a Winsock
loopback query (see `../tiamat_loopback.py`).

| File | What it tests | Needs | Validated |
| --- | --- | --- | --- |
| `run_compat.py`, `victory_compat_suite.py` | v1 compatibility suite runner (all stages) | VIctory runtime tree + baseline image via `../cloud_runtime.py` | Internal only; superseded by v2 |
| `test_dxvk_vkd3d.py` | DXVK/VKD3D-Proton behaviour comparison | Modal GPU; edit the `artifacts/legacy/` paths first | Internal only; superseded |
| `test_phase1_2.py`, `test_phase5.py`, `test_wsi_shm.py` | Phased bring-up tests (WSI shared-memory present, phase gates) | Modal GPU; probe binaries; edit paths first | Internal only; superseded |
| `remote_display.py` | Separate X11/VNC remote-display demo on a T4 | Modal account only | Internal demo; unrelated to the game streamer |
| `game_validation.py` | v1 helper that drives Tiamat/New Guy and saves screenshot evidence | Imports helper names (`connect_tls`, `send_input`, `verify_rejected`) that no longer exist in the v2 `stream_client.py`; will not run against v2 as-is | Broken against v2; reference only |

## Related main-tree experiment

`../tiamat_loopback.py` is used by the main launcher's Tiamat mode. It
rewrites the Tiamat client's Winsock imports in a scratch copy to tolerate
the loopback `IPV6_V6ONLY` query. Internal validation still recorded Tiamat
stopping at that query, so treat the Tiamat mode as blocked, not validated.
