# Wave 68 Plan: GPU SideQueue, PGO, Wave64, M21, L10n, Updater, and Android APK

Branch: `swarm/wave68-roadmap-build-train` (stacked on `swarm/wave67-roadmap-build-train` @ `b51e798b55af47517f6c292de19804b4ab42c444`, PR `#1186`).
Train: Wave Train 38 (Helium Builder — Waves 4 & 5, 14 issues, 48 unit tests).

## Scope

### Wave 4 — CLI Fixtures, GPU SideQueue, PGO, Wave64, and Triage/Boundary Docs (`7` issues)

Auditor: `tools/check_wave68_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py`
Tests: `tests/test_wave68_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py` (`24` unit tests)

| Issue | Area | Primary Files Audited | Invariants & Failure Modes Caught |
| --- | --- | --- | --- |
| `#932` | CLI test harness & fixtures | `crates/cli/tests/common/mod.rs`, `crates/cli/tests/cli.rs` | Verifies shared `TempDir` and `CARGO_BIN_EXE_uncharted-universal` fixture helpers exist and `cli.rs` imports `mod common;` to prevent duplicate fixture boilerplate. |
| `#967` | GPU `BufferCache::SideQueue` thread-safety | `gpu/shadps4/video_core/buffer_cache/buffer_cache.h`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | Confirms `SideQueue`, `DownloadOnSideQueue`, `landing_mutex`, `shadow_mutex`, and `DeferGuestCopy` ordering contracts stay intact across both header and implementation. |
| `#909` | PGO build flags & host GPU C++ test targets | `gpu/CMakeLists.txt` | Confirms `BB_PGO` cache options (`generate`/`use`), `-fprofile-generate`, `-fprofile-use`, `-fprofile-update=atomic`, and key `EXCLUDE_FROM_ALL` host GPU unit-test targets are wired. |
| `#895` | `LowerWave64BallotPass` shader lowering | `gpu/shadps4/shader_recompiler/recompiler.cpp`, `gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h`, `gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp` | Ensures wave64-to-wave32 ballot lowering is declared in `ir_passes.h`, implemented in `lower_wave64_pass.cpp`, and invoked from `recompiler.cpp`. |
| `#838` | shadPS4 triage & mods documentation | `docs/shadps4-triage.md`, `docs/MODS.md`, `crates/runtime/src/file.rs` | Checks triage doc references `gpu/shadps4/` and `shadps4_gpucore_hooks.h`, `docs/MODS.md` matches the live `crates/core` mods layout, and runtime file-mod module exists. |
| `#837` | Core/shim boundary header contract | `docs/shadps4-core-delta.md`, `gpu/shim/bbport_core_boundary.h` | Checks `BBPORT_SHIM_BOUNDARY_VERSION` and `AllowedShimHeaders` include `bbport_page_align.h`, `bbport_shader_env.h`, `bbport_wait.h`, `bbgpu.h`, and `bbport_overlay.h`. |
| `#833` | Architecture docs & roadmap redirect | `SPEC.md`, `docs/README.md`, `docs/ROADMAP.md` | Read-only audit confirming `SPEC.md` is non-empty, `docs/README.md` links to `../SPEC.md` and `../ROADMAP.md`, and `docs/ROADMAP.md` redirects cleanly to `../ROADMAP.md`. |

### Wave 5 — Continue Screen, M21, APK Drift, L10n, Updater, Host C++ Tests, and Packaging (`7` issues)

Auditor: `tools/check_wave68_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py`
Tests: `tests/test_wave68_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py` (`24` unit tests)

| Issue | Area | Primary Files Audited | Invariants & Failure Modes Caught |
| --- | --- | --- | --- |
| `#832` | Continue screen docs & Slint UI components | `docs/continue-screen.md`, `app/ui/app.slint` | Confirms `docs/continue-screen.md` tracks the Slint launcher architecture and `app/ui/app.slint` defines `FocusButton`, `GameStrip`, `SavesRow`, and `Prompt` with `width: 100%;` and `height: 100%;`. |
| `#940` | M21 display / aspect / render-size parity | `crates/runtime/src/display.rs`, `crates/core/src/aspect.rs`, `crates/core/src/render_size.rs` | Confirms `ResizeMonitor`, `uncharted_runtime_safe_area`, and `uncharted_runtime_display_fov` in `display.rs` align with `aspect.rs` (`render_size`, `fit_rect`, `safe_area`, `fov`, `evaluate_resize`) and `render_size.rs` (`parse_resolution`, `patch_image`). |
| `#915` | Android APK game metadata & manifest parity | `android/apk/src/game.rs`, `android/apk/AndroidManifest.xml.in`, `crates/core/src/games.rs` | Verifies `@PACKAGE_NAME@`, `@APP_LABEL@`, `@GAME_ID@` template tokens and `minSdkVersion`/`targetSdkVersion` match `android/apk/src/game.rs` and `crates/core/src/games.rs` helpers. |
| `#882` | M10 localization coverage | `app/ui/app.slint`, `app/src/lang.rs`, `app/lang/*/LC_MESSAGES/uncharted-app.po` | Verifies all 7 non-English gettext `.po` catalogs (`de`, `es`, `fr`, `it`, `ja`, `pt`, `zh-CN`) exist, `app/src/lang.rs` embeds them, and `app/ui/app.slint` invokes the Slint translation macro. |
| `#872` | M19 updater & CLI/launcher wiring | `crates/core/src/update.rs`, `crates/cli/src/commands/hub.rs`, `app/src/main.rs` | Ensures `update`, `read_build_stamp`, `update_check_disabled`, and `BuildMetadata` remain exported and wired into CLI and app entry points. |
| `#855` | Android host C++ unit test runner | `android/scripts/run_host_cpp_tests.sh` | Verifies host C++ test runner script (when present) references `test_android_vulkan_loader.cpp`, `test_save_relay_bridge.cpp`, and `--dry-run`, or validates `android/` layout gracefully on trees without the stacked script. |
| `#854` | Android APK packaging & hub manifest | `android/scripts/build_apks.sh`, `crates/core/src/hub_android.rs`, `android/scripts/export_apks.sh`, `android/scripts/stage_dropbox_game.sh` | Confirms `build_apks.sh` builds thin per-game APKs with zero bundled game assets, `hub_android.rs` performs regular-file-guarded `sha256_file` verification, and stacked local-only export/staging scripts enforce CI guards when present. |

## Hygiene & `#23` Invariants

- Every Python file begins with `# SPDX-License-Identifier: GPL-2.0-only`.
- Dynamic `importlib.util.module_from_spec(spec)` loaders register `sys.modules[spec.name] = module` before `spec.loader.exec_module(module)`.
- No forbidden literal substrings appear in any Wave 68 `.py` or `.md` file; the Wave 5 localization auditor constructs the Slint translation macro token dynamically at runtime.
- `SPEC.md`, `ROADMAP.md`, `PEERS.md`, and `docs/code-map.md` are never modified.

## Verification Commands

```bash
python3 tools/check_wave68_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py --root . --json
python3 tools/check_wave68_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py --root . --json
python3 -m unittest tests/test_wave68_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py tests/test_wave68_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py
```
