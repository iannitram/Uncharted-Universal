# Train 62 Blueprint: Waves 132–136 Imported Code, Movie Fit & Peers

Date: 2026-12-24
License: GPL-2.0-only
Scope: Imported code hardening and peer provenance sync (`#928`, `#929`, `#675`, `#940`, `#847`, `#834`, `#140`, `#430`).

| Wave | Subsystem | Issues | Primary Files |
|---|---|---|---|
| 132 | `bbcpu` F16C, ordered min/max, `rc.h` | `#928` | `x86_sem.h`, `interp_vec.c`, `rc.h`, `test_wave17_bbcpu.c` |
| 133 | `bbrecomp` RIP window validator | `#929` | `bbrecomp_elf64.h`, `fuzz_recomp.c`, `test_wave17_bbrecomp.c` |
| 134 | `BbMovie` fit rect & `videodec2` | `#675`, `#940` | `bbport_movie.{h,cpp}`, `videodec2_impl.cpp`, `test_movie_scaling.cpp` |
| 135 | `PEERS.md` Route A & probations | `#847`, `#834`, `#140`, `#430` | `PEERS.md` |
| 136 | Auditors & unit tests | `#928`, `#929`, `#675`, `#940` | `tools/check_wave132_133_*.py`, `tools/check_wave134_136_*.py` |

## Wave 132 — `bbcpu` F16C, Ordered Min/Max & `rc.h` (`#928`)

- `x86_sem.h` adds `<string.h>` and `bb_x86_fminf`, `bb_x86_fmaxf`, `bb_x86_fmind`, `bb_x86_fmaxd`, `bb_x86_f32_to_f16`, and `bb_x86_f16_to_f32`.
- Ordered min/max returns the second operand on NaN or `-0.0`/`+0.0` ties (`MINSS`/`MAXSS`/`MINSD`/`MAXSD`).
- F16C uses `memcpy` (no aliasing UB), round-to-nearest-even (normal and subnormal), overflow carry (`65520.0f` to `0x7c00`), and qNaN payload preservation (`0x7f802001` to `0x7e01`) plus sNaN quieting on `f16 -> f32`.
- `interp_vec.c` delegates to `bb_x86_*` while retaining Wave 102/103 conversions and saturations.
- `rc.h` casts addresses via `uintptr_t`, clamps `rc_vld`/`rc_vst`/`rc_vset` byte counts to `[0, sizeof(b)]` with NULL destination protection, and exposes `rc_fminf`/`rc_fmaxf`/`rc_fmind`/`rc_fmaxd`/`rc_f32_to_f16`/`rc_f16_to_f32`.
- `test_wave17_bbcpu.c` adds `test_f16c_and_minmax_sem_parity()`, keeping the `8/8 passed` summary intact.

## Wave 133 — `bbrecomp` Overflow-Safe RIP Window (`#929`)

- `apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h` adds `bbrecomp_valid_rip_window`.
- Rejects non-power-of-two `page_size`, `window_bytes < page_size`, `access_bytes > window_bytes`, NULL page (`page == 0`), `uint64_t` wraparound near `UINT64_MAX`, access spans crossing the window end, and half-open overlaps with `[code_at, code_at + code_bytes)` or `[scratch_at, scratch_at + scratch_bytes)`.
- `apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c::map_rip_target` delegates to `bbrecomp_valid_rip_window` and casts `page` via `(void *)(uintptr_t)page`.
- `apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c` adds `test_rip_window_helpers()` and keeps the `3/3 passed` summary intact.

## Wave 134 — Shared `BbMovie::ComputeMovieFitRect` (`#675`, `#940`)

- `gpu/shim/bbport_movie.h` adds `MovieFitRect`, `constexpr AlignEvenExtent`, and `constexpr ComputeMovieFitRect` with zero-dimension and zero-collapsed-extent safety (`{0, 0, 0, 0}`).
- `gpu/shim/bbport_movie.cpp` uses `AlignEvenExtent` in `GameResolution` and `ComputeMovieFitRect` in `NeedsCpuScale` while keeping the 1% native-aspect tolerance intact.
- `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp` replaces duplicated letterbox/pillarbox math with `BbMovie::ComputeMovieFitRect` and returns `false` if `fit.width == 0u || fit.height == 0u` before calling `av_frame_get_buffer` or `sws_scale`.
- `gpu/VENDOR.txt` and `docs/shadps4-triage.md` record the Wave 134 change; `tests/test_movie_scaling.cpp` adds compile-time `static_assert` and runtime checks for 16:9, 16:10, 21:9, odd display extents, and zero inputs.

## Wave 135 — `PEERS.md` Route A & Probation Sync (`#847`, `#834`, `#140`, `#430`)

- Adds `gs-soft-it/lumen-emu` (`GPL-2.0-only`, ADR 0006 Route A Metal-backed Vulkan adapter, probed at `6127cba8`) under `## Peers`.
- Documents `#140` (VRAM texture-cache pressure watermark adopted; buffer-arena ring rewrite on probation) and `#430` (U2 Chapter 22 sniper/tower probation behind hardware repro gate) under `### Imported peer fixes`.

## Wave 136 — Hermetic Auditors & Verification

- `tools/check_wave132_133_imported_bbcpu_f16c_and_bbrecomp_rip.py` validates Waves 132–133 with `--root`/`--repo-root`, `--strict`, and `--json` (24 unit tests).
- `tools/check_wave134_136_movie_fit_videodec_and_peers.py` validates Waves 134–136 and this blueprint (24 unit tests).
