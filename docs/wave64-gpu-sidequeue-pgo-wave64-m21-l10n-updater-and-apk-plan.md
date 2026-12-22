# Wave 64 Plan: GPU SideQueue, PGO, Wave64, Triage Docs, Mods Docs, M21, L10n, Updater, and Android Packaging

- **Wave Train:** 34 (`Wave 64`) — Waves 4 and 5 (Helium builder scope: 14 issues)
- **Base Ref:** `swarm/wave63-roadmap-build-train` @ `2a5887b630db29e3680d73f816e6c77ac9157326` (PR `#1181`)
- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Auditors:**
  - Wave 4: `tools/check_wave64_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py` (`#932, #967, #909, #895, #838, #837, #833`)
  - Wave 5: `tools/check_wave64_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py` (`#832, #940, #915, #882, #872, #855, #854`)

## 1. Execution Sequencing & Non-Conflict Guarantees

- **Routing:** Workflow changes in `#909` and `#855` route through `.github/workflows/build.yml` and `.github/workflows/check.yml`, with fallback documentation parity in `docs/ci-workflows-unblock-patch.md`. Track wave completion in `docs/wave-trains-status.md` without altering Wave 63 baselines.
- **Independent Waves:** Wave 4 focuses on `crates/cli` test fixtures, GPU `buffer_cache.cpp` / `lower_wave64_pass.cpp`, Linux build/PGO scripts, and `docs/` triage/core-delta pages. Wave 5 focuses on `docs/MODS.md` / continuation / keyboard docs, 4-way M21 display math, `android/apk` parity, Slint/Rust localization, M19 updater wiring, Android host C++ tests, and Android release APK signing/hub serving.
- **Zero-Conflict File Ownership:** Only `packaging/linux/build.sh` is inspected by both auditors (`#909` checks `${tests[@]}` Linux GPU binaries; `#855` checks `run_host_cpp_tests.sh` invocation inside `--test`). Edits must be applied as separate non-overlapping hunks in the `--test` runner section.
- **Hygiene:** Every Python file is stdlib-only with `# SPDX-License-Identifier: GPL-2.0-only`, zero literal retail PS4 title IDs (`CU`+`SA` prefix with 5 digits kept dynamic in checks/tests), zero literal dump-root tokens (`dvdroot` + `_` + `ps4`), and zero `<br>` tags in Markdown tables.

## 2. Wave 4 Engineering & Invariant Breakdown

### `#932` — `crates/cli` Test Fixture Dedup & Strict Non-`NOT_BUILT` Exit Assertions
- **Targets:** `crates/cli/tests/common/mod.rs`, `crates/cli/tests/cli.rs`, `crates/cli/tests/hub_loopback.rs`, `crates/cli/src/setup.rs`.
- **Root Cause:** Local copies of `struct TempDir`, `fn sfo`, and `fn make_dump` drifted across CLI test files, while stub-era assertions in `prepare` and `steam-add` tests continued accepting exit code `3` (`NOT_BUILT`).
- **Target Invariant:** Shared fixtures live solely in `crates/cli/tests/common/mod.rs`. All `prepare` and `steam-add` tests assert real success/error exit codes and reject exit code `3` acceptance patterns (`matches!(code, 0 | 3)` or `code == 3`).

### `#967` — `buffer_cache.cpp` Unified `SideQueue` `eErrorDeviceLost` & `DeferGuestCopy`/`UploadCopies` Dedup
- **Targets:** `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`.
- **Root Cause:** Multiple `SideQueue` submission/wait sites handled device loss inconsistently (missing `vk::Result::eErrorDeviceLost` handling in `DownloadOnSideQueue`), left dead `guest_part = false` / `gated = false` branches, duplicated `DeferGuestCopy` vs `DeferGuestCopyBatch` setup, and repeated consecutive `BbToggle::DeferredUploads` checks inside `UploadCopies`.
- **Target Invariant:** One unified `SideQueue` submit/wait helper handles `vk::Result::eErrorDeviceLost` across all callers including `DownloadOnSideQueue`. Dead `guest_part = false` / `gated = false` flags are removed, and `UploadCopies` checks `BbToggle::DeferredUploads` once per entry.

### `#909` — `BB_PGO_MAX_UNMATCHED` CI Budget & Full Linux GPU Unit-Test Execution
- **Targets:** `.github/workflows/build.yml` (or `docs/ci-workflows-unblock-patch.md`), `packaging/linux/build.sh`.
- **Root Cause:** Missing explicit `BB_PGO_MAX_UNMATCHED` threshold left PGO profile drift unguarded in CI, and `packaging/linux/build.sh --test` sliced `${tests[@]:0:13}`, silently skipping newer GPU test binaries including `shader-preload-test` and `shim-boundary-test`.
- **Target Invariant:** Explicit `BB_PGO_MAX_UNMATCHED` budget configured in CI (or unblock patch doc). `packaging/linux/build.sh --test` executes the full `${tests[@]}` array with zero truncation slice and explicitly covers `shader-preload-test` and `shim-boundary-test`.

### `#895` — `LowerWave64BallotPass` 16-Lane Tensor G2 / Mali-G710 Subgroup Lowering
- **Targets:** `gpu/shadps4/shader_recompiler/ir_passes/lower_wave64_pass.cpp`.
- **Root Cause:** Hardcoded 32-lane assumptions (`num_threads <= 32`, `Imm32(5)` shift, `& 31` mask) break on 16-lane subgroups such as Google Tensor G2 / ARM Mali-G710.
- **Target Invariant:** Lowering reads `profile.subgroup_size` dynamically and includes a `subgroup_size == 16` path using shift `4`, mask `15`, and 4x16-bit ballot packing into SPIR-V `uvec4`.

### `#838` — `docs/shadps4-triage.md` `BbOverlay`/`DumpRaw`/`#4818`/`vk_instance.cpp` Truth Sync
- **Targets:** `docs/shadps4-triage.md`.
- **Root Cause:** Triage doc falsely claimed `vk_presenter` lacked overlay/screenshot support, listed `#4818` as pending after `#4818`/`#5118`/`#5524`/`#5737`/`#5761` landed, omitted `vk_instance.cpp`, and referenced deleted `runtime_file.c`.
- **Target Invariant:** Accurately documents `BbOverlay`, `DumpRaw`, M21 fit/resize, `BbStereo`, landed `#4818` status, and `vk_instance.cpp`, with zero references to `runtime_file.c`.

### `#837` — `docs/shadps4-core-delta.md` `AllowedShimHeaders` Parity
- **Targets:** `docs/shadps4-core-delta.md`, `tests/test_shim_boundary.cpp`.
- **Root Cause:** Core delta documentation drifted from the test-enforced `AllowedShimHeaders` allowlist.
- **Target Invariant:** Both `docs/shadps4-core-delta.md` and `tests/test_shim_boundary.cpp` list `bbport_stereo.h`, `bbport_dlss_policy.h`, and `bbport_core_boundary.h` with zero omissions.

### `#833` — Active `docs/` Pending-`SPEC.md` & Retired Binary/Script Reference Cleanup
- **Targets:** `docs/README.md`, `docs/BUILDING_LINUX.md`, `docs/LINUX_BUILD.md`, `docs/PKG.md`, `docs/maps/overview.md`, `docs/resolution.md`.
- **Root Cause:** Active docs overstated `SPEC.md` approval status, instructed users to invoke retired `uncharted_pc`, `bb-probe`, or `run.sh`, cited deleted `test_pkg.py` and `src/runtime*.c`, claimed M21a was Windows-only, and referenced stale `01.02` patch version.
- **Target Invariant:** `SPEC.md` explicitly marked pending re-approval; zero retired binary/script/source references; accurate cross-platform M21a and current patch status.

## 3. Wave 5 Engineering & Invariant Breakdown

### `#832` — `docs/MODS.md`, `docs/ru/MODS.md`, `docs/continue-screen.md` & `docs/keyboard-prompts.md` Truth Sync
- **Targets:** `docs/MODS.md`, `docs/ru/MODS.md`, `docs/continue-screen.md`, `docs/keyboard-prompts.md`.
- **Root Cause:** Mod docs retained invalid `--dump` / `bash run.sh` CLI syntax, claimed a wired launcher Mods UI tab, and carried legacy `AppVer="01.09"`, `Bloodborne.xml`, raw dump-root, and raw 5-digit title ID leftovers. Continuation and keyboard docs still described the draft Python launcher, deleted `runtime_pad.c`, and Tk keysyms.
- **Target Invariant:** Mod docs match CLI/folder-driven workflow with zero legacy leftovers; `continue-screen.md` documents the Stage 2.04–2.06 Slint launcher; `keyboard-prompts.md` documents Rust `crates/runtime/src/pad` and Slint key handling.

### `#940` — 4-Way M21 Display / Aspect / `ResizeMonitor` / `BbResizeTracker` Convergence
- **Targets:** `crates/core/src/render_size.rs`, `crates/core/src/aspect.rs`, `crates/runtime/src/display.rs`, `gpu/shim/bbgpu.cpp`, `gpu/shim/bbport_resize.h`, `android/apk/src/display.rs`.
- **Root Cause:** Duplicate `uncharted_runtime_*` resize FFI exports and divergent debounce/threshold constants between `ResizeMonitor` and `BbResizeTracker` risked desynchronized letterbox/render-size behavior across desktop, GPU shim, and Android.
- **Target Invariant:** `crates/core` owns canonical aspect/letterbox/render-size math; zero dead duplicate `uncharted_runtime_*` resize FFI exports; `ResizeMonitor` and `BbResizeTracker` share identical debounce/threshold constants.

### `#915` — `android/apk` Workspace `aspect.rs`, `gamepad.rs` & `driver.rs` Parity
- **Targets:** `android/apk/src/aspect.rs`, `android/apk/src/gamepad.rs`, `android/apk/src/driver.rs`, `android/driver_loader.h`.
- **Root Cause:** `aspect.rs` duplicated aspect math and exposed dead `uncharted_android_*` C-ABI exports; `gamepad.rs` lacked complete controller-family detection and analog edge tracking; `driver.rs` risked ABI drift vs `android/driver_loader.h`.
- **Target Invariant:** `aspect.rs` reuses canonical core math with zero dead C-ABI exports; `gamepad.rs` detects `"xbox"`, `"xinput"`, `"sixaxis"`, and `"pro controller"` and tracks `Option<Nav>` edges; `driver.rs` ABI version/struct constants match `android/driver_loader.h`.

### `#882` — M10 Slint Ternary/Concatenated `@tr`, 11-`Choice` Labels & Launcher `Texts` Coverage
- **Targets:** `app/ui/app.slint`, `app/src/main.rs`, `app/src/firstrun.rs`, `app/src/card.rs`, `app/src/vm/{saves,fleet,settings,trophies}.rs`.
- **Root Cause:** Ternary/concatenated Slint expressions bypassed `@tr(...)` wrapping, only 4 of 11 `Choice` labels in `app/src/main.rs` routed through `Texts`, and Rust launcher views leaked unwrapped English strings.
- **Target Invariant:** All target UI strings (`"Saves"`, `"Settings"`, `"Tuning..."`, `"Tune this device"`, `"Please wait"`) use `@tr(...)` in Slint; all 11 `Choice` labels route through `Texts`; Rust launcher views avoid unwrapped literals in UI setters.

### `#872` — M19 Save-Preserving Updater (`crates/core::update::update`) Wiring & `install.sh` Repo Slug
- **Targets:** `crates/core/src/update.rs`, `app/` or `crates/cli/`, `install.sh`.
- **Root Cause:** `crates/core::update::update` lacked live non-test callers, `LINUX_BUILD`/`NO_UPDATE_CHECK` markers were orphaned, and `install.sh` still referenced legacy `spacepepperoni/uncharted_Linux`.
- **Target Invariant:** Live non-test caller invokes `update::update`, channel-suppression markers (`LINUX_BUILD` and `NO_UPDATE_CHECK`) are wired in both core and caller, and `install.sh` targets `iannitram/Uncharted-Universal`.

### `#855` — Android Host C++ Test Runner Execution in CI & `build.sh --test`
- **Targets:** `android/scripts/run_host_cpp_tests.sh`, `packaging/linux/build.sh`, `.github/workflows/check.yml` (or `docs/ci-workflows-unblock-patch.md`).
- **Root Cause:** Host C++ Android tests (`tests/test_android_vulkan_loader.cpp`, `android/test_save_relay_bridge.cpp`, `android/test_save_relay_real.cpp`) were not guaranteed to run in both local `--test` and CI `android` jobs.
- **Target Invariant:** `run_host_cpp_tests.sh` compiles and runs all 3 C++ test files and is wired into both `packaging/linux/build.sh --test` and CI (or unblock patch doc).

### `#854` — Android Shared Release Signing, Versioned APKs, No-Game-Data Scan, Dropbox Export & `hub_android` Serving
- **Targets:** `android/scripts/build_apks.sh`, `android/scripts/check_apk_release_naming.sh`, `tools/check_apk_no_game_data.py`, `android/scripts/export_apks.sh`, `android/scripts/stage_dropbox_game.sh`, `crates/core/src/hub_android.rs`, `crates/core/src/hub.rs`, `crates/cli/src/commands/hub.rs`.
- **Root Cause:** Separate debug keys break `SharedTokenProvider` signature-level permissions across `u1`/`u2`/`u3`, unversioned APKs obscure releases, APK game-data leakage lacked automated scanning, exports risked partial writes, and `hub_android` was unwired.
- **Target Invariant:** Shared release keystore across `u1`/`u2`/`u3`, versioned `uncharted-<game>-<version>.apk` naming verified by `check_apk_release_naming.sh`, `zipfile` scan in `check_apk_no_game_data.py`, atomic `.partial` export, `--prepared-dir` enforced in Dropbox staging, and `AndroidHubManifest` wired into `hub::serve` and CLI `hub` command.

## 4. Verification Matrix

| Issue | Wave | Auditor Function | Primary Targets | Test Coverage |
| --- | --- | --- | --- | --- |
| `#932` | 4 | `check_issue_932` | `crates/cli/tests/common/mod.rs`, `cli.rs`, `hub_loopback.rs`, `setup.rs` | 2 failure + 1 fix |
| `#967` | 4 | `check_issue_967` | `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | 2 failure + 1 fix |
| `#909` | 4 | `check_issue_909` | `.github/workflows/build.yml`, `packaging/linux/build.sh` | 2 failure + 1 fix |
| `#895` | 4 | `check_issue_895` | `gpu/shadps4/shader_recompiler/ir_passes/lower_wave64_pass.cpp` | 2 failure + 1 fix |
| `#838` | 4 | `check_issue_838` | `docs/shadps4-triage.md` | 2 failure + 1 fix |
| `#837` | 4 | `check_issue_837` | `docs/shadps4-core-delta.md`, `tests/test_shim_boundary.cpp` | 2 failure + 1 fix |
| `#833` | 4 | `check_issue_833` | `docs/README.md`, build docs, `PKG.md`, `overview.md`, `resolution.md` | 2 failure + 1 fix |
| `#832` | 5 | `check_issue_832` | `docs/MODS.md`, `docs/ru/MODS.md`, `continue-screen.md`, `keyboard-prompts.md` | 2 failure + 1 fix |
| `#940` | 5 | `check_issue_940` | `crates/core/src/{render_size,aspect}.rs`, `runtime/display.rs`, `gpu/shim/*`, `android/apk/src/display.rs` | 2 failure + 1 fix |
| `#915` | 5 | `check_issue_915` | `android/apk/src/{aspect,gamepad,driver}.rs`, `android/driver_loader.h` | 2 failure + 1 fix |
| `#882` | 5 | `check_issue_882` | `app/ui/app.slint`, `app/src/main.rs`, `firstrun.rs`, `card.rs`, `vm/*.rs` | 2 failure + 1 fix |
| `#872` | 5 | `check_issue_872` | `crates/core/src/update.rs`, `app/`/`crates/cli/`, `install.sh` | 2 failure + 1 fix |
| `#855` | 5 | `check_issue_855` | `android/scripts/run_host_cpp_tests.sh`, `build.sh`, `check.yml` | 2 failure + 1 fix |
| `#854` | 5 | `check_issue_854` | `android/scripts/*`, `tools/check_apk_no_game_data.py`, `hub_android.rs` | 2 failure + 1 fix |

## 5. Practitioner Traps & Reversal Triggers

- **`#895` 16-lane SPIR-V `SubgroupBallotKHR` packing on Mali-G710:** On Google Tensor G2 / ARM Mali-G710, `subgroup_size == 16` means each wave64 ballot spans 4 subgroup lanes of 16 bits (`uvec4` lanes `0..3` packed via shift `4` and mask `15`). Reversing to hardcoded `Imm32(5)` / `& 31` silently corrupts lane 32–63 masks and triggers GPU hangs or missing geometry.
- **`#854` Android `signature` protectionLevel failure:** `SharedTokenProvider` across `u1`/`u2`/`u3` requires the exact same signing certificate. Any fallback to ephemeral per-APK debug keys breaks cross-APK IPC silently at runtime even when all three APKs install cleanly.
- **`#882` Slint `@tr` extraction limits on ternary/concatenated expressions:** Slint's translation extractor skips bare English literals inside ternary branches and `+` string concatenations. Each branch must wrap its literal in `@tr("...")` rather than wrapping the outer expression.
- **`#909` Silent slice truncation in Bash test loops:** Leaving `${tests[@]:0:13}` in `packaging/linux/build.sh` returns exit code `0` while skipping newly added binaries. Revisit triggers: any new GPU C++ test binary added to CMake must run inside `${tests[@]}` without a numeric slice cap.
- **`#967` Asymmetric `SideQueue` device-loss handling:** Catching `vk::Result::eErrorDeviceLost` on upload but omitting it on `DownloadOnSideQueue` causes unrecoverable hang/abort on transient GPU resets. All `SideQueue` wait paths must route through one helper.
