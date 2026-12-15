# Release blockers

This copy is sanitized and ready to inspect locally. It is not yet a clean
public release. Resolve or explicitly accept each item below before
publishing a fork.

## 1. No licence for this code

There is no `LICENSE` file. The internal tree this was copied from had none
for the streaming code. The maintainer must choose a licence and add it
before any public release. Until then, treat the code as all rights reserved
and do not redistribute it. See `THIRD_PARTY_NOTICES.md` for components that
are fetched at build or run time; their licences are separate.

## 2. Game runtimes and game files are external (by design, still a blocker for those modes)

- `victory`, `leonida`, and `larp` need runtime builds from separate projects
  (`victory.exe`, `leonida.exe`, `larp.exe`) under `VI_CLOUD_ASSET_PARENT`.
  Those projects are not included and are not fetched by this code.
- Those modes also need `game_scarlett_master.exe` inside the
  `victory-game-assets` Modal volume. The filename is enforced by
  `game_executable()` in `stream_server.py`. The default `--game-path`
  (`GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe`) and the hard-coded
  save-profile folder name in the `larp` branch (`7952987A`) are specific to
  one title. A maintainer publishing this should consider changing the
  defaults to obvious placeholders and documenting the required layout in
  the README (the `--game-path` flag already allows any folder name).
- Never commit the game executable, game archives, saves, or shader caches.
  `.gitignore` covers the common shapes; review staged files before every
  commit.

## 3. Pinned binaries with no source or build instructions here

`cloud_runtime.py` pins these files by SHA-256 in `runtime_manifest.json`
when they are present. Missing files are now skipped with a warning, so the
`d3d12` and `vkcube` smoke modes can start without them, but the modes that
need them cannot run until you supply your own builds:

- `VIctory-NVIDIA/target/release/victory.exe` and
  `VIctory-NVIDIA/tests/fixtures/hle-probe/target/debug/hle_probe.dll`
  (from the separate VIctory project).
- `artifacts/bin/tests/*.exe` (Cargo test artifacts from that project). The
  internal packaging script that produced them was not copied: it hard-codes
  an author Modal profile and baseline image ID. Publish a sanitized
  version before claiming the pinned tests are reproducible.
- `artifacts/bin/imgui_dx12.exe` (needed by `--app-kind imgui`; no source in
  the internal tree this was copied from).
- `artifacts/bin/d3dcompiler_47.dll`, `dxcompiler.dll`, `dxil.dll`,
  `dxc.exe` (Microsoft shader compiler components; no source or download
  instructions in this repo, and redistribution terms must be checked with
  Microsoft's terms before bundling them in any image you publish).
- `leonida.exe` builds and the `larp-main-bin` folder (separate projects).

Two probe executables do have sources and a build script:
`victory_compat_probe` and `mesh_draw_probe` (`scripts/build_probes.ps1`,
sources in `experiments/rendering_probes/`).

## 4. Baseline image: source path is new in this copy and not Modal-validated

The internal launcher used a prebuilt baseline image that only exists in the
author's Modal account. This copy defaults to building the baseline from
source (`VI_CLOUD_BASE_IMAGE=source`, or an empty `baseline_image` in the
manifest) using the v1 launcher's source definition plus
`native/build_modal_runtime.sh`. That definition is real code from the
internal tree, but it was not re-run on Modal while preparing this copy
(launching jobs was out of scope). The first `d3d12` smoke run in your own
account is the validation step. If it fails, fall back to building the same
image from `native/build_modal_runtime.sh` characteristics and pin your own
image ID with `VI_CLOUD_BASE_IMAGE` or `runtime_manifest.example.json`.

## 5. Validation gaps carried over from the internal tree

Summarized from internal reports that were excluded from this copy (they
contain personal paths, Modal IDs, and proprietary file hashes):

- The `victory` title path decoded frames but the internal report recorded
  uniformly black frames and a crash during initialization. Treat
  `victory`/`leonida`/`larp` gameplay as not validated end to end.
- Tiamat started under Wine but stopped before rendering at a Winsock
  `IPV6_V6ONLY` query on a loopback socket; the optional loopback shim
  (`tiamat_loopback.py`) did not fix it in the internal validation.
- WebRTC was evaluated and not implemented: Modal forwards here are TCP/TLS,
  and there is no UDP media path without an external TURN server. The probe
  remains in `experiments/modal_probes/webrtc_probe.py`.
- No gamepad forwarding exists. Keyboard and mouse only.

## 6. Experiments need configuration before use

Files under `experiments/` are reference material, not turnkey tools. Before
running any of them, replace the placeholders `im-REPLACE-WITH-YOUR-IMAGE-ID`
and `your-modal-profile`, check hard-coded volume names and folder constants
at the top of each file, and confirm every path points at resources in your
own Modal account. The two volume-copy probes copy between Modal profiles;
only run them between workspaces you own. The legacy v1 tests write to
`artifacts/legacy/` and need their input paths edited. `game_validation.py`
imports helper names that no longer exist in the v2 client and will not run
against it as-is.

## 7. Provenance checks still owed

- `experiments/rendering_probes/sm66_*.h` are precompiled shader headers
  included by the mesh/compat probes. Confirm how they were generated and
  whether they may be redistributed before publishing them.
- Verify the licence of every component in `THIRD_PARTY_NOTICES.md`,
  especially anything you bake into an image that you then share.
- Publish sanitized validation evidence if you claim the internal results:
  metrics JSON redactions are fine, raw logs and captures usually are not.

## 8. Optional DLSS Frame Generation

- DLSS-G works only with user-supplied Streamline SDK DLLs in a local streamline/ folder (not redistributable, never committed). Without them the VI_WINESERVER_TREE switch and FSR frame generation still work; DLSS-G reports it did not start and presents normally.
- DLSS-G requires an RTX 40-series or newer GPU (optical-flow accelerator). Ampere cards (including RTX A6000) cannot run it.

## 9. Experimental `nativ64` / `vkx` path (world-entry `gpu.device_lost` open)

- Requires a user-supplied `nativ64-linux-1.6.1-x86_64.AppImage` placed in the `vi-cloud-nativ64-app` Modal volume (never committed). Optional `build_vkx32.py` rebuilds additionally require setting `VI_CLOUD_VKX_SRC_ZIP` to your local `linux-native` source archive.
- `native/patch_vkx_queue.py`, `WSI_VKX_PRESENT_QUEUE=1`, and `WSI_BYPASS_X11=1` fix WSI/submitter queue contention: Modal L40S sessions stream menus and loading cleanly at **54–60 FPS** (`run-ztsn_ugr` completed cleanly through frame `f31671`, `57.98 fps` reported at exit).
- **Open blocker entering 3D gameplay:** two recorded L40S sessions (`run-0p238lo_` at `f4031` and `run-10ndsio2` at `f8790`) failed on world entry with `gpu.device_lost` (`exit 1`) inside `vkQueueSubmit2` at `rec=34757` (`op[36..38] DrawInstanced`). `VK_EXT_device_fault` reported `INSTRUCTION_POINTER_FAULT` plus `READ_INVALID` on an unmapped device VA (`0x685850000` in `run-0p238lo_`, `0x67a980000` in `run-10ndsio2`; `va_history` had `0 ranges` ever reported over the faulting page), `root_table[0] desc[0] BUF` reported a past-view's-end offset, streaming-arena `IMG` views showed `arena_dev=0x0`, and logs accumulated `gpu.null_address_view` (`20,839` / `21,565`) and `gpu.null_table_push` (`14,372` / `28,513`) counts under `NATIV64_VKX_DESCRIPTOR_GUARD=off`. Leave this open until isolated in `vkx-native`; `Play-VKX.ps1` exposes `-GuardDescriptors` and `-VkxSet` for diagnostic toggles without code edits.
