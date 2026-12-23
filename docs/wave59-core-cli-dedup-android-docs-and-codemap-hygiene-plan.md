# Wave 59 Plan: Core/CLI Dedup, Android Docs, Runtime Comments, CMake & CI Gates

**Train:** Wave Train 29 (`Wave 59`, Helium slice: Waves 4–5)
**Base:** `swarm/wave58-roadmap-build-train` @ `3f15f8fcdd1d4779764f9f52f716ec23524c0fc3` (PR `#1176`)
**License:** `GPL-2.0-only`
**Date:** `2026-12-20`
**Scope:** `14` issues (`7` Wave 4 + `7` Wave 5), `2` static audit checkers, `2` hermetic `unittest` suites (`48` total test methods).

---

## Scope Summary

| Wave | Checker | Test Suite | Issues | Test Methods |
| :--- | :--- | :--- | :--- | :---: |
| Wave 4 | `tools/check_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup.py` | `tests/test_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup.py` | `#943, #941, #942, #937, #933, #931, #925` | `24` |
| Wave 5 | `tools/check_wave59_android_docs_runtime_comments_cmake_and_ci_gates.py` | `tests/test_wave59_android_docs_runtime_comments_cmake_and_ci_gates.py` | `#819, #820, #824, #830, #839, #840, #913` | `24` |

---

## Shared Checker & CLI Contract

Both checkers implement the repository's Wave 59 static audit contract using pure Python 3 stdlib only:

- Module constants: `SCHEMA_VERSION = 1`, `WAVE = 59`, `CHECKER_NAME = "<stem>"`, `ISSUES = [...]`, `CHECKER_ISSUES = ISSUES`.
- Entry function: `run_audit(repo_root: Path) -> Dict[str, Any]` returning:
  - `schema_version`: `1`
  - `wave`: `59`
  - `checker`: `CHECKER_NAME`
  - `issues`: `list(ISSUES)`
  - `passed`: `len(findings) == 0`
  - `finding_count`: `len(findings)`
  - `findings`: list of dicts with keys `code`, `issue`, `message`, `path` (and optional `details`).
- CLI flags in `main(argv)`:
  - `--repo-root` (default `"."`)
  - `--json` (`action="store_true"`, JSON is emitted by default)
  - `--strict` (`action="store_true"`, exit `1` if findings exist, `0` if clean; non-strict always exits `0`).
- Hygiene rules: 5-line teaching guide header on every `.py` file, zero forbidden raw substrings (no raw process-spawn module token, no raw GPL v3 token, no literal title IDs, no raw `<game_dump_root>` token).

---

## Wave 4: Core / CLI Deduplication (`ISSUES = [943, 941, 942, 937, 933, 931, 925]`)

| Issue | Target Files | Finding Codes | Contract Verified |
| :---: | :--- | :--- | :--- |
| `#943` | `crates/core/src/tune.rs`, `app/src/vm/settings.rs` | `TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE`, `TUNE_UNREACHABLE_UPSCALER_LABELS` | `bench_from_reports` delegates to `tune::parse_bench` / `BenchSummary` validation; no dead `pub fn pick(` alongside `pick_for`; no unreachable `"fsr411"` / `"xess"` label arms absent from `tune.rs` `upscalers`. |
| `#941` | `crates/core/src/saves.rs`, `crates/core/src/backup.rs`, `crates/core/src/update.rs`, `app/src/pages_io.rs` | `SAVES_DEAD_SPLIT_SAVES_OR_LAYOUT_API`, `SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK` | Remove unused `pub fn split_saves` / `pub enum SaveLayout` when superseded by `migrate_windows_slots`; expose shared `synced_files`; reuse `saves::copy_tree` in `pages_io.rs` and `saves::synced_files` in `backup.rs` / `update.rs`. |
| `#942` | `crates/core/src/hub.rs`, `crates/core/src/setup.rs`, `crates/core/src/steam.rs`, `crates/cli/src/commands/hub.rs`, `crates/cli/src/commands.rs` | `HUB_DUPLICATED_PAIRING_OR_DEVICE_NAME`, `STEAM_DUPLICATED_USER_DIRS_OR_RUNNING` | Share `hub::parse_pairing_code` and sanitized 64-char `setup::device_name`; no duplicate `fn device_name(` or inline 6-digit pairing parser in `commands/hub.rs`; no duplicate `pub fn user_dirs` / `pub fn steam_running` in `commands.rs`. |
| `#937` | `crates/core/src/playtest.rs`, `crates/runtime/src/pad/read.rs`, `crates/cli/src/commands.rs` | `PLAYTEST_ORPHANED_RUN_ROUTE`, `PLAYTEST_DUPLICATED_PAD_TOKEN_TABLE` | Wire `playtest::run_route` in `crates/cli/src/commands.rs`; share a single canonical `BB_PAD_FILE` token table instead of divergent `PAD_BUTTON_TOKENS` and `const NAMES:`. |
| `#933` | `crates/core/src/patches.rs`, `crates/core/src/cheats.rs`, `crates/core/src/bundle.rs`, `crates/core/src/game_download.rs`, `crates/core/src/hub_android.rs` | `CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ`, `CORE_DUPLICATED_BBPATCH2_OR_PATH_SAFETY` | Stream SHA-256 reads (no `std::fs::read(path)` in `hub_android.rs` `sha256_file`); keep at most one `fn is_sha256_hex(` across core modules; delegate `to_cheats_bin` to `patches::to_bin_with_base`; keep at most one `fn decode_hex(`. |
| `#931` | `crates/cli/src/commands.rs`, `crates/core/src/launch.rs`, `crates/core/src/patches.rs`, `crates/core/src/prepare.rs` | `CLI_DUPLICATE_RUNTIME_RUNNER_WRAPPER`, `CLI_DIVERGENT_PATCHES_XML_SCANNER` | Remove `pub struct RuntimeRunner` wrapper around `ChildRunner`; share `patches::load_dir` / `read_selection` across `prepare.rs` and `commands.rs` without case-sensitive `ends_with(".xml")` drift. |
| `#925` | `crates/cli/src/setup.rs`, `crates/cli/src/main.rs`, `app/src/work.rs`, `app/src/firstrun.rs`, `crates/core/src/relay.rs` | `SETUP_BYPASSES_CTX_WITH_LOCAL_CX`, `APP_CLI_DUPLICATED_CLOSE_STEAM_OR_RELAY_BESIDE` | Remove `pub struct Cx` bypassing `&Ctx`; include `"relay"` and `"setup"` in `COMMANDS`; avoid duplicate `fn close_steam(` across `app/src/work.rs` and `crates/cli/src/setup.rs`; keep `DesktopRelay::beside` in `relay.rs`; remove stale `"save-relay is not in this build yet"` comments. |

---

## Wave 5: Android Docs, Runtime Comments, CMake & CI Gates (`ISSUES = [819, 820, 824, 830, 839, 840, 913]`)

| Issue | Target Files | Finding Codes | Contract Verified |
| :---: | :--- | :--- | :--- |
| `#819` | `android/README.md` | `ANDROID_README_MISSING_LOCK_OR_SCRIPTS`, `ANDROID_README_MISSING_BRIDGES_OR_TESTS` | Inventory `save-relay`, `components.lock.json`, `android/apk/`, `build_apks.sh`, `stage_dropbox_game.sh`, plus `driver_loader`, `fex_bridge`, `save_relay_jni` / `save_relay`, and `test_save_relay`. |
| `#820` | `android/apk/README.md`, `ROADMAP.md`, `android/apk/Cargo.toml` | `ANDROID_APK_FALSE_SLINT_CLAIM`, `ANDROID_APK_README_OMITS_SHIPPED_LAYERS` | Reject false `slint::android::init` / Slint-on-Android claims when `android/apk/Cargo.toml` has no `slint` dependency; reject stale `Stages 7.04–7.06` future-tense text; document `Home.java` / `java/org/uncharted`, `android_bridge.cpp`, `save_relay_jni.c`, `src/display.rs`, `src/save_relay.rs`, and `res/`. |
| `#824` | `crates/core/src/patches.rs`, `crates/core/src/link.rs` | `PATCHES_OR_LINK_PROBE_ONLY_COMMENT` | Attribute `BBPATCH2` and `BBPROBE5` to `crates/runtime` / `runtime::loader` (`loader/patches.rs` / `MAX_PATCH_BYTES`) instead of citing `src/probe.c` alone. |
| `#830` | `crates/runtime/src/{trophy,services,display,file,file/guest,kernel,time}.rs` | `RUNTIME_STALE_DELETED_PY_REF`, `RUNTIME_STALE_DELETED_C_OR_ERRNO_CLAIM` | Remove deleted Python refs (`run.py`, `scripts/trophies.py`, `scripts/mods.py`), deleted C refs (`runtime_thread.c`, `compat_win.c`), and stale unported claims (`until the thread module is Rust`, `the guest errno path is not implemented yet`). |
| `#839` | `gpu/CMakeLists.txt`, `docs/code-map.md` | `CMAKE_STALE_C_RUNTIME_TROPHY_COMMENT`, `CODEMAP_MISSING_NP_TROPHY_EXCLUSION` | Attribute trophies to `crates/runtime` in `gpu/CMakeLists.txt`; remove `"Trophies and the system dialogs stay in the C runtime"`; document `np_trophy` and `trophy_ui` exclusion in `docs/code-map.md`. |
| `#840` | `gpu/shadps4/common/path_util.cpp`, `docs/code-map.md` | `PATH_UTIL_STALE_PRE_MAIN_RUN_PY_COMMENT`, `CODEMAP_MISSING_646_PATH_UTIL_NOTE` | Replace `"this runs before main"` / `"run.py"` with first-use `BuildUserPaths` / `bbgpu_init` (`BB_GPU_USER_DIR`) comment and record `#646` note in `docs/code-map.md`. |
| `#913` | `tools/ci_unittest.py`, `tools/expected-test-skips.json`, `tools/check_no_game_data.sh`, `.github/workflows/build.yml` | `CI_UNITTEST_LINUX_LOCKED`, `RELEASE_NO_GAME_DATA_GATE_INCOMPLETE` | Support `"linux"`, `"windows"`, and `"macos"` in `ci_unittest.py` and `expected-test-skips.json`; support `.tar.gz` in `check_no_game_data.sh`; run release gate on `uncharted-windows.zip`, `uncharted-linux`, and `uncharted-macos.zip` in `build.yml`. |

---

## Verification Matrix

Each checker is paired with a standalone `unittest` suite loaded dynamically via `importlib.util.spec_from_file_location`:

1. Metadata contract (`SCHEMA_VERSION`, `WAVE`, `CHECKER_NAME`, `ISSUES`, `CHECKER_ISSUES`).
2. 5-line teaching guide header and forbidden-substring hygiene on checker, test, and this plan document.
3. Live-repo non-strict invocation (`--repo-root`) exiting `0`.
4. Empty-repo non-strict invocation exiting `0`.
5. Empty-repo `--strict` invocation exiting `1`.
6. Clean synthetic repo `--strict` invocation exiting `0`.
7. `18` targeted negative tests per suite exercising every finding code with anti-masking mutations so no secondary file hides a missing requirement.
