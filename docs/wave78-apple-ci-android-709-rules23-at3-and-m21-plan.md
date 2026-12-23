# Wave 78 Plan: Apple CI, Android 709 Drift, Rules #23, AT3, Benchmark, Autotune, Saves, and M21

Wave Train 48 / Wave 78 delivers two focused audit slices covering 14 tracked issues across Apple CI workflows, Android native/relay packaging, repository hygiene, runtime benchmarking, hardware autotuning, diagnostic logging, save slots, and aspect/resize handling.

## Scope & Repository Anchors

- Repository: `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- Baseline commit: `main` @ `3b0650ff4c6e16a6e779e5984f009821e00e4a90`
- Local verification layout: `<dev root>/Uncharted-Universal`
- Total automated tests: 48 `unittest` methods (24 per suite, 0 skips)

## Wave 2 — Apple CI Paths, Android Relay, 709 Drift & Signing

Auditor: `tools/check_wave78_apple_ci_paths_android_relay_709_drift_and_signing.py`
Test suite: `tests/test_wave78_apple_ci_paths_android_relay_709_drift_and_signing.py`
Issues: `#695`, `#916`, `#852`, `#917`, `#620`, `#821`, `#671`

1. **#695 — Apple CI workflow path filters**
   - `.github/workflows/apple-ios.yml` must exist, be non-empty, and trigger on `apple/**` and `packaging/save-relay/**` so relay edits cannot silently bypass iOS checks.
   - `.github/workflows/apple-gpu.yml` must exist, be non-empty, and trigger on `tests/apple_metal/**`.
2. **#916 — Android bridge & download/auth safety**
   - `android/apk/native/android_bridge.cpp` must exist, be non-empty, and expose `bb_android_open_vulkan_driver`.
   - `android/apk/java/org/uncharted/universal/DropboxAuth.java` must exist, be non-empty, and omit leaked secret markers (`SECRET_` + `LEAK_` prefix).
   - `android/apk/java/org/uncharted/universal/GameDownload.java` must exist, be non-empty, and not regress to `Stage704DownloadState`.
3. **#852 — Android component lock & save-relay JNI**
   - `android/components.lock.json` must exist, be non-empty, parse as a JSON object (`dict`), pin `v1.0.0-rc.3`, and forbid stale `v1.0.0-rc.2`.
   - `android/apk/native/save_relay_jni.c` must exist, be non-empty, and implement both `save_relay_pull` and `save_relay_push`.
4. **#917 — Android APK build script portability**
   - `android/scripts/build_apks.sh` must exist, be non-empty, reference `SAVE_RELAY_SOURCE_DIR` and `save_relay_jni.c`, forbid hardcoded user home prefixes, and forbid legacy `save_relay_bridge.cpp`.
5. **#620 — Android Vulkan & GPU build guards**
   - `gpu/CMakeLists.txt` must exist, be non-empty, and guard desktop-only targets with `NOT ANDROID`.
   - `android/scripts/build_apks.sh` must reference `libvulkan_freedreno.so`.
   - `android/apk/native/android_bridge.cpp` must use `ANativeWindow`.
6. **#821 — Upstream repository slug consistency**
   - `README.md`, `install.sh`, `.github/ISSUE_TEMPLATE/bug_report.yml`, `shell.nix`, and `packaging/linux/build_dlss.sh` must all exist, be non-empty, and exclude legacy fork slug references.
   - `README.md` and `install.sh` must explicitly cite `iannitram/Uncharted-Universal`.
7. **#671 — Windows README version & probe entry**
   - `packaging/windows/README-Uncharted.txt` must exist, be non-empty, and document `01.00` (flagging stale `1.02` when `01.00` is absent).
   - `src/probe.c` must exist and be non-empty.

## Wave 3 — Rules #23, AT3, Benchmark, Autotune, Saves & M21

Auditor: `tools/check_wave78_rules23_at3_benchmark_autotune_saves_and_m21.py`
Test suite: `tests/test_wave78_rules23_at3_benchmark_autotune_saves_and_m21.py`
Issues: `#23`, `#173`, `#166`, `#165`, `#1022`, `#433`, `#436`

1. **#23 — License, roadmap & Wave 78 script hygiene**
   - `ROADMAP.md` must exist, be non-empty, and mention `GPL-2.0` and `20 W`.
   - `LICENSE` must exist and be non-empty.
   - Any `tools/check_wave78_*.py` and `tests/test_wave78_*.py` files present under the repo root must start with the `GPL-2.0-only` SPDX header, include the three-line teaching guide block (`What it does`, `How it fits`, `What to read next`), and exclude disallowed SPDX tags, raw title IDs, and forbidden shell-runner imports.
2. **#173 — Runtime benchmark harness**
   - `crates/runtime/src/pad.rs` must reference `BB_BENCHMARK`.
   - `crates/runtime/src/benchmark.rs` must reference `benchmark.json` and `avg_fps`.
   - `crates/runtime/src/benchmark_run.rs` must exist and be non-empty.
3. **#166 — Hardware autotune profiles**
   - `crates/core/src/tune.rs` must define `Handheld 30`, `Balanced 60`, `Max quality`, and a `6144` or `6_144` threshold.
4. **#165 — Structured crash & playthrough logs**
   - `crates/core/src/logs.rs` must reference `where.json`, `Crash:`, `KnownIssue`, and `playthrough.jsonl`.
5. **#1022 — Save slot layout**
   - `crates/core/src/saves.rs` must reference `SAVEDATA0` and `slot`.
6. **#433 — Safe area & aspect ratio handling**
   - `crates/core/src/aspect.rs` must reference `safe_area` and `16:9`.
7. **#436 — GPU shim resize header**
   - `gpu/shim/bbport_resize.h` must exist, be non-empty, and contain `resize` (case-insensitive).

## Shared CLI & Report Contract

Both auditors export `WAVE = 78`, `ISSUES`, `audit_repo(root)`, `run_audit = audit_repo`, and `main(argv=None)`. Each supports `--root` / `--repo-root`, `--json`, and `--strict`. Exit code is `1` when errors exist or when `--strict` is set and findings are non-empty; otherwise `0`.

## Verification Checklist

- Run both unit test suites (24 tests each, 48 total, 0 skips).
- Run both auditors with `--strict --json` against a clean synthetic repository and confirm exit code `0` with `clean: true`.
- Inspect all five files for `#23` header compliance and zero banned tokens.
