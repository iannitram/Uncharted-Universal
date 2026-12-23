<!-- SPDX-License-Identifier: GPL-2.0-only -->

# Wave 80 — Imported `sirit`, `shadps4`, Wave64 Lowering & Peers Audit Plan

Scope: Wave Train 50 (`Waves 2–5`) for `iannitram/Uncharted-Universal` (`GPL-2.0-only`).
Tracked issues: `#845`, `#841`, `#842`, `#843`, `#895`, `#847`, `#144`, `#928`, `#929`.

## Wave 2 — Imported `sirit` & `shadps4` Core Annotations

- **`#845` (`gpu/third_party/sirit/src/instructions/extension.cpp`)**: Add explicit
  `// bbport:` provenance above `DEFINE_TRINARY(GetGLSLstd450(), OpNClamp, GLSLstd450NClamp)`
  documenting local `OpNClamp` / `GLSLstd450NClamp` support from shadPS4 PR #5257
  (GCN NaN semantics).
- **`#841` (`gpu/shadps4/common/lru_cache.h`)**: Document the `std::invoke_result_t` fix
  directly above `ForEachItemBelow` so early-stop boolean predicates compile under strict C++20.
- **`#841, #842` (`gpu/shadps4/common/logging/log.h`)**: Mark local `Common::Log::basename`
  and `LOG_GENERIC` macro parameter edits (`#841`) and document that
  `gpu/shim/common/logging/log.h` shadows the vendored header across all CMake targets (`#842`).

## Wave 3 — Vulkan Pipeline, Sampler & Wave64 Subgroup Lowering

- **`#843, #144` (`gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp`)**: Annotate
  `if (uses_push_descriptors)` with the deferred recording chunk layout
  (`IsRecordingDeferred` / `ReserveRecordData` / `RecordData`, `#843`) and the
  RDNA4 / U-BLACKPIX (`#130`, `#144`) descriptor binding trace anchor.
- **`#843` (`gpu/shadps4/video_core/texture_cache/sampler.h`)**: Annotate
  `UsesCustomBorderColor` for custom border color helpers, deterministic `SamplerKey`,
  and `extra_lod_bias` support.
- **`#895` (`gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp`)**: Implement
  dual subgroup-size lowering (`sg_size == 16` for Google Tensor / Mali-G710 `#895` / `#536`,
  and `sg_size == 32`):
  - Include `<bit>` and compute `sg_shift = std::countr_zero(sg_size)`,
    `lane_mask = sg_size - 1u`, `words_per_wave = 64u / sg_size`, and
    `wave_stride_mask = ~(words_per_wave * 4u - 1u)`.
  - Align `scratch_base` to `words_per_wave * sizeof(u32)` so wave-aligned LDS loads stay
    in-bounds even when guest `shared_memory_size` is only 8-byte aligned.
  - `Ballot`: keep 64-bit LDS reload on 32-lane devices; on 16-lane devices, mask to
    `0xFFFFu`, write per-subgroup word, reload `w0..w3` from `wave_base + {0, 4, 8, 12}`,
    reconstruct `lo32` / `hi32`, and pack via `PackUint2x32(CompositeConstruct(lo32, hi32))`.
  - `ReadLane`: replace hardcoded `31`, `5u`, `~7u` with `lane_mask`, `sg_shift`, and
    `wave_stride_mask` so 16-lane and 32-lane broadcasts both work.

## Wave 4 — Peer Registry & Vendor Provenance (`#847`)

- `PEERS.md` records `Wozzardman/shadp2p` and `IFreemz/shadPS4-Bloodborne-DLSS-FSR`
  without the stale `(#427, partial)` tag.
- `gpu/VENDOR.txt` records both `OpNClamp` and `lower_wave64_pass.cpp`.

## Wave 5 — Follow-on CPU/Runtime Coordination (`#928`, `#929`)

- `#928` and `#929` track follow-on `bbcpu` / runtime integration checks that consume the
  verified GPU/shader invariants above without modifying vendored headers outside `bbport:`
  annotations and `lower_wave64_pass.cpp`.

## Verification

- Standalone C++20 harness (`verify_wave64.cpp`) exercises `sg_size` 16 and 32 for both
  `Ballot` (with dirty upper-16-bit injection) and `ReadLane` across aligned and unaligned
  shared-memory bases.
- `tools/check_wave80_imported_sirit_shadps4_wave64_and_peers.py` audits all 7 issues
  (`845, 841, 842, 843, 895, 847, 144`) via `audit_repo(root: Path)` and CLI `--json --strict`.
- `tests/test_wave80_imported_sirit_shadps4_wave64_and_peers.py` runs 24 stdlib-only unit
  tests covering synthetic clean pass, single-issue mutations, and CLI exit behavior.
