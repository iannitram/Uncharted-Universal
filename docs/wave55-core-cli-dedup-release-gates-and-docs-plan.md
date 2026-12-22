# Wave 55 Plan — Core/CLI/App Deduplication, Release Gates, M18 Save-Relay Umbrella, and Documentation Alignment

- **Wave Train**: 25 (`Wave 55`)
- **Branch**: `swarm/wave55-roadmap-build-train` (stacked on `swarm/wave54-roadmap-build-train`)
- **Scope**: 16 issues across Wave 4 (9 issues) and Wave 5 (7 issues)
- **Auditors**:
  - `tools/check_wave55_core_cli_app_dedup_and_runner_parity.py` (Wave 4: `#943, #941, #942, #937, #933, #938, #931, #925, #932`)
  - `tools/check_wave55_release_gates_relay_umbrella_and_docs.py` (Wave 5: `#913, #859, #249, #838, #834, #833, #832`)
- **Unit Test Suites**:
  - `tests/test_wave55_core_cli_app_dedup_and_runner_parity.py`
  - `tests/test_wave55_release_gates_relay_umbrella_and_docs.py`

> **Hygiene note**: Forbidden copyleft licenses are referenced in prose and identifiers as `forbidden_v3_copyleft` or `bbnet20`. Legacy Bloodborne leftovers are referenced via `Bloodborne.xml`, `AppVer="01.09"`, and `bbport/mods` without literal console title IDs or extracted game directory names.

---

## Wave 4 — Core, CLI, and App Deduplication & Runner Parity (9 Issues)

### 1. `#943` — Tune, Bench Reports, and Upscaler Label Deduplication
- **Contract**:
  - `app/src/vm/settings.rs::bench_from_reports` must route every report through `tune::parse_bench`, enforcing game-key matching and finite positive `avg_fps`, `seconds`, `frame_ms`, and `vram`.
  - Raw unvalidated field extraction (e.g., `r["avg_fps"].as_f64()`) is prohibited because it lets `NaN`, negative, or zero metrics poison hardware tuning decisions.
  - Dead/legacy helpers `tune::bench_from`, `tune::cards_from`, and `tune::pick` must be retired or folded into `pick_for`.
  - `upscaler_label` must not carry unreachable `"fsr411"` or `"xess"` arms unless those upscaler IDs are actually offered by `core::tune::upscalers`.
- **Auditor check**: `audit_tune_bench_settings_dedup`.

### 2. `#941` — Saves Synced-File Walk and `copy_tree` Deduplication
- **Contract**:
  - Retire unused `saves::split_saves`, `SaveLayout`, `windows_save_dir`, `relay_saves_dir_for_layout`, and `mapping_for_layout` from the public surface.
  - `backup.rs` and `update.rs` must share a single `synced_files(game, save_root)` helper rather than duplicating recursive directory walks paired with `saves::is_synced`.
  - `app/src/pages_io.rs` must not carry a private re-implementation of `copy_tree`; it must reuse the shared helper.
- **Auditor check**: `audit_saves_synced_walk_and_copy_tree_dedup`.

### 3. `#942` — Pairing Code, Hub Staging, Device Name, and Steam Helper Deduplication
- **Contract**:
  - One canonical 6-digit pairing-code parser: `hub::parse_pairing_code`, stripping whitespace/hyphens and requiring exactly 6 ASCII digits. Duplicate parsers in `setup::pairing_code` or `commands/hub.rs::pair_plan` are flagged.
  - One sanitized `device_name` helper enforcing `<= 64` chars, control-character stripping, and `BB_DEVICE_NAME` override support.
  - Unified `pull_plan` and `setup::client::install_staged_games` shared across `#[cfg(feature = "hub")]` and `#[cfg(not(feature = "hub"))]`.
  - Single shared Steam helpers: `steam::user_dirs` (numeric IDs excluding `"0"`), `userdata(os, vars)` honoring `ctx.os` rather than `Os::current()`, and `steam_running`.
- **Auditor check**: `audit_pairing_code_hub_and_steam_dedup`.

### 4. `#937` — Playtest Runner and `BB_PAD_FILE` Token Parity
- **Contract**:
  - Exact 1-to-1 parity across all **16** `BB_PAD_FILE` button/input tokens between `crates/core/src/playtest.rs` and `crates/runtime/src/pad/read.rs`:
    `up`, `down`, `left`, `right`, `cross`, `circle`, `square`, `triangle`, `l1`, `r1`, `l2`, `r2`, `l3`, `r3`, `options`, `touch`.
  - Flag dead `playtest::run_route` / `PlaytestHost` definitions if they are neither wired into `crates/cli` `playtest` nor cleanly trimmed.
- **Auditor check**: `audit_playtest_runner_and_pad_tokens`.

### 5. `#933` — Core Hash, `BBPATCH2` Bin Builder, and Path Safety Deduplication
- **Contract**:
  - `cheats::to_cheats_bin` (`base = 0`) and `patches::to_patches_bin` (`base = EBOOT_BASE`) must share `to_bin_with_base`.
  - One streaming SHA-256 file hasher across core/hub/android. Explicitly flag whole-file `std::fs::read` hashing in `hub_android::sha256_file` and duplicate `is_sha256_hex` / `decode_hex` / `hex` copies across `cheats.rs`, `bundle.rs`, `game_download.rs`, `prepare.rs`, `hub.rs`, and `hub_android.rs`.
  - One unified relative-path safety validator rejecting `..`, absolute roots, control/non-ASCII chars, DOS reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`), and `.part` leaks.
- **Auditor check**: `audit_core_hash_bbpatch2_and_path_safety_dedup`.

### 6. `#938` — Prepare Game Dir, Metadata Parity, and ELF/SELF Parsing Deduplication
- **Contract**:
  - Unified `BB_GAME_DIR_U1..3 -> BB_GAME_DIR` lookup across `prepare::locate`, `setup::dump_folder`, and `app/src/load.rs`.
  - Exact 3-game identity parity (`u1`, `u2`, `u3` keys and executable filenames) between `crates/core/src/games.rs` and `android/apk/src/game.rs`.
  - Shared SCE dynamic-table (`PT_DYNAMIC`, `PT_SCE_DYNLIBDATA`, `DT_SCE_JMPREL`, `DT_SCE_RELA`) and SELF plain-segment (`0x800`, `0x2 | 0x8`) parsing across `prepare.rs`, `link.rs`, and `dump.rs`.
  - Flag dead or `vaddr`-0-incompatible `patches::eboot_segments`.
- **Auditor check**: `audit_prepare_game_dir_metadata_and_elf_self_dedup`.

### 7. `#931` — CLI `ChildRunner` and Patches XML Discovery Deduplication
- **Contract**:
  - `crates/cli` must use `ChildRunner` directly rather than wrapping it in a duplicate `RuntimeRunner` with divergent signal-exit handling.
  - Shared case-insensitive `.xml` patch discovery (`patches::load_dir`) and `read_selection` (`BB_PATCHES_CONFIG`) between `uncharted-universal patches` and `prepare::compile_patches`. Silent drops of malformed XML files are prohibited.
- **Auditor check**: `audit_cli_child_runner_and_patches_xml_dedup`.

### 8. `#925` — Setup `Ctx`, Relay, Steam Lifecycle, Nextcloud Validation, and App Cleanup
- **Contract**:
  - `crates/cli/src/setup.rs` must accept `&Ctx` (no standalone `Cx` bypassing `ctx.os`/`ctx.vars`).
  - `crates/cli/src/main.rs` `COMMANDS` must include `relay`.
  - Shared `DesktopRelay::beside(&exe)` helper.
  - Shared 60s `close_steam` / `start_steam` lifecycle helper.
  - Shared Nextcloud control-char/empty validation across `core`, `cli`, `app`, and `android`.
  - Shared `Temp` test helper across `app` tests.
  - Absence of stale `"waiting for save-relay"` and `"Continue texts are English"` comments.
- **Auditor check**: `audit_setup_ctx_relay_steam_and_app_cleanup`.

### 9. `#932` — CLI Test Fixture Deduplication and `NOT_BUILT` Assertions
- **Contract**:
  - Shared `TempDir`, `sfo`, `dump`, and `uu` test scaffolding across `crates/cli/tests/cli.rs`, `crates/cli/tests/hub_loopback.rs`, and `crates/cli/src/setup.rs`.
  - Remove stale assertions that still allow `NOT_BUILT` (exit status `3`) for implemented `prepare` and `steam-add` commands.
- **Auditor check**: `audit_cli_test_fixtures_and_not_built_assertions`.

---

## Wave 5 — Release Gates, M18 Save-Relay Umbrella, and Documentation Alignment (7 Issues)

### 10. `#913` — CI Unittest and Release Archive Game-Data Gates
- **Contract**:
  - `tools/ci_unittest.py` and `tools/expected-test-skips.json` must support all 3 desktop platforms: `"linux"`, `"windows"`, `"macos"`.
  - Release archive game-data scanning must cover `dist/uncharted-macos.zip`, `dist/uncharted-windows.zip`, and `dist/uncharted-linux.tar.gz` (or AppDir), including `.tar.gz` extraction/scanning support.
- **Auditor check**: `audit_ci_unittest_and_release_no_game_data_gates`.

### 11. `#859` — Apple CI, Vendored `bbcpu`, Runtime Linking, and Licence Gates
- **Contract**:
  - `.github/workflows/apple-ios.yml` path triggers must include `crates/runtime/src/**`, `Cargo.toml`, and `Cargo.lock`.
  - Simulator smoke job must cover `u1`, `u2`, and `u3` without `continue-on-error: true`.
  - `apple-nojit-synthetic` must use vendored `apple/vendor/bbcpu` (`UU_BBCPU_*`) rather than live `git clone` of `bloodborne-native/bbcpu` or `zyantific/zydis`.
  - `tests/recomp` must link `libuncharted_runtime.a` with no local `runtime_low_map` stub.
  - `packaging/macos/bundle.sh` must pass `--target aarch64-apple-darwin` to `rust_licences.py`.
  - `tools/rust_licences.py` must include `uncharted_recomp`.
  - `tools/licence_check.py` `apple` target must scan `crates/recomp` and `tests/recomp` for `bbnet20` and `forbidden_v3_copyleft` licenses.
- **Auditor check**: `audit_apple_ci_vendored_bbcpu_and_licence_gates`.

### 12. `#249` — M18 Save-Relay Every-Build Umbrella
- **Effective amendments**:
  - **2026-12-19 `#1148` Amendment**: 3 separate per-game app manifests (`packaging/save-relay/uncharted-1.json`, `uncharted-2.json`, `uncharted-3.json`) with dual role (`save_sync` + `installer_staging`).
  - **2026-12-16 iOS `#251` Retirement Ruling**: `ios_ipados` is retired (`not_planned`) and excluded from the `1.0` `9.02` round-trip gate.
- **Contract**:
  - Pinned `iannitram/save-relay` `v1.0.0-rc.3`:
    - `source_commit == "1bb84b888f43c531afe3181b0888098979df71cb"`
    - `upstream_commit == "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"`
    - SHA-256 and license notice recorded
    - Android source-build fallback `--no-default-features --features ffi`
  - Pull-before-Play and push-after-quit flow with conflict UI and offline local-save fallback.
  - Active-slot `BB_SAVEDATA_DIRS` mapping (slot-1-only sync is rejected).
  - Platform gate matrix: `windows`, `linux_steamos`, `macos` required for `1.0` `9.02` round-trip; `ios_ipados` retired `not_planned`; `android` `7.05` tracked for `1.x`.
- **Auditor check**: `audit_m18_save_relay_every_build_umbrella`.

### 13. `#838` — `docs/shadps4-triage.md` Accuracy
- **Contract**:
  - Flag stale claims: `"screenshot and ImGui overlay removed"`, `"#4818 pending upstream"`, and deleted `runtime_file.c`.
  - Require coverage of: `BbOverlay`, `DumpRaw`, `BB_FRAME_DUMP_TRIGGER`, `bbgpu_movie_fit_rect`, `bbgpu_notify_resize`, `BbStereo`, landed `#4818` / `#5118` / `#5524` / `#5737` / `#5761`, `BB_GC_BUDGET_CAP_MB`, `vk_instance.cpp`, `vk_rasterizer.cpp` (`ScaleMotionBlur`, `BB_STALE_CHECK`, `bbgpu_safe_area`), and `vk_pipeline_cache.cpp` (`BbShaderPreload`).
- **Auditor check**: `audit_shadps4_triage_doc_accuracy`.

### 14. `#834` — Apple Docs and ADR-0006 Alignment
- **Contract**:
  - Flag unmarked pre-ADR-0006 contradictions in `docs/apple/*`: `"Xcode signing over a cable"`, `"synthetic Metal probe was not executed"`, `"bloodborne-runtime's renderer_metal remains the base"`, and stale `truwa/nathan-drake-collection-macos` peer row—unless explicitly marked historical / Route-B fallback superseded by `docs/adr/0006-apple-recompiled-metal.md`.
  - Require alignment tokens: SideStore unsigned `.ipa`, Route A `lumen-emu`, `tests/apple_metal/`, and `macgametest/nathan-drake-collection-macos`.
- **Auditor check**: `audit_apple_docs_and_adr0006_alignment`.

### 15. `#833` & `#832` — Active Docs Pre-Universal and Mods Drift
- **Contract**:
  - `docs/README.md`: Flag stale `"approved spec"` while `SPEC.md` says `"Approval: pending"`.
  - `docs/BUILDING_LINUX.md`, `docs/LINUX_BUILD.md`, `docs/PKG.md`, `docs/maps/overview.md`, `docs/resolution.md`: Flag unarchived `iannitram/uncharted_pc.git`, `bash run.sh`, deleted `tests/test_pkg.py`, nonexistent `docs/maps/loader.md` or `.github/workflows/sync-upstream.yml`, and Windows-only M21a wording in `docs/resolution.md`.
  - `docs/MODS.md` and `docs/ru/MODS.md`: Flag nonexistent GUI `"Mods group"` / `"Third-party patches"`, invalid `uncharted-universal play u1 --dump`, `BB_MODS_CONFIG` / `out/mod-game-*` symlink claims (vs `crates/core/src/mods.rs` unwired JSON overlay), and Bloodborne leftovers (`AppVer="01.09"`, `Bloodborne.xml`, `bbport/mods`).
  - `docs/continue-screen.md`: Flag stale `"draft, waiting for the owner's 'approved'"` or `"Python launcher"`.
  - `docs/keyboard-prompts.md`: Flag deleted `runtime_pad.c`, Tkinter `keysym`, or empty trailing Markdown heading.
- **Auditor check**: `audit_active_docs_pre_universal_and_mods_drift`.

---

## Verification Matrix

| Wave | Auditor Function | Issue(s) | Key Failure Modes Caught |
|------|------------------|----------|--------------------------|
| 4 | `audit_tune_bench_settings_dedup` | `#943` | Raw `avg_fps.as_f64()`, missing `tune::parse_bench`, dead `tune::bench_from`/`cards_from`/`pick`, unreachable `fsr411`/`xess` arms |
| 4 | `audit_saves_synced_walk_and_copy_tree_dedup` | `#941` | Leftover `split_saves`/`SaveLayout` API, duplicated `saves::is_synced` walks, private `copy_tree` in `pages_io.rs` |
| 4 | `audit_pairing_code_hub_and_steam_dedup` | `#942` | Duplicate pairing parsers, unsanitized `device_name`, cfg-split `pull_plan`, `Os::current()` in `userdata` |
| 4 | `audit_playtest_runner_and_pad_tokens` | `#937` | `BB_PAD_FILE` token drift (!= 16 or mismatched), unwired dead `run_route`/`PlaytestHost` |
| 4 | `audit_core_hash_bbpatch2_and_path_safety_dedup` | `#933` | Missing `to_bin_with_base`, whole-file `std::fs::read` hashing, duplicate hex helpers, missing DOS/`.`/`..` path validation |
| 4 | `audit_prepare_game_dir_metadata_and_elf_self_dedup` | `#938` | Missing `BB_GAME_DIR_U1..3` fallback, `u1..3` exe mismatch, duplicate SCE/SELF parsing, dead `patches::eboot_segments` |
| 4 | `audit_cli_child_runner_and_patches_xml_dedup` | `#931` | Wrapper `RuntimeRunner`, divergent XML discovery or silent malformed XML drops |
| 4 | `audit_setup_ctx_relay_steam_and_app_cleanup` | `#925` | Standalone `Cx`, missing `relay` command, missing `DesktopRelay::beside`/`close_steam`, stale comments |
| 4 | `audit_cli_test_fixtures_and_not_built_assertions` | `#932` | Duplicated CLI test helpers, stale `NOT_BUILT` (exit `3`) assertions for `prepare`/`steam-add` |
| 5 | `audit_ci_unittest_and_release_no_game_data_gates` | `#913` | Missing `macos` in CI unittest/skips, missing `.tar.gz`/Linux/macOS/Windows archive scan |
| 5 | `audit_apple_ci_vendored_bbcpu_and_licence_gates` | `#859` | Missing workflow path triggers, `continue-on-error: true`, live `git clone` of `bbcpu`/`zydis`, `runtime_low_map` stub, missing `--target aarch64-apple-darwin` or `forbidden_v3_copyleft` scan |
| 5 | `audit_m18_save_relay_every_build_umbrella` | `#249` | Missing 3-app manifests, wrong `v1.0.0-rc.3` commits, slot-1-only sync, iOS `#251` wrongly gated for `1.0` |
| 5 | `audit_shadps4_triage_doc_accuracy` | `#838` | Stale overlay/`#4818`/`runtime_file.c` claims, missing M21/stereo/landed-PR/Vulkan sections |
| 5 | `audit_apple_docs_and_adr0006_alignment` | `#834` | Unmarked pre-ADR-0006 contradictions, missing SideStore/Route-A/`lumen-emu` references |
| 5 | `audit_active_docs_pre_universal_and_mods_drift` | `#833, #832` | Spec approval mismatch, unarchived repo/script refs, fake GUI mods, Bloodborne leftovers, deleted `runtime_pad.c`/Tkinter refs |
