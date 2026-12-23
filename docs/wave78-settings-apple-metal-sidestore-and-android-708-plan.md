# Wave 78 Plan: Settings JSON, Apple Recomp/Metal/IPAs/Prompts, First-Boot, 3-App Relay, Android 708, Win32, and Spec

- **Wave Train:** 48 (Wave 78, Waves 4 & 5)
- **License:** `GPL-2.0-only`
- **Repository Baseline:** `iannitram/Uncharted-Universal` (`main` @ `3b0650ff4c6e16a6e779e5984f009821e00e4a90`)
- **Scope:** 14 issues, 2 read-only stdlib auditors, 2 unit test suites (48 tests total, 0 skips)

## Overview

Wave 78 consolidates static contract checks for Waves 4 and 5 into two deterministic, pure-stdlib Python auditors. Every check is read-only, runs offline against a repository root (`--root` / `--repo-root`), and emits zero warnings on a clean tree so strict CI gates (`--strict --json`) exit `0`.

## Wave 4 Auditor

- **Tool:** `tools/check_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py`
- **Tests:** `tests/test_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py` (24 tests)
- **Issues:** `#921`, `#396`, `#408`, `#409`, `#410`, `#441`, `#523`

| Issue | Files Checked | Key Invariants |
| --- | --- | --- |
| `#921` | `app/src/settings_store.rs`, `crates/core/src/language.rs`, `crates/core/src/launch_settings.rs`, `app/src/settings_file.rs`, `crates/cli/src/commands.rs` | All non-empty; `settings_store.rs` and `language.rs` require `"rename"` for atomic writes. |
| `#396` | `crates/recomp/src/lib.rs`, `crates/recomp/src/guard.rs`, `.github/workflows/apple-recomp.yml` | All non-empty; `lib.rs` requires `"ADR 0006"`, forbids `"0x7020000000"` and raw title IDs. `guard.rs` requires `"check_output_dir"` and `"recomp-out"`, forbids `"0x7020000000"`, and forbids raw title IDs in the production slice before `#[cfg(test)]`. |
| `#408` | `tests/apple_metal/probe.m`, `docs/apple/metal-renderer-inventory.md` | Non-empty; `probe.m` requires `"MTLCreateSystemDefaultDevice"` and `"crc"`, forbids `"gpu/bbnet20"`. |
| `#409` | `packaging/macos/bundle.sh`, `tools/write_ci_manifest.py`, `apple/package_ipa.sh`, `apple/check_ios.sh`, optional `apple/ios/Info.plist.in` | `bundle.sh` forbids `"1.x"`; `write_ci_manifest.py` requires `"uncharted-macos.zip"`; `package_ipa.sh` and `Info.plist.in` (when present) forbid `"increased-memory-limit"` and `"extended-virtual-addressing"`. |
| `#410` | `crates/runtime/src/pad/apple.rs` | Requires `"GCXboxGamepad"`, `"GCDualShockGamepad"`, `"GCDualSenseGamepad"`, and `"Switch Pro Controller"`. |
| `#441` | `crates/runtime/src/pad/apple.rs` | Requires `"PromptFamily"` and `"prompt_family"`. |
| `#523` | `apple/ios/App/RelayHost.swift`, `apple/ios/components.lock.json`, `apple/ios/games.json` | All non-empty; both JSON files must parse cleanly via `json.loads`. |

## Wave 5 Auditor

- **Tool:** `tools/check_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py`
- **Tests:** `tests/test_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py` (24 tests)
- **Issues:** `#252`, `#1148`, `#853`, `#536`, `#626`, `#628`, `#850`

| Issue | Files Checked | Key Invariants |
| --- | --- | --- |
| `#252` | `packaging/macos/bundle.sh`, `packaging/macos/components.lock.json` | Non-empty; `components.lock.json` must be a valid JSON object containing `"v1.0.0-rc.3"`. |
| `#1148` | `packaging/save-relay/upstream.json`, `packaging/save-relay/uncharted-{1,2,3}.json` | All valid JSON objects; `upstream.json` requires `"v1.0.0-rc.3"` and pinned commit `"a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"`. Each `uncharted-{idx}.json` requires its own `SAVEDATA0{idx}*/**` glob and forbids sibling `SAVEDATA0{other}` references. |
| `#853` | `android/apk/src/entry.rs`, `android/apk/src/display.rs`, `android/apk/native/android_bridge.cpp` | All exist and are non-empty. |
| `#536` | `android/apk/src/driver.rs`, `android/apk/src/entry.rs` | `driver.rs` requires `"0x13B5"`, `"0x5143"`, `"dynamic_rendering"`, `"synchronization2"`, `"timeline_semaphore"`, `"buffer_device_address"`, and `"VK_KHR_swapchain"`; `entry.rs` requires `"0x13B5"`. |
| `#626` | `.github/workflows/check.yml` | Requires `"x86_64-pc-windows-gnullvm"` and `"CARGO_BUILD_JOBS="`. |
| `#628` | `packaging/windows/package.sh` | Requires `"rust_faces.sh"` and `"bundle_relay.py"`. |
| `#850` | `SPEC.md`, `PIPELINE.md`, `crates/core/src/trophies.rs` | `SPEC.md` requires `"crates/runtime"` and forbids raw title IDs; `PIPELINE.md` requires `"Rust"`; `trophies.rs` exists and is non-empty. |

## CLI & Output Contract

Both auditors export `WAVE = 78`, `ISSUES`, `audit_repo(root: Path)`, `run_audit`, and `main(argv)`.

```text
python3 <dev root>/tools/check_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py --root <dev root> --strict --json
python3 <dev root>/tools/check_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py --root <dev root> --strict --json
python3 -m unittest tests/test_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py tests/test_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py
```

Exit code is `1` when `error_count > 0` or when `--strict` is set and `clean` is `False`; otherwise `0`.

## Hygiene Constraints

- Line 1 of every Python file is `# SPDX-License-Identifier: GPL-2.0-only`, followed by the three-line teaching guide header.
- Pure Python 3 standard library only; no external process spawning helpers.
- No local workstation paths, vendor-private references, or raw title IDs in documentation, auditors, or test fixtures.
- Test modules register `sys.modules[spec.name] = module` before `exec_module` for Python 3.14 compatibility.
