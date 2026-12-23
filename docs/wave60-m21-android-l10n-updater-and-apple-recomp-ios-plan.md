# Wave 60 Engineering & Verification Blueprint: M21/Android/L10n/M19 Updater & Apple Recomp/iOS

- **Wave Train:** Wave Train 30 (`Wave 60`)
- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Date:** `2026-12-20`
- **Stacked Base:** `swarm/wave59-roadmap-build-train` @ `12a618ca85706cbf4d5d0c544fe1aadc0c77cb72` (PR `#1177`)
- **Builder:** Helium Builder (Waves 4 & 5)
- **Covered Issues:** `14` total — Wave 4 (`#940, #915, #882, #872, #855, #854, #249`) and Wave 5 (`#946, #944, #860, #859, #858, #848, #834`)

## 1. Executive Summary

Wave 60 closes two high-leverage convergence tracks without mutating user-facing behavior before verification gates are green:

1. **Wave 4 — M21 Display/C-ABI, Android APK, M10 L10n, M19 Updater & M18 Save Relay (`#940, #915, #882, #872, #855, #854, #249`):** Eliminates duplicate aspect/display/WxH logic between `crates/core`, `crates/runtime`, `gpu/shim`, and `android/apk`; closes dynamic Slint localization gaps and `Texts` view-model coverage; wires `update::update` and reconciles `LINUX_BUILD` / `NO_UPDATE_CHECK` and `install.sh` slug drift; ensures all three Android C++ test suites run in `build.sh --test` and CI; stabilizes Android release keystore signing, versioned `.apk` output, `.apk` no-game-data scanning, and `hub_android` serving; and pins the 3-app Save Relay `v1.0.0-rc.3` umbrella lockfile while honoring the `#251` iOS retirement amendment.
2. **Wave 5 — Apple Recompiler (`uu-recomp`), iOS `BB_NO_JIT` Execution, Dropbox Stager, Apple CI & Documentation Alignment (`#946, #944, #860, #859, #858, #848, #834`):** Reuses `crates/core` dump resolution and single-pass `recomp_inputs_from_image`; Apple-gates `crates/recomp`'s `cc` build-dependency so `guard.rs` tests run on every OS; adds TLS, callback, and `setjmp`/`longjmp` execution coverage under `iphonesimulator` `BB_NO_JIT`; tightens Apple CI path triggers, vendored `apple/vendor/bbcpu`, license checks, and `ci_unittest.py --platform macos`; adds Mac-hub iOS Dropbox payload staging, resumable streaming downloads, and PKCE OAuth URL handling; and aligns `PIPELINE.md`, `docs/ARCHITECTURE.md`, and `docs/apple/*` with the active Rust/SideStore/ADR 0006 Route A architecture.

---

## 2. Wave 4 Issue-by-Issue Plan (`#940, #915, #882, #872, #855, #854, #249`)

### `#940` — M21 Display Patching, `ResizeMonitor`, `WxH` Parsing & C ABI Convergence
- **Root-Cause Locations:** `crates/runtime/src/display.rs`, `gpu/shim/bbgpu.cpp`, `gpu/shim/bbport_resize.h`, `crates/core/src/render_size.rs`.
- **Converged Invariant:**
  - `crates/runtime/src/display.rs::resize_needs_restart` delegates directly to `uncharted_core::aspect::resize_needs_restart`.
  - `gpu/shim/bbgpu.cpp` consumes the `uncharted_runtime_display_fov`, `uncharted_runtime_movie_fit_rect`, `uncharted_runtime_resize_needs_restart`, and `uncharted_runtime_safe_area` C-ABI exports rather than keeping dead exports alongside a duplicated `BbResizeTracker`.
  - `crates/core/src/render_size.rs::game_res_env` reuses `parse_size` (single `WxH` parser), and binary patching (`patch_block`, `grow_budget`, `movie_slots`) has a single authoritative implementation shared with `crates/runtime/src/display.rs`.
- **Regression Trigger:** Re-introducing local aspect math, an uncalled `uncharted_runtime_*` export, or a second `WxH` split parser.

### `#915` — `android/apk` Workspace Isolation, Aspect/C-ABI Duplication, Gamepad & `driver_loader.h` Drift
- **Root-Cause Locations:** `android/apk/Cargo.toml`, `android/apk/src/display.rs`, `android/apk/src/gamepad.rs`, `android/apk/src/driver.rs`, `android/driver_loader.h`.
- **Converged Invariant:**
  - `android/apk/Cargo.toml` joins the workspace (no isolated standalone `[workspace]`) and depends on `uncharted_core`.
  - `android/apk/src/display.rs` delegates aspect/fit/safe-area/FOV calculations to `uncharted_core::aspect` and drops duplicate `uncharted_android_*` C-ABI exports.
  - `android/apk/src/gamepad.rs::PromptStyle::from_android_device` recognizes `"xbox"`, `"xinput"`, `"sixaxis"`, `"ps3 controller"`, and `"pro controller"`, and tracks directional stick state via `Option<Nav>` instead of `stick_x_held: bool`.
  - `VENDOR_ID_SAMSUNG` and `android_vulkan_tuning` stay synchronized between `android/apk/src/driver.rs` and `android/driver_loader.h`.
- **Regression Trigger:** Adding a standalone `[workspace]` table, duplicating `fit_rect`/`safe_area`/`fov`, losing controller aliases, or diverging struct/vendor constants across Rust and C headers.

### `#882` — M10 Localization Coverage for Dynamic Slint Expressions, All 11 `Choice` Labels & `Texts` View-Models
- **Root-Cause Locations:** `app/ui/app.slint`, `app/src/main.rs`, `app/src/lang.rs`, `app/src/vm/{saves,fleet,trophies}.rs`, `app/src/firstrun.rs`, `app/src/card.rs`.
- **Converged Invariant:**
  - All user-visible `text:` and `label:` bindings in `app/ui/app.slint`—including ternary (`?` / `:`) and concatenation (`+`) expressions—wrap quoted literals in `@tr("...")`.
  - `apply_settings` in `app/src/main.rs` translates all 11 `Choice` variants explicitly with no wildcard `_ => choice.label.clone()` fallback.
  - `show_fleet`, `apply_first`, `apply_saves`, and `apply_trophies` accept `&Texts`, and `app/src/lang.rs` checks expression literals rather than only `text: "` / `label: "`.
- **Regression Trigger:** Adding bare UI string literals in Slint expressions or falling back to untranslated `choice.label.clone()`.

### `#872` — M19 Save-Preserving `update::update` Wiring, `LINUX_BUILD`/`NO_UPDATE_CHECK` & `install.sh` Repo Slug
- **Root-Cause Locations:** `crates/cli/src/commands/hub.rs` (or `commands.rs`), `app/src/work.rs`, `packaging/linux/package.sh`, `packaging/windows/README-Uncharted.txt`, `install.sh`.
- **Converged Invariant:**
  - `uncharted_core::update::update` (`update::update`) has active non-test callers in both `crates/cli/` and `app/`.
  - `LINUX_BUILD` and `NO_UPDATE_CHECK` written by `packaging/linux/package.sh` are consumed in `app/` or `crates/` (or cleanly removed from packaging and README docs if manual-only).
  - `install.sh` references `iannitram/Uncharted-Universal` rather than the stale `spacepepperoni/uncharted_Linux` slug.
- **Regression Trigger:** Dead update API, ignored environment flags in packaging scripts, or stale upstream repo URL in `install.sh`.

### `#855` — CI & `build.sh --test` Execution of All Three Android C++ Test Suites
- **Root-Cause Locations:** `build.sh`, `android/scripts/run_host_cpp_tests.sh`, `.github/workflows/check.yml`, `docs/ci-workflows-unblock-patch.md`.
- **Converged Invariant:**
  - `tests/test_android_vulkan_loader.cpp` and `android/test_save_relay_bridge.cpp` are compiled and executed under `build.sh --test` and Android CI.
  - `android/test_save_relay_real.cpp` is wired whenever `libsave_relay.a` is present.
- **Regression Trigger:** Leaving any of the three Android C++ suites compile-only or omitted from `run_host_cpp_tests.sh` / CI.

### `#854` — Android Release Keystore Stability, Versioned `.apk` Naming, No-Game-Data Scan & `hub_android`
- **Root-Cause Locations:** `android/scripts/build_apks.sh`, `android/apk/manifests/u1/AndroidManifest.xml` (or `.in`), `tools/check_no_game_data.sh` / `tools/check_apk_no_game_data.py`, `android/scripts/stage_dropbox_game.sh`, `crates/core/src/hub.rs` (or `hub/service.rs`), `crates/cli/src/commands/hub.rs`.
- **Converged Invariant:**
  - `build_apks.sh` produces versioned `uncharted-<game>-<version>.apk` artifacts (no hardcoded unversioned `uncharted-$game-thin.apk`), parameterizes `versionCode`/`versionName`, and uses a stable release keystore instead of per-run ephemeral debug signing so `SharedTokenProvider` survives across `u1`/`u2`/`u3`.
  - Release checks invoke `.apk` no-game-data scanning.
  - `stage_dropbox_game.sh` enforces prepared artifacts (`boot-linked.bin`, `content.bin`, `patches.bin`, `install.json`).
  - `AndroidHubManifest` (`hub_android`) is wired in both `crates/core/src/hub*` and `crates/cli/src/commands/hub.rs`.
- **Regression Trigger:** Ephemeral release signing, hardcoded `versionCode="1"`, raw dump packing, or disconnected `hub_android` manifests.

### `#249` — M18 Save Relay 3-App `v1.0.0-rc.3` Umbrella Compliance & iOS `#251` Retirement Parity
- **Root-Cause Locations:** `packaging/save-relay/uncharted-{1,2,3}.json`, `android/components.lock.json`, `packaging/save-relay/components.lock.json`, `crates/core/src/launch.rs`.
- **Converged Invariant:**
  - All three per-game manifests exist with distinct per-title game IDs and slot-aware save paths.
  - `save-relay` is pinned consistently to `v1.0.0-rc.3` (`1bb84b888f43c531afe3181b0888098979df71cb`) with SHA-256 and license metadata in lockfiles.
  - `crates/core/src/launch.rs` wires pre-launch pull and post-quit push hooks while honoring the `2026-12-16` `#251` iOS retirement amendment.
- **Regression Trigger:** Shared game IDs across titles, lockfile version/SHA drift, missing launch hooks, or resurrecting retired `#251` requirements.

---

## 3. Wave 5 Issue-by-Issue Plan (`#946, #944, #860, #859, #858, #848, #834`)

### `#946` — `uu-recomp` Dump Resolution / CLI Reuse & Single-Pass `recomp_inputs_from_image`
- **Root-Cause Locations:** `crates/recomp/src/main.rs`, `crates/recomp/src/guard.rs`, `crates/core/src/link.rs`.
- **Converged Invariant:**
  - Removes hardcoded `DEFAULT_GAME_DIR` (`"~/Games/shadps4 games/CUSA<5-digit-id>"`), custom `expand_home`, and direct `game_dir.join(args.game.executable())` in favor of `prepare::uses_own_eboot`, `executable_in`, `setup::dump_folder`, and `prepare::locate`.
  - Properly handles `--flag=value` and missing-value CLI errors (e.g., `--title --out`).
  - `crates/core/src/link.rs` exports `recomp_inputs_from_image(&image)` and `crates/recomp/src/main.rs` calls it on a single loaded image instead of calling both `load_image(&bytes)` and `recomp_inputs(&bytes)`.
- **Regression Trigger:** Re-introducing duplicate ELF parsing, hardcoded user paths, or missing CLI argument validation.

### `#944` — `crates/recomp` Apple-Gated `cc` Build-Dependency, Cross-OS `guard.rs` Tests & `API_VERSION` Cleanup
- **Root-Cause Locations:** `crates/recomp/Cargo.toml`, `crates/recomp/src/lib.rs`, `crates/recomp/build.rs`.
- **Converged Invariant:**
  - `cc` is declared under `[target.'cfg(all(target_vendor = "apple", target_arch = "aarch64"))'.build-dependencies]`, never unconditional `[build-dependencies]`.
  - Pure modules (`pub mod guard;`) compile and test on Linux/Windows as well as Apple Silicon.
  - Removes dead `cargo:rustc-env=UU_RECOMP_LIB_DIR=` from `build.rs` and unifies or equality-tests `API_VERSION` vs `EXPECTED_API_VERSION`.
- **Regression Trigger:** Unconditional `cc` dependency breaking cross-OS builds or blanket `#![cfg]` disabling `guard.rs` tests.

### `#860` — iOS `iphonesimulator` `BB_NO_JIT` Recompiler Execution Target & Execution Corpus
- **Root-Cause Locations:** `tests/recomp/fixture.rs`, `tests/recomp/host.c`, `crates/recomp/tests/e2e.rs`, `.github/workflows/apple-recomp.yml`.
- **Converged Invariant:**
  - Authored execution tests actually run (a) `fs:`/`gs:` TCB/TLS loads, (b) nested `guest -> host -> guest` callbacks (`bbcpu_call` re-entry), and (c) `setjmp`/`longjmp` frame unwinding.
  - `.github/workflows/apple-recomp.yml` executes the statically linked `iphonesimulator` / `BB_NO_JIT` corpus instead of only compiling for `aarch64-apple-ios`.
- **Regression Trigger:** Falling back to static-only `setjmp_callers_left == 1` assertions or compile-only iOS CI steps.

### `#859` — Apple CI Path Triggers, Vendored `apple/vendor/bbcpu`, License Coverage & `ci_unittest.py --platform macos`
- **Root-Cause Locations:** `.github/workflows/apple-ios.yml`, `tests/apple_nojit/run.sh`, `tests/recomp/host.c`, `packaging/macos/bundle.sh`, `packaging/rust_licences.py`, `packaging/licence_check.py`, `tools/ci_unittest.py`.
- **Converged Invariant:**
  - `.github/workflows/apple-ios.yml` triggers on `crates/runtime/src/**`, `Cargo.toml`, and `Cargo.lock`, removes `continue-on-error: true`, and smokes `u1`, `u2`, and `u3`.
  - `tests/apple_nojit/run.sh` uses vendored `apple/vendor/bbcpu` (no `git clone` of `bloodborne-native/bbcpu` or `zyantific/zydis`) and `tests/recomp/host.c` links `libuncharted_runtime.a` rather than stubbing `runtime_low_map`.
  - `bundle.sh` targets `aarch64-apple-darwin`, `rust_licences.py` includes `uncharted_recomp`, `licence_check.py` scans `crates/recomp` and `tests/recomp`, and `tools/ci_unittest.py` supports `--platform macos`.
- **Regression Trigger:** Network cloning in CI tests, missing path triggers, or unscanned crates in license checks.

### `#858` — Mac-Hub iOS Dropbox Payload Stager, Resumable Streaming FFI & PKCE OAuth URL Scheme
- **Root-Cause Locations:** `apple/scripts/stage_ios_game.sh` (or `crates/core`/`crates/cli`), `android/apk/native/save_relay.h` (or `apple/ios/` header), `apple/ios/App/RelayHost.swift`, `apple/ios/Info.plist.in`, `apple/ios/App/SceneDelegate.swift`.
- **Converged Invariant:**
  - A Mac-hub iOS stager prepares per-game payloads with the `"game"` field required by `GameAssetManifest`.
  - C headers declare resumable download FFI entry points and `URLSessionNetwork` streams HTTP responses to disk/file handles (`.part`, `URLSessionDownloadTask`, or `FileHandle`) instead of buffering full bodies in memory (`transfer.body = Data()` + `transfer.body.append(data)`).
  - `Info.plist.in` defines `CFBundleURLTypes`/`CFBundleURLSchemes` and `SceneDelegate.swift` handles PKCE OAuth callbacks (`scene(_:openURLContexts:)` or `ASWebAuthenticationSession` calling `save_relay_sign_in_finish`).
- **Regression Trigger:** In-memory buffering of multi-GB downloads or missing OAuth redirect wiring.

### `#848` — `PIPELINE.md` & `docs/ARCHITECTURE.md` Stale 2026-11-06 Snapshot Cleanup
- **Root-Cause Locations:** `PIPELINE.md`, `docs/ARCHITECTURE.md`.
- **Converged Invariant:**
  - Removes stale 2026-11-06 claims (`"scope/status refreshed 2026-11-06"`, `"retain the legacy C/C++/Python path"`, `"skeleton CLI (every command still says not built)"`, `"Apple and Android engine/app adoption is still planned"`).
  - Android architecture reflects Tensor/Mali alongside Adreno and `2026-11-23` `SPEC.md` updates.
  - `docs/ARCHITECTURE.md` no longer claims active implementation in legacy `src/runtime_*.c` files or GTK4/Tkinter launchers.
- **Regression Trigger:** Re-introducing legacy C/Python/GTK4/Tkinter architecture prose as current status.

### `#834` — `docs/apple/*`, `docs/adr/0006-apple-recompiled-metal.md` & `PEERS.md` Alignment
- **Root-Cause Locations:** `docs/apple/feasibility-211.md`, `docs/apple/peer-findings-2026-11.md`, `docs/apple/metal-peers.md`, `docs/adr/0006-apple-recompiled-metal.md`, `PEERS.md`.
- **Converged Invariant:**
  - `feasibility-211.md` marks historical claims (Xcode cable provisioning, unexecuted Metal probe, vendored shadPS4 Metal) as superseded by SideStore `.ipa`s (`apple/package_ipa.sh`), `tests/apple_metal/`, and `ADR 0006` Route A (`lumen-emu`).
  - `peer-findings-2026-11.md` and `metal-peers.md` note the rename from `truwa/nathan-drake-collection-macos` to `macgametest/nathan-drake-collection-macos` (`PEERS.md`), and mark `bloodborne-runtime`'s `renderer_metal` as Route B fallback rather than the active base.
- **Regression Trigger:** Presenting superseded feasibility prose or renamed peer URLs as active truth.

---

## 4. Exact CLI Verification Commands

```bash
# Wave 4 checker (JSON & strict CI mode)
python3 tools/check_wave60_m21_apk_drift_l10n_m19_updater_and_android_relay.py --root . --json --strict
python3 -m unittest tests/test_wave60_m21_apk_drift_l10n_m19_updater_and_android_relay.py -v

# Wave 5 checker (JSON & strict CI mode)
python3 tools/check_wave60_apple_recomp_ios_nojit_dropbox_ci_and_docs.py --root . --json --strict
python3 -m unittest tests/test_wave60_apple_recomp_ios_nojit_dropbox_ci_and_docs.py -v
```
