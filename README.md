# VI-Cloud

Stream a Windows game running on a Modal GPU container to a player on your own
Windows machine — video, audio, keyboard, and mouse included.

You bring two things: your own legally obtained game files, and your own Modal
account. This repository contains the host launcher, the streaming path, the
Windows player, and the build scripts. It contains **no game files** and no
game runtimes.

- **TOC:** [Quick start](#quick-start) · [How it works](#how-it-works) ·
  [Modes](#modes) · [What you need](#what-you-need) ·
  [GPU and encoder options](#gpu-and-encoder-options) ·
  [Frame generation and upscaling](#frame-generation-and-upscaling) ·
  [Launch](#launch) · [Configuration reference](#configuration-reference) ·
  [Troubleshooting](#troubleshooting) · [Performance notes](#performance-notes) ·
  [Repository layout](#repository-layout) ·
  [License and legal](#license-and-legal)

**Work through the [smoke test](#1-smoke-test-first-no-game-files-needed)
before bringing your own game.** Experiments live in
[`experiments/`](experiments/README.md) and are not part of the setup flow.

## Quick start

On Windows 10 or 11, from the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

modal token new
modal volume create victory-game-assets

$env:PYTHONUTF8 = "1"
$env:VI_CLOUD_BASE_IMAGE = "source"
$env:VI_CLOUD_PLAY_GPU = "T4"
$env:VI_CLOUD_ENCODER = "nvenc"

modal run stream_server.py --app-kind d3d12 --mode play --fullscreen
```

The first run builds the baseline container image in your Modal account and
takes longer than later runs. If the smoke test window opens and responds to
input, the whole path works; then see [Launch](#launch) for your own game.

## How it works

1. `stream_server.py` is the launcher. Its local entrypoint (`main`) starts one
   Modal function, `run_stream_server`, on the GPU type you select.
2. In the container, Wine runs the game through VKD3D-Proton and a patched
   Vulkan WSI layer (`native/patch_wsi.py`, applied by
   `native/build_modal_runtime.sh`). Instead of a real window, the layer
   writes raw frames to a FIFO.
3. FFmpeg encodes that FIFO (`h264_nvenc` by default, or `libx264`).
   Audio comes from a PulseAudio null sink (`vi_audio.monitor`, 48 kHz
   stereo) fed by Wine's PulseAudio driver. A persistent XTest daemon
   (`native/vi_input_daemon.c`) injects keyboard and mouse events.
4. Video, audio, and control travel over three TLS connections forwarded by
   Modal (ports 9100, 9101, 9102), authenticated with a per-session token the
   launcher generates.
5. `stream_client.py` is the Windows player: a fullscreen PyQt6 window with
   Intel QSV hardware decode when available (software H.264 fallback), audio
   playback with a bounded jitter buffer, raw-mouse capture, and keyboard and
   mouse forwarding. The launcher opens the player for you in `play` mode.

```mermaid
flowchart LR
    subgraph Home["Your Windows machine"]
        P["stream_client.py<br/>player (PyQt6)"]
    end
    subgraph Modal["Modal container (your account)"]
        W["Wine + VKD3D-Proton<br/>your game"]
        F["FFmpeg<br/>h264_nvenc / libx264"]
        D["XTest input daemon<br/>native/vi_input_daemon.c"]
        W -->|"raw frames (FIFO)"| F
    end
    P -->|"keyboard + mouse (9102)"| D
    D --> W
    W -->|"game audio (PulseAudio sink)"| F
    F -->|"video (9100) + audio (9101)"| P
```

## Modes

`--app-kind` selects what runs in the container. Start with `d3d12`.

| Mode | What it is | Game files needed? |
| --- | --- | --- |
| `d3d12` | Built-in interactive D3D12 harness (source embedded in `stream_server.py`) | No — smoke test |
| `vkcube` | `vkcube` from the baseline image | No |
| `tiamat` | Tiamat, downloaded at run time from its pinned GitHub release | No (known issue, see experiments) |
| `newguy` | New Guy (itch.io, UE5 DX12) | `NewGuy-DX12.zip` under your asset folder |
| `imgui` | `imgui_dx12.exe` demo | Yes — binary not in this repo, see [blockers](docs/RELEASE_BLOCKERS.md) |
| `victory` | Separate VIctory runtime | Yes — your build + your game exe in the volume |
| `leonida` | Separate Leonida (Mandy) runtime | Yes — your build + your game exe in the volume |
| `larp` | Separate Larp runtime | Yes — your build + your game exe in the volume |
| `nativ64` | Linux-native `vkx` runtime via `Play-VKX.ps1` | Yes — your `nativ64` AppImage + game files in Modal volumes |

`--mode` selects how a run behaves: `play` (interactive, opens the player),
`verify` / `game-check` / `victory-check` (headless, saves frames and metrics
under `artifacts/`, exits on its own).

## What you need

### Your machine

- Windows 10 or 11, 64-bit.
- Python 3.11. Dependencies: `python -m pip install -r requirements.txt`
  (`modal`, `PyAV`, `PyQt6`, `numpy`, `Pillow`, `sounddevice`).
- A Modal account. Create a token with `modal token new` and select your
  profile with `--profile`, `MODAL_PROFILE`, or the Modal default. Every
  command runs against your account and uses your compute.
- Optional, only for the upload helper in `scripts/`: a WSL2 Ubuntu distro
  with `rsync` and `openssh-client`.
- Optional, only to rebuild probe executables: Visual Studio 2022 with the
  C++ x64 tools (`scripts/build_probes.ps1` finds them with `vswhere`).

### Modal side (created in your account)

- Volume `victory-game-assets` must exist before the first run:
  `modal volume create victory-game-assets`. The `victory`, `leonida`, and
  `larp` modes read your game executable from this volume.
- Volumes `vi-cloud-play-state` (and `vi-cloud-lavapipe-state` when
  `VI_CLOUD_LAVAPIPE=1`) are created automatically and hold per-session save
  and cache state.
- The baseline image builds in your account on first use. With the committed
  `runtime_manifest.json` (`baseline_image` empty), the launcher builds it
  from source: `nvidia/cuda:12.4.1-base-ubuntu22.04` plus
  `native/build_modal_runtime.sh`, then layers PulseAudio, `libxtst`, the
  input daemon, and the SIGSEGV shim. Set `VI_CLOUD_BASE_IMAGE` to an image ID
  in your own account to reuse a prebuilt image instead. See
  `config/vi-cloud.env.example`.

### Files you supply (never committed)

| Mode | Files you must supply |
| --- | --- |
| `newguy` | `NewGuy-DX12.zip` under `<VI_CLOUD_ASSET_PARENT>/artifacts/game-validation/`. The launcher reads its hash locally and fetches the current download URL from itch.io. |
| `imgui` | `artifacts/bin/imgui_dx12.exe` (no source in this repo) |
| `victory` | A `victory.exe` build at `VIctory-NVIDIA/target/release/victory.exe` under `VI_CLOUD_ASSET_PARENT`, plus your game executable in the volume |
| `leonida` | A `leonida.exe` build (`d3d12/target/play|diag|release/leonida.exe` in a `mandy-next` tree by default; `VI_CLOUD_MANDY_CHANNEL` selects `next`, `exp`, `perfexp`, `prev`), plus your game executable in the volume |
| `larp` | A Larp binary folder (`larp-main-bin` by default; `VI_CLOUD_LARP_CHANNEL` selects it), plus your game executable in the volume |
| `nativ64` | A `nativ64-linux-1.6.1-x86_64.AppImage` uploaded to the `vi-cloud-nativ64-app` Modal volume, populated save slots under `vi-cloud-play-state`, plus your game files in `victory-game-assets` |

For `victory`, `leonida`, and `larp`, the game path inside the volume must end
in `game_scarlett_master.exe`. The code rejects any other filename and any
path with `..`. The default is
`GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe`; pass `--game-path`
to use your own folder name. The separate game runtimes are not downloaded
for you — build them from their own projects and point
`VI_CLOUD_ASSET_PARENT` at the folder that contains them.

Optional pinned binaries under `artifacts/bin/` (`victory_compat_probe.exe`,
`mesh_draw_probe.exe`, `d3dcompiler_47.dll`, `dxcompiler.dll`, `dxil.dll`,
`dxc.exe`, and the `artifacts/bin/tests/` executables) are copied into the
image when present and skipped with a `VI_CLOUD_OPTIONAL_MISSING` warning
when absent. `scripts/build_probes.ps1` rebuilds the two probe executables
from `experiments/rendering_probes/`. The compiler DLLs and test executables
have no build instructions in this repo; modes that need them fail at launch
until you supply them. See [Release blockers](docs/RELEASE_BLOCKERS.md).

## GPU and encoder options

Set the GPU with `VI_CLOUD_PLAY_GPU`. The launcher maps it to CPU, memory,
and function timeout exactly as follows (`stream_server.py`):

| GPU | vCPU | RAM | Function timeout |
| --- | --- | --- | --- |
| `T4` (default) | 8 | 32 GiB | 1200 s |
| `A10` | 16 | 32 GiB | 3900 s |
| `L4` | 32 | 32 GiB | 3900 s |
| `L40S` | 24 | 64 GiB | 3900 s |
| `RTX-PRO-6000` | 32 | 64 GiB | 3900 s |
| `A100-80GB` | 32 | 64 GiB | 3900 s |

`VI_CLOUD_PLAY_CPU` overrides the vCPU count. `VI_CLOUD_REGION` takes a
comma-separated Modal region list. Pick a region near you when your account
allows it; input latency is dominated by the round trip.

Set the encoder with `VI_CLOUD_ENCODER`:

- `nvenc` (default): FFmpeg `h264_nvenc`, preset `p1`, tune `ull`, zero
  latency, CBR at `--bitrate-kbps`. Requires a GPU with NVENC.
- `x264`: FFmpeg `libx264`, preset `ultrafast`, tune `zerolatency`. Use this
  on GPUs without NVENC, for example `A100-80GB`. The host checks that the
  image's FFmpeg has `libx264` and stops with an explicit error if it does
  not.

The player decodes with `h264_qsv` (Intel QuickSync) when PyAV offers it and
falls back to software `h264`. `VI_CLOUD_LAVAPIPE=1` switches the container to
the Mesa Lavapipe CPU Vulkan driver (separate state volume:
`vi-cloud-lavapipe-state`); it is a fallback, not the tested path.

## Frame generation and upscaling

Frame generation multiplies **displayed** frames. It does not change how
fast the game renders, and it adds latency. Judge performance by real
rendered frame time (`ms/frame` in the host log), never by the displayed
rate alone. The two systems below are mutually exclusive — enable one.

**FSR frame generation (AMD FidelityFX).** Passed to the game runtime with
`--victory-set`, for example:

```powershell
$fixes = @(
    'LEONIDA_FSR_FRAMEGEN=1'
    'LEONIDA_FIDELITYFX_DIR=Z:\opt\vi-cloud\larp\bin\fsr'
) -join ','
modal run stream_server.py --app-kind leonida --mode play --fullscreen --victory-set $fixes
```

**DLSS Frame Generation (NVIDIA Streamline).** Needs the Streamline SDK
DLLs, which are NVIDIA proprietary binaries under NVIDIA's licence
(own use only) and are **never committed to this repository**. To enable it:

1. Download the Streamline SDK from NVIDIA yourself.
2. Copy `sl.interposer.dll`, `sl.common.dll`, `sl.dlss_g.dll`,
   `sl.reflex.dll`, `sl.pcl.dll`, and `nvngx_dlssg.dll` into a `streamline/`
   folder next to `cloud_runtime.py` (the folder is git-ignored). The image
   build copies it to `/opt/vi-cloud/streamline` when present.
3. Requires an RTX 40-series or newer GPU (optical-flow accelerator).
   Ampere cards cannot run DLSS-G.
4. Enable with `LEONIDA_FRAME_GEN=2` (2×) up to `LEONIDA_FRAME_GEN=6` (6×)
   in `--victory-set`, with `LEONIDA_FSR_FRAMEGEN=0`.

Without the folder, runs simply present without DLSS-G. See
[docs/RELEASE_BLOCKERS.md](docs/RELEASE_BLOCKERS.md) §8.

**Wineserver rbtree (optional).** The image builds a second wineserver from
the same Wine source with upstream commit `3217449b1f` backported
(per-process memory views in a red-black tree instead of a list;
`native/wineserver-view-tree.patch`). The stock binary is untouched and the
wire protocol is identical. Select it per run with
`$env:VI_WINESERVER_TREE = "1"` (default off). The launcher prints
`WINESERVER_BIN ...` at startup and stops any running wineserver before
switching.

## Launch

### 1. Smoke test first (no game files needed)

```powershell
modal run stream_server.py --app-kind d3d12 --mode play --fullscreen
```

A headless variant that captures frames and exits on its own is useful for
checking the basic path:

```powershell
modal run stream_server.py --app-kind d3d12 --mode verify --duration 120 --frames 360
```

### 2. Bring your own game (`victory`, `leonida`, or `larp`)

Upload your game folder to the volume. Either use the bundled resumable
uploader (needs the WSL2 setup above):

```powershell
.\scripts\upload-game-to-modal.ps1 -Source C:\path\to\your-game-folder -Foreground
```

or copy files with the Modal CLI so the executable lands at the path you
will pass with `--game-path`:

```powershell
modal volume put victory-game-assets C:\path\to\your-game-folder\game_scarlett_master.exe GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe
```

Then launch:

```powershell
modal run stream_server.py --app-kind victory --mode play --fullscreen --width 960 --height 540 --fps 30 --game-path GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe
modal run stream_server.py --app-kind leonida --mode play --fullscreen --game-path GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe
```

`--mode victory-check` runs the same titles headlessly, saves frames and
server metrics under `artifacts/` (git-ignored), and is the right choice for
automated checks. `--mode game-check` does the same for `newguy` and
`tiamat`.

Per-run game settings ride in `--victory-set` as comma-separated
`KEY=VALUE` pairs; they become environment variables for the game process
inside the container. Example (Leonida runtime):

```powershell
$fixes = @(
    'LEONIDA_TEXBACK_PARTIAL=1'
    'LEONIDA_FRAME_GEN=0'
    'LEONIDA_FSR_FRAMEGEN=0'
) -join ','
modal run stream_server.py --app-kind leonida --mode play --fullscreen --victory-set $fixes
```

### 3. Standalone player (advanced)

`stream_client.py` can also run on its own against any host that speaks the
protocol in `stream_protocol.py`:

```powershell
$env:VI_CLOUD_STREAM_TOKEN = "<token-shared-with-your-host>"
python stream_client.py --video HOST:9100 --audio HOST:9101 --input HOST:9102 --mode play --fullscreen
```

The normal launcher flow generates the token and opens the player for you,
so most users never need this form.

### Player controls

| Key | Action |
| --- | --- |
| `F11` | Toggle fullscreen |
| `F8` or right `Alt` | Lock the mouse (raw input) for camera control |
| `Esc` | Unlock the mouse and release all held keys |
| `F9` | Toggle the telemetry HUD (FPS, codec, RTT, frame gaps, bitrate, audio buffer) |

Losing window focus, closing the player, or losing the control connection
releases all held keys on the host (`release_all`).

In `leonida` mode the game runtime adds its own on-screen menu: `F1` opens
settings, `F3` cycles the stats overlay (pill → full panel → off), and `F4`
opens the trainer menu. If the stats panel seems missing, press `F3`
before assuming anything was removed.

### Supported inputs

Keyboard and mouse only. The player forwards X11 keysyms for letters,
digits, function keys, modifiers, arrows, and keypad keys; absolute mouse
position, relative (raw) mouse deltas, mouse buttons 1–3, click, and wheel
steps. There is no gamepad or joystick forwarding. If your game needs a
controller, use the keyboard and mouse bindings your game offers.

## Configuration reference

All launcher configuration is by environment variable. See
`config/vi-cloud.env.example` for a sanitized template.

| Variable | Meaning |
| --- | --- |
| `VI_CLOUD_BASE_IMAGE` | `source` (build in your account) or your own image ID |
| `VI_CLOUD_PLAY_GPU` | Modal GPU type (table above) |
| `VI_CLOUD_PLAY_CPU` | Override vCPU count |
| `VI_CLOUD_REGION` | Comma-separated Modal region list |
| `VI_CLOUD_ENCODER` | `nvenc` (default) or `x264` |
| `VI_CLOUD_LAVAPIPE` | `1` selects the Lavapipe CPU Vulkan fallback |
| `VI_CLOUD_STALL_TRACE` | `1` enables the WSI stall trace build extra |
| `VI_CLOUD_MANIFEST` | Manifest file to use (default `runtime_manifest.json`) |
| `VI_CLOUD_ASSET_PARENT` | Folder holding your game-runtime builds |
| `VI_CLOUD_MANDY_CHANNEL` | Leonida build channel: `next`, `exp`, `perfexp`, `prev` |
| `VI_CLOUD_LARP_CHANNEL` | Larp binary folder selector |
| `VI_WINESERVER_TREE` | `1` selects the rbtree wineserver (default off) |
| `VI_CLOUD_STREAM_TOKEN` | Standalone player only |
| `VI_CLOUD_CONSOLE`, `VI_CLOUD_RESOLUTION`, `VI_CLOUD_RENDER_SCALE`, `VI_CLOUD_OWN_UPSCALER`, `VI_CLOUD_LAND_THREADS`, `VI_CLOUD_THIN_THREADS`, `VI_CLOUD_SUBRENDER_WORKERS`, `VI_CLOUD_DRIVER_CACHE_TRIM`, `VI_CLOUD_ASK_EARLY` | Leonida-mode container defaults (`VI_CLOUD_DRIVER_CACHE_TRIM=0` and `VI_CLOUD_SUBRENDER_WORKERS=5` by default on Modal) |
| `VI_CLOUD_VKX`, `VI_CLOUD_VKX_BASE_IMAGE`, `VI_CLOUD_VKX_SRC_ZIP`, `VI_VKX_DESCRIPTOR_GUARD`, `VI_VKX_SET` | Linux-native `vkx` launcher, base image/source rebuild, and per-run overrides (used by `Play-VKX.ps1`, `prepare_vkx.py`, `build_vkx32.py`) |

`runtime_manifest.example.json` shows the manifest shape if you pin your own
prebuilt baseline image instead of building from source.

## Troubleshooting

Watch the launcher output first. The host prints `STREAM_READY ...`,
`ENCODER=...`, `INPUT_DAEMON_READY ...`, `WINESERVER_BIN ...`, and
`TUNNELS video=... audio=... control=...` when the three forwarded
connections are up, and a `RuntimeError: Stream application exited with
code N` if the game process dies. Check modes save host logs and metrics
under `artifacts/` next to the launcher (for example `artifacts/verify-v2/`,
`artifacts/game-check-v2/`, `artifacts/victory-check/`).

**No video, or the player never opens.** Confirm the `TUNNELS` line appears.
If the host stops before it, read the first error: a missing `libx264`
message means `VI_CLOUD_ENCODER=x264` but the image FFmpeg lacks `libx264`
(use `nvenc` on an NVENC GPU, or supply an FFmpeg with `libx264`); a checksum
or pin error from `cloud_runtime.py` means the image on Modal does not match
`runtime_manifest.json` (rebuild from source in your account); a
`FileNotFoundError` naming `game_scarlett_master.exe` means the executable
is not at `--game-path` inside `victory-game-assets` (re-upload it, and
check the volume with `modal volume ls victory-game-assets`).
`VI_CLOUD_OPTIONAL_MISSING` warnings are expected on a clean checkout and
only matter for the mode that needs that binary.

**Black screen with audio or input working.** The stream path is up but the
game is not presenting frames. Run a check mode and open the newest saved
frames and host logs under `artifacts/`: zero decoded frames means the game
exited before presenting (look for the game exit code and its stdout tail in
the launcher output); decoded but uniformly black frames mean the game
started and is rendering nothing (check the resolution the game requested
against `--width`/`--height`, and the game log for device or swapchain
errors). For `victory`/`leonida`/`larp`, a stall during early initialization
followed by a crash log in the check artifacts points at the game runtime,
not at the streamer; note the exact crash file name when you report it.

**Input does nothing, or the camera does not move.** Look for
`INPUT_DAEMON_READY` in the host output. In the player, press `F8` (or right
`Alt`) to lock the mouse before judging camera controls; absolute moves only
work unlocked, and the game window must be the focused window on the host
(the host clicks/focuses it for `victory`-family modes). Mouse-look that
dies after moving feels different: relative deltas accumulate at the Xvfb
screen edge if the game does not recenter the cursor — tell whether the
keyboard still works to separate an edge-clip from a dead control channel.
If keys stick after an interruption, unlock with `Esc` or refocus the
player window; both send `release_all`. Remember that gamepads are not
forwarded (see above).

**Frame generation does not start.** For DLSS-G, look for
`Streamline did not start` in the game log: the usual cause is a missing
`LEONIDA_STREAMLINE_DIR` (the `streamline/` folder was not next to
`cloud_runtime.py` at deploy time, or the image predates it). Re-deploy
after staging the DLLs. Ampere GPUs cannot run DLSS-G at all. For FSR,
confirm `LEONIDA_FSR_FRAMEGEN=1` and a valid `LEONIDA_FIDELITYFX_DIR` in
`--victory-set`. The two systems are mutually exclusive.

**No audio.** The host captures Wine audio from the `vi_audio` PulseAudio
null sink and the player reports `AUDIO_OUT_DISABLED` if it cannot open a
48 kHz stereo output device. Check the built-in HUD audio buffer (`F9`): a
zero buffer with a running host usually means the game produced no audio or
the PulseAudio sink did not start in the container (check the host log);
`audio_packets=0` in check results confirms the host side. On the player,
confirm the default Windows output device is the device you expect.

**Authentication or connection refused errors.** Each session uses a fresh
token from the launcher, so stale endpoints from an earlier run will not
work. Re-run the launcher instead of reusing old tunnel addresses. For the
standalone player, `PermissionError` from `connect_tls` means the token does
not match the host session.

**Frame gaps and jitter.** Press `F9` for live gap and RTT numbers. Short
gaps are normal on reconnect (the player drops to the next keyframe). Long
recurring gaps usually mean local network saturation, a distant Modal
region (`VI_CLOUD_REGION`), or an overloaded host GPU; try the verify mode
quantitatively (`max_frame_gap_ms`, `gaps_over_100ms` in its result) before
changing encoders.

**Wine synchronization.** Under Modal's sandbox, Wine falls back to
server-side synchronization: `WINEFSYNC=1` and `WINEESYNC=1` are both
rejected silently (log line 1 of the game stdout still says
`using server-side synchronization`). Do not spend runs testing them there;
they need a host kernel that supports futex/eventfd-based sync.

## Performance notes

Read these before quoting FPS numbers from any fork:

- **Displayed FPS is not real FPS.** Frame generation (FSR or DLSS-G)
  multiplies shown frames. Compare versions by real rendered frame time
  (`ms/frame` in the host summary lines) at the same scene, same draw
  count, frame generation off, median and p95.
- **CPU is usually the wall.** In-container, the game and the translation
  layer compete for vCPUs; GPU utilization in the hundreds of draws per
  frame is typically in single digits. A bigger GPU does not fix a
  CPU-bound title. Expect the title's own thread work to set a floor no
  streamer tuning can cross.
- **Scene variance is large.** Draw counts swing frame to frame as the
  world streams. Small percentage differences between runs are noise
  unless the scene, camera, and settings are locked.

## Validation status

This public copy was prepared locally without launching Modal jobs. The
author's internal tree recorded these results on the author's own Modal
account; treat them as internal-only evidence, not as a re-run for this copy:

- D3D12 interactive harness (`d3d12 --mode verify`, 960x540@60): passed,
  hardware decode in the Windows player, audio packets received, scripted
  keyboard and mouse phases verified.
- New Guy DX12 (`newguy --mode game-check`): passed, menu and gameplay
  frames decoded with scripted movement and mouse input.
- Local loopback smoke test of the PyQt6 player (decode across a forced
  disconnect/reconnect, HUD/fullscreen/mouse-lock toggles): passed.
- `victory` title path: decoded frames were observed, but the internal
  report recorded black frames and an initialization crash. Do not treat
  the `victory` path as validated end to end. See
  [docs/RELEASE_BLOCKERS.md](docs/RELEASE_BLOCKERS.md).
- Tiamat: started under Wine but stopped before rendering at a Winsock
  query; see the experiments index.

Local checks run on this copy (see the commit message for the exact list):
Python compilation of every `.py` file, import of the launcher, runtime, and
player modules without launching Modal, the player `--help` entry point, and
offline protocol tests (packet round-trip and the Annex-B frame assembler).
The source-built baseline image path in `cloud_runtime.py` was not re-run on
Modal for this copy, because launching jobs was out of scope. Your first
`d3d12` smoke run is the check that covers it.

## Repository layout

| Path | Contents |
| --- | --- |
| `stream_server.py` | Modal host launcher and in-container streamer (entrypoint: `modal run`). |
| `stream_client.py` | Windows player (PyQt6, QSV/software decode, audio, input). |
| `stream_protocol.py` | Framed TLS video/audio protocol and Annex-B assembler. |
| `cloud_runtime.py` | Modal image construction, pinned runtime files, Wine environment. |
| `vkx_runtime.py`, `Play-VKX.ps1` | Linux-native `nativ64` / `vkx` launcher, cache staging, and Modal `NativeSession` runner. |
| `prepare_vkx.py`, `build_vkx32.py`, `vkx_preflight.py` | Optional `vkx` pipeline pre-compilation, source rebuilds (`VI_CLOUD_VKX_SRC_ZIP`), and preflight checks. |
| `runtime_manifest.json`, `runtime_manifest.example.json` | Pinned commits and checksums; example for your own prebuilt image. |
| `tiamat_loopback.py` | Optional Winsock loopback shim for the Tiamat experiment. |
| `native/` | Files baked into the Modal image: WSI patching, runtime builder, wineserver rbtree patch, input daemon, SIGSEGV shim, fault probe. |
| `scripts/` | `build_probes.ps1` (rebuild probe executables) and the rsync-based game uploader. |
| `config/` | Sanitized environment-variable example. |
| `docs/` | Release blockers and third-party notices. |
| `experiments/` | Rendering probes, Modal probes/benchmarks, and legacy v1 entry points. Not needed for setup. See its README index. |
| `streamline/` | Optional, git-ignored, user-supplied NVIDIA Streamline DLLs for DLSS-G. Not in the repo. |

Build outputs, captures, logs, saves, and your game files are git-ignored.
Run `scripts/build_probes.ps1` to create `artifacts/bin/` probe executables
on Windows with Visual Studio C++ tools.

## Release blockers (read this first)

This is a sanitized copy of an internal working tree. The items in
[docs/RELEASE_BLOCKERS.md](docs/RELEASE_BLOCKERS.md) still require private or
user-supplied material, or a maintainer decision, and block calling any fork
a clean public release. In short: the `victory`, `leonida`, and `larp` game
runtimes and the game executable are external and not included;
`imgui_dx12.exe`, the DXC/D3DCompiler DLLs, and the pinned `artifacts/bin`
test executables have no source or build instructions in this repo; DLSS-G
needs user-supplied NVIDIA DLLs that must never be committed; and the
committed internal reports were excluded because they contain personal
paths, Modal app and image IDs, and hashes of proprietary game files.

## License and legal

This repository's own code is released under the MIT License — see
[LICENSE](LICENSE). Third-party components fetched at image-build or run
time are listed in [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md)
with their licences. In particular: Wine is LGPL; the wineserver patch in
`native/` is a backport of an upstream Wine commit; NVIDIA Streamline/DLSS
DLLs are proprietary and own-use only; and the game runtimes and game files
are yours to supply under their own terms. If you bundle any of those into
an image or release you publish, verify redistribution rights first.

