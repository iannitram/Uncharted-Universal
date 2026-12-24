# Waves 112-116: Imported bbcpu x87, bbrecomp ELF64, and shadPS4 Hardening

Train 58 (`2026-12-23`) covers five imported-code waves across `bbcpu`, `bloodborne-recomp`, `gpu/shadps4`, `gpu/shim`, and `docs/shadps4-triage.md`, leaving Rust crates untouched.

| Wave | Scope | Key Files | Main Change | Status |
| :--- | :--- | :--- | :--- | :--- |
| 112 | bbcpu x87 & image base | `x86_sem.h`, `interp_x87.c`, `cpu_internal.h` | Shared x87/f80 helpers and `bbcpu_image_base()` | Complete |
| 113 | bbrecomp ELF64 helpers | `bbrecomp_elf64.h`, `bbrecomp.c`, `scan.c` | Overflow-safe `PT_LOAD` and vaddr-to-offset | Complete |
| 114 | shadPS4 device-lost | `buffer_cache.cpp`, `gpu/VENDOR.txt` | `CheckVkDeviceLost` and `WaitFenceOrDeviceLost` | Complete |
| 115 | Movie crop & comments | `bbport_movie.{h,cpp}`, `bbport_overlay.cpp` | `MacroblockAlignedExtent` and `ActiveUvSpan` | Complete |
| 116 | Adversarial review | `tools/check_wave112_113_*.py`, `check_wave114_116_*.py` | UB/overflow fixes and 48 stdlib unit tests | Complete |

## Wave 112: bbcpu x87 Semantics and Image Base

- `apple/vendor/bbcpu/src/cpu/x86_sem.h` defines `BB_X86_FSW_C0`, `BB_X86_FSW_C2`, `BB_X86_FSW_C3`, `BB_X86_FSW_CC`, `bb_x86_fsw_compare`, `bb_x86_round_fcw`, `bb_x86_x87_to_int`, `bb_x86_f80_to_f64`, and `bb_x86_f64_to_f80`.
- `interp_x87.c` delegates status-word compares, FCW rounding, integer-indefinite clamping, and 80-bit memory conversions to `x86_sem.h` using `uintptr_t` pointer casts.
- `cpu_internal.h` declares weak `bb_image_base` and `static inline uint64_t bbcpu_image_base(void)`, reused by `jit_arm64.c` and `record.c`.
- `tests/test_wave17_bbcpu.c` adds `test_x87_sem_and_image_base_parity` covering FSW codes, rounding modes, integer indefinite limits, subnormals, `-0.0`, `Inf`, and `NaN`.

## Wave 113: bbrecomp ELF64 Bounds and Register Indexing

- `apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h` adds `bbrecomp_elf64_valid_load_segment`, `bbrecomp_elf64_vaddr_to_offset` (with `memcpy` into stack-aligned `Elf64_Ehdr`/`Elf64_Phdr`), and `bbrecomp_gpr64_index_range`.
- `bbrecomp.c`, `scan.c`, and `fuzz_recomp.c` reuse these helpers, rejecting overflowing `p_offset + p_filesz`, `p_filesz > p_memsz`, `p_vaddr + p_memsz`, and BSS-tail spans beyond `p_filesz`.
- `tests/test_wave17_bbrecomp.c` adds `test_elf64_load_vaddr_and_gpr64_helpers` covering valid ranges, overflow rejection, BSS tails, NULL guards, and unaligned `e_phoff`.

## Waves 114-115: shadPS4 Device-Lost, Movie Crop, and Hygiene

- `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` consolidates repeated Vulkan device-lost checks and fence waits into `CheckVkDeviceLost` and `WaitFenceOrDeviceLost` while preserving `SideQueue::SubmitCopy` shutdown slicing and sparse-bind diagnostics.
- `gpu/shim/bbport_movie.h` adds `constexpr MacroblockAlignedExtent` and `ActiveUvSpan` alongside `FrameCropOffset`; `bbport_movie.cpp` uses `MacroblockAlignedExtent(1080u)` instead of a magic `1088.0f` literal.
- `gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.h` and `gpu/shim/bbport_overlay.cpp` replace stale title-specific comments with guest HDR scene color and `crates/core/src/patches.rs` / `crates/core/src/cheats.rs` references.
- `gpu/VENDOR.txt` and `docs/shadps4-triage.md` are synced with the updated provenance entries.

## Wave 116: Carbon Adversarial Catches

- **Catch 1 (NULL output guard in `bb_x86_f64_to_f80`)**: Added `if (!mant_out || !se_out) return;` in `apple/vendor/bbcpu/src/cpu/x86_sem.h` to prevent NULL-dereference UB on invalid caller pointers.
- **Catch 2 (Unaligned `Elf64_Phdr` dereference in `bbrecomp.c`)**: Both `PT_LOAD` loops in `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c` cast raw `data + eh->e_phoff + i * eh->e_phentsize` directly to `const Elf64_Phdr *`, risking misaligned-pointer UB on odd `e_phoff`. Switched both loops to `Elf64_Phdr ph; memcpy(&ph, ..., sizeof(ph));`, dropped redundant checks already covered by `bbrecomp_elf64_valid_load_segment`, and added an unaligned `e_phoff = 65` assertion in `test_wave17_bbrecomp.c`.
- **Catch 3 (`uint32_t` wraparound in `MacroblockAlignedExtent`)**: Values above `0xFFFFFFF0u` wrapped `(active_extent + 15u) & ~15u` to `0u` in `gpu/shim/bbport_movie.h`. Clamped `active_extent > 0xFFFFFFF0u` to `0xFFFFFFF0u` and added boundary assertions in `tests/test_movie_scaling.cpp`.
