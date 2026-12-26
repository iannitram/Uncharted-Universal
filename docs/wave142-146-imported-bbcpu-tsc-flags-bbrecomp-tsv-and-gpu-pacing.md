# Train 64 Blueprint: Waves 142–146 Imported `bbcpu`, `bloodborne-recomp`, & `gpu` Hardening

## Scope & Provenance

Train 64 (`train/wave142-146-imported-code`) advances imported C and C++ subsystems first across `apple/vendor/bbcpu`, `apple/vendor/bloodborne-recomp`, `gpu/shim`, `gpu/shadps4/video_core/buffer_cache`, and `PEERS.md` while keeping `SPEC.md`, `Cargo.lock`, `.github/workflows/`, and `uncharted_runtime.h` untouched.

| Wave | Issue(s) | Subsystem | Key Deliverable |
| --- | --- | --- | --- |
| 142 | `#928` | `apple/vendor/bbcpu` | `bb_x86_tsc_scale_counter` (overflow-free 64-bit TSC scaling), `BB_X86_FK_*` / `bb_x86_lazy_flags`, and `bb_x86_vec_clamp_bytes` shared across `interp.c`, `interp_vec.c`, and `rc.h` |
| 143 | `#929` | `apple/vendor/bloodborne-recomp` | `bbrecomp_is_setjmp_symbol`, `bbrecomp_parent_dir_prefix`, and `bbrecomp_parse_tsv_u64_pair` in `bbrecomp_elf64.h`; OOM-checked `bbrecomp_xrealloc_array` and shard-path truncation guards in `bbrecomp.c` |
| 144 | `#967`, `#17` | `gpu/shim` & `BufferCache` | `BbThreads::ParseEnvIntBounded` replacing `std::atoi`, 64-bit `FlipVblankDivisor`, and `BufferCache::IsValidDeferredCopyRange` |
| 145 | `#844`, `#847` | `gpu/VENDOR.txt`, `docs/shadps4-triage.md`, `PEERS.md` | Provenance and peer-mitigation sync for Wave 144 helpers |
| 146 | `#928`, `#929`, `#967` | `tools/`, `tests/` | Carbon-64 adversarial fixes plus 2 `--strict` zero-subprocess auditors and 50 unit tests |

## Carbon-64 Adversarial Findings & Fixes

1. **Shard Path Truncation in `bbrecomp.c` (`#929`):** Guarded `stem` (`stem >= sizeof(path) - 24u`) and `snprintf` return length (`shard_len < 0 || (size_t)shard_len >= sizeof(path)`) before `fopen(path, "w+")` so long `OUT.c` arguments fail closed instead of opening truncated filenames without `.c`.
2. **Inverted Bounds Safety in `BbThreads::ParseEnvIntBounded` (`#17`):** Normalized `min_val > max_val` via `std::swap(min_val, max_val)` before clamping valid or `ERANGE` inputs.

## Verification Gates

- `sh tests/apple_nojit/run.sh host` and `test_wave17_bbcpu` / `test_wave17_bbrecomp` / `test_wave17_scan` (`-Wall -Wextra -Werror`)
- `tests/test_wait_backoff.cpp` and `tests/test_video_pacing.cpp` (`-std=c++20 -Wall -Wextra -Werror`)
- `python3 packaging/licence_check.py apple`
- `python3 tools/check_wave142_143_imported_bbcpu_tsc_flags_and_bbrecomp_tsv.py --strict` and `python3 tools/check_wave144_146_gpu_threads_pacing_and_buffercache_defer.py --strict` (`50/50` unit tests)
