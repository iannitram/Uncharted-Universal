# Wave 58 Plan: Campaign Soak, Acceptance, Android Save-Relay, MSYS2 Hygiene & Code-Map Audit

- **Wave:** 58 (Waves 4–5 of `wave_train_28`)
- **Date:** `2026-12-20`
- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Owner / Builder:** Helium (Waves 4–5; Neon owns Waves 1–3)
- **Total Issues Covered:** `14` (`7` in Wave 4, `7` in Wave 5)
- **Total Unit Tests:** `48` (`24` in Wave 4 suite, `24` in Wave 5 suite)

---

## Hygiene & Safety Invariants

All Wave 58 plan documents, checkers, and test suites enforce:

1. **License:** `GPL-2.0-only` only; zero references to the forbidden later license version string (written as `GPL v3` if referenced in prose).
2. **Identifiers:** No literal 5-digit title IDs (written as `<TITLE_ID>`) and no literal dump root directory token (written as `<game_dump_root>`).
3. **Pure stdlib checkers:** No shell/process spawning module imports anywhere in any `.py` file.
4. **Dual-mode CLI contract:** `WAVE = 58`, `SCHEMA_VERSION = 1`, `ISSUES = [...]`, `CHECKER_ISSUES = ISSUES`, `run_audit(repo_root: Path)`, and `main(argv=None) -> int`. Non-strict mode always exits `0`; `--strict` exits `1` when findings exist and `0` when clean.

---

## Wave 4 Architecture & Audit Matrix (`7` Issues, `24` Tests)

- **Checker:** `tools/check_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py`
- **Tests:** `tests/test_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py` (**24** `unittest` methods)
- **Issues:** `[430, 112, 111, 157, 130, 154, 160]`

| Issue | Check Key | Target Modules / Files | Finding Codes | Core Audit Contract |
|---:|---|---|---|---|
| `#430` | `430_u2_monastery_sniper_gate_hold_hook` | `PEERS.md`, `crates/runtime/src/hooks/u2_monastery_sniper.rs` | `U2_MONASTERY_PEER_PROVENANCE_MISSING`, `U2_MONASTERY_GATE_HOLD_HOOK_MISSING`, `U2_MONASTERY_HARDCODED_GAME_BYTES` | Preserves GPL-2.0 peer adoption provenance (`e8d4a6b`, `fc5be37`, `f0458df`, `76781d2`), requires live-NPC counting before tunnel gate close and bridge-side sniper spawn guard, and forbids hardcoded game bytes. |
| `#112` | `112_u2_gpu_modified_ranges_and_flip_lock_order` | `gpu/shadps4/video_core/buffer_cache/buffer_cache.h`, `buffer_cache.cpp`, `gpu/shadps4/video_core/amdgpu/liverpool.cpp`, `gpu/shim/landing_gate.h` (or `gpu/shadps4/video_core/landing_gate.h`) | `GPU_MODIFIED_RANGES_CONTRACT_MISSING`, `GPU_FLIP_LOCK_ORDER_DEADLOCK_HAZARD` | Verifies `gpu_modified_ranges` / `IsRegionGpuModified` presence and explicit lock-order / flip-wait deadlock guards for deaths, cutscenes, and tower puzzles. |
| `#111` | `111_m3_readback_gates_and_u1_ch3_frame_pacing` | `crates/core/src/run_env.rs`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`, `crates/runtime/src/time.rs` | `M3_READBACK_GATE_MISSING_OR_REGRESSED`, `M3_READBACK_GATE_DUPLICATED`, `U1_CH3_FRAME_PACING_GUARD_MISSING` | Preserves landed U3 readback gates (`BB_READBACK_SMALL_GATE`, `BB_COPY64_EOP_READBACK` from `dca99bb`) without duplication/regression; enforces U1 ch. 3 vine-swing & U3 ch. 2–3 30/60 Hz Mailbox + FIFO timestep/readback pacing (`<= 5` FPS delta budget). |
| `#157` | `157_u2_jungle_glitch_fix_fps_cost_and_scoping` | `crates/core/src/run_env.rs`, `crates/core/src/recipe.rs`, `gpu/shadps4/video_core/` | `U2_JUNGLE_GLITCH_FIX_GLOBAL_FPS_HAZARD`, `U2_JUNGLE_GLITCH_FIX_MISSING_FRAME_STATS` | Ensures U2 glitch-fix toggle avoids unconditional global 50%+ FPS loss in jungle ch. 2 via location-scoped recipe gating and `BB_FRAME_STATS` profiling hooks. |
| `#130` | `130_blackpix_particle_blend_and_unfilled_buffer_guard` | `gpu/shadps4/video_core/renderer_vulkan/`, `gpu/shadps4/video_core/texture_cache/` | `BLACKPIX_PARTICLE_BLEND_GUARD_MISSING`, `BLACKPIX_UNFILLED_BUFFER_GUARD_MISSING` | Enforces particle blend/attachment format state and unfilled post-process/readback buffer zero-init or barrier guards for `U-BLACKPIX` enemy-death and treasure-pickup effects. |
| `#154` | `154_u2_flashlight_and_torch_surface_projection` | `gpu/shadps4/video_core/` | `U2_FLASHLIGHT_PROJECTION_GUARD_MISSING` | Verifies light-pass projective spotlight and torch shadow/cookie texture binding and sampling guards for U2 chapters 2 and 4 dark sections. |
| `#160` | `160_u3_sully_vertex_explosion_nan_and_fetch_guard` | `gpu/shadps4/video_core/` | `U3_SULLY_VERTEX_NAN_SANITIZATION_MISSING`, `U3_SULLY_STALE_VB_INVALIDATION_MISSING` | Verifies vertex-shader NaN/Inf position sanitization and stale vertex-buffer invalidation guards for the U3 Sully follow mission. |

### Peer Commit Provenance (Wave 4)
- **`#430`:** `e8d4a6b`, `fc5be37`, `f0458df`, `76781d2` (`GPL-2.0-only`, no hardcoded game bytes; clean live-NPC tunnel-gate hold hook + bridge-side sniper spawn guard).
- **`#111`:** `dca99bb` (landed U3 readback gates `BB_READBACK_SMALL_GATE` and `BB_COPY64_EOP_READBACK`; must be preserved without duplication or regression).

---

## Wave 5 Architecture & Audit Matrix (`7` Issues, `24` Tests)

- **Checker:** `tools/check_wave58_acceptance_android_relay_msys2_and_codemap.py`
- **Tests:** `tests/test_wave58_acceptance_android_relay_msys2_and_codemap.py` (**24** `unittest` methods)
- **Issues:** `[77, 78, 250, 851, 930, 823, 828]`

| Issue | Check Key | Target Modules / Files | Finding Codes | Core Audit Contract |
|---:|---|---|---|---|
| `#77` | `77_mu2_handheld_acceptance_playthrough_contract` | `crates/core/src/logs.rs`, `docs/handheld-acceptance.md` | `MU2_PLAYTHROUGH_JSONL_FIELD_MISSING`, `MU2_ACCEPTANCE_READINESS_MISSING` | Verifies `playthrough.jsonl` schema fields (`build`, `game`, `location`, `preset`, `avg_fps`, `assertions`) and U2 1.0 handheld acceptance readiness (`BB_FRAME_STATS=1`, mid-game save reload, blockers `#109` & `#62`). |
| `#78` | `78_mu3_handheld_acceptance_playthrough_contract` | `crates/core/src/logs.rs`, `docs/handheld-acceptance.md` | `MU3_PLAYTHROUGH_JSONL_FIELD_MISSING`, `MU3_ACCEPTANCE_READINESS_MISSING` | Verifies `playthrough.jsonl` schema fields (`build`, `game`, `location`, `preset`, `avg_fps`, `assertions`) and U3 1.0 handheld acceptance readiness (`BB_FRAME_STATS=1`, mid-game save reload, blockers `#63` & `#64`). |
| `#250` | `250_android_705_save_relay_3apk_and_jni_lock` | `android/components.lock.json`, `android/apk/AndroidManifest.xml.in`, `packaging/save-relay/uncharted-1.json`..`uncharted-3.json`, `android/scripts/build_apks.sh`, `android/apk/native/save_relay_jni.c`, legacy `android/save_relay_bridge.h`/`.cpp` | `ANDROID_SAVE_RELAY_LOCK_DRIFT`, `ANDROID_SAVE_RELAY_MANIFEST_OR_AUTHORITY_DRIFT`, `ANDROID_SAVE_RELAY_JNI_MISSING`, `ANDROID_LEGACY_SAVE_RELAY_BRIDGE_UNRETIRED` | Enforces the `2026-12-19` `#1148` amendment: `save-relay` `v1.0.0-rc.3` @ `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`, `build_from_source: true`, `--no-default-features --features ffi --target aarch64-linux-android`, 3 thin per-game APKs with isolated `SharedTokenProvider` authorities, active `save_relay_jni.c`, and retirement of legacy `android/save_relay_bridge.h`/`.cpp`. |
| `#851` | `851_orphaned_single_apk_manifest_and_docs_cleanup` | `android/apk/AndroidManifest.xml`, `android/apk/src/driver.rs`, `android/README.md`, `android/apk/README.md` | `ANDROID_ORPHANED_SINGLE_APK_MANIFEST`, `ANDROID_DRIVER_STALE_PACKAGE_PATH`, `ANDROID_README_MISSING_SAVE_RELAY`, `ANDROID_APK_README_STALE_STAGES` | Flags orphaned pre-split `org.uncharted.universal` manifest with hardcoded `uncharted-u1` scheme, stale `org.uncharted.universal` test package paths in `driver.rs`, missing `save-relay` docs in `android/README.md`, and stale `"Stages 7.04-7.06"` prose in `android/apk/README.md`. |
| `#930` | `930_msys2_clang64_pacman_deps_single_source` | `.github/workflows/build.yml`, `.github/workflows/check.yml`, `packaging/windows/README.md`, `packaging/windows/msys2-clang64-deps.txt` | `MSYS2_SHARED_DEPS_MANIFEST_MISSING`, `MSYS2_CI_OR_DOCS_DRIFT` | Enforces a single-source MSYS2 CLANG64 package manifest (`mingw-w64-clang-x86_64-*`, `make`, `nasm`) referenced by CI workflows and Windows packaging docs rather than duplicated inline `pacman -S` lists. |
| `#823` | `823_stale_launch_cli_docstrings_and_hub_discover_codemap` | `crates/core/src/launch.rs`, `crates/cli/src/main.rs`, `docs/code-map.md` | `LAUNCH_RS_STALE_DOCSTRING`, `CLI_MAIN_MISSING_PLAYTEST_USAGE`, `CODEMAP_MISSING_HUB_DISCOVER` | Flags stale launch docstrings (`"calls the second trait Game"`, `"Not here yet"` + `BB_RESTART_COMMAND`, deleted `run.py`, deleted `runtime_services.c`), missing `playtest` subcommand in `crates/cli/src/main.rs` usage block, and omitted `crates/core/tests/hub_discover.rs` in `docs/code-map.md`. |
| `#828` | `828_stale_core_runtime_root_docstrings_and_app_vm_codemap` | `crates/core/src/lib.rs`, `crates/runtime/src/lib.rs`, `crates/runtime/Cargo.toml`, `crates/runtime/src/memory/linux.rs`, `crates/runtime/src/memory.rs`, `docs/code-map.md` | `CORE_LIB_STALE_DOCSTRING`, `RUNTIME_ROOT_STALE_DOCSTRING`, `CODEMAP_MISSING_APP_VM_FILES` | Flags stale planned-app, pure-Rust, skeleton `#![allow(unused_variables)]`, pending loader/savedata, `--probe`-only, `src/runtime_fault.c`, and macOS/iOS table-only docstrings; enforces `app/src/vm/about.rs`, `app/src/vm/fleet.rs`, and `app/src/vm/mod.rs` entries in `docs/code-map.md`. |

### `#250` Amendment Note (`2026-12-19`, `#1148`)
- Pinned tag: `save-relay` `v1.0.0-rc.3`
- Pinned commit: `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`
- Build flags: `build_from_source: true`, `--no-default-features --features ffi --target aarch64-linux-android`
- Packaging: 3 thin per-game APKs (`packaging/save-relay/uncharted-1.json`..`uncharted-3.json`) with isolated `SharedTokenProvider` authorities
- Active JNI bridge: `android/apk/native/save_relay_jni.c` (legacy `android/save_relay_bridge.h`/`.cpp` must be retired)

---

## Verification Matrix

- **Wave 4 Test Count:** `24` unique `test_*` methods in `tests/test_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py`
- **Wave 5 Test Count:** `24` unique `test_*` methods in `tests/test_wave58_acceptance_android_relay_msys2_and_codemap.py`
- **Total:** `48` `unittest` methods across Waves 4–5
- **Non-strict CLI check:** Exits `0` on empty/live/populated repos while reporting structured JSON or text findings.
- **Strict CLI check (`--strict`):** Exits `0` on `_build_clean_repo` fixtures (`passed == True`, `finding_count == 0`) and `1` when any finding is present.
