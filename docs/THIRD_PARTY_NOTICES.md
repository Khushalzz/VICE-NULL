# Third-party notices

No third-party binaries are included in this repository. The build and
runtime fetch the components below at pinned revisions. Each component keeps
its own licence; this file only records what is fetched and where the pin
lives so a maintainer can verify terms before publishing. Nothing here is a
licence grant for VICE//NULL itself (see `RELEASE_BLOCKERS.md` item 1).

## Fetched when the baseline image is built (`native/build_modal_runtime.sh`)

| Component | Pin in this repo | Fetched from |
| --- | --- | --- |
| NVIDIA CUDA base image | `nvidia/cuda:12.4.1-base-ubuntu22.04` in `cloud_runtime.py` | Docker Hub `nvidia/cuda` (NVIDIA container image terms apply in your account) |
| Vulkan-Headers | commit `d277a0a3cda9c682708c93279f0c72cd6b0ae3f3` | `github.com/KhronosGroup/Vulkan-Headers` |
| vulkan-wsi-layer | commit `cb898f876f39622700c3435b99006c2a99932913` (also `wsi_commit` in `config/runtime_manifest.json`), then patched by `native/patch_wsi.py` and `native/patch_wsi_capture_size.py` | `github.com/ginkage/vulkan-wsi-layer` |
| Wine (Proton build) | `proton-11.0-3` | `github.com/Kron4ek/Wine-Builds` release asset |
| DXVK | `3.2` | `github.com/doitsujin/dxvk` release asset |
| llvm-mingw (UCRT) | `20260908` | `github.com/mstorsjo/llvm-mingw` release asset |
| VKD3D-Proton | commit `71cae091b06571e51446cf2a937f0b04c237c04d` (also `vkd3d_commit` in the manifest), built with Meson `1.12.1` | `github.com/HansKristian-Work/vkd3d-proton` |

System packages installed with `apt` inside your Modal image (FFmpeg,
PulseAudio, X11/XTest libraries, Mesa Lavapipe when `VI_CLOUD_LAVAPIPE=1`,
and build tools) come from the Ubuntu archives and keep their own licences.

## Python dependencies (not vendored)

`requirements.txt` lists the launcher/player dependencies (`modal`, `PyAV`,
`PyQt6`, `numpy`, `Pillow`, `sounddevice`) with the versions this copy was
checked against. Install them from PyPI in your own environment; their
licences apply to your use.

## Not included, and why that matters

The separate game runtimes used by the `victory`, `leonida`, and `larp`
modes, the DXC/D3DCompiler files, and the pinned probe/test executables are
user-supplied (see `RELEASE_BLOCKERS.md`). If you choose to bundle any of
them into an image or release, verify redistribution rights first and add
the required notices here.

## Wine wineserver patch (native/wineserver-view-tree.patch)

Backport of upstream Wine commit 3217449b1f (`server: Store per-process` / `memory views in an rbtree`, Wine 11.23) onto ValveSoftware/wine 957ac7cfa4f. Wine is under the LGPL; the patch is included so the image build can compile a patched wineserver next to the stock one. See native/build_modal_runtime.sh.

## NVIDIA Streamline / DLSS (not included)

DLSS Frame Generation needs NVIDIA Streamline SDK DLLs (sl.interposer.dll, sl.common.dll, sl.dlss_g.dll, sl.reflex.dll, sl.pcl.dll) plus nvngx_dlssg.dll. These are NVIDIA proprietary binaries under NVIDIA licence (own use only): they are NEVER part of this repository. To enable DLSS-G on RTX 40-series and newer, obtain the Streamline SDK from NVIDIA yourself, place the DLLs in a streamline/ folder next to cloud_runtime.py, and the image build copies them in (see cloud_runtime.local_image). Without the folder, runs simply present without DLSS-G.

## Mandy optimization experiments (patches 01–08)

The [private Mandy archive](../patches/mandy/README.md) includes GPL-3.0-or-later Mandy-derived source diffs, with retained notices and [GPL text](../patches/mandy/LICENSE-GPL-3.0.txt). That material is not covered by the repository's root MIT grant. It includes adaptations referencing VIctory-SandBar, larp-amd, and Darner, which likewise declare GPL-3.0-or-later. Patch 08 references the Apache-2.0 Rust libdeflater/libdeflate-sys wrappers and MIT libdeflate C library, but vendors none of them. See [revisions, attribution and blockers](../patches/mandy/PROVENANCE.md); recovery for private review does not clear public redistribution.
