# GPU Shadowed Logger, Sirit `OpNClamp`, `bbport:` Provenance, and `PEERS.md`/`SPEC.md` Reconciliation Plan

**Wave Train:** 21 (`Wave 51`, branch `swarm/wave51-roadmap-build-train`)  
**Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)  
**Issues Covered:** `#842`, `#845`, `#841`, `#843`, `#847`, `#850`  
**Checker:** `tools/check_gpu_shadowed_log_sirit_and_spec_peers.py`  
**Tests:** `tests/test_wave51_gpu_shadowed_log_sirit_and_spec_peers.py`

> This document is an operational remediation plan and provenance ledger. It contains no proprietary game data or assets.

---

## 1. Verified Issue Findings

### `#842` — Shadowed `gpu/shadps4/common/logging/log.h` and Unconfigured `spdlog`
- **Build-system reality:** `gpu/CMakeLists.txt` compiles `shim/common/logging/log.cpp` and places `shim` ahead of `${BB_SHADPS4_CORE_DIR}` and `${BB_SHADPS4_NET_DIR}` on the include path.
- **Shadowing effect:** `gpu/shim/common/logging/log.h` shadows `gpu/shadps4/common/logging/log.h` across `bbnet`, `bbgpu`, and test targets.
- **Missing dependency configuration:** `gpu/CMakeLists.txt` never calls `find_package(spdlog)`.
- **Unmarked local drift:** Despite being shadowed, `gpu/shadps4/common/logging/log.h` carries uncompiled local macro rewrites (`Common::Log::basename` and `LOG_GENERIC` with `class_arg` / `level_arg` / `fmt_arg`) without `bbport:` markers and without corresponding entries in `gpu/VENDOR.txt` or `docs/shadps4-triage.md`.

### `#845` — `sirit` `OpNClamp` / `GLSLstd450NClamp` Without Provenance
- **Upstream port:** Commit `5bdb6e6c` (port of shadPS4 PR `#5257`) added `OpNClamp` to `gpu/third_party/sirit/include/sirit/sirit.h` and `GLSLstd450NClamp` to `gpu/third_party/sirit/src/instructions/extension.cpp` (consumed by `emit_spirv_floating_point.cpp`).
- **Missing provenance:** Neither sirit file carries a `bbport:` marker explaining the patch, and neither `gpu/VENDOR.txt` nor `docs/shadps4-triage.md` records `OpNClamp`, PR `#5257`, or commit `5bdb6e6c`.

### `#841` — Unmarked Local Edits in `gpu/shadps4/common/*`
Four locally modified headers under `gpu/shadps4/common/` need `bbport:` markers and complete `gpu/VENDOR.txt` + `docs/shadps4-triage.md` coverage:
1. `gpu/shadps4/common/serdes.h` (`Reader::TryRead` / `CanRead`)
2. `gpu/shadps4/common/slot_vector.h` (`SlotVectorReservePages`)
3. `gpu/shadps4/common/logging/log.h` (tracked jointly under `#842` for shadowing / `spdlog`)
4. `gpu/shadps4/common/lru_cache.h` (`std::invoke_result_t`)

### `#843` — Unmarked Local Additions/Edits in `gpu/shadps4/video_core/*`
Five locally added or modified files under `gpu/shadps4/video_core/` require `bbport:` markers and complete `gpu/VENDOR.txt` + `docs/shadps4-triage.md` coverage:
1. `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`
2. `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`
3. `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp` (deferred push descriptors)
4. `gpu/shadps4/video_core/amdgpu/pm4_cmds.h` (`TestValue`)
5. `gpu/shadps4/video_core/texture_cache/sampler.h` (`extra_lod_bias`)

### `#847` & `#850` — Post-Train `PEERS.md`, `SPEC.md`, and `crates/core/src/trophies.rs` Reconciliation
To avoid merge conflicts across active stacked PR trains, `PEERS.md` and `SPEC.md` remain **untouched** during the stacked build train and are reconciled immediately post-train:
- **`PEERS.md` (`#847`):**
  - Remove `(partial)` from `PEERS.md:67` (`#427` / `#450`).
  - Add `Wozzardman/shadp2p` and `IFreemz/shadPS4-Bloodborne-DLSS-FSR`.
- **`SPEC.md` (`#850`):**
  - Replace stale `host runtime (\`src/\`)` references with `crates/runtime`.
  - Replace deleted `packaging/windows/make_uncharted_art.py` references with `launcher/uncharted_art.py`.
  - Document the Windows CMake → Cargo build order.
  - Replace `"bbnet stays as upstream has it"` with `Wozzardman/shadp2p` `bbnet` provenance and `np_tus.cpp` `bbport:` edits.
  - Update Won't entries to reflect shipped launcher trophies (`#12`) and selectable `5120x2160` output (`#158`).
- **`crates/core/src/trophies.rs` (`#850`):**
  - Remove stale `src/runtime_trophy.c` / Won't comments (or qualify any historical reference explicitly with `deleted`, `removed`, `retired`, `historical`, `former`, or `legacy`).

---

## 2. Remediation Plan

1. **Tag local vendor drift (`#842`, `#845`, `#841`, `#843`):**
   - Add concise `// bbport:` comments describing each local deviation in:
     - `gpu/shadps4/common/logging/log.h` (note shim precedence or align with upstream)
     - `gpu/third_party/sirit/include/sirit/sirit.h` and `gpu/third_party/sirit/src/instructions/extension.cpp` (cite `5bdb6e6c` / shadPS4 PR `#5257`)
     - `gpu/shadps4/common/serdes.h`, `slot_vector.h`, `lru_cache.h`
     - `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`, `host_shaders/taa_sharpen.comp`, `renderer_vulkan/vk_pipeline_common.cpp`, `amdgpu/pm4_cmds.h`, `texture_cache/sampler.h`
2. **Update vendor ledgers (`#845`, `#841`, `#843`):**
   - Add `OpNClamp` / `#5257` / `5bdb6e6c` to `gpu/VENDOR.txt`.
   - Record the common headers (`serdes.h`, `slot_vector.h`, `lru_cache.h`, `logging/log.h`) and video-core files (`taa_sharpen.comp`, `scene_resolution.h`, `vk_pipeline_common.cpp`, `pm4_cmds.h`, `sampler.h`) in `docs/shadps4-triage.md`.
3. **Decide `#842` logger direction:**
   - Either keep `shim/common/logging/log.cpp` as the intentional override (and document it with `bbport:` markers in `gpu/shadps4/common/logging/log.h` and `docs/shadps4-triage.md`), or configure `find_package(spdlog REQUIRED)` in `gpu/CMakeLists.txt` and drop the shadowed rewrite.
4. **Post-train companion parity (`#847`, `#850`):**
   - Once stacked PRs merge, apply the `PEERS.md`, `SPEC.md`, and `crates/core/src/trophies.rs` updates in a single dedicated documentation reconciliation PR and verify `--strict` passes with zero findings.

---

## 3. CLI Usage

Run from repository root (report mode always exits `0`; `--strict` exits `1` when any finding is reported):

```bash
# Report mode (human-readable)
python3 tools/check_gpu_shadowed_log_sirit_and_spec_peers.py --root .

# Report mode (machine-readable JSON)
python3 tools/check_gpu_shadowed_log_sirit_and_spec_peers.py --root . --json

# Strict CI gate (exits 1 if finding_count > 0)
python3 tools/check_gpu_shadowed_log_sirit_and_spec_peers.py --root . --strict

# Unit tests (pure stdlib, in-process via importlib.util)
python3 -m unittest tests/test_wave51_gpu_shadowed_log_sirit_and_spec_peers.py
```

---

## 4. Check IDs & Finding Codes

| Check ID | Issues | Finding Code | Trigger Condition |
| --- | --- | --- | --- |
| `shadowed_shadps4_log_and_spdlog_842` | `#842` | `missing_gpu_log_targets_842` | One or more of `gpu/shadps4/common/logging/log.h`, `gpu/shim/common/logging/log.h`, `gpu/CMakeLists.txt` is missing. |
| `shadowed_shadps4_log_and_spdlog_842` | `#842` | `shadowed_log_h_unmarked_local_drift_842` | `gpu/shadps4/common/logging/log.h` contains `Common::Log::basename` or `class_arg` without a `bbport:` marker. |
| `shadowed_shadps4_log_and_spdlog_842` | `#842` | `unconfigured_spdlog_without_shim_precedence_842` | `gpu/shadps4/common/logging/log.h` includes `<spdlog/` while `gpu/CMakeLists.txt` lacks both `find_package(spdlog` and the `shim/common/logging/log.cpp` override. |
| `sirit_opnclamp_and_vendor_provenance_845` | `#845` | `missing_sirit_targets_845` | One or more of `gpu/third_party/sirit/include/sirit/sirit.h`, `gpu/third_party/sirit/src/instructions/extension.cpp`, `gpu/VENDOR.txt` is missing. |
| `sirit_opnclamp_and_vendor_provenance_845` | `#845` | `sirit_opnclamp_missing_bbport_marker_845` | `OpNClamp` in `sirit.h` or `GLSLstd450NClamp` in `extension.cpp` is present without `bbport:` in both sirit files. |
| `sirit_opnclamp_and_vendor_provenance_845` | `#845` | `vendor_txt_omits_sirit_opnclamp_patch_845` | Any of `OpNClamp`, `#5257`, or `5bdb6e6c` is absent from `gpu/VENDOR.txt`. |
| `common_and_video_core_bbport_coverage_841_843` | `#841`, `#843` | `missing_gpu_bbport_targets_841_843` | Any of the 3 common headers, 5 video-core files, or `docs/shadps4-triage.md` is missing. |
| `common_and_video_core_bbport_coverage_841_843` | `#841`, `#843` | `common_headers_missing_bbport_or_triage_841` | Any of `serdes.h`, `slot_vector.h`, `lru_cache.h` lacks `bbport:`, or `serdes.h` is missing from `docs/shadps4-triage.md`. |
| `common_and_video_core_bbport_coverage_841_843` | `#841`, `#843` | `video_core_files_missing_bbport_or_triage_843` | Any of `scene_resolution.h`, `taa_sharpen.comp`, `vk_pipeline_common.cpp`, `pm4_cmds.h`, `sampler.h` lacks `bbport:`, or `taa_sharpen.comp` is missing from `docs/shadps4-triage.md`. |
| `peers_spec_and_trophies_docstring_drift_847_850` | `#847`, `#850` | `missing_peers_spec_targets_847_850` | One or more of `PEERS.md`, `SPEC.md`, `crates/core/src/trophies.rs` is missing. |
| `peers_spec_and_trophies_docstring_drift_847_850` | `#847`, `#850` | `peers_partial_427_or_missing_forks_847` | `PEERS.md` contains `(#427, partial)` or omits `Wozzardman/shadp2p` or `IFreemz`. |
| `peers_spec_and_trophies_docstring_drift_847_850` | `#847`, `#850` | `spec_stale_runtime_art_build_or_wonts_850` | `SPEC.md` contains `host runtime (\`src/\`)`, `make_uncharted_art.py`, `bbnet stays as upstream has it`, or `trophies to the launcher (#12)`. |
| `peers_spec_and_trophies_docstring_drift_847_850` | `#847`, `#850` | `trophies_rs_stale_runtime_trophy_c_850` | `crates/core/src/trophies.rs` mentions `runtime_trophy.c` without a historical qualifier (`deleted`, `removed`, `retired`, `historical`, `former`, `legacy`). |
