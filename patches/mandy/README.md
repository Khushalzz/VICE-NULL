# Mandy optimization patches 01–08

Private research archive, **not cleared for public redistribution**. The eight numbered diffs are byte-for-byte copies of the recovered files. The separately labeled 06 relocation records a later source-only variant. Nothing here changes the launcher, enables switches, or includes upstream trees, game data, executables, or SDKs.

| Patch | Historical switch (all off unless explicitly enabled) | Scope / status |
| --- | --- | --- |
| [01 ReBAR upload](01-rebar-upload.patch) | `LEONIDA_REBAR_UPLOAD=1` | CPU-write-only mapped VRAM upload for buffers ≥1 MiB; falls back to a RAM upload heap. Activated in logs; gain not isolated. |
| [02 Settle re-ask](02-bench-skip-settle-reask.patch) | `LEONIDA_BENCH_SKIP_SETTLE_REASK=1` | **Unsafe benchmark ceiling only.** Skips post-wait re-asks, not first ask or fences; can leave stale data. |
| [03 Texture subresources](03-texback-subpartial.patch) | `LEONIDA_TEXBACK_SUBPARTIAL=1` | Selected, supported linear subresource rows only; otherwise uses the old path. Not the earlier changed-page-only optimization. |
| [04 Placed refresh](04-placed-no-refresh.patch) | `LEONIDA_PLACED_NO_REFRESH=1` | Omits refresh steps for title-in-place shadows; no isolated A/B. |
| [05 Coherent landing](05-land-coherent.patch) | `LEONIDA_LAND_COHERENT=1`; optional `LEONIDA_LAND_COHERENT_MAX_MB` (default 256) | **Failed, keep off.** Can discard GPU writes rather than defer them, leaving stale title memory. |
| [06 CPU sets](06-cpusets-affinity.patch) | `LEONIDA_CPUSETS_AFFINITY=1` | Original code is gated behind `vodka` and did not reach the normal play binary. Later [kernel relocation](06-kernel-relocation.experimental.patch) is an **alternative to** the original, not an add-on; not runtime-validated. |
| [07 Async audio](07-apu-async.patch) | `LEONIDA_APU_ASYNC=1`; `LEONIDA_APU_WORKERS` (default 4) | Recovered revision uses nonblocking sends. Still experimental; full queues can drop reset/deactivate commands. |
| [08 libdeflate](08-libdeflate-inflate.patch) | `LEONIDA_INFLATE_LIBDEFLATE=1` | Whole-stream zlib decode with fallback to zlib-rs. No lockfile delta recovered. |

[series](series) is an inventory, **not a recommendation to enable every experiment**. In a separate copy of the intended `mandy-perfexp/d3d12` baseline, `git apply --check /path/to/patch` verifies application without changing source. The patched areas share some files but no original patch requires another numbered patch to apply. Switch interaction, build compatibility and correctness are separate questions. Roll back a run by unsetting the experiment switches and using an unchanged binary. Do not use 02 or 05 on live state.

See [provenance and validation](PROVENANCE.md) and the [upstream GPL license text](LICENSE-GPL-3.0.txt). The repository root MIT license is not a license for the upstream material in these diffs.
