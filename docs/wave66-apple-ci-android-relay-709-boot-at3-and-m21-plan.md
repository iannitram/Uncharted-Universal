# Wave 66 Plan — Apple CI, Android Relay / 7.09 Boot, Hygiene, Rules, AT3 & M21

Refs #695, #916, #852, #917, #620, #821, #671, #23, #173, #166, #165, #1022, #433, #436

## Scope & Auditor Mapping

| Wave | Checker | Test Suite (`24` methods) | Issues |
| :--- | :--- | :--- | :--- |
| Wave 2 | `tools/check_wave66_apple_ci_android_downloader_relay_709_and_hygiene.py` | `tests/test_wave66_apple_ci_android_downloader_relay_709_and_hygiene.py` | `#695, #916, #852, #917, #620, #821, #671` |
| Wave 3 | `tools/check_wave66_rules23_at3_autotune_crash_saves_and_m21_resize.py` | `tests/test_wave66_rules23_at3_autotune_crash_saves_and_m21_resize.py` | `#23, #173, #166, #165, #1022, #433, #436` |

## Repo Invariants

- Every Python file begins with `# SPDX-License-Identifier: GPL-2.0-only`.
- No `GPL v3`, `MIT`, or `Apache` license headers in repository Python tools or tests.
- No literal 5-digit title IDs, no literal guest data root paths, and no literal translation call markers in Markdown or Python sources.
- All Wave 66 auditors emit JSON conforming to the `wave = 66` contract (`wave`, `issues`, `total_findings`, `error_count`, `warning_count`, `clean`, `by_issue`, `findings`).

## Wave 2 — Apple CI, Android Relay, 7.09 Boot & Hygiene

### #695 — Apple CI Workflow Path Triggers
- **Targets**: `.github/workflows/apple-ios.yml`, `.github/workflows/apple-gpu.yml`.
- **Root cause**:
  - `apple-ios.yml` (`paths:` lines 9–17) omits `crates/runtime/src/**`, `crates/runtime/Cargo.toml`, `crates/core/**`, `Cargo.toml`, and `Cargo.lock`.
  - `apple-gpu.yml` (`paths:` lines 9–19) omits `apple/**` and `gpu/**`.
- **Gate**: Both workflows trigger on every crate/header directory that feeds their builds.

### #916 — Android `android::apk::java` Triple-Stack Cleanup
- **Targets**: `android/apk/java/` (`GameDownload.java`, `DropboxAuth.java`, `GameDownloadJob.java`), `android/android_bridge.cpp`.
- **Root cause**:
  - `DropboxAuth.java` (lines 24, 313–363) embeds a hardcoded `APP_KEY`.
  - `GameDownload.java` (lines 160–243) and `GameDownloadJob.java` (`JOB_ID = 704`) leave dead `Stage704DownloadState` / `CBridgeGameFilesBackend` / `RunGameFilesPhase` paths and layout mismatches.
  - `android_bridge.cpp` (lines 351–409) bypasses `bb_android_open_vulkan_driver`.
- **Gate**: No hardcoded `APP_KEY`, dead Stage 7.04 downloader classes retired or unified, and `android_bridge.cpp` opens Vulkan through `bb_android_open_vulkan_driver`.

### #852 — Stage 7.04 Save Relay Cutover
- **Targets**: `android/components.lock.json`, `android/save_relay_jni.c`, `android/apk/java/SaveRelay.java`, `crates/core/src/game_download.rs`, `crates/core/src/hub_android.rs`.
- **Root cause**:
  - Owner ruling (`2026-11-23`, `ROADMAP.md:43`) requires `save-relay#305` / PR `#324` rather than bespoke Stage 7.04 `#525`.
  - `android/components.lock.json` (lines 43–51) still pins `v1.0.0-rc.2` instead of `v1.0.0-rc.3` or newer.
  - `save_relay_jni.c` (lines 328–410) and `SaveRelay.java` (lines 17–39) lack `save_relay_download_game_files` and `save_relay_game_files_status`.
  - Dead `crates/core/src/game_download.rs` (1,229 lines) and `hub_android.rs` (701 lines) remain unretired.
- **Gate**: Export both relay game-files symbols, bump `components.lock.json` off `rc.2`, and track retirement of dead downloader modules.

### #917 — Android Save Relay Bridge & Packaging Hygiene
- **Targets**: `android/save_relay_bridge.cpp`, `android/save_relay_bridge.h`, `android/apk/src/save_relay.rs`, `android/build_apks.sh`.
- **Root cause**:
  - `save_relay_bridge.cpp` (1,417 lines) is uncompiled; `android/apk/src/save_relay.rs` (lines 221–279) references unlinked `bb_android_save_relay_*`.
  - Three C++ tests have zero CI targets; manifest JSON is duplicated 4×.
  - `build_apks.sh:160` hardcodes `/home/deck/dev/save-relay/...` and duplicates `libadrenotools` setup (lines 74–118).
- **Gate**: Zero hardcoded `/home/deck/` paths, single `libadrenotools` block, and compiled/wired `save_relay_bridge`.

### #620 — Stage 7.09 Android Boot (Pixel Fold `36101FDHS000X9`)
- **Targets**: `gpu/CMakeLists.txt`, `android/build_apks.sh`, `android/android_bridge.cpp`.
- **Root cause**:
  - `gpu/CMakeLists.txt` must build `arm64-v8a` `libbbgpu.so` with `VK_KHR_android_surface` and `ANativeWindow`.
  - `android/build_apks.sh` must link `libFEXCore`, `libSDL3`, and `libbbgpu.so`.
  - `android/android_bridge.cpp` must wire the guest ELF/SELF loader and FEXCore execution path.
- **Gate**: All three build/link/runtime hooks are present and ready for device verification on `36101FDHS000X9`.

### #821 — Upstream Repository Reference Hygiene
- **Targets**: `.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, `install.sh`, `shell.nix`, `packaging/linux/build_dlss.sh`.
- **Root cause**: Stale `spacepepperoni/uncharted_Linux` references remain in `.github/ISSUE_TEMPLATE/bug_report.yml:2,10-31`, `README.md:22,86`, `install.sh:9`, `shell.nix:1`, and `packaging/linux/build_dlss.sh:31`.
- **Gate**: Active user-facing metadata and install scripts point to `iannitram/Uncharted-Universal`.

### #671 — Windows 1.0 Text Fixes (`a13c5b37`)
- **Targets**: `src/probe.c`, `packaging/windows/README-Uncharted.txt`, `crates/cli/src/commands.rs`.
- **Root cause**:
  - BUG 6: `prepare` file count is off by 1.
  - BUG 7: `src/probe.c:1726` still prints `prepare.py` instead of `uncharted-universal prepare`.
  - BUG 8: `packaging/windows/README-Uncharted.txt:40-42` cites raw mouse `1.02` note while `SUPPORTED` lists `01.00` only.
- **Gate**: No stale `prepare.py` guidance in `src/probe.c`, accurate version note in Windows README, and reconciled `prepare` count.

## Wave 3 — Rules, AT3 Benchmark, Auto-Tune, Crash Help, Saves & M21

### #23 — Project Goals & Rules
- **Targets**: `ROADMAP.md`, `LICENSE`, `docs/rules.md` (or equivalent rules ledger).
- **Invariants**: No game files or keys, `iannitram` no-reply commit email, no force-push, ask before upstream PRs, **GPL-2.0 only**, **20 W power target**, **>60 FPS not a goal**, label `measured` vs `read`, only our builds in store.

### #173 — AT3 Benchmark Harness
- **Targets**: `crates/runtime/`, `gpu/shim/`.
- **Contract**: Honor `BB_BENCHMARK=<seconds>` across `pad` and `gpu/shim/`, writing `<saves folder>/benchmark.json`. Three consecutive runs must stay within 5% `avg_fps`.

### #166 — Auto-Tune M5 Profile Cards
- **Targets**: `crates/core/src/tune.rs`, `app/src/vm/settings.rs`.
- **Contract**: Expose three cards (`Handheld 30`, `Balanced 60`, `Max quality`), enforce the `< 6 GB` VRAM gate, and emit the iGPU warning (`#171`, `#172`–`#174`, `#178`).

### #165 — Crash Help & Known Issues
- **Targets**: `crates/core/src/logs.rs`, `known_issues.json` (`#169`, `#175`).
- **Contract**: Emit `out/where.json` (`#168`), a `Crash:` log line (`#168`), `out/playthrough.jsonl` (`#170`), and surface `KnownIssue` entries on the after-crash page (`2.07`).

### #1022 — Per-Game Save Folders Parity
- **Targets**: `crates/core/src/saves.rs`, `docs/` provenance notes.
- **Contract**: Preserve per-game save folders imported from Python `uncharted_pc` `#83` (commits `590d9cdd`, `3e8d574b`, tag `v0.3.11-linux.184`).

### #433 — M21b HUD Safe-Area Anchoring
- **Targets**: `crates/core/src/aspect.rs` (or `aspect.rs`), aspect test suite.
- **Contract**: Anchor HUD inside the safe area across `6:5`, `3:2`, `16:9`, and `16:10`.

### #436 — M21e Runtime Resize & Foldable Transition
- **Targets**: `gpu/shim/`, presenter/window resize handler.
- **Contract**: Handle runtime resize including Pixel Fold transitions `2092x1080` ↔ `2208x1840`, rescale presenter output, and prompt restart when guest dimensions change.

## Verification Commands

```bash
python3 -m unittest tests/test_wave66_apple_ci_android_downloader_relay_709_and_hygiene.py
python3 -m unittest tests/test_wave66_rules23_at3_autotune_crash_saves_and_m21_resize.py
python3 tools/check_wave66_apple_ci_android_downloader_relay_709_and_hygiene.py --root . --json --strict
python3 tools/check_wave66_rules23_at3_autotune_crash_saves_and_m21_resize.py --root . --json --strict
```
