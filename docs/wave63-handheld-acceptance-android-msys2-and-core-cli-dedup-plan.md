# Wave 63 Plan — Handheld Acceptance, Android Save-Relay, MSYS2, Docstrings, and Core/CLI Dedup

- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Wave Train:** 33 (`Wave 63`), covering **Wave 4** (`#77, #78, #250, #851, #930, #823, #828`) and **Wave 5** (`#943, #941, #942, #937, #933, #931, #925`)
- **Staged Auditors:**
  - `tools/check_wave63_handheld_acceptance_android_relay_msys2_and_docstrings.py` (`ISSUES = (77, 78, 250, 851, 930, 823, 828)`)
  - `tools/check_wave63_core_tune_saves_hub_playtest_hash_and_cli_dedup.py` (`ISSUES = (943, 941, 942, 937, 933, 931, 925)`)
- **Staged Test Suites:** `24 + 24 = 48` stdlib-only `unittest` tests exercising clean fixtures, targeted failures, Rust lifetime preservation, hygiene checks, and CLI flags (`--repo-root`, `--issue`, `--json`, `--strict-warnings`).

## 1. Wave 4 Verification Matrix (`#77, #78, #250, #851, #930, #823, #828`)

| Issue | Scope | Primary Files | Pass Gate | Key Failure Mode |
| --- | --- | --- | --- | --- |
| `#77` | M-U2 handheld playthrough (20 W, SteamOS) | `crates/core/src/logs.rs`, `SPEC.md`, U2 acceptance doc | `playthrough.jsonl`, `20 W`, `30`/`60` Hz, `BB_FRAME_STATS=1`, `#109`/`#62` tracked | Missing frame-stats or blocker tracking |
| `#78` | M-U3 handheld playthrough (20 W, SteamOS) | `crates/core/src/logs.rs`, `SPEC.md`, U3 acceptance doc | `playthrough.jsonl`, `20 W`, `30`/`60` Hz, `BB_FRAME_STATS=1`, `#63`/`#64` tracked | Unlogged 60 Hz video freezes or geometry blockers |
| `#250` | Android `save-relay` integration (M18, `#1148`) | `android/components.lock.json`, `android/LICENSES.md`, `packaging/save-relay/uncharted-{1,2,3}.json`, `android/apk/native/save_relay_jni.c` | Pinned `v1.0.0-rc.3` (`a6ce1ee9...`), `build_from_source: true`, `--features ffi`, pull/push/conflict/offline + `SharedTokenProvider` | Retired `android/save_relay_bridge.cpp` still compiled |
| `#851` | Orphaned single-APK manifest & stale docs | `android/apk/AndroidManifest.xml`, `android/apk/AndroidManifest.xml.in`, `android/apk/src/driver.rs`, `android/apk/README.md`, `android/README.md` | Single-APK manifest removed; no `org.uncharted.universal` test path; `save-relay` & `build_apks.sh` documented | Stale single-APK manifest alongside `.in` template |
| `#930` | MSYS2 CLANG64 pacman deps dedup | `packaging/windows/msys2-deps.txt`, `packaging/windows/install_msys2_deps.sh`, `.github/workflows/{build,check}.yml`, `packaging/windows/README.md` | Single source of truth with `make`, `nasm`, and `mingw-w64-clang-x86_64-*` packages | Inline duplicated 23-package `pacman -S` lists |
| `#823` | Stale `launch.rs`/`cli/main.rs` docstrings & code map | `crates/core/src/launch.rs`, `crates/cli/src/main.rs`, `docs/code-map.md` | Names `Relay and Runner traits`, includes `playtest` usage, lists `hub_discover.rs` | Cites deleted `run.py` / `runtime_services.c` |
| `#828` | Stale crate-root docstrings & VM code map | `crates/core/src/lib.rs`, `crates/runtime/src/lib.rs`, `crates/runtime/Cargo.toml`, `crates/runtime/src/memory.rs`, `crates/runtime/src/memory/linux.rs`, `docs/code-map.md` | No stale skeleton/pending claims; lists `vm/about.rs`, `vm/fleet.rs`, `vm/mod.rs` | Cites `src/runtime_fault.c` or `"Only --probe is built"` |

## 2. Wave 4 Quantitative Targets & Practitioner Notes

- **Handheld acceptance (`#77`, `#78`):**
  - Power ceiling: **20 W** TDP target in SteamOS Game Mode.
  - Refresh / frame pacing: **30 Hz** or **60 Hz** preset with average FPS captured via `BB_FRAME_STATS=1`.
  - Playthrough evidence schema: `commit`, `preset`, `avg_fps`, mid-game save reload verification, and credits roll completion recorded alongside `playthrough.jsonl` (`#170`).
  - Known blocker tracking: `#77` explicitly tracks `#109` (streaming assertion) and `#62` (Ch. 21 progression); `#78` explicitly tracks `#63` (climbable geometry) and `#64` (`videodec2` 60 Hz video freezes).
  - **Pitfall:** Treating a clean build or partial chapter run as acceptance. Both `#77` and `#78` require end-to-end credits roll plus reload verification on the target handheld power envelope.
- **Android `save-relay` (`#250`, `#851`):**
  - Lock pin: `save-relay` tag `v1.0.0-rc.3`, commit `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`, `build_from_source: true`, target `aarch64-linux-android`, Cargo `--features ffi`.
  - Per-game packaging: 3 thin APKs configured via `packaging/save-relay/uncharted-1.json`, `uncharted-2.json`, and `uncharted-3.json` rendered from `android/apk/AndroidManifest.xml.in`.
  - Native bridge: `android/apk/native/save_relay_jni.c` is the active JNI entrypoint; retired `android/save_relay_bridge.cpp` must not appear in `CMakeLists.txt` or `build_apks.sh`.
  - **Pitfall:** Leaving orphaned `android/apk/AndroidManifest.xml` in the tree causes ambiguous packaging and stale single-APK test assumptions (`org.uncharted.universal`).
- **MSYS2 dependency list (`#930`):**
  - Canonical package list lives in `packaging/windows/msys2-deps.txt` and is installed via `packaging/windows/install_msys2_deps.sh`.
  - Required build tools: `make`, `nasm`, and `mingw-w64-clang-x86_64-*` toolchain packages.
  - **Pitfall:** Updating a library package in `build.yml` while forgetting `check.yml` or `packaging/windows/README.md` silently introduces CI vs. local build skew.

## 3. Wave 5 Verification Matrix (`#943, #941, #942, #937, #933, #931, #925`)

| Issue | Scope | Primary Files | Pass Gate | Key Failure Mode |
| --- | --- | --- | --- | --- |
| `#943` | Tune & settings `benchmark.json` dedup | `crates/core/src/tune.rs`, `app/src/vm/settings.rs` | `settings.rs` delegates to `tune::parse_bench`; legacy `bench_from`/`cards_from`/`pick(` retired | Unvalidated `r["avg_fps"].as_f64()` or dead `fsr411`/`xess` arms |
| `#941` | Saves `copy_tree` & synced-file dedup | `crates/core/src/saves.rs`, `crates/core/src/backup.rs`, `crates/core/src/update.rs`, `app/src/pages_io.rs` | `saves.rs` exports `synced_files` & `copy_tree`; legacy `split_saves`/`SaveLayout` retired | Private duplicate `copy_synced`/`count_synced`/`copy_tree` helpers |
| `#942` | Pairing code, `device_name` & Steam dedup | `crates/core/src/hub.rs`, `crates/core/src/setup.rs`, `crates/core/src/steam.rs`, `crates/cli/src/commands/hub.rs`, `crates/cli/src/commands.rs` | Uses `hub::parse_pairing_code`, sanitized `device_name` (64-char max), and `ctx.os` | Duplicate `pairing_code` or `Os::current()` bypass |
| `#937` | `playtest::run_route` & `BB_PAD_FILE` tokens | `crates/core/src/playtest.rs`, `crates/runtime/src/pad/read.rs`, `crates/cli/src/commands.rs` | Single canonical token table or parity check; `playtest` CLI invokes `run_route` | Independent `PAD_BUTTON_TOKENS` vs `NAMES` drift |
| `#933` | SHA-256/SHA-1, `BBPATCH2`, hex & path safety | `crates/core/src/patches.rs`, `crates/core/src/hub_android.rs`, `crates/core/src/` | Shared `to_bin_with_base`, single `is_sha256_hex`/`decode_hex`/`regular_file_in_tree`, streaming SHA-256 | Whole-file `std::fs::read` in `hub_android.rs` `sha256_file` |
| `#931` | CLI `RuntimeRunner` & `.xml` patch scanner | `crates/cli/src/commands.rs`, `crates/core/src/prepare.rs`, `crates/core/src/patches.rs` | Uses `ChildRunner` directly; shares `patches::load_dir` / `patches::read_selection` | Duplicate `RuntimeRunner` or case-sensitive `ends_with(".xml")` |
| `#925` | `app::work` & `cli::setup` lifecycle dedup | `crates/cli/src/setup.rs`, `crates/core/src/relay.rs`, `app/src/work.rs`, `app/src/settings_file.rs`, `app/src/firstrun.rs` | Reuses `&Ctx`, `DesktopRelay::beside`, shared `close_steam`/Nextcloud helpers | Standalone `pub struct Cx` or duplicate test `struct Temp` |

## 4. Wave 5 Architecture Rules & Pitfalls

- **Single source of truth for parsing & validation (`#943`, `#942`, `#933`, `#931`):**
  - Benchmark results MUST validate finite/positive `avg_fps`, `frame_ms`, and `game` inside `tune::parse_bench` before UI consumption.
  - Pairing codes MUST route through `hub::parse_pairing_code` (6-digit validation); device names MUST strip control characters and cap length at **64 characters**.
  - `hub_android.rs` hashing MUST stream chunks instead of buffering an entire APK/bundle into memory with `std::fs::read`.
  - XML patch scanning MUST be case-insensitive (or delegate to `patches::load_dir` / `patches::read_selection`).
- **Rust lifetime-safe scanning:**
  - Auditors strip comments and string/char literals while preserving Rust lifetime markers (`'a`, `'static`, `&'a mut T`, `pub struct Cx<'a>`). Never use naive quote toggles when scanning `.rs` files.
- **Repository hygiene gates (all 14 issues):**
  - Zero raw retail PS4 title IDs (regex constructed dynamically in auditors).
  - Zero legacy dump root directory names (regex constructed dynamically in auditors).
  - Zero incompatible copyleft v3 references (`GPL-2.0-only` repository).
  - Zero forbidden process-spawning module references in auditor or test files.

## 5. Verification Workflow

Run both auditors in-process or via Python 3.10+ stdlib `unittest`:
- Wave 4 auditor supports `--repo-root`, repeatable `--issue`, `--json`, and `--strict-warnings`.
- Wave 5 auditor supports the identical CLI contract and JSON schema (`issues`, `ok`, `finding_count`, `error_count`, `warning_count`, `findings`).
- Unknown `--issue` values exit with status code `2`; clean runs exit `0`; error findings (or warnings under `--strict-warnings`) exit `1`.
