<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
# GPU Vendor `bbport:` Markers Audit (Wave 4)

- **Train / Branch:** Wave Train 8 (`swarm/wave38-roadmap-build-train`, stacked on `swarm/wave37-roadmap-build-train` / PR `#1155`)
- **Tracked Issues:** `#841`, `#842`, `#843`, `#845`
- **Upstream Baseline:** shadPS4 `b4e7ae7` (per `gpu/VENDOR.txt:2,12`)
- **Checker Script:** [`tools/check_bbport_markers.py`](../tools/check_bbport_markers.py)

## Why These Files Were Not Blindly Overwritten via MCP

The vendored C++ and GLSL files under `gpu/shadps4/` and `gpu/third_party/sirit/` are **not** edited blindly through MCP in this wave because:

1. **Truncated patch context at base commit `6849d33c`:** Commit inspection at `6849d33c` truncates full unified diffs for large vendor files, preventing verified line-exact hunk patching without a full local git checkout.
2. **External shared-core boundary safety:** `gpu/shadps4/` participates in the `-DBB_SHADPS4_CORE_DIR` shared-core split (`docs/shadps4-core-delta.md:11-29`). Blind full-file writes risk dropping concurrent renderer changes, misaligning line numbers, or clobbering Train 5 updates (such as PR `#1153`).
3. **Actionable alternative:** This ledger documents every audited unmarked file, its exact commit/line evidence, doc/triage omissions, and ready-to-apply `// bbport:` marker specs for a local checkout. `tools/check_bbport_markers.py` automates verification of marker presence and `gpu/VENDOR.txt` provenance in CI or pre-sync checks.

---

## Audit Ledger

| Issue | Path | Kind | Originating Commit(s) | Summary of Local Modification | Marker Status (pre-apply) | Doc / Triage Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `#841` | `gpu/shadps4/common/serdes.h` | Modified header | `c595c42b`, `aa14fcf5` | Adds `Archive::Remaining()`, `Reader::CanRead()`, and four `Reader::TryRead()` overloads (incl. `Container auto&`, `std::string&`) required by `gpu/shim/bbport_shader_preload.h:14,130-149` (`CacheIdentity::Deserialize`). | Missing `bbport:` | Omitted from `gpu/VENDOR.txt`, `docs/shadps4-triage.md` (still claims 192 files at line 5), and `docs/shadps4-core-delta.md`. `docs/apple/metal-renderer-inventory.md:259` has stale counts (`159` lines vs `199`, `1` marker vs `0`). |
| `#841` | `gpu/shadps4/common/slot_vector.h` | Modified header | `fddcf621` | Replaces reallocating `Reserve()`/`delete[]` with `SlotVectorReservePages` / `SlotVectorCommitPages` / `SlotVectorReleasePages` (`gpu/shim/common/slot_vector_pages.cpp:2`, which already carries `// bbport:`) and `AddChunk()`. | Missing `bbport:` | Documented at `docs/shadps4-triage.md:104`, omitted from `gpu/VENDOR.txt`. `docs/apple/metal-renderer-inventory.md:264` has stale line count (`299` vs `280`). |
| `#841`, `#842` | `gpu/shadps4/common/logging/log.h` | Modified header (shadowed) | `8d03e59b`, `c4035a29`, `61a88d58`, `ff440274`, `590e70b9`, `2bd88270` | Replaces `to_string_view` with `Common::Log::basename` and rewrites `LOG_GENERIC` parameters (`class_arg`, `level_arg`, `fmt_arg`) and level/basename lookup. **Shadowed** in all CMake targets (`bbnet`, `bbgpu`, tests at `gpu/CMakeLists.txt:227,268,308,396-627`) by `gpu/shim/common/logging/log.h:1-45`; `spdlog` is not declared via `find_package(spdlog)`. | Missing `bbport:` | Omitted from `gpu/VENDOR.txt`, `docs/shadps4-triage.md:5`, and `docs/shadps4-core-delta.md:51`. |
| `#841` | `gpu/shadps4/common/lru_cache.h` | Modified header | `75114926` | Changes `std::invoke_result` to `std::invoke_result_t` at line 59. | Missing `bbport:` | Documented at `docs/shadps4-triage.md:103`, omitted from `gpu/VENDOR.txt`. |
| `#843` | `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h` | Locally added header | `37c8eacb`, `bf953964` | Local scene-resolution helper header under `renderer_vulkan/`. | **Updated in Train 5 PR `#1153`** (verify with `check_bbport_markers.py`) | Verify listing in `docs/shadps4-triage.md`. |
| `#843` | `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp` | Locally added shader | `bf953964` | Local TAA sharpening compute shader. | **Updated in Train 5 PR `#1153`** (verify with `check_bbport_markers.py`) | Previously omitted from `docs/shadps4-triage.md:94-96` alongside `taa.comp`. |
| `#843` | `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp` | Modified source | `454d5437` | Deferred `IsRecordingDeferred` / `ReserveRecordData` / `RecordData` push descriptors (lines 42–76). Note: matching header `vk_pipeline_common.h:39` already uses `bbport:`. | Missing `bbport:` | Update `gpu/VENDOR.txt` / `docs/shadps4-triage.md` reference. |
| `#843` | `gpu/shadps4/video_core/amdgpu/pm4_cmds.h` | Modified header | `13486e5a` | Extracts `TestValue(u32)` for `BB_DRAW_PIPE` (lines 700–703). | Missing `bbport:` | Ensure preserved during upstream rebases. |
| `#843` | `gpu/shadps4/video_core/texture_cache/sampler.h` | Modified header | `bf953964` | Adds `extra_lod_bias = 0.0f` (line 20). Note: `texture_cache.h:219` already marks `extra_lod_bias` as `bbport:`. | Missing `bbport:` | Ensure preserved during upstream rebases. |
| `#843` | `gpu/shadps4/video_core/texture_cache/sampler.cpp` | Modified source (secondary note) | — | Unmarked Uncharted 2 Radeon 780M guard at lines 28, 69 (noted in `#843` evidence). | Missing `bbport:` | Omitted from `docs/shadps4-triage.md`. |
| `#845` | `gpu/third_party/sirit/include/sirit/sirit.h` | Modified vendored header | `5bdb6e6c` (shadPS4 PR `#5257`) | Declares `OpNClamp` (lines 859–861), called unconditionally by `gpu/shadps4/shader_recompiler/backend/spirv/emit_spirv_floating_point.cpp:156,162`. | Missing `bbport:` | Omitted from `gpu/VENDOR.txt:2,12-17`, `docs/code-map.md:248`, and `docs/shadps4-triage.md:122`. |
| `#845` | `gpu/third_party/sirit/src/instructions/extension.cpp` | Modified vendored source | `5bdb6e6c` (shadPS4 PR `#5257`) | Emits `GLSLstd450NClamp` (line 77), required by `emit_spirv_floating_point.cpp:156,162`. | Missing `bbport:` | Omitted from `gpu/VENDOR.txt`, `docs/code-map.md:248`, and `docs/shadps4-triage.md:122`. |

---

## Ready-to-Apply `// bbport:` Marker Specs (Local Checkout)

Apply these minimal comment-only edits locally (no behavior changes) and re-run `python3 tools/check_bbport_markers.py --strict`:

### 1. `gpu/shadps4/common/serdes.h` (`#841`)
- Above `Archive::Remaining()` (`:59-61`):
  ```cpp
  // bbport: bounds-checked deserialization helpers required by gpu/shim/bbport_shader_preload.h (c595c42b, aa14fcf5).
  ```
- Above `Reader::CanRead()` and `Reader::TryRead()` overloads (`:110-160`):
  ```cpp
  // bbport: non-throwing CanRead/TryRead overloads for CacheIdentity::Deserialize.
  ```

### 2. `gpu/shadps4/common/slot_vector.h` (`#841`)
- Above `SlotVectorReservePages` / `SlotVectorCommitPages` / `SlotVectorReleasePages` declarations (`:29-32`):
  ```cpp
  // bbport: page-backed SlotVector growth via gpu/shim/common/slot_vector_pages.cpp (fddcf621).
  ```
- Above `AddChunk()` and call sites (`:95,108,111-112,228,236-267`):
  ```cpp
  // bbport: preserve element pointers across Reserve() using committed page chunks.
  ```

### 3. `gpu/shadps4/common/logging/log.h` (`#841`, `#842`)
- **Preferred fix (`#842`):** Restore pristine upstream `b4e7ae7` copy because `gpu/shim/common/logging/log.h:1-45` intentionally shadows it across `bbnet`, `bbgpu`, and all CMake test targets (`gpu/CMakeLists.txt:227,268,308,396-627`).
- **If local edits are retained:** Place above line 48 (`Common::Log::basename` / `LOG_GENERIC`):
  ```cpp
  // bbport: shadowed by gpu/shim/common/logging/log.h in CMake builds; requires spdlog if included directly (#842).
  ```

### 4. `gpu/shadps4/common/lru_cache.h` (`#841`)
- Above `std::invoke_result_t` (`:59`):
  ```cpp
  // bbport: use std::invoke_result_t for compiler compatibility (75114926).
  ```

### 5. `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp` (`#843`)
- Above deferred push-descriptor recording block (`:42-76`):
  ```cpp
  // bbport: deferred push-descriptor recording (IsRecordingDeferred/ReserveRecordData/RecordData) (454d5437).
  ```

### 6. `gpu/shadps4/video_core/amdgpu/pm4_cmds.h` (`#843`)
- Above `TestValue(u32)` (`:700-703`):
  ```cpp
  // bbport: extracted TestValue(u32) helper for BB_DRAW_PIPE (13486e5a).
  ```

### 7. `gpu/shadps4/video_core/texture_cache/sampler.h` & `sampler.cpp` (`#843`)
- In `sampler.h:20` above `extra_lod_bias`:
  ```cpp
  // bbport: extra_lod_bias override matching texture_cache.h:219 (bf953964).
  ```
- In `sampler.cpp:28,69` above the Uncharted 2 Radeon 780M guard:
  ```cpp
  // bbport: Uncharted 2 Radeon 780M sampler guard (#843).
  ```

### 8. `gpu/third_party/sirit/` (`#845`)
- In `gpu/third_party/sirit/include/sirit/sirit.h:859-861` above `OpNClamp`:
  ```cpp
  // bbport: OpNClamp declaration from shadPS4 PR #5257 (5bdb6e6c); required by emit_spirv_floating_point.cpp:156,162.
  ```
- In `gpu/third_party/sirit/src/instructions/extension.cpp:77` above `GLSLstd450NClamp`:
  ```cpp
  // bbport: GLSLstd450NClamp emission from shadPS4 PR #5257 (5bdb6e6c); see #845.
  ```
- Optional follow-up: extract the sirit diff into `gpu/patches/sirit/` following the existing `gpu/patches/fsr-vulkan/` convention, and update `gpu/VENDOR.txt`, `docs/code-map.md:248`, and `docs/shadps4-triage.md:122`.

---

## Companion Documentation Updates Needed Locally

1. `gpu/VENDOR.txt`: record the `gpu/shadps4/common/` deviations (`serdes.h`, `slot_vector.h`, `lru_cache.h`, and shadowed status of `logging/log.h`) and the `gpu/third_party/sirit/` `OpNClamp` backport (`5bdb6e6c` / PR `#5257`).
2. `docs/shadps4-triage.md`: add `serdes.h`, `logging/log.h` (or mark restored), `scene_resolution.h`, `taa_sharpen.comp`, `sampler.cpp`, and note `sirit`'s `OpNClamp` dependency; refresh total file count.
3. `docs/shadps4-core-delta.md`: document the `serdes.h` `TryRead`/`CanRead` contract for `-DBB_SHADPS4_CORE_DIR` (or move those helpers into `gpu/shim/bbport_shader_preload.h`).
4. `docs/apple/metal-renderer-inventory.md`: refresh stale line/marker counts for `serdes.h` (`:259`) and `slot_vector.h` (`:264`).
5. `docs/code-map.md:248`: note the local `OpNClamp` patch on vendored `sirit`.
