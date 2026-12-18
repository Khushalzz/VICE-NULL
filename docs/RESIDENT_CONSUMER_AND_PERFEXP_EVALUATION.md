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

Testing a rebuilt `mandy-perfexp` (`play` profile + `diagnostics`, zero sync GPU consumer waits) on the Gambit Bay waterfront scene produced **`171.3–187.6 ms` median (`5.4 FPS` HUD, `184.9 ms` matched sample)**:

### What Actually Improved
- **`TABLES_UNCHANGED` descriptor caching restored:** Reused hashes jumped from `0.0` (`0%`) → **`5,129.8–5,392.6` / frame (`~37%` reuse)** out of `~12,923–14,087` descriptor tables, alongside **`1,049` raw buffer-view twins reused/frame**. Parallel `bind` worker thread-sum dropped (`~301 → 276 ms`), though `bind` runs beside the serial submit lane so frame wall time stayed flat.
- **`LEONIDA_XMEM_SECTION_ALLOC=1` section-backed landing:** Expanded `merge_beside` from **`228–238` pieces** (`XMEM_SECTION_ALLOC` unset) → **`2,184–2,402` pieces** in **`0.17–0.38 ms` total**.

### Why FPS Stayed at `5.4 FPS` (`184.9 ms`)
1. **Unsectioned `4095 MiB` region still forces `~57%` of pieces into `merge_direct`:**
   - `2,712–2,938` pieces/frame STILL hit `merge_direct` (**`198.4–229.1 ms` CPU / `83.7–110.0 ms` wall**) while `merge_beside` handled `2,184–2,221` pieces in **`0.17 ms`**.
   - Boot allocation telemetry confirmed **`0x98b400000+0xfff00000` (`4095 MiB`, `kind 0x202000`, `protect 0x2404`, `flags 0x283`)** — where the `0x9b...` / `0x9c...` / `0x9d...` copyback targets reside — was skipped by `try_section_alloc()` (`size > 2 GiB` and `MEM_COMMIT == 0`).
2. **Copyback `settles` = `0.0 ms`, leaving the frame pinned by Green + Orange:**
   - In matched `183–185 ms` frames (`L40S` busy **`22.6–28.0 ms`**):
     - **GPU waits/settles on copyback:** `0.0 ms` (so side-thread `land` / `TABLES_UNCHANGED` gains didn't shrink wall frame time).
     - **Serial submit thread (`85.5–108.6 ms` while GPU sits idle):** `GetWriteWatch` (`25.8–33.7 ms`), `flight_writes` (`13.4–30.5 ms`), `16–17` refresh flushes (`29.5–34.1 ms`), copies & fills (`10.7–14.2 ms`), and `LEONIDA_PASSES_AHEAD=2` waits (`11.6–19.1 ms`).
     - **Title handoff before submit (`46.4–76.8 ms` while GPU sits idle):** Unattributed without `LEONIDA_CARD_TIMES=1`; concurrent mapping-change holds (`LEONIDA_REMAP_SPANS=1` active) averaged `14.25–34.49 ms` (longest `62.19 ms`), with `34.1–43.0 ms` spent changing page protections (`mprotect`) across threads.
3. **Why page-at-a-time diffing (`shadow.rs::take_inner`) isn't the `34.1 ms` culprit:**
   - `LEONIDA_SEND_CHANGED` logged **`0.0 MB compared`** per frame, meaning `take_inner` already bypasses its 4 KiB comparison loop and executes a single contiguous `copy_mapped` (`self.copy`). The `34.1 ms` refresh cost is in `host.rs` span pruning, `watch::ask_ahead`, and `16×` worker barrier joins per frame.
