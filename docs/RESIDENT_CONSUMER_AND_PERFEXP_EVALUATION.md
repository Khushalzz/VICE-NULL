# Resident GPU Consumers & `perfexp` L40S Evaluation (Dec 18, 2026)

This note records controlled Modal L40S experiments (`1920x1080`, `game_scarlett_master.exe` Series S profile) testing two hypotheses against Mandy's `5.4 FPS` (`~185 ms`) baseline:

1. **Moving CPU copyback consumers onto GPU compute (`mandy-consumer-lab`)**
2. **Expanding section-backed `beside` copyback, repairing `TABLES_UNCHANGED`, and parallelizing texture writeback (`mandy-perfexp`)**

---

## 1. GPU-Resident Consumer Experiment (`mandy-consumer-lab`)

**Design tested:**
- Lifted `set_b_sample` (`+0x47640`, water simulation cell lookup) from live x86-64 into SM 6.6 DXIL compute kernels (`k0`, `k1`, `k2`) via `iced-x86`.
- Elided `Case::WaterTarget` readback into a VRAM `D3D12_HEAP_TYPE_DEFAULT` row buffer (`gpu_buffer`) when `LEONIDA_RESIDENT_GPU=1`, falling back via `ensure_cpu_readback()` when Set A (`set_a_sample`), `region_sample`, or small batches touched those targets.
- Passed all offline D3D12 WARP unit tests cleanly before live Modal GPU testing.

### Live Modal L40S Measurements

| Mode (`mandy-consumer-lab`) | Frame Time / HUD FPS | `RESIDENT` GPU Launches / Frame | Key Measured Bottleneck |
| --- | --- | --- | --- |
| `MIN_COUNT=32`, `VERIFY=1` (`24` vCPU) | `317.3 ms` (`3.2 FPS` HUD, `357 ms` median) | **`0`** (`0 / 182` frames) | `avoided_bytes = 1,474,560`, **but** `67–75` `set_b_sample` calls/frame had `count < 32` (`UnprofitableCount`), forcing `ensure_cpu_readback()` (`copyback/buffers.rs:600`) synchronous `host.execute` stalls (**`11.4–120.3 ms/frame`**). |
| `MIN_COUNT=1`, `VERIFY=0` (`32` vCPU, `XMEM_SECTION_ALLOC=1`) | `410.8–467.7 ms` median (**`2.3 FPS`** HUD) | **`322–447`** (`reason=gpu_active`) | Water rendered correctly and `buffers.rs:600` disappeared, **but** **`375–391` synchronous `host.execute(&[&hl])` fence waits/frame** (`resident_exec.rs:522`) burned **`266.1–272.1 ms/frame`** (`waits for GPU 122.3 ms`, `GPU busy 84.8 ms`). |

### Key Takeaway
Moving CPU-consumed readback work onto GPU compute **regresses frame rate (`5.4 → 2.3 FPS`) unless both criteria hold**:
1. Execution must remain **asynchronous** in the command stream (like `LEONIDA_GPU_COMPACT=1`) with **zero per-call CPU→GPU→CPU synchronous fence round-trips**.
2. It must target the **critical-path submission/title bottleneck**, not a `1.47 MB/frame` side consumer while `merge_direct` (`~5,050–5,440` pieces, `19–31 MB/frame`) still lands through title views.

---

## 2. `mandy-perfexp` L40S Iteration (`32` vCPU, `1080p`)

Testing a rebuilt `mandy-perfexp` (`play` profile + `diagnostics`, zero sync GPU consumer waits) on the Gambit Bay waterfront scene produced **`4.7–5.4 FPS` (`171.3–187.6 ms` median, `184.9–212.5 ms/frame` mean)** across gameplay (`4.39` final client decode FPS over `267.5 s`, `9.00` cumulative encoder FPS including menus):

### What Actually Improved
- **`TABLES_UNCHANGED` descriptor caching restored:** Reused hashes jumped from `0.0` (`0%`) → **`5,129.8–5,392.6` / frame (`~37%` reuse)** out of `~12,923–14,360` descriptor tables, alongside **`1,049–1,069` raw buffer-view twins reused/frame**. Parallel `bind` worker thread-sum sat at `276.0–297.6 ms` beside the serial submit lane, so frame wall time stayed flat.
- **`LEONIDA_XMEM_SECTION_ALLOC=1` section-backed landing:** Expanded `merge_beside` from **`228–238` pieces** (`XMEM_SECTION_ALLOC` unset) → **`2,184–2,402` calls** in **`0.17–0.38 ms` total**.

### Why FPS Stayed at `4.7–5.4 FPS` (`184.9–212.5 ms`)
1. **Unsectioned `4095 MiB` region still forces `~57%` of pieces into `merge_direct` (and burns kernel CPU):**
   - `2,853–3,031` calls/frame STILL hit `merge_direct` (**`229.1–262.6 ms` CPU sum across threads / `83.7–121.6 ms` wall**), while `merge_beside` handled `2,248–2,286` calls in **`0.17–0.33 ms`**.
   - In `mandy-perfexp`, `try_section_alloc()` had already removed the `> 2 GiB` cap and added `SEC_RESERVE` + `note_section_commit()` (passing an offline `4095 MiB` Windows unit test). Yet in live Modal/Wine telemetry, **`0x98b400000+0xfff00000` (`4095 MiB`, `kind 0x202000`, `protect 0x2404`, `flags 0x283`)** still did **not** register as section-backed — `try_section_alloc()` passed its pre-checks and silently returned `None` inside Wine (`CreateFileMappingW SEC_RESERVE` / `MapViewOfFile3`), falling back to `VirtualAlloc2`.
   - Meanwhile, total process CPU hit **`1,042 ms user + 956 ms kernel`** per frame (`~48%` kernel time, matching `43.0–71.5 ms` `VirtualProtect`, `32.9–33.7 ms` `GetWriteWatch`, and `32.3–60.1 ms` write-watch fault region lookups).
2. **Copyback `settles` = `0.0 ms`, leaving the frame pinned by Green + Orange:**
   - In `155.0–182.6 ms` GPU-idle windows (`L40S` busy **`~13–15%`** / `22.6–28.0 ms`):
     - **GPU waits/settles on copyback:** `0.0 ms` (so side-thread `land` / `TABLES_UNCHANGED` gains didn't directly shrink wall frame time).
     - **Serial submit thread (`85.5–108.6 ms` while GPU sits idle):** `GetWriteWatch` (`25.8–35.4 ms`), `flight_writes` (`13.4–30.5 ms`), `16–17` refresh flushes (`29.5–38.0 ms`), copies & fills (`10.7–14.2 ms`), and `LEONIDA_PASSES_AHEAD=2` waits (`11.6–22.7 ms`).
     - **Title handoff before submit (`46.4–75.6 ms` while GPU sits idle):** Unattributed without `LEONIDA_CARD_TIMES=1`; concurrent mapping-change holds (`LEONIDA_REMAP_SPANS=1` active) averaged `14.25–34.49 ms` holding title memory still (longest `62.19 ms`), with `43.0–71.5 ms` spent changing page protections (`mprotect`) across threads.
3. **Why page-at-a-time diffing (`shadow.rs::take_inner`) isn't the `34.1 ms` culprit:**
   - `LEONIDA_SEND_CHANGED` logged **`0.0 MB compared`** per frame, meaning `take_inner` already bypasses its 4 KiB comparison loop and executes a single contiguous `copy_mapped` (`self.copy`). The `34.1 ms` refresh cost is in `host.rs` span pruning, `watch::ask_ahead`, and `16×` worker barrier joins per frame.

---

## 3. `kuzz.best` Run: `LEONIDA_CARD_TIMES=1` + `copystat` + `traffic` (`32` vCPU, `1080p`, NVENC)

Running `mandy-perfexp` with `LEONIDA_CARD_TIMES=1` and `VI_CLOUD_ENCODER=nvenc` on Gambit Bay (`5.5 FPS` / `180.2 ms` mean, `201.8 ms` median over `26` active frames; `1,391 ms user + 1,151 ms kernel` total CPU/frame) pinned down four facts:

1. **Direct proof `0x98b400000+0xfff00000` (`4095 MiB`) holds `merge_direct` copyback:**
   - **`7` of the top `8`** heaviest copyback regions (`0x9b9880000`, `0x9bd100000`, `0x99f840f00`, `0x99f7e0f00`, `0x9c86b0000`, `0x9bc590000`, `0x9b8d10000`) sit inside `[0x98b400000, 0xa8b300000)`, directly matching the `4,391` `merge_direct` calls (**`242.51 ms` thread sum**) vs `1,714` `merge_beside` calls (**`0.25 ms`**).
2. **Over half of the serial submit lane (`thread 608`) is Wine/OS kernel calls:**
   - Inside `10.0` submissions/frame: **`42.3 ms user + 49.6 ms kernel`** (`54%` kernel — driven by `28.6–29.3 ms` `GetWriteWatch`, `61.9 ms` `VirtualProtect`, and `65.2 ms` watches/`102` guard faults), plus `3.7 ms` submission-lock wait and `4.6 ms user + 1.9 ms kernel` between submissions.
3. **Title recording threads are well-parallelized; remaining Orange overhead is sync + resets + guards:**
   - All `8` recording threads took **`45–52 ms` wall each** (`69,946` calls, `373.6 ms` total).
   - Frame-boundary gaps: **`17.0 ms` after `Present` until first list call** (`20.5 ms` until first submission), **`6.5 ms` after last submission to `Present`**, **`17.8 ms` in list resets**, **`22.62 ms`** waiting on `ranges held` locks, and **`13.71–28.82 ms`** on `guards` locks.
4. **GPU execution & queue waits (`cardzones`):**
   - `graphics queue` active work was **`23.39 ms`**, and submissions stood sent-but-unstarted only **`8.43 ms`** (`4.27 ms` unblocked + `4.17 ms` behind copy-queue waits), vs **`181.26 ms` (`151.1 ms` clock idle)** waiting on unsent CPU submissions.
   - Note: `cardzones.rs` currently skips calling `framewaits::report()` (`// Not ported in this tree`), so `Title Sleep` and ms-after-present histograms did not emit yet.
