<!-- SPDX-License-Identifier: GPL-2.0-only -->
# Waves 172–176 (Train 70): Imported bbcpu Watch/Format Helpers, bbrecomp Hex Parsing, and GPU Unsigned Env Hardening

## Scope

Train 70 continues the `Uncharted-Universal` (`GPL-2.0-only`) hardening series across the imported/vendored C/C++ surfaces while preserving the core/shim boundary allowlist (`gpu/shim/bbport_core_boundary.h`) and licence policy (`packaging/licence_check.py apple`).

## Summary by Wave

### Wave 172 — `bbcpu` Watch/Range & Formatting Primitives (`#928`)
- Neon's slice hardens `apple/vendor/bbcpu` with shared `bb_x86_range_contains`, `bb_x86_snprintf_clamped_len`, and `bb_x86_parse_int_bounded` helpers across `x86_sem.h` and its callers.

### Wave 173 — `bloodborne-recomp` Hex Span & Buffer Append Hardening (`#929`)
- Neon's slice hardens `apple/vendor/bloodborne-recomp` with shared `bbrecomp_parse_hex_bytes_line`, `bbrecomp_parse_hex_span`, `bbrecomp_parse_int_bounded`, and `bbrecomp_buf_append_advance` helpers.

### Wave 174 — `gpu/shim` & `gpu/shadps4` Strict Unsigned MiB/KiB & Thread-Count Env Parsing (`#967`, `#17`)
- `gpu/shim/bbport_threads.h` (already allowlisted in `AllowedShimHeaders` of `gpu/shim/bbport_core_boundary.h`):
  - Adds `BbThreads::ParseEnvU64Bounded(raw, min_val, max_val, fallback)` using strict unsigned base-10 digit accumulation (rejecting `nullptr`, empty/whitespace-only strings, leading `+`/`-`, trailing garbage like `"512MB"`, and `min_val > max_val`, while clamping overflow to `max_val`).
  - Adds `BbThreads::ParseEnvMiBBytes(raw, fallback_mib, max_mib)` capping `effective_max` at `UINT64_MAX >> 20` so `<< 20` never wraps.
- Routes 8 imported `gpu/shadps4` env parsing sites through `BbThreads`:
  1. `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_serialization.cpp` (`BB_WARM_THREADS`): fixes signed-to-unsigned wrap (`atoi("-1") -> 4294967295u -> 64`) via `ParseEnvIntBounded(env, 1, 64, static_cast<int>(threads))`.
  2. `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp` (`BB_PREP_WORKERS`): preserves `fallback` on invalid input like `"auto"` via `ParseEnvIntBounded(env, 0, 16, static_cast<int>(fallback))`.
  3. `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp` (`BB_FRAMES_AHEAD`): replaces `std::atoi` with `ParseEnvIntBounded(std::getenv("BB_FRAMES_AHEAD"), 0, 16, 1)`.
  4. `gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp` (`BB_DUMP_FRAMES`): replaces `std::atoi` with `ParseEnvIntBounded(std::getenv("BB_DUMP_FRAMES"), 1, 10000, 8)`.
  5. `gpu/shadps4/video_core/renderer_vulkan/vk_vram.h` (`EnvMiB`, `TestLimit`, `BB_TEST_VRAM_MB`): routes through `ParseEnvU64Bounded` and `ParseEnvMiBBytes`.
  6. `gpu/shadps4/video_core/renderer_vulkan/vk_staging_buffer_pool.cpp` (`BB_STAGING_KEEP_MB`): routes through `ParseEnvMiBBytes(std::getenv("BB_STAGING_KEEP_MB"), 512) / BLOCK_SIZE`.
  7. `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` (`BB_GC_BUDGET_MB`, `BB_GC_BUDGET_CAP_MB`): routes both sites through `ParseEnvMiBBytes`.
  8. `gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp` (`BB_COPY_MERGE_KB`): routes through `ParseEnvU64Bounded(std::getenv("BB_COPY_MERGE_KB"), 0, (1ull << 30), 64) * 1024ull`.
- `tests/test_wait_backoff.cpp` adds runtime assertions for `ParseEnvU64Bounded` and `ParseEnvMiBBytes`.

### Wave 175 — GPU Provenance, Triage, Peers & Auditor (`#844`, `#847`)
- Updates `gpu/VENDOR.txt`, `docs/shadps4-triage.md`, and `PEERS.md`.
- Adds `tools/check_wave174_176_gpu_mib_thread_env_and_provenance.py` and `tests/test_wave174_176_gpu_mib_thread_env_and_provenance.py`.

### Wave 176 — Adversarial Audit & Reconciliation
- Carbon audits all Train 70 changes end-to-end before push.

## Verification

- `python3 tools/check_wave174_176_gpu_mib_thread_env_and_provenance.py --strict`
- `python3 -m unittest tests/test_wave174_176_gpu_mib_thread_env_and_provenance.py -v`
