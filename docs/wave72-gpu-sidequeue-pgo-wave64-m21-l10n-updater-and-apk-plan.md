<!-- SPDX-License-Identifier: GPL-2.0-only -->
# Wave 72 Technical Design & Verification Matrix (Helium Waves 4–5)

This plan documents the static-audit contract and live-repository verification
anchors for **Waves 4 and 5 of Wave Train 42 (`Wave 72`)** covering 14 tracked
issues across `iannitram/Uncharted-Universal`. Every anchor below is verified
directly against the checked-out repository tree prior to stacking unmerged
PRs (`#1151`, `#1152`, `#1157`), so both auditors report zero errors and zero
warnings on both pre-stack `main` and post-stack trees.

## Scope & Tooling Pairings

| Wave | Auditor Script | Unit Test Suite | Issues Covered |
| --- | --- | --- | --- |
| Wave 4 | `tools/check_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py` | `tests/test_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py` (24 tests) | `#932, #967, #909, #895, #838, #837, #833` |
| Wave 5 | `tools/check_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py` | `tests/test_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py` (24 tests) | `#832, #940, #915, #882, #872, #855, #854` |

Both auditors support `--repo-root <path>`, `--json`, and `--strict`. Under
`--strict`, any warning or error returns exit code `1`; otherwise only errors
fail. Both are pure standard-library Python scripts with zero subprocess calls.

## Wave 4 Matrix (`#932, #967, #909, #895, #838, #837, #833`)

| Issue | Primary Live Files | Verified Symbol / Content Anchors | Pre-Stack / Stacked Notes |
| --- | --- | --- | --- |
| `#932` | `crates/cli/tests/cli.rs` (optional `crates/cli/tests/common/mod.rs`) | `CARGO_BIN_EXE_uncharted-universal`, `struct TempDir`, `fn sfo(`, `fn dump(`, `fn uu(`, `#[test]` (>= 4) | Accepts inline fixtures on pre-stack `main` OR extracted `crates/cli/tests/common/mod.rs` once `#1151` lands. |
| `#967` | `gpu/shadps4/video_core/buffer_cache/buffer_cache.h`, `buffer_cache.cpp` | `SideQueue`, `DownloadOnSideQueue`, `landing_mutex`, `shadow_mutex`, `DeferGuestCopy` | Checks both header declarations and `.cpp` implementation definitions (`CanDeferGuestCopy` / `SideQueue`). |
| `#909` | `gpu/CMakeLists.txt` | `BB_PGO`, `-fprofile-generate`, `-fprofile-use=`, `-fprofile-update=atomic`, `EXCLUDE_FROM_ALL`, `add_executable(` | Verifies PGO two-phase profile flags and `EXCLUDE_FROM_ALL` isolation for optional/test targets. |
| `#895` | `gpu/shadps4/shader_recompiler/recompiler.cpp`, `ir/passes/ir_passes.h`, `ir/passes/lower_wave64_pass.cpp` | `LowerWave64BallotPass`, `Ballot` | Confirms pass declaration, implementation, and invocation inside the recompiler pipeline. |
| `#838` | `docs/shadps4-triage.md`, `docs/MODS.md`, `crates/runtime/src/file.rs` | `# shadPS4 triage`, `## Per-game files`, `# File mods`, `mod overlay`, `pub fn from_io` | Ensures triage ledger, mod overlay docs, and runtime read-only `/app0` overlay handling stay aligned. |
| `#837` | `docs/shadps4-core-delta.md`, `gpu/shim/bbport_core_boundary.h` | `BB_SHADPS4_CORE_DIR`, `bbport_core_boundary.h`, `BBPORT_SHIM_BOUNDARY_VERSION`, `AllowedShimHeaders` | Keeps external core build documentation and canonical C++ allow-list header synchronized. |
| `#833` | `SPEC.md`, `docs/README.md`, `docs/ROADMAP.md`, `ROADMAP.md` | `# Uncharted Universal: spec for 1.0`, `../ROADMAP.md`, `SPEC.md` | Enforces single root `ROADMAP.md` with stub redirect at `docs/ROADMAP.md` and valid index links. |

## Wave 5 Matrix (`#832, #940, #915, #882, #872, #855, #854`)

| Issue | Primary Live Files | Verified Symbol / Content Anchors | Notes |
| --- | --- | --- | --- |
| `#832` | `docs/continue-screen.md`, `app/ui/app.slint` | `# The Continue screen brief: Uncharted 1, 2 and 3`, `## Save card fields`, `## Actions`, `## Controller path, all states`, `<data>/input.ini`, `mouse_raw`, `mouse_aim_sensitivity`, `BB_SAVEDATA_DIRS`; `FocusButton`, `GameStrip`, `SavesRow`, `Prompt` | Accepts pre-`#1152` wording. |
| `#940` | `crates/runtime/src/display.rs`, `crates/core/src/aspect.rs`, `crates/core/src/render_size.rs` | `ResizeMonitor`, `uncharted_runtime_safe_area`, `uncharted_runtime_display_fov`, `render_size`, `to_byte_write`, `Error::RenderSize` | M21 scaling ABI & math. |
| `#915` | `android/apk/src/game.rs`, `android/apk/AndroidManifest.xml.in`, `crates/core/src/games.rs` | `pub const fn key`, `<manifest`, `package="@PACKAGE_NAME@"`, `<application`, `<activity`, `pub fn key` | Thin APK identity alignment. |
| `#882` | `app/ui/app.slint`, `app/src/lang.rs`, `app/lang/{de,es,fr,it,ja,pt,zh-CN}/LC_MESSAGES/uncharted-app.po` | Slint tr macro (>= 10, dynamic token), `LC_MESSAGES/uncharted-app.po`, 7 locales (>= 50 `msgid` each) | Avoids literal macro token. |
| `#872` | `crates/core/src/update.rs`, `crates/cli/src/commands/hub.rs`, `app/src/main.rs` | `pub struct Updated`, `pub fn update(`, `backup::backup_saves(`, `saves::is_synced(`, `pub fn hub(` | M19 backup-first updater. |
| `#855` | `android/test_save_relay_bridge.cpp`, `android/test_save_relay_real.cpp`, `android/test_wave17_driver_loader.cpp`, `android/driver_loader.{h,cpp}`, `android/save_relay_bridge.{h,cpp}` | `int main(`, `#include <cassert>`, `BbAndroidVulkanCaps`, `SaveRelayHttpSink` | Checks optional `#1157` runner if present. |
| `#854` | `android/scripts/build_apks.sh`, `crates/core/src/hub_android.rs` | `aapt2`, `zipalign`, `apksigner`, `sha256_file`, `is_valid_apk_path` | APK packaging & SHA-256. |

## Verification & Hygiene
- Both auditors exit `0` with `clean == True`, `error_count == 0`, and `warning_count == 0` under `--strict --json` on the live repo.
- Both `unittest` suites pass `24` tests each (`48` total): live pass, JSON schema, CLI exit codes, and synthetic regressions.
- `#23` hygiene: `GPL-2.0-only` SPDX, teaching headers, `sys.modules[spec.name] = module`, zero subprocess usage, no forbidden tokens or hardcoded paths.
