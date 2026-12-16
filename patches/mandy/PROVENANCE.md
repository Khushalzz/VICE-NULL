# Provenance and validation

## Baseline and scope

The direct parent for all originals is the December 14, 2026 `mandy-perfexp/d3d12` working snapshot, derived from `mandy-exp` with earlier local changes, including changed-page texture landing. It is not an upstream Git commit. All eight distinct source preimages exactly match the patch index prefixes. The local `mandy-next` and `mandy-memory-pilot` checkouts both pin `c76ac7cf97cb13c3976b6f3844d06b188e5ec4dc` (Mandy); **06–08 match that revision on all touched files** and apply there too. Patches 01–05 touch local preimages that differ from that checkout and from the other available shallow Mandy checkout (`23a51c494591a590402abd5be7c1f9f59aed4f04`). Do not identify either SHA as the exact clean parent for 01–05. The full baseline ancestry and intervening local delta remain unverified.

| Baseline path (relative to `d3d12`) | Git blob SHA-1 |
| --- | --- |
| `crates/leonida-gpu/src/host.rs` | `cf7893abfb7f587deca836d81cd6047ece3eba15` |
| `crates/leonida-gpu/src/texback.rs` | `015a34e2d02e9614d7395bc984dab83e285881e0` |
| `crates/leonida-gpu/src/shadow.rs` | `ef03d4581fe411528c2a90edee84ddc97de7ec16` |
| `crates/leonida-gpu/src/land.rs` | `a1913d8d1ae527b4935544446fc4cedea457ad00` |
| `crates/leonida-hle/src/modules/placement.rs` | `29848348b920e2f599dda5b494a715cfb346c3bf` |
| `crates/leonida-hle/src/modules/apu.rs` | `1add67485b3c410a53df857c02dc612fa4ad85f6` |
| `crates/leonida-hle/Cargo.toml` | `46292ca498e8023814a661ecf706e0c92421dbc0` |
| `crates/leonida-hle/src/modules/dstorage.rs` | `1c8854d30b24a9a060778d1e91e56b0e6e5a9925` |

## Per-patch audit

| ID | Files and implementation | Origin and dependency | Recorded performance and correctness |
| --- | --- | --- | --- |
| 01 | `leonida-gpu/src/host.rs`: `Host::upload_buffer`, `rebar_upload`, `rebar_upload_wanted`. Calls existing `mapped_card_buffer` when eligible; keeps existing readback, fallback and fence behavior. | Local routing change on Mandy's existing mapped-VRAM mechanism; no separate donor confirmed. Depends on available mapped GPU upload memory; not a requirement to apply the patch. | Historical `run-1m7iepwa` logged at least 1,920 allocations. Not an isolated win: CPU-to-VRAM PCIe writes can be slower than RAM staging. No speedup assigned. |
| 02 | `leonida-gpu/src/host.rs`: `Host::settle_stale` and `bench_skip_settle_reask`. | Local benchmark gate around existing Mandy write-watch; no separate donor confirmed. Only affects execution that reaches the stale settle path. | Did not engage in the recorded comparison. Not correctness-safe: freshly completed copyback writes may be missed. Range-limited safe replacement not recovered. |
| 03 | `leonida-gpu/src/texback.rs`: `subpartial`, `sub_ranges`, `selected_sub_ranges`, `write_ranges`, `write`, two tests. Requires a nonempty proper subset of known subresources in a supported linear layout. | Local extension to the earlier texture landing baseline; no separate donor confirmed. Not GPU-side change discovery. | Historical texback suite reported 10/10, including a byte-for-byte test and untouched out-of-range bytes. No eligible subresource path observed in the reported scene. The 771→152 ms / ten-frame copy span comparison was not this patch or a clean A/B. |
| 04 | `leonida-gpu/src/host.rs`: `HostList::take_coming`, `HostList::defer_refresh`, `placed_no_refresh`. Suppresses `Step::Refresh` only for title-in-place shadows. | Mandy adaptation of VIctory-SandBar's `VICTORY_PLACED_NO_REFRESH`, present in snapshot `27449060604e0eb0816200eb166b7035ac2a6475` (Git archive comment). Exact donor introduction commit not established. | No isolated Mandy timing result. Audit update/order invariants before treating those refreshes as redundant in a different runtime or combined configuration. |
| 05 | `leonida-gpu/src/shadow.rs`: `Shadow`, initialization, `update_range`, `coherent_join`, `coherent_allows`, env helpers; `land.rs`: `piece_at` and counter. Joins 64 KiB blocks on overlapping pending-flight refresh, gates staged landing outside the set, and opens the gate beyond a per-shadow cap. | Local adaptation of SandBar `VICTORY_POOL_COHERENT` concept (same archived snapshot); not a faithful import of a deferred-copy protocol. | **Unsafe by design:** skipped staged bytes are discarded, not deferred. Worklog reports 57,216 skipped pieces in `run-7hoz87t0` and unresponsive controls in that multi-change run. Attribution of the whole freeze is not proven. No valid performance win. |
| 06 | `leonida-hle/src/modules/placement.rs`: CPU-set helpers and the two CPU-set exports. Maps group-0 selections to affinity masks; unrecognized cases fall back to host calls. Alternative 06 relocation touches `kernel.rs` and `placement.rs`. | Local answer to SandBar issue #88 per source comment, not a sourced code transplant. Original requires Mandy's `vodka` feature to be present in the built binary. Alternative changes export registration to the always-built kernel module; dormant duplicate retained as found. | Original absent from the diagnostics-only build; no FPS attribution. Relocation found in local source, not verified in a play binary. Hard affinity is not the same policy as CPU-set preferences and can reduce scheduling flexibility. |
| 07 | `leonida-hle/src/modules/apu.rs`: `XApuConnect`, `XApuEnqueueCommand`, `XApuDequeueResult`, pool/worker/create/complete helpers. Offloads Opus decode/conversion, shards by stream, and retains inline behavior for decoderless streams. | Adaptation after larp-amd PR #1163 (snapshot `06dbe4068d973eda3d09042adbe5e8275efa8c7a`), without the donor MMCSS path. The donor credits MiniXS/ReVIctory PR #37 and LarpCity PR #2903; nested revisions and extent of reuse not pinned in this recovery. The nonblocking queue correction is recorded in the local worklog and present in source. | Original blocking-send variant could deadlock on a full queue while holding the lock needed by workers; its exact diff was not recovered. Current variant uses `try_send`; reset/deactivate discard failed sends, so saturation remains a correctness risk. Build presence reported, no isolated audio latency or FPS gain measured. |
| 08 | `leonida-hle/Cargo.toml` and `leonida-hle/src/modules/dstorage.rs`: `inflate`, `libdeflate_on`, `inflate_zlib_rs`; per-thread decoder, nonempty buffer, fallback on decode failure. | Local wrapper after Darner PR #1005 (snapshot `04f9a539712ad6274ae90e3164cce4b9c2bd7b75`; donor `inflate_fast.rs`). Mandy adds `libdeflater = "1.26.1"`; its recovered patch has no `Cargo.lock` change. Donor lockfile pins both Rust crates at 1.26.1, not proof of Mandy's resolved versions. | Donor reported 580 vs 456 MB/s of worker time, not Mandy FPS. Mandy build presence reported, no isolated activation throughput. Short-output tails can differ; malformed input, fallback after partial writes, and locked-build resolution not revalidated. |

## Validation scope

All eight original files passed individual `git apply --check` and a single combined check on the saved baseline. Exact equality of the touched preimage blobs was checked separately. The reconstructed 06 relocation is an exact two-file diff against that baseline, not a ninth optimization. Run and build statements above are historical evidence, not newly reproduced results. This recovery did not compile or run the game, launch Modal, test toggle combinations, or report fresh FPS. The combined comparison (233.7 to 169.1 ms median, differing scenes/draw counts) is not a patch-level speedup.

## Notices and release blockers

Mandy, the archived SandBar snapshot, larp-amd and Darner declare **GPL-3.0-or-later** in their workspace manifests. The diffs include Mandy context and adaptations and are archived with the original notices and GPL text, not under the root MIT grant. Upstream other components retain their own terms. Patch 08 references but does not vendor [libdeflater](https://docs.rs/crate/libdeflater/1.26.1/source/Cargo.toml.orig) and [libdeflate-sys](https://docs.rs/crate/libdeflate-sys/1.26.1/source/Cargo.toml.orig) (Apache-2.0 metadata); the bundled upstream [libdeflate](https://github.com/ebiggers/libdeflate/blob/master/COPYING) C library is MIT, with notices for Eric Biggers and Google LLC in the inspected donor copy. Preserve the exact resolved dependency notices if distributing a build.

Do not include this directory in a public export until the baseline lineage and earlier patches, donor introduction and nested attribution, exact dependency lock and notices, and redistribution obligations are resolved. The private archive is not authority to restore a taken-down source or publish a runtime. Keep 02 and 05 disabled; do not promote 06/07/08 without the relevant build and correctness validation.

## Original patch SHA-256

- 01-rebar-upload.patch: 6cb4ddf35e7eeee4b279a2edbbf4b1d787819a6ad45d8c900a9a7ba0a0e9bc8b
- 02-bench-skip-settle-reask.patch: dd4e7b8676e9f96af226dddc14ec07a70b625bc85255c68811ec4396fd83750c
- 03-texback-subpartial.patch: b20199b380db3c4020bb3bace4f916adf522390929cd13205e52d1f4979e3c45
- 04-placed-no-refresh.patch: ab56917f12a30db636c295b092531bc698f4c8d830a732b173a6af7bf5ecc228
- 05-land-coherent.patch: b7282bf6d821b8dfe3a07c28278dc731f743919622ea6b598f0d41abc2a19907
- 06-cpusets-affinity.patch: fb1bd7d9aa343cf85033c22d3f9d2f46ee9f686fb0ac0179daf55dcd0f4d8aeb
- 07-apu-async.patch: 0931b05dc424c57328f9c82c5de6162f8fadfc2379f0e8ee6c4fa4b7c617a460
- 08-libdeflate-inflate.patch: 7c94a1a3cf2bad0f6273321304f3e238bfadf7cee00bf395b4e595f476371b4b
