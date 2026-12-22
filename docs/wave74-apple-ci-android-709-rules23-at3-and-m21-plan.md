# Wave 74 Plan — Apple CI, Android 7.09, Rules #23, AT3 Benchmark, Auto-Tune, Saves, and M21

Wave Train 44 (`Wave 74`, Waves 2–3) adds two read-only Python stdlib auditors and 48 hermetic unit tests covering 14 standing invariants across Apple CI workflows, Android native/Java bridges, Save Relay cutover, upstream slug hygiene, Windows README/probe checks, standing project rules (`#23`), AT3 benchmarking, auto-tune presets, crash diagnostics, save discovery, and M21 aspect/resize headers.

## Wave 2 — Apple CI, Android Relay/7.09, Drift & Signing (`#695, #916, #852, #917, #620, #821, #671`)

Auditor: `tools/check_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py`
Tests: `tests/test_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py` (24 tests)

| Issue | Audited paths | Live invariants | Base-branch follow-ups |
| --- | --- | --- | --- |
| `#695` | `.github/workflows/apple-ios.yml`, `.github/workflows/apple-gpu.yml` | `apple-ios.yml` triggers on `apple/**` and `packaging/save-relay/**`; `apple-gpu.yml` triggers on `tests/apple_metal/**`. | Confirm CI path filters trigger cleanly on Apple runner PRs. |
| `#916` | `android/apk/native/android_bridge.cpp`, `android/apk/java/org/uncharted/universal/DropboxAuth.java`, `GameDownload.java` | Native bridge exports `bb_android_open_vulkan_driver`; `DropboxAuth.java` has no secret leak marker; `GameDownload.java` is non-empty without `Stage704DownloadState`. | Wire final Dropbox OAuth redirect check on device QA. |
| `#852` | `android/components.lock.json`, `android/apk/native/save_relay_jni.c` | Lock pins `v1.0.0-rc.3` (not `v1.0.0-rc.2`); JNI exposes `save_relay_pull` and `save_relay_push`. | Re-verify lock checksums on next Save Relay RC bump. |
| `#917` | `android/scripts/build_apks.sh` | References `SAVE_RELAY_SOURCE_DIR` and `save_relay_jni.c`; no hardcoded home path prefix; no stale `save_relay_bridge.cpp`. | Validate clean-container APK build without local overrides. |
| `#620` | `gpu/CMakeLists.txt`, `android/scripts/build_apks.sh`, `android/apk/native/android_bridge.cpp` | CMake guards desktop libs with `NOT ANDROID`; script packages `libvulkan_freedreno.so`; bridge binds `ANativeWindow`. | Complete Stage 7.09 Adreno boot smoke test. |
| `#821` | `README.md`, `install.sh`, `.github/ISSUE_TEMPLATE/bug_report.yml`, `shell.nix`, `packaging/linux/build_dlss.sh` | None reference legacy upstream slug; `README.md` and `install.sh` reference `iannitram/Uncharted-Universal`. | Audit any newly added docs for upstream slug drift. |
| `#671` | `packaging/windows/README-Uncharted.txt`, `src/probe.c` | Windows README documents `01.00` (not `1.02` without `01.00`); `src/probe.c` exists and is non-empty. | Keep Windows bundle docs synced with patch target. |

## Wave 3 — Rules #23, AT3 Benchmark, Auto-Tune, Saves & M21 (`#23, #173, #166, #165, #1022, #433, #436`)

Auditor: `tools/check_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py`
Tests: `tests/test_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py` (24 tests)

| Issue | Audited paths | Live invariants | Base-branch follow-ups |
| --- | --- | --- | --- |
| `#23` | `ROADMAP.md`, `LICENSE`, `tools/check_wave74_*.py` | `ROADMAP.md` cites `GPL-2.0` and `20 W`; `LICENSE` is non-empty; Wave 74 auditors start with `# SPDX-License-Identifier: GPL-2.0-only`, no non-GPL-2.0 SPDX, no raw title IDs. | Extend SPDX/hygiene sweep to future Wave 75+ scripts. |
| `#173` | `crates/runtime/src/pad.rs`, `crates/runtime/src/benchmark.rs`, `crates/runtime/src/benchmark_run.rs` | `pad.rs` checks `BB_BENCHMARK`; `benchmark.rs` emits `benchmark.json` and `avg_fps`; `benchmark_run.rs` is non-empty. | Record baseline AT3 frame-time numbers on target handheld. |
| `#166` | `crates/core/src/tune.rs` | Defines `Handheld 30`, `Balanced 60`, `Max quality` presets and `< 6 GB` VRAM gate (`6144` or `6_144`). | Verify preset VRAM caps on 4 GB and 6 GB GPUs. |
| `#165` | `crates/core/src/logs.rs` | References `where.json`, `Crash:`, `KnownIssue`, and `playthrough.jsonl`. | Expand `KnownIssue` patterns as crash reports arrive. |
| `#1022` | `crates/core/src/saves.rs` | Matches `SAVEDATA0` folders and performs `slot` discovery. | Add round-trip regression coverage for multi-slot backups. |
| `#433` | `crates/core/src/aspect.rs` | Defines `safe_area` anchoring and `16:9` aspect baseline. | Verify ultrawide HUD offsets on 21:9/32:9 monitors. |
| `#436` | `gpu/shim/bbport_resize.h` | Exists and declares `resize` (case-insensitive). | Smoke-test live swapchain resize under Vulkan/Metal. |

## Verification Commands

Run both auditors in strict JSON mode against the repository root:

```bash
python3 tools/check_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py --root . --json --strict
python3 tools/check_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py --root . --json --strict
```

Run both hermetic unit test suites (48 tests total, 0 skips):

```bash
python3 -m unittest -v tests/test_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py
python3 -m unittest -v tests/test_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py
```

## Contract Summary

- Exit code `0` when clean (`error_count == 0`, and with `--strict`, `warning_count == 0`); exit code `1` otherwise.
- JSON output fields: `wave`, `issues`, `total_findings`, `error_count`, `warning_count`, `ok`, `clean`, `by_issue`, and `findings`.
- Python standard library only; zero external dependencies and zero child-process spawning calls.
