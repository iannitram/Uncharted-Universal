# Wave 70 Plan: Apple CI, Android APK, Rules #23, AT3 & M21 Resize

**Wave:** 70 (Wave Train 40, Waves 2–3)
**Repository:** `iannitram/Uncharted-Universal`
**License:** GPL-2.0-only (no proprietary assets, keys, or title identifiers)

## Scope and Issue Matrix

Wave 70 pairs two complementary static audit modules (`tools/check_wave70_*.py`)
and matching unit-test suites (`tests/test_wave70_*.py`, 24 test methods each).
Every finding carries an `issue` integer, a `severity` (`error` or `warning`),
a repository-relative `path`, and a concise remediation `message`.

- **`error`** is reserved for structural, security, and already-landed invariants
  verified on `main`, so live runs exit `0` with `error_count == 0` while regressions
  immediately trip CI.
- **`warning`** tracks open post-stack backlog items that have not yet landed on
  `main`. Passing `--strict` returns exit code `1` whenever any `error` or `warning`
  finding is present (`not report["clean"]`).

### Wave 2 — Apple CI, Android APK, Text Drift & Shell Hygiene

Auditor: `tools/check_wave70_apple_ci_android_apk_text_drift_and_shell_hygiene.py`
Issues: `(695, 916, 852, 917, 620, 821, 671)`

| Issue | Area | Primary Files Checked | Error Invariant | Warning Backlog |
| --- | --- | --- | --- | --- |
| `#695` | Apple CI workflow triggers | `.github/workflows/apple-ios.yml`, `.github/workflows/apple-gpu.yml` | Both files exist; iOS watches `apple/**` and `packaging/save-relay/**`; GPU watches `tests/apple_metal/**` | iOS watches `crates/runtime/src/**` and `Cargo.lock`; GPU watches `apple/**` and `gpu/**` |
| `#916` | Android Java & Vulkan driver entry | `DropboxAuth.java`, `GameDownload.java`, `android_bridge.cpp` | `android_bridge.cpp` exists and exposes `bb_android_open_vulkan_driver`; no `SECRET_LEAK_` sentinel in `DropboxAuth.java` | Legacy `Stage704DownloadState` in `GameDownload.java`; legacy `APP_KEY` literal in `DropboxAuth.java` |
| `#852` | Stage 7.04 Save Relay cutover | `android/components.lock.json`, `save_relay_jni.c` | Lock pins `v1.0.0-rc.3` without `v1.0.0-rc.2`; JNI defines `save_relay_pull` and `save_relay_push` | JNI defines `save_relay_download_game_files` and `save_relay_game_files_status` |
| `#917` | Android build script hygiene | `android/scripts/build_apks.sh` | Script exists, references `SAVE_RELAY_SOURCE_DIR` and `save_relay_jni.c`, contains no `/home/` path | Uncompiled legacy `android/save_relay_bridge.cpp` removed |
| `#620` | Stage 7.09 Android boot readiness | `gpu/CMakeLists.txt`, `build_apks.sh`, `android_bridge.cpp` | CMake guards desktop X11 with `NOT ANDROID`; build bundles `libvulkan_freedreno.so`; bridge uses `ANativeWindow` | CMake references `VK_KHR_android_surface`; bridge references `FEXCore` |
| `#821` | Upstream repo reference hygiene | `.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, `install.sh`, `shell.nix`, `packaging/linux/build_dlss.sh` | `README.md` and `install.sh` reference `iannitram/Uncharted-Universal`; none of the 5 files point to legacy upstream slug | `.github/ISSUE_TEMPLATE/bug_report.yml` present |
| `#671` | Windows 1.0 text fixes | `packaging/windows/README-Uncharted.txt`, `src/probe.c` | README exists, states `01.00`, does not state `1.02` without `01.00`; `src/probe.c` exists | Legacy `prepare` helper script mention removed from `src/probe.c` |

### Wave 3 — Rules #23, AT3 Benchmark, Auto-Tune, Crash Help, Saves & M21 Resize

Auditor: `tools/check_wave70_rules23_at3_autotune_crash_saves_and_m21_resize.py`
Issues: `(23, 173, 166, 165, 1022, 433, 436)`

| Issue | Area | Primary Files Checked | Error Invariant | Warning Backlog |
| --- | --- | --- | --- | --- |
| `#23` | Project goals & rules | `ROADMAP.md`, `tools/check_wave70_*.py` | `ROADMAP.md` states `GPL-2.0` and `20 W`; Wave 70 tool scripts contain no forbidden license or raw 5-digit title ID | Top-level `LICENSE` file present |
| `#173` | AT3 `BB_BENCHMARK` harness | `crates/runtime/src/pad.rs`, `crates/runtime/src/benchmark.rs` | `pad.rs` reads `BB_BENCHMARK`; `benchmark.rs` writes `benchmark.json` with `avg_fps` | `crates/runtime/src/benchmark_run.rs` present |
| `#166` | Auto-Tune M5 profile cards | `crates/core/src/tune.rs` | Defines `Handheld 30`, `Balanced 60`, and `Max quality` | Explicitly encodes the `6144` MB (`6_144`) `< 6 GB` VRAM gate |
| `#165` | Crash help & `KnownIssue` | `crates/core/src/logs.rs` | Contains `where.json` and `Crash:` diagnostic markers | Includes `KnownIssue` and `playthrough.jsonl` hooks |
| `#1022` | Per-game save folders parity | `crates/core/src/saves.rs` | Handles `SAVEDATA0` and `slot` entries | Documents save-folder parity hashes `590d9cdd` and `3e8d574b` |
| `#433` | M21b HUD safe-area anchoring | `crates/core/src/aspect.rs` | Implements `safe_area` layout calculations | Covers `6:5`, `3:2`, `16:9`, and `16:10` aspect presets |
| `#436` | M21e runtime resize | `gpu/shim/bbport_resize.h` | File exists and declares resize handling (case-insensitive) | Documents Pixel Fold cover/inner transitions (`2092x1080`, `2208x1840`) |

## Path Resolution Strategy

Android files exist at either the nested APK layout or the flattened legacy layout.
Both Wave 2 checks use `_first_existing(root, candidates)` so audits remain stable
across partial migrations:

- `DropboxAuth.java` under `android/apk/java/org/uncharted/universal/` or `android/apk/java/`
- `GameDownload.java` under `android/apk/java/org/uncharted/universal/` or `android/apk/java/`
- `android_bridge.cpp` under `android/apk/native/` or `android/`
- `save_relay_jni.c` under `android/apk/native/` or `android/`
- `build_apks.sh` under `android/scripts/` or `android/`

For Wave 3 resize checks, `_first_existing` resolves `gpu/shim/bbport_resize.h`
before falling back to `gpu/shim/bbport_presenter.cpp`.

## CLI and JSON Contract

Both auditors share the same deterministic CLI surface:

- `--root <path>`: repository root to inspect (defaults to `.`)
- `--json`: emit a single JSON document to stdout
- `--strict`: exit `1` when `not report["clean"]` (any error or warning)

JSON output fields:

1. `wave`: integer `70`
2. `issues`: ordered list of the 7 issue numbers covered by the auditor
3. `total_findings`: integer count of all emitted findings
4. `error_count`: integer count of findings with `severity == "error"`
5. `warning_count`: integer count of findings with `severity == "warning"`
6. `clean`: boolean (`total_findings == 0`)
7. `by_issue`: object mapping stringified issue IDs to finding counts
8. `findings`: list of `{issue, severity, path, message}` records

## Verification Plan

1. Run both unit-test suites in-process using `python3 -m unittest -v`:
   - `tests/test_wave70_apple_ci_android_apk_text_drift_and_shell_hygiene.py` (24 tests)
   - `tests/test_wave70_rules23_at3_autotune_crash_saves_and_m21_resize.py` (24 tests)
2. Run both auditors against a live repository checkout with `--json` and confirm
   `wave == 70` and `error_count == 0`.
3. Inspect any `warning` findings to schedule targeted follow-up PRs for post-stack
   items (`#695`, `#916`, `#852`, `#917`, `#620`, `#821`, `#671`, `#23`, `#173`, `#166`,
   `#165`, `#1022`, `#433`, `#436`).
4. Confirm all 5 authored files carry GPL-2.0-only SPDX headers (Python files include
   the 3-line teaching guide) and contain zero forbidden tokens or developer paths.

## Follow-Up Sequencing

1. Close remaining Wave 2 warnings (`save_relay_download_game_files`, legacy Java
   state names, `prepare` comment cleanup in `src/probe.c`, and Android surface guards).
2. Close remaining Wave 3 warnings (top-level `LICENSE`, `benchmark_run.rs`, save
   folder parity constants, and Pixel Fold resize geometry notes).
3. Promote a warning check to `error` only after the corresponding change lands on
   `main` so CI stays green across wave trains.
