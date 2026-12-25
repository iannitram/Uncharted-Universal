<!-- SPDX-License-Identifier: GPL-2.0-only -->
# Waves 162–166 (Train 68): Imported bbcpu Range Helpers, bbrecomp Alloc Hardening, and GPU Shader Cache Parity

## Scope

Train 68 continues the `Uncharted-Universal` (`GPL-2.0-only`) hardening and parity series across the three imported/vendored surfaces while keeping the core/shim boundary allowlist (`gpu/shim/bbport_core_boundary.h`) and licence policy (`packaging/licence_check.py apple`) intact.

## Summary by Wave

### Wave 162 — `bbcpu` Range & Token Parsing Unification (`#928`)
- `apple/vendor/bbcpu/VENDOR.txt` records the `x86_sem.h` additions: `bb_x86_range_valid`, `bb_x86_ranges_overlap`, `bb_x86_parse_u64_token`, and `bb_x86_parse_offset_size_pair`.
- `recomp.c`, `record.c`, and `cpu.c` route range checks and offset/size token parsing through those shared primitives.

### Wave 163 — `bloodborne-recomp` Allocation & Line-Tail Hardening (`#929`)
- `apple/vendor/bloodborne-recomp/VENDOR.txt` records `bbrecomp_elf64.h` additions: `bbrecomp_xrealloc_array` and `bbrecomp_flush_line_tail`.
- `tools/recomp/scan.c` and `tools/recomp/bbrecomp.c` unify dynamic array growth (`0` raw `realloc` calls), `@LIST` line-tail/token hardening, and `bbrecomp_join_dir_file` for `imports.tsv`/`calls.tsv`.

### Wave 164 — `gpu/shim` & `gpu/shadps4` Shader Cache Key & Toggle Unification (`#978`, `#905`, `#895`)
- `gpu/shim/bbport_shader_env.h`:
  - Adds `FocusFix = "BB_FOCUS_FIX"` and `PrepCompile = "BB_PREP_COMPILE"`.
  - Adds `constexpr int ParseNanGuardMode(const char* raw) noexcept` and `ParseEnvNanGuardMode() noexcept`: trims ASCII whitespace and returns `0` iff exact `"0"`, `2` iff exact `"2"`, and `1` otherwise (eliminating `env[0]` prefix/whitespace bugs on `"00"`, `"20"`, `" 0 "`, `" 2 "`).
- `gpu/shim/bbport_nan_guard.h`:
  - Includes `"bbport_shader_env.h"`, exposes `BbNanGuard::ParseNanGuardMode(const char*)`, and delegates `NanGuardMode()` directly to `BbShaderEnv::ParseEnvNanGuardMode()`.
- `gpu/shim/bbport_focus_fix.h`:
  - Includes `"bbport_shader_env.h"`, adds `BbFocusFix::FocusFixEnabled()`, and routes `FocusCentreShader(unsigned long long)` through it.
- `gpu/shim/bbport_shader_preload.h`:
  - Adds `FeatureFlag::NanGuardClampInf = 1ull << 9` and `FeatureFlag::FocusFix = 1ull << 10`.
  - Updates `CurrentFeatureFlags()` so `BB_NAN_GUARD=0/1/2` distinguishes `NanGuard` and `NanGuardClampInf`, and `BB_FOCUS_FIX` sets `FeatureFlag::FocusFix` (while preserving Wave 154 `trim_ws` helpers verbatim).
- `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp`:
  - Includes allowlisted `"bbport_shader_env.h"`.
  - Routes `BB_INTERP_INT_FIX` through `BbShaderEnv::detail::TrimAsciiWhitespace` + `BbShaderEnv::ParseBoolToggle(env, false)` when non-empty (falling back to the NVIDIA non-barycentric hardware default when unset or whitespace-only), achieving 1:1 parity with `BbShaderPreload::CurrentFeatureFlags()`.
  - Routes `BB_PREP_COMPILE` through `BbShaderEnv::ParseBoolToggle(env, worker_compile)`.
- `tests/test_nan_guard.cpp` and `tests/test_shader_preload.cpp` add `static_assert` and runtime parity coverage for `ParseNanGuardMode`, `BbFocusFix`, `FeatureFlag::NanGuardClampInf`, `FeatureFlag::FocusFix`, and `BB_INTERP_INT_FIX`.

### Wave 165 — Provenance Sync & Automated Audit (`#844`, `#847`)
- Syncs `apple/vendor/bbcpu/VENDOR.txt`, `apple/vendor/bloodborne-recomp/VENDOR.txt`, `gpu/VENDOR.txt`, and `docs/shadps4-triage.md`.
- Adds `tools/check_wave164_166_gpu_shader_cache_parity_and_provenance.py` (`--repo-root`/`--root`, `--strict`, `--json`) and `tests/test_wave164_166_gpu_shader_cache_parity_and_provenance.py` (25 unit tests including compiled C++20 behavioral verification).

## Verification

- `python3 tools/check_wave164_166_gpu_shader_cache_parity_and_provenance.py --repo-root . --strict`
- `python3 -m unittest tests/test_wave164_166_gpu_shader_cache_parity_and_provenance.py`
- `python3 tools/check_wave154_156_gpu_shader_env_toggles_and_provenance.py --repo-root . --strict`
- `python3 -m unittest tests/test_core_delta.py`
