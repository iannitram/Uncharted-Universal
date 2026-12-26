# Waves 152–156 (Train 66): Imported `bbcpu` Recomp/x87 Sem, `bloodborne-recomp` Scan Safety, & `gpu/shim` Shader Env Parity

**Refs:** `#928`, `#929`, `#978`, `#905`, `#895`, `#844`, `#847`

## 1. Wave 152 — `apple/vendor/bbcpu` Recomp Table/Hash/CSV & x87 Semantic Unification (`#928`)
- `apple/vendor/bbcpu/src/cpu/x86_sem.h`:
  - `BB_X86_FNV1A64_INIT` (`0xcbf29ce484222325`) and `bb_x86_fnv1a64_byte` unify FNV-1a 64-bit code hashing.
  - `bb_x86_csv_contains_substr` replaces non-reentrant `strtok` + `char copy[512]` truncation in `recomp.c::name_matches` (`BB_RECOMP_THREADS` / `BB_RECOMP_NOT_THREADS`).
  - `bb_x86_pow2_table_bits(count, 10, 30)` computes the open-addressing table bit width with load factor `<= 0.5` without `2 * count` wraparound or `UINT64_C(1) << bits` (`bits >= 63`) undefined behavior.
  - `BB_X86_X87_ADD..DIVR` and `bb_x86_x87_arith` unify x87 binary arithmetic with `interp_x87.c`.
- `apple/vendor/bbcpu/src/cpu/recomp.c` & `interp_x87.c`: route `reserve`, `hash_more`, `bbcpu_recomp_hash`, `hooked_entry`, `name_matches`, and `arith`/`arith_kind` through `x86_sem.h`, with overflow-checked `run_translated` frame growth and `offset_set` `ftell`/`realloc` guards.

## 2. Wave 153 — `apple/vendor/bloodborne-recomp` `scan.c` Segment, Path, & Pointer Hardening (`#929`)
- `apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h`:
  - `bbrecomp_join_dir_file` formats `<dir>/<file>` without duplicate slashes and fails closed (`0`) on `NULL`, empty components, or truncation.
  - `bbrecomp_parse_pointer_line` parses unsigned `0x`/`0X` hex or base-10 pointers (allowing whitespace and `#` comments) while rejecting leading `+`/`-` signs, `uint64_t` overflow, and trailing garbage.
- `apple/vendor/bloodborne-recomp/tools/recomp/scan.c`:
  - `c_string` dereferences `at(va + n, 1)` on every byte and verifies `at(va, n + 1)` before `write_string`, preventing out-of-bounds buffer reads and `NULL` dereferences across disjoint `PT_LOAD` segments.
  - `end_of_code` uses wraparound-safe subtraction bounds (`code_hi - pc >= 16` and `pc - end < 0x10000`).
  - `discover` flushes overlong `pointers` lines past `\n` so comment tails cannot inject forged candidate addresses, and `OPEN` fails closed via `bbrecomp_join_dir_file`.

## 3. Waves 154–156 — `gpu/shim` & `shader_recompiler` Toggle Parity, Provenance, & Strict Auditors (`#978`, `#905`, `#895`, `#844`, `#847`)
- `gpu/shim/bbport_shader_env.h` adds `LogLds` (`"BB_LOG_LDS"`), `ParseBoolToggle`, `ParseEnvBoolToggle`, `ParseExactOneToggle`, and `ParseEnvExactOneToggle`.
- `gpu/shim/bbport_shader_preload.h` aligns `CurrentFeatureFlags()` with ASCII-whitespace-trimmed boolean and exact-`"1"` rules while remaining buildable against minimal header stubs.
- `effect_loop_clamp_pass.cpp`, `shared_memory_bounds_pass.cpp`, `shared_memory_barrier_pass.cpp`, and `control_flow_graph.cpp` route `BB_EFFECT_LOOP_CLAMP`, `BB_LDS_BOUNDS`, `BB_WAVE_BUFFER_BARRIERS`, `BB_LOG_LDS`, and `BB_SCOPE_SPLIT_BARRIER` through `BbShaderEnv`, eliminating cache-identity vs. recompiler-pass divergence on empty, whitespace-padded, or `"10"` env values.
- Provenance synced across `apple/vendor/bbcpu/VENDOR.txt`, `apple/vendor/bloodborne-recomp/VENDOR.txt`, `gpu/VENDOR.txt`, and `docs/shadps4-triage.md`, backed by `tools/check_wave152_153_imported_bbcpu_recomp_and_bbrecomp_scan.py` and `tools/check_wave154_156_gpu_shader_env_toggles_and_provenance.py` (`50` unit tests).
