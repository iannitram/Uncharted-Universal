# Wave Trains Status (Companion Codemap & Roadmap Sync)

> **Purpose:** Authoritative companion codemap and roadmap sync ledger for **Wave Trains 1–19** (`#1149`–`#1166` and stacked Train 19 `swarm/wave49-roadmap-build-train`).
>
> **Why a companion file?** `ROADMAP.md`, `docs/code-map.md`, `PEERS.md`, and `SPEC.md` are intentionally preserved untouched in automated swarm trains due to their large commit histories and high merge-conflict risk across stacked PRs. Note that `docs/ROADMAP.md` is a redirect pointer to root `ROADMAP.md` (per PR `#292`).
>
> **Refs:** `#847`, `#850`, `#851`, `#854`, `#855`, `#930`, `#933`, `#937`, `#938`, `#941`, `#943`, `#827`, `#830`, `#858`, `#882`, `#942`, `#953`, `#940`, `#915`, `#959`, `#872`, `#931`, `#925`, `#1014`, `#1000`, `#963`, `#946`, `#944`, `#909`, `#860`, `#967`, `#895`, `#929`, `#928`, `#639`, `#641`, `#916`, `#852`, `#880`, `#878`, `#874`, `#873`, `#917`, `#695`, `#671`, `#626`, `#628`, `#952`, `#619`, `#877`, `#911`, `#410`, `#441`, `#620`, `#853`, `#536`, `#592`, `#675`, `#823`, `#841`, `#842`, `#843`, `#845`, `#173`, `#166`, `#165`, `#408`, `#409`, `#523`, `#433`, `#436`, `#158`, `#396`, `#191`, `#111`, `#112`, `#157`, `#140`, `#430`, `#70`, `#160`, `#154`, `#130`, `#115`, `#117`, `#109`, `#144`, `#129`, `#128`, `#63`, `#64`, `#108`, `#624`, `#167`, `#838`, `#832`, `#77`, `#78`

---

## 1. Live Stacked PR Train Index (Trains 1–19)

> **Live CI & Merge Status (Run `50594260110` on PR `#1162`; Run `50601626102` queued on `#1163`; Run `50603206705` queued on `#1164`; Run `50604602689` queued on `#1165`):** **0 green PRs / 0 merged** across open stacked PRs `#1149`–`#1166`. Actions Run `50601626102` is queued on `#1163` carrying the `crates/runtime/src/display.rs` `#952` fix, Run `50603206705` is queued on `#1164`, and Run `50604602689` is queued on `#1165`. On `#1162`: `apple-nojit-synthetic` passed; `rust (linux)`, `rust (windows)`, and `rust (macos)` failed in 6–14s on `check.yml`'s Python runtime-file check over build-time `apple/check_games_json.py` + 4 `android/test_wave*.py` files; `android` and `ios` failed in 18s/30s on `E0433` `render_size` gated to `x86_64`/`test` in `crates/runtime/src/display.rs` (from `#1143`); `native-windows` and `build.yml / windows` failed in 34s on `pacman -S` without `-Sy` against stale `windows-latest` MSYS2 sync DBs. **Wave Train 15 (`#1163`) ships the byte-verified `crates/runtime/src/display.rs` cross-arch fix directly (`Refs #952`) and documents the byte-verified `.github/workflows/check.yml` + `build.yml` patch in `docs/ci-workflows-unblock-patch.md` (`Refs #626, #628, #695`; MCP tokens lack `workflows: write` OAuth scope).**

| Train | PR | Head Branch | Head SHA | Base Branch | Issues (`Closes` / `Refs`) | Summary |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | [`#1149`](https://github.com/iannitram/Uncharted-Universal/pull/1149) | `swarm/wave31-save-relay-3app-train` | `f4947ad798984f8d7bd5c888d9f8dadcb957b417` | `main` (`013968125466fed56f8553ccbd9ed1682e9fc52d`) | `Closes #819`; `Refs #1148, #249, #250, #251, #252, #917, #1022` | `save-relay/*` three-app Save Relay integration train |
| 2 | [`#1150`](https://github.com/iannitram/Uncharted-Universal/pull/1150) | `swarm/wave32-roadmap-build-train` | `627269325d3ed8ad351e5841322e8d491ab0f6d9` | `swarm/wave31-save-relay-3app-train` | `Closes #824, #829`; `Refs #820, #851` | Android APK driver/docs, core patches & link, pad hooks & U2 sniper (`android/apk/README.md`, `android/apk/src/driver.rs`, `crates/core/src/patches.rs`, `crates/core/src/link.rs`, `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs`) |
| 3 | [`#1151`](https://github.com/iannitram/Uncharted-Universal/pull/1151) | `swarm/wave33-ci-unblock-roadmap-train` | `4556727261c7cde2ec15ce840ad6f59df3cbffac` | `swarm/wave32-roadmap-build-train` | `Closes #837, #932`; `Refs #830` | CI unblock, core delta doc, CLI setup/tests, runtime benchmark (`docs/shadps4-core-delta.md`, `crates/cli/src/setup.rs`, `crates/cli/tests/common/mod.rs`, `crates/cli/tests/cli.rs`, `crates/runtime/src/benchmark.rs`) |
| 4 | [`#1152`](https://github.com/iannitram/Uncharted-Universal/pull/1152) | `swarm/wave34-roadmap-build-train` | `d3f68b33a68092dd9da8fa773efe69831ecde1db` | `swarm/wave33-ci-unblock-roadmap-train` | `Refs #838, #834, #832, #833, #841, #843, #845` | Triage/peer/platform docs and vendor manifest (`docs/shadps4-triage.md`, `docs/apple/metal-peers.md`, `docs/apple/peer-findings-2026-11.md`, `docs/continue-screen.md`, `docs/PKG.md`, `gpu/VENDOR.txt`) |
| 5 | [`#1153`](https://github.com/iannitram/Uncharted-Universal/pull/1153) | `swarm/wave35-roadmap-build-train` | `10d056da323323307945ff636e4ba3ac6b8a2e45` | `swarm/wave34-roadmap-build-train` | `Refs #843, #828, #943, #834, #841, #832` | Metal renderer inventory, keyboard prompts, Vulkan scene resolution & TAA sharpen shader, Linux memory & core tune (`docs/apple/metal-renderer-inventory.md`, `docs/keyboard-prompts.md`, `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`, `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`, `crates/runtime/src/memory/linux.rs`, `crates/core/src/tune.rs`) |
| 6 | [`#1154`](https://github.com/iannitram/Uncharted-Universal/pull/1154) | `swarm/wave36-roadmap-build-train` | `3e999b6f888bbbabb10901a2a56e3e0489dc548c` | `swarm/wave35-roadmap-build-train` | `Refs #921, #853, #850, #250` | App settings file, synthetic FEX smoke probes, trophies doc/code sync, pipeline & Android licenses (`app/src/settings_file.rs`, `android/synthetic/fex_smoke.cpp`, `android/synthetic/fexcore_smoke_entry.cpp`, `crates/core/src/trophies.rs`, `PIPELINE.md`, `android/LICENSES.md`) |
| 7 | [`#1155`](https://github.com/iannitram/Uncharted-Universal/pull/1155) | `swarm/wave37-roadmap-build-train` | `b9c43d0a16bdf5294c1ad1a0c0d38852bdfa49e5` | `swarm/wave36-roadmap-build-train` | `Refs #853, #921, #877, #942` | Android bridge/entry, core language, settings store, runtime C entry, CLI hub command (`android/apk/native/android_bridge.cpp`, `android/apk/src/entry.rs`, `crates/core/src/language.rs`, `app/src/settings_store.rs`, `crates/runtime/c/uncharted_run_main.c`, `crates/cli/src/commands/hub.rs`) |
| 8 | [`#1156`](https://github.com/iannitram/Uncharted-Universal/pull/1156) | `swarm/wave38-roadmap-build-train` | `ca4890dc3c2a3b05cd63e26905d859d3bd4fec89` | `swarm/wave37-roadmap-build-train` | `Refs #847, #850, #841, #842, #843, #845, #854` | Companion status ledger, GPU vendor markers audit, tech-debt plan, Dropbox staging gate, local APK exporter, `bbport:` markers checker & tests (`docs/wave-trains-status.md`, `docs/gpu-vendor-markers-audit.md`, `docs/tech-debt-wave38-plan.md`, `android/scripts/stage_dropbox_game.sh`, `android/scripts/export_apks.sh`, `tools/check_bbport_markers.py`, `tests/test_wave38_stage_dropbox_game.py`, `tests/test_wave38_export_apks.py`, `tests/test_wave38_parity_guards.py`) |
| 9 | [`#1157`](https://github.com/iannitram/Uncharted-Universal/pull/1157) | `swarm/wave39-roadmap-build-train` | `ddaaaf811144651bfe7ed12c45517cf3e3ca9a51` | `swarm/wave38-roadmap-build-train` | `Refs #855, #930, #933, #937, #938, #941, #943` | Host C++ test runner, streaming SHA-256 in `hub_android.rs`, shared MSYS2 deps manifest/installer, status ledger & tests (`android/scripts/run_host_cpp_tests.sh`, `crates/core/src/hub_android.rs`, `packaging/windows/msys2-deps.txt`, `packaging/windows/install_msys2_deps.sh`, `docs/wave-trains-status.md`, `tests/test_wave39_android_cpp_runner.py`, `tests/test_wave39_msys2_deps.py`, `tests/test_wave39_cross_crate_parity.py`) |
| 10 | [`#1158`](https://github.com/iannitram/Uncharted-Universal/pull/1158) | `swarm/wave40-roadmap-build-train` | `cd877109fb44ae4f71efee7acb25e4a0dd5c76cb` | `swarm/wave39-roadmap-build-train` | `Refs #847, #850, #851, #854, #855, #930, #933, #937, #941, #943` | Android release APK naming guard, `android/README.md` sync, APK no-game-data scanner, core/runtime parity checker, Android release packaging plan, status ledger & tests (`android/scripts/check_apk_release_naming.sh`, `android/README.md`, `tools/check_apk_no_game_data.py`, `tools/check_core_runtime_parity.py`, `docs/android-release-packaging-plan.md`, `docs/wave-trains-status.md`, `tests/test_wave40_apk_game_data_guard.py`, `tests/test_wave40_android_readme_and_layout.py`, `tests/test_wave40_core_runtime_parity.py`, `tests/test_wave40_apk_release_naming.py`) |
| 11 | [`#1159`](https://github.com/iannitram/Uncharted-Universal/pull/1159) | `swarm/wave41-roadmap-build-train` | `8b83016cfec3e8413f0cd6e23de05da47683063a` | `swarm/wave40-roadmap-build-train` | `Refs #827, #830, #858, #882, #938, #942, #953` | M10 localization coverage checker, `std::os::*` portability rule auditor, runtime hygiene & split `ERRNO` TLS auditor, iOS payload staging & metadata parity plan/checker, status ledger & tests (`tools/check_localization_coverage.py`, `tools/check_std_os_usage.py`, `tools/check_runtime_hygiene.py`, `tools/check_game_metadata_parity.py`, `docs/ios-payload-staging-and-parity-plan.md`, `docs/wave-trains-status.md`, `tests/test_wave41_*.py`) |
| 12 | [`#1160`](https://github.com/iannitram/Uncharted-Universal/pull/1160) | `swarm/wave42-roadmap-build-train` | `954505655a46f6d7ffbddb6e2fdff24c12b1928f` | `swarm/wave41-roadmap-build-train` | `Refs #940, #915, #959, #872, #931, #925` | M21 display/`ResizeMonitor` & Android drift auditor, runtime intra-crate `extern "C"` FFI & `AppContent` boundary auditor, M19 save-preserving updater wiring auditor & plan, CLI/app duplication auditor, status ledger & tests (`tools/check_display_resize_parity.py`, `tools/check_runtime_intra_ffi.py`, `tools/check_m19_updater_wiring.py`, `tools/check_cli_app_duplication.py`, `docs/m19-updater-wiring-plan.md`, `docs/wave-trains-status.md`, `tests/test_wave42_*.py`) |
| 13 | [`#1161`](https://github.com/iannitram/Uncharted-Universal/pull/1161) | `swarm/wave43-roadmap-build-train` | `03878ddf93643eecd1bfb563334c6ec06eaa4b4a` | `swarm/wave42-roadmap-build-train` | `Refs #1014, #1000, #963, #946, #944, #909, #860` | `src/probe.c` retirement & duplication auditor and Stage 3.17e cutover plan, `bbport_settings` & `bbnet` build-graph divergence auditor, `crates/recomp` build/CLI reuse & iOS `BB_NO_JIT` auditor, PGO unmatched-function & skipped GPU C++ test-target auditor, status ledger & tests (`tools/check_probe_retirement.py`, `docs/probe-retirement-plan.md`, `tools/check_shim_settings_and_bbnet.py`, `tools/check_recomp_build_and_cli.py`, `tools/check_pgo_and_gpu_tests.py`, `docs/wave-trains-status.md`, `tests/test_wave43_*.py`) |
| 14 | [`#1162`](https://github.com/iannitram/Uncharted-Universal/pull/1162) | `swarm/wave44-roadmap-build-train` | `7e235c32bc45474b8aefe98392a3812db1858083` | `swarm/wave43-roadmap-build-train` (`03878ddf93643eecd1bfb563334c6ec06eaa4b4a`) | `Refs #967, #895, #929, #928, #639, #641, #916, #852` | 10 files: GPU BufferCache SideQueue & Wave64 subgroup auditor, Apple vendored `bbcpu`/`bloodborne-recomp` auditor, Windows packaging runtime & target-triple auditor + CLANG64/`gnullvm` plan, Android triple-stack downloader & dead `JobService` auditor, status ledger & tests (`tools/check_gpu_sidequeue_and_wave64.py`, `tools/check_apple_vendor_recomp.py`, `tools/check_windows_packaging.py`, `docs/windows-packaging-runtime-plan.md`, `tools/check_android_downloader_drift.py`, `docs/wave-trains-status.md`, `tests/test_wave44_*.py`) |
| 15 | [`#1163`](https://github.com/iannitram/Uncharted-Universal/pull/1163) | `swarm/wave45-roadmap-build-train` | `f382527ad73d85075ee1968aabdd60dccdb54a03` | `swarm/wave44-roadmap-build-train` (`7e235c32bc45474b8aefe98392a3812db1858083`) | `Refs #952, #626, #628, #695, #880, #878, #874, #873, #917, #671` | 12 files: cross-arch `crates/runtime/src/display.rs` compile fix (`#952`), companion `docs/ci-workflows-unblock-patch.md` (`#626`/`#628`/`#695`), `docs/wave-trains-status.md`, `tools/check_non_x86_hle_and_apple_abi.py`, `docs/apple-recomp-ios-static-plan.md`, `tools/check_recomp_ios_and_prepare_gates.py`, `tools/check_android_save_relay_wiring.py`, `tools/check_ci_workflows_and_text_drift.py`, and `tests/test_wave45_*.py` |
| 16 | [`#1164`](https://github.com/iannitram/Uncharted-Universal/pull/1164) | `swarm/wave46-roadmap-build-train` | `3ef278eba77552e9cc27cc93d342ee531421edf6` | `swarm/wave45-roadmap-build-train` (`f382527ad73d85075ee1968aabdd60dccdb54a03`) | `Refs #619, #877, #911, #410, #441, #620, #853, #536, #592, #675, #823` | 11 files: Stage 3.17e C retirement & Win32 cbindgen auditor/plan, Apple GameController & prompt families auditor, Android 7.09/7.06/7.08 boot & controller auditor/plan, GPU flip-race & movie-stride/docstring auditor, status ledger & tests (`docs/stage-317e-win32-cbindgen-plan.md`, `docs/android-709-full-boot-and-706-plan.md`, `tools/check_stage317e_and_win32_cbindgen.py`, `tools/check_apple_gamecontroller_and_prompts.py`, `tools/check_android_boot_and_controller_709.py`, `tools/check_gpu_flip_race_and_docstrings.py`, `tests/test_wave46_*.py`) |
| 17 | [`#1165`](https://github.com/iannitram/Uncharted-Universal/pull/1165) | `swarm/wave47-roadmap-build-train` | `604cffaff93b54492eaac4e2ccf657a705551344` | `swarm/wave46-roadmap-build-train` (`3ef278eba77552e9cc27cc93d342ee531421edf6`) | `Refs #173, #166, #165, #408, #409, #252, #523, #433, #436, #158, #1022, #913, #859, #828` | 11 files: BB_BENCHMARK AT3/auto-tune/crash-help auditor/plan, Apple 8.04 Metal/8.05 release/9.03 Save Relay/8.13 first-boot auditor, M21b safe-area/M21e resize/5K2K auditor/plan, legacy uncharted_pc save folders & cross-platform release gates auditor, status ledger & tests (`docs/benchmark-autotune-crash-help-plan.md`, `docs/m21-gpu-safe-area-and-live-resize-plan.md`, `tools/check_benchmark_autotune_and_crash_help.py`, `tools/check_apple_metal_and_ios_firstboot.py`, `tools/check_m21_gpu_safe_area_and_resize.py`, `tools/check_legacy_saves_and_release_gates.py`, `tests/test_wave47_*.py`) |
| 18 | [`#1166`](https://github.com/iannitram/Uncharted-Universal/pull/1166) | `swarm/wave48-roadmap-build-train` | `e1370cd84f5fac413fb6d2e1d81a81cb8e893ee8` | `swarm/wave47-roadmap-build-train` (`604cffaff93b54492eaac4e2ccf657a705551344`) | `Refs #921, #249, #250, #1148, #396, #834, #191, #111, #112, #157, #140, #430, #70, #160, #154, #130, #833` | 11 files: four-way `settings.json` atomic consolidation & M18 Save Relay 3-app parity auditor/plan, Apple 8.03 recompiler & ADR-0006 doc drift auditor, GPU readbacks/locks/VRAM auditor/plan, campaign hooks/overlay/docs auditor, status ledger & tests (`docs/settings-json-and-m18-save-relay-plan.md`, `docs/gpu-readbacks-lock-order-and-vram-plan.md`, `tools/check_settings_json_and_m18_relay.py`, `tools/check_apple_803_recomp_and_adr0006.py`, `tools/check_gpu_readbacks_locks_and_vram.py`, `tools/check_campaign_hooks_overlay_and_docs.py`, `tests/test_wave48_*.py`) |

**Train 19 (current):** `swarm/wave49-roadmap-build-train` stacked on `swarm/wave48-roadmap-build-train` @ `e1370cd84f5fac413fb6d2e1d81a81cb8e893ee8` (PR `#1166`) — **11 files** across Waves 1–5 (`docs/wave-trains-status.md`, `docs/u2-jungle-train-physics-and-streaming-plan.md`, `tools/check_u2_train_physics_and_streaming.py`, `tests/test_wave49_u2_train_physics_and_streaming.py`, `tools/check_campaign_gpu_rendering_and_videodec.py`, `tests/test_wave49_campaign_gpu_rendering_and_videodec.py`, `docs/tune-bench-dedup-and-controller-hygiene-plan.md`, `tools/check_tune_bench_dedup_and_controller_hygiene.py`, `tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py`, `tools/check_shadps4_triage_mods_docs_and_acceptance.py`, `tests/test_wave49_shadps4_triage_mods_docs_and_acceptance.py`; `Refs #115, #117, #109, #144, #129, #128, #63, #64, #108, #943, #624, #167, #838, #832, #77, #78`).

---

## 1.1 CI Check-Run Audit Across Open Stacked PRs `#1149`–`#1166` (Run `50594260110` on `#1162`; Run `50601626102` queued on `#1163`; Run `50603206705` queued on `#1164`; Run `50604602689` queued on `#1165`)

- **Overall Stack Health:** `0` green PRs / `0` merged across `#1149`–`#1166`.
- **`apple-nojit-synthetic`:** Passed on `#1162`.
- **`rust (linux)`, `rust (windows)` & `rust (macos)` (failed in 6s–14s):** Triggered by `.github/workflows/check.yml`'s `Enforce no Python runtime files (roadmap 2.11)` check flagging build-time `apple/check_games_json.py` plus 4 `android/test_wave*.py` files.
- **`android` & `ios` (failed in 18s / 30s, plus `build.yml / android` & `build.yml / macos`):** `E0433` unresolved import `render_size` in `crates/runtime/src/display.rs` (introduced in `#1143`) because `uncharted_core::render_size` was gated to `#[cfg(any(target_arch = "x86_64", test))]`.
- **`native-windows` & `build.yml / windows` (failed in 34s):** `pacman -S` without `-Sy` hit HTTP 404 against stale `windows-latest` MSYS2 sync databases.
- **Wave Train 15 (`#1163`) CI-Unblock Deliverables:**
  1. `crates/runtime/src/display.rs` (`62,521` bytes from `62,503`-byte baseline, shipped directly): imports `uncharted_core::render_size` unconditionally while keeping `BTreeMap` and `Game` gated to `#[cfg(any(target_arch = "x86_64", test))]` (`Refs #952`).
  2. `docs/ci-workflows-unblock-patch.md` (companion patch for `workflows: write` scope): records the byte-verified `.github/workflows/check.yml` (`12,605` → `12,703` bytes) and `.github/workflows/build.yml` unified diffs excluding build-time `./apple/check_games_json.py` and `./android/test_wave*.py`, refreshing MSYS2 sync DB (`pacman -Sy --needed --noconfirm`), and setting `CARGO_BUILD_JOBS=2` on `cargo test --workspace --target x86_64-pc-windows-gnullvm` (mitigating `#626` `rustc` OOM at high job counts, distinct from the roadmap 2.11 Python runtime-file gate; `#628` tracks the separate `packaging/windows/package.sh` `rayon` dylib `std` stub race).

---

## 2. Code Map Delta (`docs/code-map.md` Sync)

File-by-file module mapping for new or substantially updated files across Trains 1–19:

| Module / Area | File Path | Train | Change | Purpose |
| --- | --- | --- | --- | --- |
| `save-relay` | `save-relay/*` | 1 (`#1149`) | Updated | Three-app Save Relay integration (`#819`, `#1148`, `#249`–`#252`, `#917`, `#1022`) |
| `android::apk` | `android/apk/README.md` | 2 (`#1150`) | Updated | Android APK documentation (`#824`, `#829`, `#820`, `#851`) |
| `android::apk` | `android/apk/src/driver.rs` | 2 (`#1150`) | Updated | Android APK runtime driver |
| `android::apk` | `android/apk/native/android_bridge.cpp` | 7 (`#1155`) | Updated | Native JNI/runtime bridge (`#853`, `#921`, `#877`, `#942`) |
| `android::apk` | `android/apk/src/entry.rs` | 7 (`#1155`) | Updated | Rust Android entry point |
| `android::synthetic` | `android/synthetic/fex_smoke.cpp` | 6 (`#1154`) | Updated | Synthetic FEX guest smoke checks |
| `android::synthetic` | `android/synthetic/fexcore_smoke_entry.cpp` | 6 (`#1154`) | Updated | Self-contained FEXCore smoke probe |
| `android::scripts` | `android/scripts/stage_dropbox_game.sh` | 8 (`#1156`) | Modified | Gates Dropbox `game.tar` staging on `--prepared-dir` (`install.json`, `boot-linked.bin`, `content.bin`, `patches.bin`) with `--allow-raw-dump` override (`#854` Finding 2) |
| `android::scripts` | `android/scripts/export_apks.sh` | 8 (`#1156`) | New | Local-only atomic `.partial` → final exporter for `uncharted-u[123]-*.apk` to `${UU_ANDROID_EXPORT:-$HOME/Dropbox/_transfers/Uncharted-Universal/android}` mirroring `apple/export_ipas.sh` (`#854` Finding 1) |
| `android::scripts` | `android/scripts/run_host_cpp_tests.sh` | 9 (`#1157`) | New | Host C++17 runner compiling and executing `tests/test_android_vulkan_loader.cpp`, `android/test_save_relay_bridge.cpp`, and optional `android/test_save_relay_real.cpp` (`#855`) |
| `android::scripts` | `android/scripts/check_apk_release_naming.sh` | 10 (`#1158`) | New | Validates Android release APK naming conventions (`#854`) |
| `android` | `android/LICENSES.md` | 6 (`#1154`) | Updated | Android third-party license ledger |
| `android` | `android/README.md` | 10 (`#1158`) | Modified | Documents `save-relay` boundary, thin per-game APKs (`u1`/`u2`/`u3`), `AndroidManifest.xml.in` split, APK/staging/export/test scripts, and native bridges (`#851`) |
| `crates::core` | `crates/core/src/patches.rs` | 2 (`#1150`) | Updated | Game patch management |
| `crates::core` | `crates/core/src/link.rs` | 2 (`#1150`) | Updated | Module/libc linking |
| `crates::core` | `crates/core/src/tune.rs` | 5 (`#1153`) | Updated | Runtime tuning configuration |
| `crates::core` | `crates/core/src/trophies.rs` | 6 (`#1154`) | Updated | Trophy metadata/cache handling (`#850`) |
| `crates::core` | `crates/core/src/language.rs` | 7 (`#1155`) | Updated | Language configuration |
| `crates::core` | `crates/core/src/hub_android.rs` | 9 (`#1157`) | Modified | Streaming SHA-256 via `crate::game_download::sha256_file` with symlink/`Error::Hub` guard and >64 KiB chunk test (`#933`) |
| `crates::runtime` | `crates/runtime/src/pad/hooks.rs` | 2 (`#1150`) | Updated | Controller input hooks |
| `crates::runtime` | `crates/runtime/src/pad/u2sniper.rs` | 2 (`#1150`) | Updated | Uncharted 2 sniper input handling |
| `crates::runtime` | `crates/runtime/src/benchmark.rs` | 3 (`#1151`) | Updated | Runtime benchmarking |
| `crates::runtime` | `crates/runtime/src/memory/linux.rs` | 5 (`#1153`) | Updated | Linux memory management |
| `crates::runtime` | `crates/runtime/c/uncharted_run_main.c` | 7 (`#1155`) | Updated | C host runner entry point |
| `crates::runtime` | `crates/runtime/src/display.rs` | 15 (`#1163`) | Modified | Unconditionally imports `uncharted_core::render_size` to fix `E0433` on non-`x86_64` Android/iOS/macOS builds (`#952`) |
| `docs` | `docs/ci-workflows-unblock-patch.md` | 15 (`#1163`) | New | Byte-verified `.github/workflows/check.yml` & `build.yml` unified diff for tokens with `workflows: write` scope (`#626`, `#628`, `#695`) |
| `crates::cli` | `crates/cli/src/setup.rs` | 3 (`#1151`) | Updated | CLI setup workflow |
| `crates::cli` | `crates/cli/src/commands/hub.rs` | 7 (`#1155`) | Updated | CLI hub command |
| `crates::cli::tests` | `crates/cli/tests/common/mod.rs` | 3 (`#1151`) | Updated | Shared CLI test harness |
| `crates::cli::tests` | `crates/cli/tests/cli.rs` | 3 (`#1151`) | Updated | CLI integration tests |
| `app` | `app/src/settings_file.rs` | 6 (`#1154`) | Updated | Launcher settings file I/O |
| `app` | `app/src/settings_store.rs` | 7 (`#1155`) | Updated | Launcher settings store |
| `gpu` | `gpu/VENDOR.txt` | 4 (`#1152`) | Updated | Vendored upstream provenance manifest |
| `gpu::shadps4` | `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h` | 5 (`#1153`) | Updated | Vulkan scene resolution handling |
| `gpu::shadps4` | `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp` | 5 (`#1153`) | Updated | TAA sharpen compute shader |
| `packaging::windows` | `packaging/windows/msys2-deps.txt` | 9 (`#1157`) | New | Shared MSYS2 dependency manifest for Windows build/packaging (`#930`, `#937`, `#938`, `#941`) |
| `packaging::windows` | `packaging/windows/install_msys2_deps.sh` | 9 (`#1157`) | New | Installer consuming `packaging/windows/msys2-deps.txt` (`#930`, `#937`, `#938`, `#941`) |
| `tools` | `tools/check_bbport_markers.py` | 8 (`#1156`) | New | Checker for `bbport:` vendor markers (`#841`, `#842`, `#843`, `#845`) |
| `tools` | `tools/check_apk_no_game_data.py` | 10 (`#1158`) | New | Standalone cross-platform `.apk` zip scanner for forbidden ELF/SELF headers, game-data paths/extensions, and zip-slip entries (`#854`) |
| `tools` | `tools/check_core_runtime_parity.py` | 10 (`#1158`) | New | Cross-crate core/runtime parity checker (`#937`, `#941`) |
| `tools` | `tools/check_localization_coverage.py` | 11 (`#1159`) | New | M10 localization coverage checker (`#882`) |
| `tools` | `tools/check_std_os_usage.py` | 11 (`#1159`) | New | `std::os::*` portability rule auditor (`#827`) |
| `tools` | `tools/check_runtime_hygiene.py` | 11 (`#1159`) | New | Runtime stale reference & split `ERRNO` TLS auditor (`#830`, `#953`) |
| `tools` | `tools/check_game_metadata_parity.py` | 11 (`#1159`) | New | Cross-platform `Game` metadata, `save_relay.h`, and iOS `Info.plist.in` parity checker (`#858`, `#938`, `#942`) |
| `tools` | `tools/check_display_resize_parity.py` | 12 (`#1160`) | New | M21 display/`ResizeMonitor` & Android aspect/gamepad/driver drift auditor (`#940`, `#915`) |
| `tools` | `tools/check_runtime_intra_ffi.py` | 12 (`#1160`) | New | Runtime intra-crate `extern "C"` FFI & `AppContent` boundary auditor (`#959`) |
| `tools` | `tools/check_m19_updater_wiring.py` | 12 (`#1160`) | New | M19 save-preserving updater wiring auditor (`#872`) |
| `tools` | `tools/check_cli_app_duplication.py` | 12 (`#1160`) | New | CLI `RuntimeRunner`, `patches.json`, & Steam/Relay duplication auditor (`#931`, `#925`) |
| `tools` | `tools/check_probe_retirement.py` | 13 (`#1161`) | New | `src/probe.c` retirement & duplication auditor (`#1014`) |
| `tools` | `tools/check_shim_settings_and_bbnet.py` | 13 (`#1161`) | New | `bbport_settings` & `bbnet` build-graph divergence auditor (`#1000`, `#963`) |
| `tools` | `tools/check_recomp_build_and_cli.py` | 13 (`#1161`) | New | `crates/recomp` build, CLI reuse, & iOS `BB_NO_JIT` auditor (`#944`, `#946`, `#860`) |
| `tools` | `tools/check_pgo_and_gpu_tests.py` | 13 (`#1161`) | New | PGO unmatched-function guard & skipped GPU C++ test-target auditor (`#909`) |
| `tools` | `tools/check_gpu_sidequeue_and_wave64.py` | 14 (`#1162`) | New | GPU BufferCache SideQueue & Wave64 subgroup auditor (`#967`, `#895`) |
| `tools` | `tools/check_apple_vendor_recomp.py` | 14 (`#1162`) | New | Apple vendored `bbcpu` / `bloodborne-recomp` auditor (`#929`, `#928`) |
| `tools` | `tools/check_windows_packaging.py` | 14 (`#1162`) | New | Windows packaging runtime & target-triple auditor (`#639`, `#641`) |
| `tools` | `tools/check_android_downloader_drift.py` | 14 (`#1162`) | New | Android triple-stack downloader & dead `JobService` auditor (`#916`, `#852`) |
| `tools` | `tools/check_non_x86_hle_and_apple_abi.py` | 15 (`#1163`) | New | Non-`x86_64` HLE resolver, cross-arch `guest!` macro, & Apple `bbcpu`/runtime bridge auditor (`#880`, `#878`) |
| `tools` | `tools/check_recomp_ios_and_prepare_gates.py` | 15 (`#1163`) | New | Apple recomp iOS static archive (`.a`) & `prepare`/`uu-recomp` gate parity auditor (`#874`, `#873`) |
| `tools` | `tools/check_android_save_relay_wiring.py` | 15 (`#1163`) | New | Android Save Relay wiring auditor (`#917`) |
| `tools` | `tools/check_ci_workflows_and_text_drift.py` | 15 (`#1163`) | New | CI workflows & docs/text drift auditor (`#695`, `#671`, `#626`, `#628`) |
| `tools` | `tools/check_stage317e_and_win32_cbindgen.py` | 16 (`#1164`) | New | Stage 3.17e C retirement, `uncharted_run_main.c` M20 boundary, & `cbindgen.toml` `_WIN32` guard auditor (`#619`, `#877`, `#911`) |
| `tools` | `tools/check_apple_gamecontroller_and_prompts.py` | 16 (`#1164`) | New | Apple Stage 8.06 & 8.12 `GameController` mapping, touch auto-hide, & button-prompt family auditor (`#410`, `#441`) |
| `tools` | `tools/check_android_boot_and_controller_709.py` | 16 (`#1164`) | New | Android 7.09 full boot & 7.06 controller/driver readiness auditor (`#620`, `#853`, `#536`) |
| `tools` | `tools/check_gpu_flip_race_and_docstrings.py` | 16 (`#1164`) | New | GPU flip landing race & docstring hygiene auditor (`#592`, `#675`) |
| `tools` | `tools/check_benchmark_autotune_and_crash_help.py` | 17 (`#1165`) | New | Runtime `BB_BENCHMARK` AT3, auto-tune cards/VRAM gates, dump check, & crash-help `known_issues.json`/`where.json` auditor (`#173`, `#166`, `#165`) |
| `tools` | `tools/check_apple_metal_and_ios_firstboot.py` | 17 (`#1165`) | New | Apple Stage 8.04 Metal renderer, Stage 8.05 Mac/iOS release, Stage 9.03 Mac Save Relay, & Stage 8.13 iOS resumable first-boot auditor (`#408`, `#409`, `#252`, `#523`) |
| `tools` | `tools/check_m21_gpu_safe_area_and_resize.py` | 17 (`#1165`) | New | M21 GPU safe area, live resize, & `5120x2160` validation auditor (`#433`, `#436`, `#158`) |
| `tools` | `tools/check_legacy_saves_and_release_gates.py` | 17 (`#1165`) | New | Legacy saves & release gates auditor (`#1022`, `#913`, `#859`, `#828`) |
| `tools` | `tools/check_settings_json_and_m18_relay.py` | 18 (`#1166`) | New | Four-way `settings.json` atomic consolidation & M18 Save Relay `v1.0.0-rc.3` 3-app parity auditor (`#921`, `#249`, `#250`, `#1148`) |
| `tools` | `tools/check_apple_803_recomp_and_adr0006.py` | 18 (`#1166`) | New | Apple Stage 8.03 recompiler address parameterization, synthetic tests/GPL-2.0, & ADR-0006 doc drift auditor (`#396`, `#834`) |
| `tools` | `tools/check_gpu_readbacks_locks_and_vram.py` | 18 (`#1166`) | New | GPU readbacks, lock ordering, & VRAM budget auditor (`#191`, `#111`, `#112`, `#157`, `#140`) |
| `tools` | `tools/check_campaign_hooks_overlay_and_docs.py` | 18 (`#1166`) | New | Campaign hooks, overlay, & docs parity auditor (`#430`, `#70`, `#160`, `#154`, `#130`, `#833`) |
| `tools` | `tools/check_u2_train_physics_and_streaming.py` | 19 (Wave 2) | New | U2 jungle train ~23 FPS profiling gate, Steam Deck 30 Hz jump velocity guard, & `iSubMesh` streaming soak auditor (`#115`, `#117`, `#109`) |
| `tools` | `tools/check_campaign_gpu_rendering_and_videodec.py` | 19 (Wave 3) | New | U2/U3 DOF & RDNA 4 black-weapon tracking, U1 blue textures & U3 geometry, & U3 `videodec2` freeze / FSR allow-list auditor (`#144`, `#129`, `#128`, `#63`, `#64`, `#108`) |
| `tools` | `tools/check_tune_bench_dedup_and_controller_hygiene.py` | 19 (Wave 4) | New | Tune/bench deduplication & controller hygiene auditor (`#943`, `#624`, `#167`) |
| `tools` | `tools/check_shadps4_triage_mods_docs_and_acceptance.py` | 19 (Wave 5) | New | shadPS4 triage, mods/docs parity, & U1/U2/U3 acceptance matrix auditor (`#838`, `#832`, `#77`, `#78`) |
| `docs` | `docs/shadps4-core-delta.md` | 3 (`#1151`) | Updated | Core delta notes against upstream shadPS4 |
| `docs` | `docs/shadps4-triage.md` | 4 (`#1152`) | Updated | shadPS4 triage log |
| `docs` | `docs/apple/metal-peers.md` | 4 (`#1152`) | Updated | Apple Metal peer comparison |
| `docs` | `docs/apple/peer-findings-2026-11.md` | 4 (`#1152`) | Updated | Apple peer findings snapshot |
| `docs` | `docs/apple/metal-renderer-inventory.md` | 5 (`#1153`) | Updated | Metal renderer inventory |
| `docs` | `docs/continue-screen.md` | 4 (`#1152`) | Updated | Continue screen spec/notes |
| `docs` | `docs/PKG.md` | 4 (`#1152`) | Updated | PKG format notes |
| `docs` | `docs/keyboard-prompts.md` | 5 (`#1153`) | Updated | Keyboard prompt mapping docs |
| `PIPELINE.md` | `PIPELINE.md` | 6 (`#1154`) | Updated | Pipeline overview sync |
| `docs` | `docs/android-release-packaging-plan.md` | 10 (`#1158`) | New | Android release versioning, signing, and packaging plan (`#854`) |
| `docs` | `docs/ios-payload-staging-and-parity-plan.md` | 11 (`#1159`) | New | iOS Dropbox payload stager, `save-relay` download FFI, & cross-platform parity plan (`#858`, `#938`, `#942`) |
| `docs` | `docs/m19-updater-wiring-plan.md` | 12 (`#1160`) | New | M19 save-preserving updater wiring & consolidation plan (`#872`) |
| `docs` | `docs/probe-retirement-plan.md` | 13 (`#1161`) | New | Stage 3.17e `src/probe.c` retirement & Rust cutover plan (`#1014`) |
| `docs` | `docs/windows-packaging-runtime-plan.md` | 14 (`#1162`) | New | Windows CLANG64 runtime packaging & `gnullvm` target plan (`#639`, `#641`) |
| `docs` | `docs/apple-recomp-ios-static-plan.md` | 15 (`#1163`) | New | Apple recomp iOS static archive (`.a`) & `prepare`/`uu-recomp` gate parity blueprint (`#874`, `#873`) |
| `docs` | `docs/stage-317e-win32-cbindgen-plan.md` | 16 (`#1164`) | New | Stage 3.17e C retirement & Windows `uncharted_run_main.c` / `cbindgen.toml` `_WIN32` boundary blueprint (`#619`, `#877`, `#911`) |
| `docs` | `docs/android-709-full-boot-and-706-plan.md` | 16 (`#1164`) | New | Android 7.09 full boot & 7.06 controller/driver integration plan (`#620`, `#853`, `#536`) |
| `docs` | `docs/benchmark-autotune-crash-help-plan.md` | 17 (`#1165`) | New | Runtime benchmark AT3 (`BB_BENCHMARK`), auto-tune cards/VRAM gates, & crash-help contract plan (`#173`, `#166`, `#165`) |
| `docs` | `docs/m21-gpu-safe-area-and-live-resize-plan.md` | 17 (`#1165`) | New | M21 GPU safe area, live resize, & `5120x2160` plan (`#433`, `#436`, `#158`) |
| `docs` | `docs/settings-json-and-m18-save-relay-plan.md` | 18 (`#1166`) | New | Four-way `settings.json` atomic consolidation & M18 Save Relay 3-app topology plan (`#921`, `#249`, `#250`, `#1148`) |
| `docs` | `docs/gpu-readbacks-lock-order-and-vram-plan.md` | 18 (`#1166`) | New | GPU readbacks, lock ordering, & VRAM budget plan (`#191`, `#111`, `#112`, `#157`, `#140`) |
| `docs` | `docs/u2-jungle-train-physics-and-streaming-plan.md` | 19 (Wave 2) | New | U2 jungle train ~23 FPS profiling, Steam Deck 30 Hz jump velocity, & `iSubMesh` streaming soak plan (`#115`, `#117`, `#109`) |
| `docs` | `docs/tune-bench-dedup-and-controller-hygiene-plan.md` | 19 (Wave 4) | New | Tune/bench deduplication & controller hygiene plan (`#943`, `#624`, `#167`) |
| `docs` | `docs/wave-trains-status.md` | 8 (`#1156`), 9 (`#1157`), 10 (`#1158`), 11 (`#1159`), 12 (`#1160`), 13 (`#1161`), 14 (`#1162`), 15 (`#1163`), 16 (`#1164`), 17 (`#1165`), 18 (`#1166`), 19 | Modified | Companion codemap & roadmap sync ledger updated through Train 18 PR `#1166`, `#823`/`#828` `docs/code-map.md` delta, and Train 19 (11 files) |
| `tests` | `tests/test_wave38_stage_dropbox_game.py` | 8 (`#1156`) | New | Unit tests for `android/scripts/stage_dropbox_game.sh` prepared-dir gate |
| `tests` | `tests/test_wave38_export_apks.py` | 8 (`#1156`) | New | Unit tests for `android/scripts/export_apks.sh` CI guard & atomic export |
| `tests` | `tests/test_wave38_parity_guards.py` | 8 (`#1156`) | New | Parity guard unit tests for Train 8 |
| `tests` | `tests/test_wave39_android_cpp_runner.py` | 9 (`#1157`) | New | Unit tests for `android/scripts/run_host_cpp_tests.sh` syntax, dry-run, and error handling (`#855`) |
| `tests` | `tests/test_wave39_msys2_deps.py` | 9 (`#1157`) | New | Unit tests validating `packaging/windows/msys2-deps.txt` and `install_msys2_deps.sh` (`#930`, `#937`, `#938`, `#941`) |
| `tests` | `tests/test_wave39_cross_crate_parity.py` | 9 (`#1157`) | New | Cross-crate parity checks across Train 9 targets (`#943`) |
| `tests` | `tests/test_wave40_apk_game_data_guard.py` | 10 (`#1158`) | New | Cross-platform unit tests for `tools/check_apk_no_game_data.py` (`#854`) |
| `tests` | `tests/test_wave40_android_readme_and_layout.py` | 10 (`#1158`) | New | Verifies `android/README.md` docs and absence of legacy `android/apk/AndroidManifest.xml` (`#851`) |
| `tests` | `tests/test_wave40_core_runtime_parity.py` | 10 (`#1158`) | New | Unit tests for `tools/check_core_runtime_parity.py` (`#937`, `#941`) |
| `tests` | `tests/test_wave40_apk_release_naming.py` | 10 (`#1158`) | New | Unit tests for `android/scripts/check_apk_release_naming.sh` (`#854`) |
| `tests` | `tests/test_wave41_localization_coverage.py` | 11 (`#1159`) | New | Unit tests for localization checker (`#882`) |
| `tests` | `tests/test_wave41_std_os_usage.py` | 11 (`#1159`) | New | Unit tests for `std::os::*` auditor (`#827`) |
| `tests` | `tests/test_wave41_runtime_hygiene.py` | 11 (`#1159`) | New | Unit tests for runtime hygiene auditor (`#830`, `#953`) |
| `tests` | `tests/test_wave41_game_metadata_parity.py` | 11 (`#1159`) | New | Unit tests for game metadata parity checker (`#858`, `#938`, `#942`) |
| `tests` | `tests/test_wave42_display_resize_parity.py` | 12 (`#1160`) | New | Unit tests for display/resize/Android parity auditor (`#940`, `#915`) |
| `tests` | `tests/test_wave42_runtime_intra_ffi.py` | 12 (`#1160`) | New | Unit tests for runtime intra-crate FFI auditor (`#959`) |
| `tests` | `tests/test_wave42_m19_updater_wiring.py` | 12 (`#1160`) | New | Unit tests for M19 updater wiring auditor & plan (`#872`) |
| `tests` | `tests/test_wave42_cli_app_duplication.py` | 12 (`#1160`) | New | Unit tests for CLI/app duplication auditor (`#931`, `#925`) |
| `tests` | `tests/test_wave43_probe_retirement.py` | 13 (`#1161`) | New | Unit tests for `src/probe.c` retirement auditor & plan (`#1014`) |
| `tests` | `tests/test_wave43_shim_settings_and_bbnet.py` | 13 (`#1161`) | New | Unit tests for `bbport_settings` & `bbnet` auditor (`#1000`, `#963`) |
| `tests` | `tests/test_wave43_recomp_build_and_cli.py` | 13 (`#1161`) | New | Unit tests for `crates/recomp` & iOS `BB_NO_JIT` auditor (`#944`, `#946`, `#860`) |
| `tests` | `tests/test_wave43_pgo_and_gpu_tests.py` | 13 (`#1161`) | New | Unit tests for PGO & GPU C++ test-target auditor (`#909`) |
| `tests` | `tests/test_wave44_gpu_sidequeue_and_wave64.py` | 14 (`#1162`) | New | Unit tests for GPU SideQueue & Wave64 auditor (`#967`, `#895`) |
| `tests` | `tests/test_wave44_apple_vendor_recomp.py` | 14 (`#1162`) | New | Unit tests for Apple vendor recomp auditor (`#929`, `#928`) |
| `tests` | `tests/test_wave44_windows_packaging.py` | 14 (`#1162`) | New | Unit tests for Windows packaging auditor & plan (`#639`, `#641`) |
| `tests` | `tests/test_wave44_android_downloader_drift.py` | 14 (`#1162`) | New | Unit tests for Android downloader drift auditor (`#916`, `#852`) |
| `tests` | `tests/test_wave45_non_x86_hle_and_apple_abi.py` | 15 (`#1163`) | New | Unit tests for non-`x86_64` HLE & Apple ABI auditor (`#880`, `#878`) |
| `tests` | `tests/test_wave45_recomp_ios_and_prepare_gates.py` | 15 (`#1163`) | New | Unit tests for Apple recomp iOS static plan & `prepare`/`uu-recomp` gates auditor (`#874`, `#873`) |
| `tests` | `tests/test_wave45_android_save_relay_wiring.py` | 15 (`#1163`) | New | Unit tests for Android Save Relay wiring auditor (`#917`) |
| `tests` | `tests/test_wave45_ci_workflows_and_text_drift.py` | 15 (`#1163`) | New | Unit tests for CI workflows & text drift auditor (`#695`, `#671`, `#626`, `#628`) |
| `tests` | `tests/test_wave46_stage317e_and_win32_cbindgen.py` | 16 (`#1164`) | New | Unit tests for Stage 3.17e C retirement & Windows `cbindgen.toml` `_WIN32` auditor & plan (`#619`, `#877`, `#911`) |
| `tests` | `tests/test_wave46_apple_gamecontroller_and_prompts.py` | 16 (`#1164`) | New | Unit tests for Apple Stage 8.06 & 8.12 `GameController` & button-prompt family auditor (`#410`, `#441`) |
| `tests` | `tests/test_wave46_android_boot_and_controller_709.py` | 16 (`#1164`) | New | Unit tests for Android 7.09 full boot & 7.06 controller/driver auditor (`#620`, `#853`, `#536`) |
| `tests` | `tests/test_wave46_gpu_flip_race_and_docstrings.py` | 16 (`#1164`) | New | Unit tests for GPU flip landing race & docstring hygiene auditor (`#592`, `#675`) |
| `tests` | `tests/test_wave47_benchmark_autotune_and_crash_help.py` | 17 (`#1165`) | New | Unit tests for benchmark AT3, auto-tune cards/VRAM gates, & crash-help auditor & plan (`#173`, `#166`, `#165`) |
| `tests` | `tests/test_wave47_apple_metal_and_ios_firstboot.py` | 17 (`#1165`) | New | Unit tests for Apple Metal, Mac/iOS release, Save Relay, & iOS first-boot auditor (`#408`, `#409`, `#252`, `#523`) |
| `tests` | `tests/test_wave47_m21_gpu_safe_area_and_resize.py` | 17 (`#1165`) | New | Unit tests for M21 GPU safe area, live resize, & `5120x2160` auditor & plan (`#433`, `#436`, `#158`) |
| `tests` | `tests/test_wave47_legacy_saves_and_release_gates.py` | 17 (`#1165`) | New | Unit tests for legacy saves & release gates auditor (`#1022`, `#913`, `#859`, `#828`) |
| `tests` | `tests/test_wave48_settings_json_and_m18_relay.py` | 18 (`#1166`) | New | Unit tests for `settings.json` consolidation & M18 Save Relay auditor & plan (`#921`, `#249`, `#250`, `#1148`) |
| `tests` | `tests/test_wave48_apple_803_recomp_and_adr0006.py` | 18 (`#1166`) | New | Unit tests for Apple Stage 8.03 recompiler & ADR-0006 doc drift auditor (`#396`, `#834`) |
| `tests` | `tests/test_wave48_gpu_readbacks_locks_and_vram.py` | 18 (`#1166`) | New | Unit tests for GPU readbacks, lock ordering, & VRAM budget auditor & plan (`#191`, `#111`, `#112`, `#157`, `#140`) |
| `tests` | `tests/test_wave48_campaign_hooks_overlay_and_docs.py` | 18 (`#1166`) | New | Unit tests for campaign hooks, overlay, & docs parity auditor (`#430`, `#70`, `#160`, `#154`, `#130`, `#833`) |
| `tests` | `tests/test_wave49_u2_train_physics_and_streaming.py` | 19 (Wave 2) | New | Unit tests for U2 jungle train profiling gate, Steam Deck 30 Hz jump velocity, & `iSubMesh` streaming soak auditor & plan (`#115`, `#117`, `#109`) |
| `tests` | `tests/test_wave49_campaign_gpu_rendering_and_videodec.py` | 19 (Wave 3) | New | Unit tests for U2/U3 DOF, RDNA 4 weapons, U1 blue textures, U3 geometry, `videodec2` freeze, & FSR allow-list auditor (`#144`, `#129`, `#128`, `#63`, `#64`, `#108`) |
| `tests` | `tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py` | 19 (Wave 4) | New | Unit tests for tune/bench deduplication & controller hygiene auditor & plan (`#943`, `#624`, `#167`) |
| `tests` | `tests/test_wave49_shadps4_triage_mods_docs_and_acceptance.py` | 19 (Wave 5) | New | Unit tests for shadPS4 triage, mods/docs parity, & U1/U2/U3 acceptance matrix auditor (`#838`, `#832`, `#77`, `#78`) |

### Pending `docs/code-map.md` Delta (`#823`, `#828`)

Recorded without mutating `docs/code-map.md` directly during stacked trains:

1. **`crates/core/tests/hub_discover.rs`:** Register alongside `hub_bundle.rs` and `hub_service.rs` in the `crates/core/tests` rows (`#823`).
2. **`crates/core/src/launch.rs`:** Update one-line description to reflect `"Relay and Runner traits"` (`#823`).
3. **`crates/cli/src/main.rs`:** Document the `playtest` subcommand header doc in the `crates/cli` row (`#823`).
4. **`app/src/vm/about.rs`, `app/src/vm/fleet.rs`, and `app/src/vm/mod.rs`:** Sync codemap entries for launcher About/Fleet view-models and module exports (`#828`).

---

## 3. Roadmap & Issue Status Delta (`ROADMAP.md` Sync)

### In Review Across Stacked Trains 1–19

- **Train 1 (`#1149`):** `Closes #819` (in review); `Refs #1148, #249, #250, #251, #252, #917, #1022`.
- **Train 2 (`#1150`):** `Closes #824, #829` (in review); `Refs #820, #851`.
- **Train 3 (`#1151`):** `Closes #837, #932` (in review); `Refs #830`.
- **Train 4 (`#1152`):** `Refs #838, #834, #832, #833, #841, #843, #845`.
- **Train 5 (`#1153`):** `Refs #843, #828, #943, #834, #841, #832`.
- **Train 6 (`#1154`):** `Refs #921, #853, #850, #250`.
- **Train 7 (`#1155`):** `Refs #853, #921, #877, #942`.
- **Train 8 (`#1156`):** `Refs #847, #850, #841, #842, #843, #845, #854`.
- **Train 9 (`#1157`):** `Refs #855, #930, #933, #937, #938, #941, #943`.
- **Train 10 (`#1158`):** `Refs #847, #850, #851, #854, #855, #930, #933, #937, #941, #943`.
- **Train 11 (`#1159`):** `Refs #827, #830, #858, #882, #938, #942, #953` — adds M10 localization coverage checker (`tools/check_localization_coverage.py`), `std::os::*` portability rule auditor (`tools/check_std_os_usage.py`), runtime stale reference & split `ERRNO` TLS auditor (`tools/check_runtime_hygiene.py`), iOS payload staging / `save-relay` download FFI parity plan (`docs/ios-payload-staging-and-parity-plan.md`), cross-platform game metadata parity checker (`tools/check_game_metadata_parity.py`), and `tests/test_wave41_*.py`.
- **Train 12 (`#1160`):** `Refs #940, #915, #959, #872, #931, #925` — adds M21 display/`ResizeMonitor` & Android drift auditor (`tools/check_display_resize_parity.py`), runtime intra-crate `extern "C"` FFI & `AppContent` boundary auditor (`tools/check_runtime_intra_ffi.py`), M19 save-preserving updater wiring auditor & plan (`tools/check_m19_updater_wiring.py`, `docs/m19-updater-wiring-plan.md`), CLI/app duplication auditor (`tools/check_cli_app_duplication.py`), and `tests/test_wave42_*.py`.
- **Train 13 (`#1161`):** `Refs #1014, #1000, #963, #946, #944, #909, #860` — adds `src/probe.c` retirement & duplication auditor and Stage 3.17e cutover plan (`tools/check_probe_retirement.py`, `docs/probe-retirement-plan.md`), `bbport_settings` & `bbnet` build-graph divergence auditor (`tools/check_shim_settings_and_bbnet.py`), `crates/recomp` build/CLI reuse & iOS `BB_NO_JIT` auditor (`tools/check_recomp_build_and_cli.py`), PGO unmatched-function guard & skipped GPU C++ test-target auditor (`tools/check_pgo_and_gpu_tests.py`), and `tests/test_wave43_*.py`.
- **Train 14 (`#1162`):** `Refs #967, #895, #929, #928, #639, #641, #916, #852` — open PR stacked on `#1161` (10 files): GPU BufferCache SideQueue & Wave64 subgroup auditor (`tools/check_gpu_sidequeue_and_wave64.py`), Apple vendored `bbcpu` / `bloodborne-recomp` auditor (`tools/check_apple_vendor_recomp.py`), Windows packaging runtime & target-triple auditor and CLANG64/`gnullvm` plan (`tools/check_windows_packaging.py`, `docs/windows-packaging-runtime-plan.md`), Android triple-stack downloader & dead `JobService` auditor (`tools/check_android_downloader_drift.py`), and `tests/test_wave44_*.py`.
- **Train 15 (`#1163`):** `Refs #952, #626, #628, #695, #880, #878, #874, #873, #917, #671` — open PR stacked on `#1162` @ `7e235c32bc45474b8aefe98392a3812db1858083` (**12 files**): byte-verified cross-arch `crates/runtime/src/display.rs` fix (`#952`), companion workflow patch `docs/ci-workflows-unblock-patch.md` (`#626`, `#628`, `#695`), updated companion ledger (`docs/wave-trains-status.md`), non-`x86_64` HLE & Apple ABI auditor (`tools/check_non_x86_hle_and_apple_abi.py`, `tests/test_wave45_non_x86_hle_and_apple_abi.py`), Apple recomp iOS static archive plan & `prepare`/`uu-recomp` gates auditor (`docs/apple-recomp-ios-static-plan.md`, `tools/check_recomp_ios_and_prepare_gates.py`, `tests/test_wave45_recomp_ios_and_prepare_gates.py`), Android Save Relay wiring auditor (`tools/check_android_save_relay_wiring.py`, `tests/test_wave45_android_save_relay_wiring.py`), and CI workflows/text drift auditor (`tools/check_ci_workflows_and_text_drift.py`, `tests/test_wave45_ci_workflows_and_text_drift.py`).
- **Train 16 (`#1164`):** `Refs #619, #877, #911, #410, #441, #620, #853, #536, #592, #675, #823` — open PR stacked on `#1163` @ `f382527ad73d85075ee1968aabdd60dccdb54a03` (**11 files** across Waves 1–5): companion ledger (`docs/wave-trains-status.md`), Stage 3.17e C retirement & Windows `uncharted_run_main.c`/`cbindgen.toml` `_WIN32` boundary plan & auditor (`docs/stage-317e-win32-cbindgen-plan.md`, `tools/check_stage317e_and_win32_cbindgen.py`, `tests/test_wave46_stage317e_and_win32_cbindgen.py`), Apple Stage 8.06 & 8.12 `GameController` mapping, touch auto-hide & button-prompt family auditor (`tools/check_apple_gamecontroller_and_prompts.py`, `tests/test_wave46_apple_gamecontroller_and_prompts.py`), Android 7.09 full boot & 7.06 controller/driver plan & auditor (`docs/android-709-full-boot-and-706-plan.md`, `tools/check_android_boot_and_controller_709.py`, `tests/test_wave46_android_boot_and_controller_709.py`), and GPU flip landing race & docstring hygiene auditor (`tools/check_gpu_flip_race_and_docstrings.py`, `tests/test_wave46_gpu_flip_race_and_docstrings.py`).
- **Train 17 (`#1165`):** `Refs #173, #166, #165, #408, #409, #252, #523, #433, #436, #158, #1022, #913, #859, #828` — open PR stacked on `#1164` @ `3ef278eba77552e9cc27cc93d342ee531421edf6` (**11 files** across Waves 1–5): companion ledger (`docs/wave-trains-status.md`), runtime benchmark AT3 / auto-tune / crash-help plan & auditor (`docs/benchmark-autotune-crash-help-plan.md`, `tools/check_benchmark_autotune_and_crash_help.py`, `tests/test_wave47_benchmark_autotune_and_crash_help.py`), Apple Stage 8.04 Metal / 8.05 Mac+iOS release / 9.03 Mac Save Relay / 8.13 iOS resumable first-boot auditor (`tools/check_apple_metal_and_ios_firstboot.py`, `tests/test_wave47_apple_metal_and_ios_firstboot.py`), M21 GPU safe area, live resize, & `5120x2160` plan & auditor (`docs/m21-gpu-safe-area-and-live-resize-plan.md`, `tools/check_m21_gpu_safe_area_and_resize.py`, `tests/test_wave47_m21_gpu_safe_area_and_resize.py`), and legacy saves & release gates auditor (`tools/check_legacy_saves_and_release_gates.py`, `tests/test_wave47_legacy_saves_and_release_gates.py`).
- **Train 18 (`#1166`):** `Refs #921, #249, #250, #1148, #396, #834, #191, #111, #112, #157, #140, #430, #70, #160, #154, #130, #833` — open PR stacked on `#1165` @ `604cffaff93b54492eaac4e2ccf657a705551344` (**11 files** across Waves 1–5): companion ledger (`docs/wave-trains-status.md`), `settings.json` atomic consolidation & M18 Save Relay `v1.0.0-rc.3` 3-app parity plan & auditor (`docs/settings-json-and-m18-save-relay-plan.md`, `tools/check_settings_json_and_m18_relay.py`, `tests/test_wave48_settings_json_and_m18_relay.py`), Apple Stage 8.03 recompiler address parameterization, synthetic tests/GPL-2.0, & ADR-0006 doc drift auditor (`tools/check_apple_803_recomp_and_adr0006.py`, `tests/test_wave48_apple_803_recomp_and_adr0006.py`), GPU readbacks, lock ordering, & VRAM budget plan & auditor (`docs/gpu-readbacks-lock-order-and-vram-plan.md`, `tools/check_gpu_readbacks_locks_and_vram.py`, `tests/test_wave48_gpu_readbacks_locks_and_vram.py`), and campaign hooks, overlay, & docs parity auditor (`tools/check_campaign_hooks_overlay_and_docs.py`, `tests/test_wave48_campaign_hooks_overlay_and_docs.py`).
- **Train 19 (`swarm/wave49-roadmap-build-train`, current):** `Refs #115, #117, #109, #144, #129, #128, #63, #64, #108, #943, #624, #167, #838, #832, #77, #78` — stacked on `#1166` @ `e1370cd84f5fac413fb6d2e1d81a81cb8e893ee8` (**11 files** across Waves 1–5): companion ledger (`docs/wave-trains-status.md`), U2 jungle train ~23 FPS profiling, Steam Deck 30 Hz jump velocity & `iSubMesh` streaming soak plan & auditor (`docs/u2-jungle-train-physics-and-streaming-plan.md`, `tools/check_u2_train_physics_and_streaming.py`, `tests/test_wave49_u2_train_physics_and_streaming.py`), campaign GPU rendering & `videodec2` / FSR allow-list auditor (`tools/check_campaign_gpu_rendering_and_videodec.py`, `tests/test_wave49_campaign_gpu_rendering_and_videodec.py`), tune/bench deduplication & controller hygiene plan & auditor (`docs/tune-bench-dedup-and-controller-hygiene-plan.md`, `tools/check_tune_bench_dedup_and_controller_hygiene.py`, `tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py`), and shadPS4 triage, mods/docs parity & acceptance matrix auditor (`tools/check_shadps4_triage_mods_docs_and_acceptance.py`, `tests/test_wave49_shadps4_triage_mods_docs_and_acceptance.py`).

### Already Landed on `main` (prior to Train 8)

- `#821`, `#839`, `#840`, `#844`, `#848`
- `#877` Finding 2 (`crates/runtime/cbindgen.toml` `"target_os = windows" = "_WIN32"` and `crates/runtime/include/uncharted_runtime.h` `_WIN32` guards; leaves `_WIN32` test coverage in `crates/runtime/tests/header.rs` and `crates/runtime/c/uncharted_run_main.c` M20 boundary open)
- Trains 6–7 (`#1154`/`#1155`, already in stack): `#853` Finding 2 fail-closed 4096-byte page-size guards (`android/synthetic/fex_smoke.cpp`, `android/synthetic/fexcore_smoke_entry.cpp`, `android/apk/native/android_bridge.cpp`, `android/apk/src/entry.rs`)

---

## 4. `PEERS.md` Delta (Refs `#847`)

Pending updates recorded from issue `#847` (without mutating `PEERS.md` directly during stacked trains):

1. **Remove `(partial)` from shader scalar/conversion imports heading (`PEERS.md:67`):**
   - Current heading: `## Shader scalar and conversion imports (#427, partial)`.
   - All five upstream commits (`#5723`, `#5724`, `#5725` in `scalar_alu.cpp`/`translate.h`, `#5719` in `format.cpp`, and `#5714` in `emit_spirv_atomic.cpp` `FMinMaxFallback`) plus `tests/test_shader_scalar_64.cpp` (`shader-scalar-64-test`) are already imported on `main`.
   - `#427` (PR `#451`, `896ac130`) and `#450` (PR `#472`, `64d657d1`) are merged on `main` and closed (as recorded in `ROADMAP.md:81,143` and `docs/code-map.md:17,45`).
   - Update heading to reflect `#427` and `#450` as imported/closed (device gameplay verification may be noted separately if desired).
2. **Add missing vendored peer forks to `## Imported code` (`PEERS.md:52-59`):**
   - **`Wozzardman/shadp2p`** — vendored into `gpu/shadps4/core/libraries/{network,np}` and `gpu/shadps4/shadnet/` (already tracked in `ROADMAP.md:225-226`, `docs/code-map.md:248`, `README.md:93-94`, and `gpu/VENDOR.txt:5-8`).
   - **`IFreemz/shadPS4-Bloodborne-DLSS-FSR`** — vendored into `gpu/shadps4/core/libraries/videodec/{videodec2,videodec2_impl}.{h,cpp}` and `videodec_error.h` (already tracked in `ROADMAP.md:225-226`, `docs/code-map.md:248`, `README.md:93-94`, and `gpu/VENDOR.txt:5-8`).
   - Include pinned revisions/dates and license notes matching `ROADMAP.md:225-226` and `gpu/VENDOR.txt:5-8`.

---

## 5. `SPEC.md` Delta (Refs `#850`)

Pending spec deltas recorded from issue `#850` (without mutating `SPEC.md` directly during stacked trains):

1. **`SPEC.md:15` — Runtime path (`crates/runtime` vs stale `src/`):**
   - `SPEC.md:15` says the host runtime lives in `src/`.
   - Current tree: the Rust host runtime is `crates/runtime`, and all `src/*.c` files except `src/probe.c` have been deleted.
2. **`SPEC.md:49` — Art generator script name (`launcher/uncharted_art.py`):**
   - `SPEC.md:49` (M20) names `packaging/windows/make_uncharted_art.py` as ported in `#190`.
   - Current tree: `packaging/windows/` contains only `make_icon.py` and `make_uncharted_icon.py`. The script ported and deleted in `#190`/`#377` was `launcher/uncharted_art.py` (`docs/code-map.md:63`).
3. **`SPEC.md:88` & `PIPELINE.md:6` — Windows CMake→Cargo build order:**
   - `SPEC.md:88` claims `crates/runtime`'s build script builds `gpu/` everywhere.
   - Current tree: `crates/runtime/build.rs:133-138` returns early on Windows (`cfg(target_os = "windows")`); on Windows, `gpu/CMakeLists.txt:350-367` builds `gpu/` and invokes `cargo build -p uncharted_runtime`.
   - `PIPELINE.md:6` also contains stale pre-Rust-CLI/pre-runtime wording describing a legacy path with a skeleton CLI.
4. **`SPEC.md:61` — `bbnet` provenance & local edits:**
   - `SPEC.md:61` says `Online play (bbnet stays as upstream has it, untested)` where `SPEC.md:11` defines upstream as `Supermedo/uncharted_pc`.
   - Current tree: `bbnet` (`gpu/shadps4/core/libraries/{network,np}` and `gpu/shadps4/shadnet/`) was vendored from `Wozzardman/shadp2p` (`gpu/VENDOR.txt:7-8`, `gpu/CMakeLists.txt:246-247`, `ROADMAP.md:225`), carries local `bbport:` TUS stub edits in `gpu/shadps4/core/libraries/np/np_tus.cpp:990-1000` and `1143-1150` (`sceNpTusPollAsync` / `sceNpTusWaitAsync`), excludes `np_trophy`/`trophy_ui` in `gpu/CMakeLists.txt:264-265`, and uses custom glue in `gpu/bbnet/bbnet_glue.cpp`.
5. **`SPEC.md:63` & `crates/core/src/trophies.rs:2,18` — Shipped launcher trophies (`#12`):**
   - `SPEC.md:63` still lists `trophies to the launcher (#12)` under `Won'ts (1.0)` / `After 1.0`.
   - `#12` closed via PR `#563`: `trophies` is wired into `crates/cli` `prepare`, `launch::ChildRunner` (`--trophies`), and `app/` `Page::Trophies` (`docs/code-map.md:158`, `ROADMAP.md:20,264`).
   - `crates/core/src/trophies.rs:2,18` also contains stale Won't and deleted `src/runtime_trophy.c` (removed in 3.05) references.
6. **`SPEC.md:63` & `ROADMAP.md:20,264` — Selectable `5120x2160` (`#158`):**
   - Still listed as an unimplemented `After 1.0` Won't, whereas `app/src/vm/settings.rs:33` already includes `"5120x2160"` in `RESOLUTIONS` and `app/src/vm/settings/tests.rs:397-433` verifies selecting it and passing `BB_RESOLUTION=5120x2160`.
   - `#158` should track full display/runtime validation rather than UI selection being unimplemented.

---

## 6. Follow-Up Ledger

- **Already landed `#859` / `#913` commits:** `2c0eceb3` (`#859`) and `c64b48d3` (`#913`) are already on `main` and do not need re-application in Train 9 or Train 10.
- **GPU vendor markers audit:** `docs/gpu-vendor-markers-audit.md` (`#841`, `#842`, `#843`, `#845`) with automated checker `tools/check_bbport_markers.py` (Train 8 `#1156`).
- **Tech debt plan:** `docs/tech-debt-wave38-plan.md` (`#933`, `#937`, `#938`, `#940`, `#943`).
- **`.apk` zip-scanning & Android release signing follow-up (`#854` Finding 1):** Train 10 (`#1158`) adds `tools/check_apk_no_game_data.py` (with `tests/test_wave40_apk_game_data_guard.py`) as a standalone cross-platform companion `.apk` scanner alongside the still-restricted `tools/check_no_game_data.sh`. Extending `tools/check_no_game_data.sh:72` directly, parameterizing `versionName`/`versionCode` and output filenames (`uncharted-<game>-<version>.apk`), and using a single non-ephemeral shared keystore across U1/U2/U3 remain open follow-up items beyond Train 8's local-only `android/scripts/export_apks.sh` and Train 10's `docs/android-release-packaging-plan.md` / `android/scripts/check_apk_release_naming.sh`.
- **`hub_android` CLI/service wiring (`#854` Finding 2):** Wiring `crates/core/src/hub_android.rs` (`AndroidHubManifest`) into `hub::serve` and `crates/cli/src/commands/hub.rs` remains open follow-up work beyond Train 8's staging gate in `android/scripts/stage_dropbox_game.sh` and Train 9's streaming SHA-256 upgrade (`#933`).
- **M10 localization coverage audit (`#882`):** Train 11 (`#1159`) Wave 2 adds `tools/check_localization_coverage.py` (and `tests/test_wave41_localization_coverage.py`).
- **`std::os::*` portability rule audit (`#827`):** Train 11 (`#1159`) Wave 3 adds `tools/check_std_os_usage.py` (and `tests/test_wave41_std_os_usage.py`).
- **Runtime hygiene & split `ERRNO` TLS audit (`#830`, `#953`):** Train 11 (`#1159`) Wave 4 adds `tools/check_runtime_hygiene.py` (and `tests/test_wave41_runtime_hygiene.py`).
- **iOS payload staging & cross-platform metadata parity (`#858`, `#938`, `#942`):** Train 11 (`#1159`) Wave 5 adds `docs/ios-payload-staging-and-parity-plan.md` and `tools/check_game_metadata_parity.py` (with `tests/test_wave41_game_metadata_parity.py`).
- **M21 display/`ResizeMonitor` & Android drift audit (`#940`, `#915`):** Train 12 (`#1160`) Wave 2 adds `tools/check_display_resize_parity.py` (and `tests/test_wave42_display_resize_parity.py`).
- **Runtime intra-crate `extern "C"` FFI & `AppContent` boundary audit (`#959`):** Train 12 (`#1160`) Wave 3 adds `tools/check_runtime_intra_ffi.py` (and `tests/test_wave42_runtime_intra_ffi.py`).
- **M19 save-preserving updater wiring audit (`#872`):** Train 12 (`#1160`) Wave 4 adds `tools/check_m19_updater_wiring.py` and `docs/m19-updater-wiring-plan.md` (with `tests/test_wave42_m19_updater_wiring.py`).
- **CLI/app duplication audit (`#931`, `#925`):** Train 12 (`#1160`) Wave 5 adds `tools/check_cli_app_duplication.py` (and `tests/test_wave42_cli_app_duplication.py`).
- **`src/probe.c` retirement & duplication audit (`#1014`):** Train 13 (`#1161`) Wave 2 adds `tools/check_probe_retirement.py`, `docs/probe-retirement-plan.md`, and `tests/test_wave43_probe_retirement.py`.
- **`bbport_settings` & `bbnet` build-graph divergence audit (`#1000`, `#963`):** Train 13 (`#1161`) Wave 3 adds `tools/check_shim_settings_and_bbnet.py` and `tests/test_wave43_shim_settings_and_bbnet.py`.
- **`crates/recomp` build, CLI reuse, & iOS `BB_NO_JIT` audit (`#944`, `#946`, `#860`):** Train 13 (`#1161`) Wave 4 adds `tools/check_recomp_build_and_cli.py` and `tests/test_wave43_recomp_build_and_cli.py`.
- **PGO unmatched-function guard & skipped GPU C++ test-target audit (`#909`):** Train 13 (`#1161`) Wave 5 adds `tools/check_pgo_and_gpu_tests.py` and `tests/test_wave43_pgo_and_gpu_tests.py`.
- **GPU BufferCache SideQueue & Wave64 subgroup audit (`#967`, `#895`):** Train 14 (`#1162`) Wave 2 adds `tools/check_gpu_sidequeue_and_wave64.py` and `tests/test_wave44_gpu_sidequeue_and_wave64.py`.
- **Apple vendored `bbcpu` / `bloodborne-recomp` audit (`#929`, `#928`):** Train 14 (`#1162`) Wave 3 adds `tools/check_apple_vendor_recomp.py` and `tests/test_wave44_apple_vendor_recomp.py`.
- **Windows packaging runtime & target-triple audit (`#639`, `#641`):** Train 14 (`#1162`) Wave 4 adds `tools/check_windows_packaging.py`, `docs/windows-packaging-runtime-plan.md`, and `tests/test_wave44_windows_packaging.py`.
- **Android triple-stack downloader & dead `JobService` audit (`#916`, `#852`):** Train 14 (`#1162`) Wave 5 adds `tools/check_android_downloader_drift.py` and `tests/test_wave44_android_downloader_drift.py`.
- **CI unblock fixes (`#952`, `#626`, `#628`, `#695`):** Train 15 (`#1163`) ships byte-verified `crates/runtime/src/display.rs` (unconditional `uncharted_core::render_size` import) directly and documents the byte-verified `.github/workflows/check.yml` + `build.yml` unified diffs in `docs/ci-workflows-unblock-patch.md` (roadmap 2.11 build-script exclusions, `pacman -Sy`, `CARGO_BUILD_JOBS=2` on `gnullvm` mitigating `#626` OOM — distinct from the Python runtime-file gate — while `#628` tracks the separate `rayon` dylib `std` stub race).
- **Non-`x86_64` HLE resolvers, cross-arch `guest!` ABI & Apple runtime/`bbcpu` bridge (`#880`, `#878`):** Train 15 (`#1163`) Wave 2 adds `tools/check_non_x86_hle_and_apple_abi.py` and `tests/test_wave45_non_x86_hle_and_apple_abi.py`.
- **Apple recomp iOS static archive plan & `prepare`/`uu-recomp` gate parity (`#874`, `#873`):** Train 15 (`#1163`) Wave 3 adds `docs/apple-recomp-ios-static-plan.md`, `tools/check_recomp_ios_and_prepare_gates.py`, and `tests/test_wave45_recomp_ios_and_prepare_gates.py`.
- **Android Save Relay wiring audit (`#917`):** Train 15 (`#1163`) Wave 4 adds `tools/check_android_save_relay_wiring.py` and `tests/test_wave45_android_save_relay_wiring.py`. Note: PR `#1086` (merged `2026-12-17`) already resolved 2 of 4 `#917` items (`android/components.lock.json` updated to `v1.0.0-rc.3` with `build_from_source: true`, and `android/scripts/build_apks.sh` updated to build `libsave_relay.a` from source when no prebuilt Android asset is published).
- **CI workflows & text drift audit (`#695`, `#671`, `#626`, `#628`):** Train 15 (`#1163`) Wave 5 adds `tools/check_ci_workflows_and_text_drift.py` and `tests/test_wave45_ci_workflows_and_text_drift.py`.
- **Stage 3.17e C retirement & Windows `uncharted_run_main.c` / `cbindgen.toml` `_WIN32` boundary (`#619`, `#877`, `#911`):** Train 16 (`#1164`) Wave 2 adds `docs/stage-317e-win32-cbindgen-plan.md`, `tools/check_stage317e_and_win32_cbindgen.py`, and `tests/test_wave46_stage317e_and_win32_cbindgen.py`.
- **Apple Stage 8.06 & 8.12 `GameController` mapping, touch auto-hide & button-prompt families (`#410`, `#441`):** Train 16 (`#1164`) Wave 3 adds `tools/check_apple_gamecontroller_and_prompts.py` and `tests/test_wave46_apple_gamecontroller_and_prompts.py`.
- **Android 7.09 full boot & 7.06 controller/driver readiness (`#620`, `#853`, `#536`):** Train 16 (`#1164`) Wave 4 adds `docs/android-709-full-boot-and-706-plan.md`, `tools/check_android_boot_and_controller_709.py`, and `tests/test_wave46_android_boot_and_controller_709.py`.
- **GPU flip landing race & docstring hygiene (`#592`, `#675`):** Train 16 (`#1164`) Wave 5 adds `tools/check_gpu_flip_race_and_docstrings.py` and `tests/test_wave46_gpu_flip_race_and_docstrings.py`.
- **Runtime benchmark AT3 (`BB_BENCHMARK`), auto-tune & crash-help (`#173`, `#166`, `#165`):** Train 17 (`#1165`) Wave 2 adds `docs/benchmark-autotune-crash-help-plan.md`, `tools/check_benchmark_autotune_and_crash_help.py`, and `tests/test_wave47_benchmark_autotune_and_crash_help.py`.
- **Apple Stage 8.04 Metal renderer, Stage 8.05 Mac/iOS release, Stage 9.03 Mac Save Relay & Stage 8.13 iOS resumable first-boot (`#408`, `#409`, `#252`, `#523`):** Train 17 (`#1165`) Wave 3 adds `tools/check_apple_metal_and_ios_firstboot.py` and `tests/test_wave47_apple_metal_and_ios_firstboot.py`.
- **M21 GPU safe area, live resize & `5120x2160` validation (`#433`, `#436`, `#158`):** Train 17 (`#1165`) Wave 4 adds `docs/m21-gpu-safe-area-and-live-resize-plan.md`, `tools/check_m21_gpu_safe_area_and_resize.py`, and `tests/test_wave47_m21_gpu_safe_area_and_resize.py`.
- **Legacy saves & release gates (`#1022`, `#913`, `#859`, `#828`):** Train 17 (`#1165`) Wave 5 adds `tools/check_legacy_saves_and_release_gates.py` and `tests/test_wave47_legacy_saves_and_release_gates.py`.
- **Four-way `settings.json` atomic consolidation & M18 Save Relay `v1.0.0-rc.3` 3-app parity (`#921`, `#249`, `#250`, `#1148`):** Train 18 (`#1166`) Wave 2 adds `docs/settings-json-and-m18-save-relay-plan.md`, `tools/check_settings_json_and_m18_relay.py`, and `tests/test_wave48_settings_json_and_m18_relay.py`.
- **Apple Stage 8.03 recompiler address parameterization, synthetic tests/GPL-2.0, & ADR-0006 doc drift (`#396`, `#834`):** Train 18 (`#1166`) Wave 3 adds `tools/check_apple_803_recomp_and_adr0006.py` and `tests/test_wave48_apple_803_recomp_and_adr0006.py`.
- **GPU readbacks, lock ordering, & VRAM budget (`#191`, `#111`, `#112`, `#157`, `#140`):** Train 18 (`#1166`) Wave 4 adds `docs/gpu-readbacks-lock-order-and-vram-plan.md`, `tools/check_gpu_readbacks_locks_and_vram.py`, and `tests/test_wave48_gpu_readbacks_locks_and_vram.py`.
- **Campaign hooks, overlay, & docs parity (`#430`, `#70`, `#160`, `#154`, `#130`, `#833`):** Train 18 (`#1166`) Wave 5 adds `tools/check_campaign_hooks_overlay_and_docs.py` and `tests/test_wave48_campaign_hooks_overlay_and_docs.py`.
- **U2 jungle train ~23 FPS profiling, Steam Deck 30 Hz jump velocity & `iSubMesh` streaming soak (`#115`, `#117`, `#109`):** Train 19 Wave 2 adds `docs/u2-jungle-train-physics-and-streaming-plan.md`, `tools/check_u2_train_physics_and_streaming.py`, and `tests/test_wave49_u2_train_physics_and_streaming.py`.
- **Campaign GPU rendering & `videodec2` / FSR allow-list (`#144`, `#129`, `#128`, `#63`, `#64`, `#108`):** Train 19 Wave 3 adds `tools/check_campaign_gpu_rendering_and_videodec.py` and `tests/test_wave49_campaign_gpu_rendering_and_videodec.py`.
- **Tune/bench deduplication & controller hygiene (`#943`, `#624`, `#167`):** Train 19 Wave 4 adds `docs/tune-bench-dedup-and-controller-hygiene-plan.md`, `tools/check_tune_bench_dedup_and_controller_hygiene.py`, and `tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py`.
- **shadPS4 triage, mods/docs parity & acceptance matrix (`#838`, `#832`, `#77`, `#78`):** Train 19 Wave 5 adds `tools/check_shadps4_triage_mods_docs_and_acceptance.py` and `tests/test_wave49_shadps4_triage_mods_docs_and_acceptance.py`.
