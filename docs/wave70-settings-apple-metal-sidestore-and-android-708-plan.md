# Wave 70 Plan: Settings Store, Apple Metal/SideStore, and Android 7.08 Audit

This document tracks **Wave Train 40 (`Wave 70`, Waves 4–5)** in `iannitram/Uncharted-Universal`.
Both companion auditors are read-only, deterministic checks that run cleanly with
`error_count == 0` against the live repository while surfacing post-stack backlog items
as `warning` findings.

## Scope

- **Wave 4** (`tools/check_wave70_settings_json_apple_recomp_metal_ipas_and_prompts.py`):
  `ISSUES = (921, 396, 408, 409, 410, 441, 523)`
- **Wave 5** (`tools/check_wave70_firstboot_3app_relay_4k_page_mali_win32_and_spec.py`):
  `ISSUES = (252, 1148, 853, 536, 626, 628, 850)`

## Wave 4 Matrix (`#921`, `#396`, `#408`, `#409`, `#410`, `#441`, `#523`)

| Issue | Area | Error Invariants (Live-Verified) | Warning Backlog Items |
| --- | --- | --- | --- |
| `#921` | Atomic `settings.json` & prompt parsing | `settings_store.rs`, `language.rs`, `launch_settings.rs`, `settings_file.rs`, `commands.rs` exist; `settings_store.rs` and `language.rs` use `rename` | `settings_file.rs` still writes via `fs::write` without `rename`; `commands.rs` parses `button_prompts` without `Choice::from_id` |
| `#396` | Stage 8.03 Apple AOT recompiler | `crates/recomp/src/lib.rs` (`ADR 0006`) and `guard.rs` (`check_output_dir`, `recomp-out`) exist; no `0x7020000000` or forbidden title IDs | `.github/workflows/apple-recomp.yml` missing |
| `#408` | Stage 8.04 Apple Metal renderer | `tests/apple_metal/probe.m` exists with `MTLCreateSystemDefaultDevice` and `crc`; no `gpu/bbnet20` reference | `docs/apple/metal-renderer-inventory.md` missing |
| `#409` | Stage 8.05 macOS bundle & SideStore IPAs | `bundle.sh`, `write_ci_manifest.py` (`uncharted-macos.zip`), `package_ipa.sh`, `check_ios.sh` exist; no `increased-memory-limit` or `extended-virtual-addressing` entitlements | `packaging/macos/bundle.sh` still references obsolete `1.x` |
| `#410` | Stage 8.06 Apple `GameController` mapping | `crates/runtime/src/pad/apple.rs` maps `GCXboxGamepad`, `GCDualShockGamepad`, `GCDualSenseGamepad`, and `Switch Pro Controller` | `apple/ios/App/TitleViewController.swift` missing or lacks `touchControlsHidden` |
| `#441` | Stage 8.12 detected button prompts | `crates/runtime/src/pad/apple.rs` defines `PromptFamily` and `prompt_family` | `crates/runtime/src/pad/apple.rs` lacks `manual_override` mid-game hook |
| `#523` | Stage 8.13 iOS/iPadOS first-boot download | `apple/ios/App/RelayHost.swift`, `apple/ios/components.lock.json`, and `apple/ios/games.json` exist | `TitleViewController.swift` lacks `"Would you like to download the rest of the game files?"` |

## Wave 5 Matrix (`#252`, `#1148`, `#853`, `#536`, `#626`, `#628`, `#850`)

| Issue | Area | Error Invariants (Live-Verified) | Warning Backlog Items |
| --- | --- | --- | --- |
| `#252` | Stage 9.03 `save-relay` in macOS app | `packaging/macos/bundle.sh` and `packaging/macos/components.lock.json` exist; lock pins `v1.0.0-rc.3` | `bundle.sh` does not yet split output into 3 per-game bundles (`uncharted-1.app`) |
| `#1148` | Pin `save-relay` `v1.0.0-rc.3` across 3 apps | `upstream.json` pins `v1.0.0-rc.3` and `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`; `uncharted-{1,2,3}.json` isolate `SAVEDATA0{1,2,3}*/**` | `android/LICENSES.md` still references `v1.0.0-rc.2` / `961513cb`, or legacy `android/save_relay_bridge.cpp` remains |
| `#853` | Android Stage 7.06 `DisplayAdaptation` & 4 KB guard | `android/apk/src/entry.rs`, `display.rs`, and `native/android_bridge.cpp` exist | `android_bridge.cpp` lacks `sysconf(_SC_PAGESIZE)` or `DisplayAdaptation`; `entry.rs` lacks `4096` |
| `#536` | Android Stage 7.08 Tensor/Mali & Snapdragon Vulkan 1.3 | `android/apk/src/driver.rs` covers `0x13B5`, `0x5143`, `dynamic_rendering`, `synchronization2`, `timeline_semaphore`, `buffer_device_address`, `VK_KHR_swapchain` | `android/apk/src/entry.rs` lacks `0x13B5` |
| `#626` | `x86_64-pc-windows-gnullvm` test OOM cap | `.github/workflows/check.yml` includes `x86_64-pc-windows-gnullvm` and `CARGO_BUILD_JOBS=` | `.github/workflows/check.yml` lacks `0xc0000409` OOM note |
| `#628` | Windows `package.sh` `rayon` isolation | `packaging/windows/package.sh` invokes `rust_faces.sh` and `bundle_relay.py` | `package.sh` lacks `CARGO_TARGET_DIR` or `rustc --print sysroot` |
| `#850` | Docs drift (`SPEC.md`, `PIPELINE.md`, `trophies.rs`) | `SPEC.md` (`crates/runtime`, no raw title ID), `PIPELINE.md` (`Rust`), and `trophies.rs` exist | `SPEC.md` still names `make_uncharted_art.py` or omits `shadp2p`; `trophies.rs` still says `Won't` |

## Auditor Contract & CLI

Both auditors support the same CLI flags and JSON report format:

- `--root <path>`: repository root to inspect (defaults to current working directory).
- `--json`: emit machine-readable JSON report to stdout.
- `--strict`: exit `1` when `not report["clean"]` (any error or warning), `0` when clean.
- Non-strict mode exits `0` even when warnings are present.

Required JSON top-level keys:

- `wave`: integer `70`
- `issues`: sorted/ordered tuple of covered issue numbers
- `total_findings`: total count of error and warning findings
- `error_count`: count of findings with `severity == "error"`
- `warning_count`: count of findings with `severity == "warning"`
- `clean`: boolean (`total_findings == 0`)
- `by_issue`: mapping from string issue ID to list of finding dicts
- `findings`: flat list of finding dicts (`issue`, `severity`, `code`, `path`, `message`)

## Verification Commands

```bash
python3 tools/check_wave70_settings_json_apple_recomp_metal_ipas_and_prompts.py --root . --json
python3 tools/check_wave70_firstboot_3app_relay_4k_page_mali_win32_and_spec.py --root . --json
python3 -m unittest discover -s tests -p "test_wave70_*.py" -v
```

## Repo Hygiene (`#23`)

- Every Python file opens with `# SPDX-License-Identifier: GPL-2.0-only` followed by
  the 3-line `# Teaching guide — What it does / How it fits / What to read next` header.
- Unit tests load auditors in-process with `sys.modules[spec.name] = module` set before
  `spec.loader.exec_module(module)` and invoke `main([...])` via `io.StringIO` redirection.
- No prohibited literals, no raw 5-digit title IDs, and no machine-specific paths appear
  anywhere in these files.

## Rollout Order

1. Merge Wave 4 auditor and tests once live repo passes with `error_count == 0`.
2. Merge Wave 5 auditor and tests once live repo passes with `error_count == 0`.
3. Burn down `warning` items in follow-up PRs by updating:
   - `app/src/settings_file.rs` and `crates/cli/src/commands.rs` (`#921`)
   - `.github/workflows/apple-recomp.yml` (`#396`)
   - `packaging/macos/bundle.sh` (`#409`, `#252`)
   - `apple/ios/App/TitleViewController.swift` (`#410`, `#523`)
   - `crates/runtime/src/pad/apple.rs` (`#441`)
   - `android/LICENSES.md` (`#1148`)
   - `android/apk/native/android_bridge.cpp` and `android/apk/src/entry.rs` (`#853`)
   - `.github/workflows/check.yml` (`#626`)
   - `packaging/windows/package.sh` (`#628`)
   - `SPEC.md` and `crates/core/src/trophies.rs` (`#850`)
4. Flip CI gates to `--strict` per wave once each wave reaches `clean == true`.

## Exit Criteria

- `48` total unit tests pass (`24` per test module).
- Both auditors emit `wave == 70`, `error_count == 0` on live `main`.
- Zero `#23` header or token hygiene violations across all 5 files.
