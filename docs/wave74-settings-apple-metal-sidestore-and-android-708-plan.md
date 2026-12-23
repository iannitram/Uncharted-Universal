# Wave 74 Plan: Settings, Apple Metal/SideStore, Relay Isolation & Android 7.08

This document tracks the Wave 74 (Waves 4–5) static audit contract for
`iannitram/Uncharted-Universal` (`GPL-2.0-only`). Both auditors verify
live-repository invariants using Python stdlib only and exit non-zero on
errors (or warnings under `--strict`).

## Wave 4 Issues (`check_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py`)

| Issue | Scope | Audited Paths | Required / Forbidden Invariants | Follow-Up |
| --- | --- | --- | --- | --- |
| `#921` | Shared `settings.json` persistence & CLI parity | `app/src/settings_store.rs`, `crates/core/src/language.rs`, `crates/core/src/launch_settings.rs`, `app/src/settings_file.rs`, `crates/cli/src/commands.rs` | Atomic `rename` in `settings_store.rs` and `language.rs`; remaining three files non-empty. | Verify launcher/CLI round-trip on Windows and macOS. |
| `#396` | Stage 8.03 Apple AOT recompiler `crates/recomp` | `crates/recomp/src/lib.rs`, `crates/recomp/src/guard.rs`, `.github/workflows/apple-recomp.yml` | `lib.rs` cites `ADR 0006`, forbids `0x7020000000` and raw title IDs. `guard.rs` defines `check_output_dir` and `recomp-out`; prod slice forbids raw title IDs. | Wire signed macOS CI artifact checks when runners scale. |
| `#408` | Stage 8.04 Apple Metal renderer probe | `tests/apple_metal/probe.m`, `docs/apple/metal-renderer-inventory.md` | `probe.m` uses `MTLCreateSystemDefaultDevice` and `crc`; forbids `gpu/bbnet20`. Inventory doc non-empty. | Expand shader CRC coverage across Apple Silicon generations. |
| `#409` | Stage 8.05 macOS bundle & SideStore IPA | `packaging/macos/bundle.sh`, `tools/write_ci_manifest.py`, `apple/package_ipa.sh`, `apple/check_ios.sh`, `apple/ios/Info.plist.in` | `bundle.sh` forbids `1.x`. Manifest cites `uncharted-macos.zip`. IPA scripts/plist forbid `increased-memory-limit` and `extended-virtual-addressing`. | Validate unsigned IPA sideload on iOS/iPadOS test hardware. |
| `#410` | Stage 8.06 Apple GameController mappings | `crates/runtime/src/pad/apple.rs` | Contains `GCXboxGamepad`, `GCDualShockGamepad`, `GCDualSenseGamepad`, and `Switch Pro Controller`. | Add live Bluetooth controller hot-plug regression test. |
| `#441` | Stage 8.12 Mac/iOS button prompt families | `crates/runtime/src/pad/apple.rs` | Contains `PromptFamily` and `prompt_family`. | Confirm glyph atlas selection on iPadOS external pads. |
| `#523` | Stage 8.13 iOS/iPadOS first-boot downloads | `apple/ios/App/RelayHost.swift`, `apple/ios/components.lock.json`, `apple/ios/games.json` | All three files exist and are non-empty. | Pin checksum verification for deferred asset bundles. |

## Wave 5 Issues (`check_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py`)

| Issue | Scope | Audited Paths | Required / Forbidden Invariants | Follow-Up |
| --- | --- | --- | --- | --- |
| `#252` | Stage 9.03 macOS `save-relay` bundling | `packaging/macos/bundle.sh`, `packaging/macos/components.lock.json` | `bundle.sh` non-empty; `components.lock.json` pins `v1.0.0-rc.3`. | Confirm codesign preservation of bundled relay binary. |
| `#1148` | Three-app Save Relay `v1.0.0-rc.3` isolation | `packaging/save-relay/upstream.json`, `packaging/save-relay/uncharted-{1,2,3}.json` | `upstream.json` pins `v1.0.0-rc.3` and commit `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`. Game configs isolate `SAVEDATA01*/**`, `SAVEDATA02*/**`, `SAVEDATA03*/**`. | Audit cross-title sync rejection in integration harness. |
| `#853` | Android Stage 7.06 display & entry modules | `android/apk/src/entry.rs`, `android/apk/src/display.rs`, `android/apk/native/android_bridge.cpp` | All three files exist and are non-empty. | Verify surface lifecycle teardown across screen rotations. |
| `#536` | Stage 7.08 Mali/Tensor & Turnip Vulkan 1.3 | `android/apk/src/driver.rs`, `android/apk/src/entry.rs` | `driver.rs` includes `0x13B5`, `0x5143`, `dynamic_rendering`, `synchronization2`, `timeline_semaphore`, `buffer_device_address`, `VK_KHR_swapchain`. `entry.rs` includes `0x13B5`. | Record physical Mali/Adreno Vulkan 1.3 capability matrix. |
| `#626` | Windows `gnullvm` CI job cap | `.github/workflows/check.yml` | Contains `x86_64-pc-windows-gnullvm` and `CARGO_BUILD_JOBS=`. | Re-benchmark CI wall time if runner memory increases. |
| `#628` | Windows `package.sh` face & relay bundling | `packaging/windows/package.sh` | Contains `rust_faces.sh` and `bundle_relay.py`. | Smoke-test packaged zip on clean Windows VM. |
| `#850` | `SPEC.md`, `PIPELINE.md`, `trophies.rs` guards | `SPEC.md`, `PIPELINE.md`, `crates/core/src/trophies.rs` | `SPEC.md` cites `crates/runtime` and forbids raw title IDs. `PIPELINE.md` cites `Rust`. `trophies.rs` non-empty. | Keep doc drift checks wired in PR CI. |

## Verification Commands

```sh
python3 tools/check_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py --root . --json --strict
python3 tools/check_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py --root . --json --strict
python3 -m unittest -v tests/test_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py
python3 -m unittest -v tests/test_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py
```

## Notes

- Title-ID checks build their pattern dynamically so neither auditor nor test
  suites embed raw five-digit title ID literals.
- `guard.rs` is split at the first `#[cfg(test)]` marker so unit-test fixtures
  do not trigger production-code title-ID failures.
- Both auditors emit identical JSON schemas: `wave`, `issues`,
  `total_findings`, `error_count`, `warning_count`, `ok`, `clean`, `by_issue`,
  and `findings`.
- Exit code is `1` when `error_count > 0`, or when `--strict` is set and
  `clean` is `False`; otherwise `0`.
