# Waves 122-126: Imported rc/x86_sem, eh_frame_hdr, BufferCache, and Movie Parse

Train 60 (`2026-12-23`) covers five imported-code waves across `bbcpu`, `bloodborne-recomp`, `gpu/shadps4`, `gpu/shim`, and `tests/test_movie_scaling.cpp`, leaving Rust crates untouched.

| Wave | Scope | Key Files | Main Change | Status |
| :--- | :--- | :--- | :--- | :--- |
| 122 | bbcpu TSC & rc_cas | `x86_sem.h`, `rc.h`, `interp.c` | Shared TSC scale/timespec helpers and atomic init | Complete |
| 123 | bbrecomp `.eh_frame_hdr` | `bbrecomp_elf64.h`, `scan.c` | Bounds-checked `.eh_frame_hdr` and `realloc` guards | Complete |
| 124 | BufferCache side window | `buffer_cache.{h,cpp}` | `IsRangeWithinArena`, window/copy/flush helpers | Complete |
| 125 | Movie size parsing | `bbport_render_size.h`, `bbport_movie.cpp` | `ParseMode::MovieBounds`, drop `std::sscanf` | Complete |
| 126 | Adversarial review | `tools/check_wave122_123_*.py`, `check_wave124_126_*.py` | C11 atomic fixes, negative `timespec`, 48 tests | Complete |

## Wave 122: bbcpu TSC Scaling and rc.h Delegation

- `apple/vendor/bbcpu/src/cpu/x86_sem.h` defines `bb_x86_tsc_scale_factors` (defaulting `cnt_hz == 0` to `24000000`, guarding `tsc_hz == 0` as `0 / 1`) and overflow-safe `bb_x86_tsc_from_timespec`.
- `bbcpu_config.h` defaults `BBCPU_HOOKED_MAX` to `64`; `recomp.c` gates the wrapper table with `#if BBCPU_HOOKED_MAX > 0` and `_Static_assert(BBCPU_HOOKED_MAX == 64, ...)`.
- `rc.h` and `interp.c` delegate TSC math to `x86_sem.h`; `test_wave17_bbcpu.c` adds `test_tsc_scaling_and_hooked_max` covering ratios, `0` guards, large `tv_sec`, `rc_cas` 1/2/4/8-byte paths, and `BBCPU_HOOKED_MAX == 64`.

## Wave 123: bbrecomp `.eh_frame_hdr` and OOM Safety

- `apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h` adds `bbrecomp_elf64_valid_eh_frame_segment`, `bbrecomp_elf64_parse_eh_frame_hdr` (version `1`, `fde_count_enc` `0x03`, `table_enc` `0x3b`, safe `bad_enc_out` NULL guard), and `bbrecomp_elf64_eh_frame_entry`.
- `apple/vendor/bloodborne-recomp/tools/recomp/scan.c` routes `PT_GNU_EH_FRAME` scanning through these helpers and adds `SIZE_MAX` overflow and NULL checks around `realloc` in `push()` and function-table growth.
- `apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c` adds `test_eh_frame_helpers` (`4/4` suites passing with vendored Zydis).

## Waves 124-125: BufferCache Helpers and Canonical Movie Parsing

- `gpu/shadps4/video_core/buffer_cache/buffer_cache.{h,cpp}` introduces `IsRangeWithinArena` (subtraction-based overflow-safe containment), `ComputeSideReadbackWindow`, `SideReadbackPage`, `CollectPageSideCopies`, and `FlushIfCurrentLandingTick` (guarding `current_tick != 0`).
- Both `DownloadOnSideQueue` and `ReadBackOnFaultThread` reject `length == 0` before computing `(page + length - 1) >> block_shift` and eliminate duplicate `constexpr u64 Window = 64_KB` blocks.
- `gpu/shim/bbport_render_size.h` adds `ParseMode::MovieBounds` with `kMinMovieExtent = 64`; `gpu/shim/bbport_movie.cpp` replaces both `std::sscanf` calls with `BbRenderSizeParse::ParseResolution`.
- `tests/test_movie_scaling.cpp` adds `TestRenderSizeParsing` verifying valid separators, whitespace, bounds, trailing junk, negative inputs, and 32-bit overflow rejection.

## Wave 126: Carbon Adversarial Catches

- **Catch 1 (C11 data race in `rc_tsc()` and `bbcpu_tsc_scale()`)**: On `__aarch64__`, concurrent threads entering `if (!__atomic_load_n(&den, __ATOMIC_ACQUIRE))` performed non-atomic writes (`num = n;` / `tsc_num = n;`) and non-atomic reads of `num` / `tsc_num`. Fixed both `rc.h` and `interp.c` to store `n` with `__ATOMIC_RELAXED` before releasing `den`/`tsc_den`, and load `den`/`tsc_den` with `__ATOMIC_ACQUIRE` before reading `num`/`tsc_num` with `__ATOMIC_RELAXED`.
- **Catch 2 (Negative `timespec` casts)**: Guarded `t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0` and `t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0` in the non-`__aarch64__` fallback of both `rc_tsc()` and `bbcpu_tsc()` so signed negative fields never wrap to huge unsigned values.
- **Catch 3 (Verification)**: Ran `test_wave17_scan` (`4/4`), `test_movie_scaling` (`-std=c++20 -Wall -Wextra -Werror`), `tests/apple_nojit/run.sh host` (`66` pass, `0` fail, `1` unsupported), `packaging/licence_check.py apple`, and `48/48` Wave 122-126 stdlib unit tests.
