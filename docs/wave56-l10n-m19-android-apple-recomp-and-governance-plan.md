# Wave 56 Plan — L10n, M19/M21 Consolidation, Android Signing/Tests, Apple Recomp, iOS Staging, and Governance

> **Train / Branch:** Wave Train 26 (`Wave 56`, branch `swarm/wave56-roadmap-build-train`) in `iannitram/Uncharted-Universal`.
>
> **License:** `GPL-2.0-only`. Zero copyrighted game assets, keys, dump directory names, or 5-digit title IDs permitted anywhere in docs, scripts, fixtures, or commits (all title IDs use `<TITLE_ID>` placeholders in prose).
>
> **Scope (14 issues across Helium Waves 4–5):**
> - **Wave 4 (`tools/check_wave56_l10n_m19_m21_android_signing_and_text_parity.py`):** `#882`, `#872`, `#940`, `#915`, `#854`, `#855`, `#671`
> - **Wave 5 (`tools/check_wave56_apple_recomp_ios_staging_pipeline_and_rules.py`):** `#946`, `#944`, `#860`, `#858`, `#848`, `#821`, `#23`

---

## 1. CLI & Auditor Contract

Both Wave 56 checkers are pure Python 3 stdlib scripts with zero `subprocess` calls and share a single deterministic CLI contract:

- **Report mode (default, CI-safe):** `python3 tools/<checker>.py --repo-root <path> [--json]`
  - Always exits `0`, even when findings exist or target files are absent in an un-refactored tree.
- **Strict gate mode (synthetic fixtures & post-fix enforcement):** `python3 tools/<checker>.py --repo-root <path> --strict [--json]`
  - Exits `0` iff `passed == True` (`finding_count == 0`); otherwise exits `1`.
- **JSON output schema (`schema_version == 1`):**
  ```json
  {
    "schema_version": 1,
    "wave": 56,
    "issues": [...],
    "repo_root": "...",
    "passed": true,
    "finding_count": 0,
    "checks": [
      {
        "issue": 882,
        "passed": true,
        "finding_count": 0,
        "findings": [{"code": "...", "issue": 882, "severity": "error", "file": "...", "message": "..."}],
        "details": {}
      }
    ]
  }
  ```

---

## 2. Wave 4 — L10n, M19/M21 Consolidation, Android Signing/Tests, and Text Fixes

### 2.1 `#882` — M10 Slint Ternary/Concatenated `@tr(...)`, All 11 `Choice` Labels, and `&Texts` Routing
- **Audited Files:** `app/ui/app.slint`, `app/src/lang.rs`, `app/src/main.rs`, `app/src/card.rs`, `app/src/load.rs`, `app/src/firstrun.rs`, `app/src/vm/saves.rs`, `app/src/vm/fleet.rs`, `app/src/vm/settings.rs`, `app/src/vm/trophies.rs`.
- **Root Cause & Findings:**
  - `app/ui/app.slint` contains unwrapped English string literals inside ternary (`? "..." : "..."`) and `+`-concatenated `text:` / `label:` bindings (e.g., `"Saves"`/`"Settings"`, `"Tuning..."`/`"Tune this device"`, `"  Choose   "`, `"Left/Right  Change"`, `"Please wait"`, `"Left and Right move..."`) lacking `@tr(...)`.
  - `lang.rs`'s `the_slint_file_shows_no_untranslated_text` only checks direct literal `text: "` / `label: "` assignments and misses ternary/concatenated expressions.
  - `apply_settings` in `app/src/main.rs` falls back to `_ => choice.label.clone()` or translates fewer than all 11 `Choice` variants (`Profile`, `FrameRate`, `Resolution`, `Upscaler`, `Quality`, `FrameGeneration`, `StereoMode`, etc.).
  - `&Texts` is not routed consistently into `show_fleet`, `apply_first`, `apply_saves`, `apply_trophies`, `card.rs`, `firstrun.rs`, and `vm/{saves,fleet,trophies}.rs`.
- **Target Invariants:**
  - Zero unwrapped English string literals in `app/ui/app.slint` ternary or `+`-concatenated `text:` / `label:` expressions.
  - `the_slint_file_shows_no_untranslated_text` inspects expression literals beyond direct `text: "` / `label: "` prefixes.
  - `apply_settings` translates all 11 `Choice` variants with no `_ => choice.label.clone()` fallback.
  - `&Texts` parameter wired across `show_fleet`, `apply_first`, `apply_saves`, `apply_trophies`, `card.rs`, `firstrun.rs`, and `vm/{saves,fleet,trophies}.rs`.

### 2.2 `#872` — M19 Save-Preserving Updater, Env Flags, and Canonical `install.sh` Repo
- **Audited Files:** `crates/core/src/update.rs`, `crates/cli/src/commands/hub.rs`, `app/src/work.rs`, `packaging/linux/package.sh`, `install.sh`.
- **Root Cause & Findings:**
  - Production code in `app/` and `crates/cli/` bypasses `uncharted_core::update::update` via raw `setup::install_all_pulled` -> `bundle::install`, risking save loss during upgrades.
  - `packaging/linux/package.sh` writes `LINUX_BUILD` and `NO_UPDATE_CHECK`, which Rust update-check logic must honor instead of ignoring.
  - `install.sh` points `repo=` at `spacepepperoni/uncharted_Linux` instead of `iannitram/Uncharted-Universal`.
- **Target Invariants:**
  - At least one non-test production caller of `update::update` in `app/` or `crates/cli/`.
  - `LINUX_BUILD` and `NO_UPDATE_CHECK` both read/honored in Rust update-check code (`crates/core/src/update.rs`, `app/src/work.rs`, or `crates/cli/src/commands/hub.rs`).
  - `install.sh` references `iannitram/Uncharted-Universal`, never `spacepepperoni/uncharted_Linux`.

### 2.3 `#940` — M21 Display Binary Patcher Consolidation & `uncharted_runtime_*` FFI Wiring
- **Audited Files:** `crates/core/src/render_size.rs`, `crates/core/src/aspect.rs`, `crates/runtime/src/display.rs`, `gpu/shim/bbgpu.cpp`, `gpu/shim/bbport_resize.h`.
- **Root Cause & Findings:**
  - `crates/runtime/src/display.rs` re-implements `resize_needs_restart` locally instead of delegating to `uncharted_core::aspect::resize_needs_restart`.
  - Duplicate `WxH` parsers (`parse_size` vs `game_res_env`) and diverging x86-64 display/budget/movie patch tables exist between `render_size.rs` and `runtime/src/display.rs`.
  - C++ `bbgpu.cpp` / `bbport_resize.h` (`BbResizeTracker`, `bbgpu_fov_scale`, `bbgpu_movie_fit_rect`, `bbgpu_safe_area`) duplicate display math instead of calling `uncharted_runtime_display_fov`, `uncharted_runtime_movie_fit_rect`, `uncharted_runtime_safe_area`, and `uncharted_runtime_resize_needs_restart`.
- **Target Invariants:**
  - Single `resize_needs_restart` implementation in `crates/core/src/aspect.rs`, delegated from `crates/runtime/src/display.rs`.
  - Single `WxH` parser and unified patch tables (no duplicate `parse_size` / `game_res_env` definitions).
  - C++ resize/aspect shim calls all 4 `uncharted_runtime_*` C-ABI exports with no uncalled dead exports.

### 2.4 `#915` — `android/apk` Workspace Drift, Gamepad Prompts, Stick Flicks, and `driver_loader.h` Parity
- **Audited Files:** `android/apk/Cargo.toml`, `android/apk/src/display.rs`, `android/apk/src/gamepad.rs`, `android/apk/src/driver.rs`, `android/driver_loader.h`.
- **Root Cause & Findings:**
  - Standalone `[workspace]` in `android/apk/Cargo.toml` encourages duplicating `render_size`, `fit_rect`, `safe_area`, `movie_fit_rect`, `fov`, `resize_needs_restart` and emitting 7 uncalled `uncharted_android_*` C-ABI exports.
  - `PromptStyle::from_android_device` omits one or more of `"xbox"`, `"x-box"`, `"xinput"`, `"sixaxis"`, `"ps3 controller"`, `"pro controller"`.
  - `stick_x_held: bool` misses rapid `-0.6` <-> `+0.6` horizontal stick flick reversals; directional `Option<Nav>` fixes it.
  - `VENDOR_ID_SAMSUNG` (`0x144D`) and `android_vulkan_tuning` struct fields can drift between `android/apk/src/driver.rs` and `android/driver_loader.h`.
- **Target Invariants:**
  - No isolated `[workspace]` duplicating core aspect math with dead `uncharted_android_*` exports.
  - All 6 controller prompt keywords present in `PromptStyle::from_android_device`.
  - Directional `Option<Nav>` stick state instead of `stick_x_held: bool`.
  - Matching `VENDOR_ID_SAMSUNG` (`0x144D`) and `android_vulkan_tuning` between Rust and C header.

### 2.5 `#854` — Android Shared Signing Key, Versioned APKs, ZIP Payload Scan, `prepare` Gate, and `AndroidHubManifest`
- **Audited Files:** `android/scripts/build_apks.sh`, `android/apk/manifests/u1/AndroidManifest.xml`, `tools/check_no_game_data.sh`, `android/scripts/stage_dropbox_game.sh`, `crates/core/src/hub_android.rs`, `crates/core/src/hub/service.rs`, `crates/cli/src/commands/hub.rs`.
- **Target Invariants:**
  - `build_apks.sh` uses a persistent non-ephemeral shared signing key for release builds (preserving `SharedTokenProvider` across U1/U2/U3) and produces versioned `uncharted-<game>-<version>.apk` filenames (not unversioned `uncharted-$game-thin.apk`).
  - `AndroidManifest.xml` does not hardcode stale `versionCode="1"` / `versionName="0.3.15"`.
  - `tools/check_no_game_data.sh` inspects `.apk` ZIP entries for SELF/ELF payloads rather than skipping `.apk` blindly.
  - `stage_dropbox_game.sh` invokes/requires `uncharted-universal prepare` producing `boot-linked.bin`, `content.bin`, and `patches.bin`.
  - `AndroidHubManifest` (`hub_android`) has production callers in `hub/service.rs` or `crates/cli/src/commands/hub.rs`.

### 2.6 `#855` — Execute All 3 Android Host C++ Test Suites
- **Audited Files:** `build.sh`, `android/scripts/run_host_cpp_tests.sh`, and optional `.github/workflows/check.yml` / `docs/ci-workflows-unblock-patch.md`.
- **Target Invariants:**
  - All 3 C++ suites compiled and executed (not skipped):
    1. `tests/test_android_vulkan_loader.cpp`
    2. `android/test_save_relay_bridge.cpp`
    3. `android/test_save_relay_real.cpp`

### 2.7 `#671` — Three User-Facing Text Fixes
- **Audited Files:** `crates/core/src/prepare.rs`, `crates/cli/src/commands/prepare.rs` (if present), `src/probe.c` (if present), `packaging/windows/README-Uncharted.txt`.
- **Target Invariants:**
  - `prepare` file count includes `install.json` (no stale `8 files` for U1 / `6 files` for U2/U3 counts).
  - `src/probe.c` (when present) tells users to run `uncharted-universal prepare`, never `run prepare.py first`.
  - `packaging/windows/README-Uncharted.txt` drops the false `needs the 1.02 update folder` raw-mouse claim.

---

## 3. Wave 5 — Apple Recomp, iOS Staging, Pipeline Docs, Stage 0.01 Cleanup, and Governance

### 3.1 `#946` — `uu-recomp` Core Reuse, CLI Arg Guard, and Single-Parse `recomp_inputs_from_image`
- **Audited Files:** `crates/recomp/src/main.rs`, `crates/recomp/src/guard.rs`, `crates/core/src/link.rs`.
- **Target Invariants:**
  - No hardcoded `DEFAULT_GAME_DIR` pointing at `~/Games/shadps4 games/` + `<TITLE_ID>` (detected dynamically via regex `"CUSA" + r"\d{5}"`).
  - No custom `guard::expand_home` or `game_dir.join(args.game.executable())` bypassing `setup::dump_folder` / `prepare::locate` / `uses_own_eboot`.
  - CLI parsing supports `--flag=value` and guards missing flag values.
  - `crates/core/src/link.rs` exports `recomp_inputs_from_image(&Image)` and `crates/recomp/src/main.rs` calls it to avoid triple-allocating `load_image(&bytes)` + `recomp_inputs(&bytes)`.

### 3.2 `#944` — `crates/recomp` Apple-Gated `cc` Dep, Cross-OS `guard.rs` Tests, Dead Env, and Single `API_VERSION`
- **Audited Files:** `crates/recomp/Cargo.toml`, `crates/recomp/build.rs`, `crates/recomp/src/lib.rs`.
- **Target Invariants:**
  - `cc` build dependency gated under `[target.'cfg(all(target_vendor = "apple", target_arch = "aarch64"))'.build-dependencies]`, never unconditional `[build-dependencies]`.
  - No crate-level Apple `cfg` suppressing `guard` unit tests on Linux/Windows.
  - No dead `cargo:rustc-env=UU_RECOMP_LIB_DIR=` emitted in `build.rs`.
  - Single canonical `API_VERSION` (no duplicate unverified `EXPECTED_API_VERSION`).

### 3.3 `#860` — iOS `iphonesimulator` `BB_NO_JIT` Recompiler Target & Execution Tests
- **Audited Files:** `tests/recomp/fixture.rs`, `tests/recomp/host.c`, `crates/recomp/tests/e2e.rs`, `docs/apple-recomp-ios-static-plan.md`, and optional `.github/workflows/apple-recomp.yml` / `.github/workflows/check.yml`.
- **Target Invariants:**
  - Authored `fs:[0]` / `gs:[disp]` TLS load test case present.
  - Nested `guest -> host -> guest` callback (`bbcpu_call` re-entry) test case present.
  - `setjmp` / `longjmp` frame-unwinding execution test present (beyond static `setjmp_callers_left == 1` check).
  - CI/plan covers `iphonesimulator` `BB_NO_JIT` execution and `cargo build --target aarch64-apple-ios -p uncharted_recomp --lib`.

### 3.4 `#858` — Mac-Hub iOS Dropbox Payload Stager, Resumable `save_relay.h` FFI, `.part` Streaming, and PKCE OAuth
- **Audited Files:** `apple/ios/App/RelayHost.swift`, `apple/ios/Info.plist.in`, `apple/ios/App/SceneDelegate.swift`, `android/apk/native/save_relay.h`, `apple/export_ipas.sh`.
- **Target Invariants:**
  - `RelayHost.swift` streams downloads to `.part` files on disk instead of buffering full bodies in memory (`transfer.body = Data()`, `transfer.body.append(data)`).
  - `save_relay.h` declares resumable game-download C FFI entry points beyond the 9 save-sync symbols.
  - `Info.plist.in` defines `CFBundleURLTypes` and `SceneDelegate.swift` handles `scene(_:openURLContexts:)` for PKCE OAuth.
  - `apple/export_ipas.sh` references `GameAssetManifest` with the required `"game"` field.

### 3.5 `#848` — `PIPELINE.md` & `docs/ARCHITECTURE.md` Status Parity
- **Audited Files:** `PIPELINE.md`, `docs/ARCHITECTURE.md`.
- **Target Invariants:**
  - `PIPELINE.md` removes stale phrases (`"refreshed 2026-11-06"`, `"retain the legacy C/C++/Python path"`, `"every command still says not built"`, `"Apple and Android engine/app adoption is still planned"`) and acknowledges Google Tensor / ARM Mali alongside Adreno.
  - `docs/ARCHITECTURE.md` removes stale `"The launcher is GTK4 on Linux and Tkinter on Windows"` and active `src/runtime_*.c` claims.

### 3.6 `#821` — Stage 0.01 Template, Docs, Installer, Nix, and DLSS Script Cleanup
- **Audited Files:** `.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, `install.sh`, `shell.nix`, `packaging/linux/build_dlss.sh`.
- **Target Invariants:**
  - Zero `spacepepperoni/uncharted_Linux` URLs in `README.md` or `install.sh`.
  - Zero `"in the Linux port"` or `"Advanced -> Copy log for GitHub"` Python launcher instructions in `bug_report.yml`.
  - No unhandled `--report` desktop action in `install.sh` (unless handled in `app/src/main.rs` + `AppRun`).
  - No references to deleted `native_probe/shell.nix` or `native_probe/run.sh` in `shell.nix`.
  - No references to deleted `launcher/uncharted_launcher.py` in `packaging/linux/build_dlss.sh`.

### 3.7 `#23` — Standing "Goals & Rules" Governance Guardrails
- **Audited Files:** `LICENSE`, `Cargo.toml`, `README.md`, `PIPELINE.md`, `SPEC.md` (if present).
- **Target Invariants:**
  - `GPL-2.0-only` licensing intact; zero forbidden alternate-license tokens (checked dynamically in Python).
  - Standing governance references preserve the `20 W` AMD Phoenix power target and `60 FPS` ceiling (flagging claims to unlock >60 FPS violating U3 cloth / 80 FPS hang guardrails).
  - Zero embedded forbidden title IDs (`"CUSA" + r"\d{5}"`), dump-directory names (`"dvdroot" + "_ps4"`), or raw PS4 SELF magic bytes (`0x1D3D154F` / `\x4f\x15\x3d\x1d`).

---

## 4. Verification Matrix

| Wave | Checker | Test Suite | Issues | Live-Repo Mode | Strict Gate Mode |
| --- | --- | --- | --- | --- | --- |
| 4 | `tools/check_wave56_l10n_m19_m21_android_signing_and_text_parity.py` | `tests/test_wave56_l10n_m19_m21_android_signing_and_text_parity.py` | `#882, #872, #940, #915, #854, #855, #671` | Exit `0` (report) | Synthetic tmpdir fixtures (`0` pass / `1` fail) |
| 5 | `tools/check_wave56_apple_recomp_ios_staging_pipeline_and_rules.py` | `tests/test_wave56_apple_recomp_ios_staging_pipeline_and_rules.py` | `#946, #944, #860, #858, #848, #821, #23` | Exit `0` (report) | Synthetic tmpdir fixtures (`0` pass / `1` fail) |
