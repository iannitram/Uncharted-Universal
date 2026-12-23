# Waves 92-96: Imported `bbcpu`, `bloodborne-recomp`, and `shadps4` Implementation & Deduplication

## Scope & Train Summary

Waves 92-96 prioritize concrete C and C++ implementation, deduplication, bounds hardening, and vendor-delta reconciliation across the imported runtime and GPU trees (`apple/vendor/bbcpu`, `apple/vendor/bloodborne-recomp`, and `gpu/shadps4`) under `GPL-2.0-only` / `GPL-2.0-or-later`.

| Wave | Builder | Targets | Issues | Outcome |
|---|---|---|---|---|
| 92 | Neon | `apple/vendor/bbcpu/src/cpu/{jit_arm64.c,x86_sem.h}` | `#928` | Unifies `jit_arm64.c` `init_cc()` onto `bb_x86_cc_of()` from `x86_sem.h` (deleting 48 duplicate mnemonic entries) and gates the ~2,820-line arm64 JIT body under `#if !BB_NO_JIT` on `TARGET_OS_IPHONE` and non-Apple-arm64 hosts |
| 93 | Neon | `apple/vendor/bloodborne-recomp/{tools/recomp/scan.c,tests/test_wave17_scan.c}` | `#929` | Routes `scan.c` ELF64 header/phdr validation through `bbrecomp_elf64_valid_phdrs()`, bounds-checks `PT_GNU_EH_FRAME` `p_filesz`, and eliminates post-`malloc` `data`/`functions` leaks via `free_scan_data()` |
| 94 | Helium | `gpu/shadps4/video_core/buffer_cache/buffer_cache.{h,cpp}` | `#967` | Extracts `AppendCoalescedSideCopy()`, `NormalizeLandingTick()`, `RecordLandingFlushStat()`, `SnapshotLandingGuard()`, and `EnqueueLandings()`, and delegates in-place `DeferGuestCopy(..., guest_part=false)` to `DeferGuestCopyBatch()` |
| 95 | Helium | `gpu/shadps4/common/logging/log.h`, `docs/shadps4-{triage,core-delta}.md` | `#842`, `#843`, `#837` | Removes unconfigured external logger includes from shadowed `gpu/shadps4/common/logging/log.h` in favor of `fmt`-compatible shim ABI parity and synchronizes `shadps4-triage.md` and `shadps4-core-delta.md` |
| 96 | Carbon | `tools/check_wave92_93_*.py`, `tools/check_wave94_96_*.py`, `tests/test_wave92_93_*.py`, `tests/test_wave94_96_*.py` | `#928`, `#929`, `#967`, `#842`, `#843`, `#837` | Adversarial audit, `gcc -Wall -Wextra -Werror` & Wave 17 C test verification, 2 `--strict` stdlib auditors, and 48 unit tests |

## Carbon Adversarial Findings Resolved Before Push

1. **Double-free hazard in `test_wave17_scan.c` (`#include "../tools/recomp/scan.c"`):** Calling `free(data)` on error returns in `scan.c` without zeroing `data` would double-free when `reset_scan_globals()` runs in `test_wave17_scan.c`. Added `free_scan_data()` resetting `data = NULL` and `data_size = 0` on every exit path, plus `CHECK(data == NULL)` assertions in `test_wave17_scan.c`.
2. **`bbcpu.h` stub collision when `!defined(BB_HAVE_BBCPU)`:** Guarding `jit_arm64.c` under `#if !BB_NO_JIT` exposed the `#else` fault stubs on non-Apple hosts where `bbcpu.h` already defines `static inline` stubs unless `BB_HAVE_BBCPU` is set. Wrapped the 3 fault stubs in `#ifdef BB_HAVE_BBCPU` and verified clean `gcc -Wall -Wextra -Werror` builds across default, `-DBB_HAVE_BBCPU=1`, and `-DBB_HAVE_BBCPU=1 -DBB_NO_JIT=1`.
3. **Uncharted 3 in-place `DeferGuestCopy` (`guest_part == false`) independence from `BB_SCALAR_COPY64_DEFER`:** Preserved unconditional in-place deferred readback delegation to `DeferGuestCopyBatch()` even when `BB_SCALAR_COPY64_DEFER` is unset, while routing `guest_part == true` raycaster copies through `CanDeferGuestCopy()` and fixing missing `IsChainTick(tick - 1)` normalization and `ReadbackGuardEnabled()` snapshots in `DeferGuestCopyBatch()`.
