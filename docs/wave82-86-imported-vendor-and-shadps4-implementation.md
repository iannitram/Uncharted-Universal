# Waves 82–86: Imported Vendor (`bloodborne-recomp`, `bbcpu`) & `shadps4` Implementation

## Overview

Train 1 (`Waves 82–86`) focuses first on implementing real C and C++ deduplication, bounds
hardening, and dead-code pruning across the repository's imported upstream modules
(`apple/vendor/bloodborne-recomp`, `apple/vendor/bbcpu`, and `gpu/shadps4` + `gpu/CMakeLists.txt`
+ `gpu/shim/bbport_movie.h`) while preserving every GPL-2.0 licence boundary and `bbport:`
patch marker.

## Wave Breakdown

### Wave 82 — `bbrecomp.c` ELF64 Bounds Hardening & Weak Symbol Reuse (`#929`)
- Removed the duplicate non-weak `runtime_low_map` stub and duplicate `uint64_t bb_image_base;`
  definition in `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c` in favor of the
  canonical `__attribute__((weak))` defaults in `apple/vendor/bbcpu/src/cpu/cpu.c` (`extern uint64_t bb_image_base;`).
- Replaced the inline `Elf64_Ehdr` / `Elf64_Phdr` definitions in `bbrecomp.c` with
  `apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h` (`bbrecomp_elf64_valid_phdrs`).
- Hardened `map_image(const char *path)` with `fseek`/`ftell` validation, `bbrecomp_elf64_valid_phdrs`,
  per-segment `PT_LOAD` bounds/overflow checks (`p_filesz <= p_memsz`, `p_offset <= file_size`,
  `p_filesz <= file_size - p_offset`, `p_vaddr <= UINT64_MAX - p_memsz`), and `end` page-align
  overflow protection (`end == 0 || end > UINT64_MAX - UINT64_C(16383)`).

### Wave 83 — `bbrecomp.c` Shared x86-64 Condition-Code Unification (`#928`, `#929`)
- Removed the duplicate 48-mnemonic `jcc[16]` / `setcc[16]` / `cmovcc[16]` table (`cc_of`) from
  `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c` and routed `recomp_cond_slot(int m)`
  directly through `bb_x86_cc_of(m)` from `apple/vendor/bbcpu/src/cpu/x86_sem.h`.

### Wave 84 — `bbcpu/src/cpu/interp.c` Shared x86-64 Semantics Unification (`#928`)
- Wired `apple/vendor/bbcpu/src/cpu/interp.c` to `apple/vendor/bbcpu/src/cpu/x86_sem.h`:
  - `condition()` delegates to `bb_x86_cc_eval(...)`.
  - `init_tables()` delegates mnemonic lookup to `bb_x86_cc_of(m)` (eliminating `interp.c`'s local
    48-mnemonic `cc_of` arrays).
  - `string_size()` delegates to `bb_x86_string_width(mnemonic)`.
  - `is_string()` delegates to `bb_x86_is_string_mnemonic(...)`, keeping `MOVSD`/`CMPSD` SSE vs
    string disambiguation unified across interpreter and recompiler.

### Wave 85 — `gpu/shadps4` `BufferCache::SideQueue::SubmitCopy` & `UploadCopies` Cleanup (`#967`)
- Added `BufferCache::SideQueue::SubmitCopy(...)` in
  `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` to unify all three async transfer-queue
  command-recording, timeline-wait, `queue.submit`, `eErrorDeviceLost` -> `Vulkan::DeviceLost`,
  and `waitForFences` / `resetFences` paths (`DownloadOnSideQueue`, `ReadBackOnFaultThread`, and
  `ExecuteLanding`, including 20 ms shutdown-aware wait slicing when `slice_for_shutdown` is set).
- Collapsed the back-to-back duplicate `if (!BbToggle::Disabled(BbToggle::DeferredUploads))`
  checks in `BufferCache::UploadCopies` into a single outer toggle guard while preserving every
  `bbport:` patch marker.

### Wave 86 — `bbnet` Trophy UI Pruning & `bbport_movie.h` Rust Core Provenance (`#839`, `#675`, `#844`)
- Updated `gpu/CMakeLists.txt` `BBNET_SOURCES` filter to exclude unused `np_trophy` and
  `trophy_ui` sources (trophies live natively in `crates/runtime/src/trophy.rs`) and refreshed the
  comment from stale "C runtime" wording to `crates/runtime`.
- Refreshed `gpu/shim/bbport_movie.h` comments from retired `run.py` / `scripts/render_res.py`
  paths to `crates/core/src/run_env.rs` and `crates/core/src/render_size.rs`.
