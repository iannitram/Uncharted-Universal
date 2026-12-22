# Wave 59 Plan — U2 Train, Deck 30 Hz Physics, 5K2K, Pad/RU, RDNA4, DOF, Textures, U3 Cutscenes & VK Doc Hygiene

**Wave Train:** 29 (`Wave 59`, Waves 2–3)
**Builder:** Neon
**Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
**Base Stack:** `swarm/wave58-roadmap-build-train` @ `3f15f8fcdd1d4779764f9f52f716ec23524c0fc3` (PR `#1176`)
**Date:** `2026-12-20`
**Scope:** `14` issues (`7` Wave 2 + `7` Wave 3), `2` standalone stdlib checkers, `2` hermetic `unittest` suites (`48` total test methods)

---

## 1. Deliverables

| File | Role | Issues | Tests |
| --- | --- | --- | --- |
| `docs/wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md` | Architectural & verification blueprint | All `14` | — |
| `tools/check_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py` | Wave 2 static audit checker | `115, 117, 109, 158, 624, 167, 70` | — |
| `tests/test_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py` | Wave 2 hermetic `unittest` suite | `115, 117, 109, 158, 624, 167, 70` | `24` |
| `tools/check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py` | Wave 3 static audit checker | `144, 129, 128, 63, 64, 108, 844` | — |
| `tests/test_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py` | Wave 3 hermetic `unittest` suite | `144, 129, 128, 63, 64, 108, 844` | `24` |

---

## 2. Shared Checker & Test Contract

Both checkers export:

- `SCHEMA_VERSION = 1`
- `WAVE = 59`
- `CHECKER_NAME = "<stem>"`
- `ISSUES = [...]` (exact 7-int list)
- `CHECKER_ISSUES = ISSUES`
- `run_audit(repo_root: Path) -> Dict[str, Any]` returning:
  ```json
  {
    "schema_version": 1,
    "wave": 59,
    "checker": "<stem>",
    "issues": [...],
    "passed": true,
    "finding_count": 0,
    "findings": []
  }
  ```
- Each finding dict contains `{"code": str, "issue": int, "message": str, "path": str}` (plus optional `"details"`).
- `main(argv: Optional[List[str]] = None) -> int` accepts:
  - `--repo-root` (default `"."`)
  - `--json` (`action="store_true"`, JSON printed by default)
  - `--strict` (`action="store_true"`)
- Exit semantics:
  - Non-strict mode ALWAYS exits `0` even when findings are present.
  - `--strict` exits `1` when `findings` is non-empty and `0` when clean.

---

## 3. Wave 2 — U2 Train, Deck 30 Hz Physics, 5K2K, ViGEmBus, Game Mode & Russian Overlay

Checker: `tools/check_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py`
Test suite: `tests/test_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py` (`24` methods)

| Issue | Area | Target Paths | Finding Codes |
| --- | --- | --- | --- |
| `#115` | U2 Jungle Train ~23 FPS profiling & soak contract | `tools/soak.sh`, `tools/ab.sh`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`, `crates/runtime/src/thread.rs` | `U2_TRAIN_SOAK_OR_AB_HARNESS_MISSING`, `U2_TRAIN_DRAW_READBACK_PROFILING_MISSING`, `U2_TRAIN_REGRESSION_BUDGET_MISSING` |
| `#117` | `U1-U2-PHYS` Steam Deck 30 Hz jump/climb velocity normalization | `crates/runtime/src/time.rs`, `crates/core/src/run_env.rs`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `DECK30_PHYSICS_TIMESTEP_CLAMP_MISSING`, `DECK30_RAYCASTER_READBACK_SYNC_MISSING` |
| `#109` | `[Review U01]` U2 `iSubMesh < m_numSubMeshInstances` assertion & 30-min soak | `crates/runtime/src/memory.rs`, `crates/runtime/src/loader.rs`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | `U2_ISUBMESH_ASSERT_SUPPRESSED`, `U2_STREAMING_EOP_LIFETIME_DIAG_MISSING` |
| `#158` | `5120x2160` (5K2K Ultrawide) Display page, `render_size`, & overlay parity | `app/src/vm/settings.rs`, `crates/core/src/render_size.rs`, `gpu/shim/bbport_overlay.cpp` | `ULTRAWIDE_5K2K_UI_OR_CORE_MISSING`, `ULTRAWIDE_5K2K_OVERLAY_MISMATCH` |
| `#624` | Windows ViGEmBus MSI unattended / driver pre-check hygiene | `docs/windows-testing.md`, `tools/check_vigembus_hygiene.ps1`, `tools/`, `scripts/`, `crates/` | `VIGEMBUS_AUTO_DRIVER_INSTALL_HAZARD`, `VIGEMBUS_PRECHECK_OR_MSI_AUDIT_MISSING` |
| `#167` | Game Mode full-screen controller menu (`after-1.0` scope & boundary) | `SPEC.md`, `gpu/shim/bbport_overlay.cpp`, `crates/runtime/src/pad.rs`, `crates/core/src/saves.rs` | `GAMEMODE_MENU_SPEC_BOUNDARY_DRIFT`, `GAMEMODE_SWITCH_EXIT_CONTRACT_MISSING` |
| `#70` | Russian (`BB_LANGUAGE=8`) in-game settings menu | `gpu/shim/bbport_overlay.cpp` | `OVERLAY_RU_WRAPPER_MISSING`, `OVERLAY_RU_UNTRANSLATED_LITERALS` |

### Key Wave 2 Guardrails
- `#115` verifies `BB_FRAME_STATS`, `1%_low` / `p99` / `avg_fps`, draw/readback/CPU-wait instrumentation without legacy `src/runtime_thread.c`, and a `>= 20%` (`1.20` / `20%`) gain gate.
- `#117` enforces a 30 Hz delta-time clamp/fixed-step guard and raycaster readback coordination without legacy `src/runtime_time.c`.
- `#109` bans hiding `iSubMesh` assertion failures and requires EOP timing, lifetime, raycaster copy sync, and `30m_soak` / `cold_warm_shader_cache` tracking.
- `#158` keeps `"5120x2160"` synchronized across launcher `RESOLUTIONS`, `render_size.rs` (no `3200x1800` cap), and `bbport_overlay.cpp`.
- `#624` forbids unattended ViGEmBus/vgamepad driver launches and requires `sc query ViGEmBus` (`1060`) plus `MsiInstaller` `1040`/`1042` and `consent.exe`/`msiexec.exe` cleanup checks.
- `#167` preserves the `after-1.0` `SPEC.md` boundary, `ImGuiConfigFlags_NavEnableGamepad`, and `pad.rs`/`saves.rs` hook contracts.
- `#70` requires `T(const char* en, const char* ru)` checking `BB_LANGUAGE == "8"` with Cyrillic font range, flags bare ImGui literals for the 5 key post-`9050e79` items, verifies `###` widget IDs on translated `Checkbox`/`BeginCombo`, and validates matching `%` format specifiers between `en` and `ru`.

---

## 4. Wave 3 — RDNA 4 Black Weapons, DOF Blur, U1 Textures, U3 Geometry/Video, FSR 3.1/TAA & VK Comments

Checker: `tools/check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py`
Test suite: `tests/test_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py` (`24` methods)

| Issue | Area | Target Paths | Finding Codes |
| --- | --- | --- | --- |
| `#144` | U2 weapons render black on AMD RDNA 4 (`RX 9070 XT` / `RX 6600`) | `gpu/shadps4/shader_recompiler/`, `gpu/shadps4/video_core/` | `RDNA4_WEAPON_MATERIAL_NAN_OR_SPECULAR_MISSING`, `RDNA4_BLACKPIX_DEDUP_TRACE_MISSING` |
| `#129` | `U2-DOF` aiming full-screen blur in U2 & zoom blur in U3 | `crates/core/src/run_env.rs`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` | `DOF_TINY_READBACK_DEFAULT_MISSING`, `DOF_STALE_DEPTH_OR_COC_INPUT_HAZARD` |
| `#128` | `U1-TEX` Uncharted 1 blue textures (Ch. 2+) & lower-half stripes (Ch. 6+) | `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `U1_BLUE_TEX_SWIZZLE_OR_EXPAND_MISSING`, `U1_CH6_LOWER_HALF_STRIPE_BARRIER_MISSING` |
| `#63` | `[Review U03]` U3 missing climbable geometry & view-blocking corruption | `gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` | `U3_GEOM_VECTOR_MEMORY_TRANSLATE_MISSING`, `U3_GEOM_CACHE_BARRIER_OR_TRACE_MISSING` |
| `#64` | `[Review U04]` U3 video freezes while audio advances (`videodec2` 60 Hz) | `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp` | `U3_VIDEODEC2_PTS_OR_DRAIN_STALL`, `U3_VIDEODEC2_SILENT_DECODE_ERROR` |
| `#108` | FSR 3.1 allow-list (`RADV PHOENIX` / `RADV STRIX_HALO`) & TAA ghosting/sharpen | `gpu/shim/`, `crates/core/src/tune.rs`, `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp` | `FSR31_RADV_ALLOWLIST_MISSING`, `TAA_GHOSTING_SHARPEN_SHADER_MISSING` |
| `#844` | Stale deleted `run.py` comments in VK C++ files | `gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` | `VK_STALE_RUN_PY_ENV_COMMENT`, `VK_MISSING_RUN_ENV_ATTRIBUTION` |

### Key Wave 3 Guardrails
- `#144` checks `gfx12`/`rdna4` NaN/denorm/specular clamps, forbids `disable_rdna4_material_guard`, and requires `#130` dedup trace markers.
- `#129` verifies `BB_TINY_READBACK` and `BB_READBACK_SMALL_BUFFERS` in `run_env.rs` (no `run.py` reference) plus CoC/depth/tiny-readback barrier guards.
- `#128` requires BCn/sRGB swizzle/expand stale-copy guards and `BUFFER_WBINVL1` / `stripe_barrier_guard` synchronization.
- `#63` enforces `vector_memory.cpp` bounds guards and `texture_cache.cpp` `u3_geometry_barrier_guard`.
- `#64` requires `videodec2` PTS monotonicity / return-code diagnostics, flush/drain/reset, and explicit `ORBIS_VIDEODEC2_ERROR_*` propagation (no silent decode error swallowing).
- `#108` enforces `PHOENIX` and `STRIX_HALO` in the RADV FSR 3.1 allow-list and `bbport:` history-clamp/RCAS parameters in `taa_sharpen.comp`.
- `#844` verifies all three C++ files exist, contain zero references to deleted `run.py`, and attribute `BB_JITTER_PS`, `BB_COPY64_EOP_READBACK`, and `BB_TINY_READBACK` to `run_env` (`crates/core/src/run_env.rs`).

---

## 5. Repository Hygiene & Verification Strategy

- Pure Python 3 stdlib only across all checkers and tests (no third-party packages).
- Exact 5-line teaching header with `License: GPL-2.0-only` on lines 1–5 of every `.py` file.
- Forbidden tokens avoided verbatim in all `.py` and `.md` files (use `<TITLE_ID>`, `<game_dump_root>`, and `GPL v3` in prose; construct test probes dynamically in Python).
- All `48` `unittest` methods use hermetic `tempfile.TemporaryDirectory()` fixtures and verify non-masking negative mutations for every finding code.
