# Wave 76 Plan: GPU SideQueue, PGO, Wave64, M21, L10n, Updater, and APK

- **Repo:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`) | **Train:** 46 (`Wave 76`, 14 issues)
- **Wave 4 (`tools/check_wave76_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py`):**
  - `#932`: `crates/cli/tests/cli.rs` (`#[test]` >= 4) + optional `common/mod.rs` helpers (`CARGO_BIN_EXE_uncharted-universal`, `TempDir`, `fn sfo(`, `fn dump(`, `fn uu(`).
  - `#967`: `buffer_cache.{h,cpp}` (`SideQueue`, `DownloadOnSideQueue`, `landing_mutex`, `shadow_mutex`; `.cpp` adds `DeferGuestCopy`).
  - `#909`: `gpu/CMakeLists.txt` (`BB_PGO`, `-fprofile-generate`, `-fprofile-use=`, `-fprofile-update=atomic`, `add_executable(`, `EXCLUDE_FROM_ALL` >= 2).
  - `#895`: `recompiler.cpp`, `ir_passes.h`, `lower_wave64_pass.cpp` (`LowerWave64BallotPass(`, `Ballot`).
  - `#838`: `docs/shadps4-triage.md`, `docs/MODS.md`, `crates/runtime/src/file.rs`.
  - `#837`: `docs/shadps4-core-delta.md`, `gpu/shim/bbport_core_boundary.h`.
  - `#833`: `SPEC.md`, `docs/README.md`, `docs/ROADMAP.md` (`< 1024`), `ROADMAP.md` (`>= 40`).
- **Wave 5 (`tools/check_wave76_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py`):**
  - `#832`: `docs/continue-screen.md`, `app/ui/app.slint`.
  - `#940`: `crates/runtime/src/display.rs`, `crates/core/src/aspect.rs`, `crates/core/src/render_size.rs`.
  - `#915`: `android/apk/src/game.rs`, `android/apk/AndroidManifest.xml.in`, `crates/core/src/games.rs`.
  - `#882`: `app/ui/app.slint` (Slint tr macro >= 10), `app/src/lang.rs`, 7 `.po` files (`msgid ` >= 5).
  - `#872`: `crates/core/src/update.rs`, `crates/cli/src/commands/hub.rs`, `app/src/main.rs`.
  - `#855`: 3 host C++ tests, `driver_loader.{h,cpp}`, `save_relay_bridge.{h,cpp}`, optional `run_host_cpp_tests.sh`.
  - `#854`: `android/scripts/build_apks.sh`, `crates/core/src/hub_android.rs`.
- **Hygiene:** pure Python 3 stdlib, no `external process`, no `skipTest`, `sys.modules` registered before `exec_module`, 48 unit tests total (24 per suite).
