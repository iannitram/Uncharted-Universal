# Wave 63 Engineering Blueprint — U2 Train, 5K2K, Overlay RU, and Campaign GPU Matrix

**Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
**Wave Train:** 33 (`Wave 63`), covering **Wave 2** (`#115, #117, #109, #158, #624, #167, #70`) and **Wave 3** (`#144, #129, #128, #63, #64, #108, #160`).
**Scope:** Read-only static/contract verification blueprint and companion Python 3.10+ stdlib auditors. No game assets, raw retail title IDs, or legacy dump roots are bundled or permitted.

---

## 1. Wave 2 — Performance, Physics, Ultrawide, Windows Controller Hygiene, Game Mode & Overlay RU

| Issue | Area | Target Files | Acceptance Threshold | Severity Gate |
|---|---|---|---|---|
| `#115` | `U2-PERF` jungle train (~23 FPS Linux Steam Machine / AMD handheld) | `tools/soak.sh`, `tools/ab.sh`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.{cpp,h}`, `vk_rasterizer.cpp`, `crates/runtime/src/thread.rs` | `>= 20%` frame-rate gain via `BB_FRAME_STATS` (avg + 1% low); cap `<= 60` FPS | Error if scripts/stats missing; warn if gain gate missing |
| `#117` | `U1-U2-PHYS` abnormal launch speed on 30 Hz Steam Deck | `crates/runtime/src/time.rs`, `crates/core/src/run_env.rs`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | 30 Hz timestep / `BB_READBACKS` pacing + raycaster-copy guard; 0 spikes across 20 attempts | Error if guard missing; warn if 20-attempt marker missing |
| `#109` | `[Review U01]` U2 streaming `iSubMesh < m_numSubMeshInstances` (M2, blocks `#77`) | `crates/runtime/src/memory.rs`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | Never suppress `iSubMesh` assert; EOP timing + 30-min cold/warm 60 Hz soak | Error if suppressed; warn if EOP/soak marker missing |
| `#158` | `5120x2160` 5K2K ultrawide (`after-1.0`) | `crates/core/src/render_size.rs`, `app/src/vm/settings.rs`, `gpu/shim/bbport_overlay.cpp` | `"5120x2160"` wired in all 3 layers; `BB_RESOLUTION` / `BB_GAME_RES` logged | Error if unsupported; warn if log env missing |
| `#624` | Windows ViGEmBus half-open MSI / UAC hygiene | `tests/win_controller_precheck.ps1` (or `packaging/windows/check_vigembus.ps1`, `crates/core/src/playtest.rs`) | `sc query ViGEmBus` pre-check blocks unattended elevated `vgamepad`/`msiexec`; audit event IDs `1040`/`1042` | Error if pre-check missing; warn if event ID audit missing |
| `#167` | Game Mode full-screen controller menu (`after-1.0` `SPEC.md` Won't) | `SPEC.md`, `gpu/shim/bbport_overlay.cpp`, `crates/runtime/src/pad.rs`, `crates/core/src/saves.rs` | Keep ImGui gamepad nav (`Insert` / `L3+R3`) in 1.0; gate full-screen menu behind `after-1.0` | Error if boundary or nav missing |
| `#70` | In-game settings menu Russian text (`BB_LANGUAGE=8`, merge `9050e79`) | `gpu/shim/bbport_overlay.cpp` | `T(en, ru)` gated on `BB_LANGUAGE=="8"`, identical `%` printf specifiers, stable `###` widget IDs | Error on format mismatch or missing `###`; warn on unwrapped literals |

### Wave 2 Practitioner Failure Modes & Mitigations
- **Unbounded FPS cap regressions (`#115`):** Removing the 60 Hz limiter masks frame-pacing bugs on AMD handhelds and breaks physics assumptions; `soak.sh` and `ab.sh` must report both average FPS and 1% lows via `BB_FRAME_STATS` while enforcing the 60 FPS cap.
- **Hidden physics spikes under 30 Hz (`#117`):** Jump/climb velocity launches can appear intermittently. Re-verify across 20 consecutive climb/jump attempts after changing `BB_READBACKS` or raycaster-copy pacing.
- **Assertion masking (`#109`):** Commenting out or `#if 0`-gating `iSubMesh < m_numSubMeshInstances` hides real GPU EOP/lifetime corruption and regresses `#77`. Instrument EOP timestamps and run a 30-minute cold/warm 60 Hz soak instead.
- **Unattended UAC prompts (`#624`):** Launching `vgamepad` or `msiexec` without checking `sc query ViGEmBus` leaves half-open MSI transactions (`consent.exe` / `msiexec.exe`) visible under MsiInstaller events `1040`/`1042`.
- **Localized `bbport.ini` ID drift (`#70`):** Passing translated strings directly to `ImGui::Checkbox` or `ImGui::BeginCombo` without a stable `###id` suffix resets saved UI state when switching languages. Mismatched `%` format specifiers crash `printf`-style formatters at runtime.

---

## 2. Wave 3 — RDNA 4 Black Weapons, DoF, U1 Textures, U3 Geometry, Videodec, FSR 3.1 & Sully Mission

| Issue | Area | Target Files | Acceptance Threshold | Severity Gate |
|---|---|---|---|---|
| `#144` | U2 weapons black on RDNA 4 (`RX 9070 XT` / `RX 6600`, rel. `#130`) | `gpu/shadps4/shader_recompiler/{ir_opt,backend/spirv}/`, `vk_pipeline_common.cpp` | NaN/denorm/specular clamping on RDNA 2–4; cross-ref `#130` (`U-BLACKPIX`) | Error if clamp guard missing; warn if `#130` ref missing |
| `#129` | `U2-DOF` ADS whole-screen blur & U3 zoom blur | `crates/core/src/run_env.rs`, `buffer_cache.cpp`, `texture_cache.cpp` | `BB_TINY_READBACK` & `BB_READBACK_SMALL_BUFFERS` per-game defaults (U2 `=1`); `0`/`1` toggle matrix | Error if env keys missing; warn if CoC diag missing |
| `#128` | `U1-TEX` blue textures (Ch. 2/6/14) & lower-half stripes (Ch. 6) | `texture_cache.cpp` (or `image_view.cpp`), `vk_rasterizer.cpp` | Swizzle/format mapping + `ExpandImage` barrier (`#31`/`#37`); separate Ch. 6 stripe barrier check | Error if swizzle/barrier missing; warn if stripe check missing |
| `#63` | `[Review U03]` U3 missing climbable geometry (M3, blocks `#78`) | `texture_cache.cpp`, `shader_recompiler/frontend/translate/vector_memory.cpp` | `BUFFER_WBINVL1` / coherency barriers + vector-memory bounds checks across AMD & NVIDIA | Error if coherency/bounds missing |
| `#64` | `[Review U04]` U3 video freeze / audio advance at 60 Hz (M3, blocks `#78`) | `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp`, `videodec_error.h` | PTS, packet/frame progress, flush/drain/reset instrumentation + explicit guest error codes | Error if PTS/flush or error codes missing |
| `#108` | FSR 3.1 allow-list (`PHOENIX` & `STRIX_HALO`) & U3 TAA ghosting | `taa_sharpen.comp`, `vk_instance.cpp` (or `tune.rs`), `docs/shadps4-triage.md` | Allow-list `PHOENIX` & `STRIX_HALO` default-on; unchecked drivers stay AA-off (`#4`) | Error if allow-list missing; warn if AA-off/ghosting missing |
| `#160` | U3 vertex explosion on Sully follow mission (upstream `#356`, rel. `#63`) | `buffer_cache.cpp`, `fetch_shader.cpp` (or `vector_memory.cpp`) | Vertex-fetch stride/VBO staleness + vertex-stage NaN/Inf position guards (RTX 3090 Ti & Linux AMD) | Error if guard missing; warn if `#356`/`#63` ref missing |

### Wave 3 Practitioner Failure Modes & Mitigations
- **RDNA 4 weapon shader NaNs (`#144`):** Denorm or NaN specular values propagate into black pixels under modern AMD drivers. Keep clamping explicit and cross-reference `#130` (`U-BLACKPIX`) to avoid duplicate triage fixes.
- **Conflating U2 blue textures with Ch. 6 stripes (`#128`):** Format/swizzle mismatches and stale `ExpandImage` copies cause blue textures, while lower-half stripes after Ch. 6 require separate post-process barrier verification.
- **Silent videodec stalls (`#64`):** Dropping decoded frames without logging PTS deltas or returning guest error codes causes U3 cutscenes to freeze while audio continues.
- **Driver-wide FSR 3.1 regressions (`#108`):** Only `RADV PHOENIX` and `RADV STRIX_HALO` are allow-listed for default-on FSR 3.1. Keep AA off by default on unverified drivers (`#4`) and sweep U3 TAA ghosting with FSR disabled.
- **Stale VBOs / unguarded vertex positions (`#160`):** Vertex explosion during the U3 Sully follow mission requires both stride/staleness checks on fetch shaders and NaN/Inf clamping in vertex positions across Windows NVIDIA and Linux AMD builds.

---

## 3. Auditor Tooling & Test Verification Matrix

| Component | Path | `ISSUES` Tuple | Test Count |
|---|---|---|---|
| Wave 2 Auditor | `tools/check_wave63_u2_train_deck_physics_5k2k_vigembus_and_overlay_ru.py` | `(115, 117, 109, 158, 624, 167, 70)` | — |
| Wave 2 Tests | `tests/test_wave63_u2_train_deck_physics_5k2k_vigembus_and_overlay_ru.py` | Exercises all 7 issues + CLI/hygiene/lifetime | `24` |
| Wave 3 Auditor | `tools/check_wave63_rdna4_dof_u1_tex_u3_geom_videodec_fsr_and_sully.py` | `(144, 129, 128, 63, 64, 108, 160)` | — |
| Wave 3 Tests | `tests/test_wave63_rdna4_dof_u1_tex_u3_geom_videodec_fsr_and_sully.py` | Exercises all 7 issues + CLI/hygiene/lifetime | `24` |

### CLI Contract (Both Auditors)
- `--repo-root PATH`: target repository root directory (defaults to current working directory).
- `--issue INT`: repeatable filter for specific issue IDs; exits with code `2` on unknown issue ID.
- `--json`: outputs `{"issues": [...], "ok": bool, "finding_count": int, "error_count": int, "warning_count": int, "findings": [...]}`.
- `--strict-warnings`: treats warnings as failures (exit code `1`).
- Standard exit codes: `0` clean, `1` error (or warning with `--strict-warnings`), `2` unknown `--issue`.
