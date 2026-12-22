# Wave 66 Engineering & Verification Plan

Refs `#921, #396, #408, #409, #410, #441, #523, #252, #1148, #853, #536, #626, #628, #850`

This plan defines the architecture, invariants, file targets, and automated verification gates for Wave Train 36 (`Wave 66`), spanning:
- **Wave 4 (`7` issues):** `#921, #396, #408, #409, #410, #441, #523` (`tools/check_wave66_settings_json_apple_recomp_metal_sidestore_and_prompts.py`)
- **Wave 5 (`7` issues):** `#252, #1148, #853, #536, #626, #628, #850` (`tools/check_wave66_mac_android_3app_relay_706_708_win32_oom_and_spec.py`)

Every Python checker and test file carries `# SPDX-License-Identifier: GPL-2.0-only` on line 1. No bundled game assets, no literal 5-digit title IDs, and no GPL v3 `bbnet20` code imports are permitted anywhere in this wave.

---

## Wave 4 — Settings JSON, Apple Recompiler/Metal/SideStore, GameController Prompts & iOS First-Boot

### `#921` — Centralize atomic `settings.json` persistence & `button_prompts` parsing
- **Root cause:** Four separate `settings.json` read/write implementations exist across:
  - `crates/core/src/language.rs:118-161`
  - `crates/core/src/launch_settings.rs:130-153`
  - `app/src/settings_store.rs:18-81`
  - `app/src/settings_file.rs:19-61`
- **Defect 1:** `app/src/settings_file.rs:59` performs a non-atomic `fs::write`, risking truncated JSON on crash or power loss.
- **Defect 2:** `crates/cli/src/commands.rs` re-parses `button_prompts` manually instead of calling `prompts::Choice::from_id`.
- **Target fix:** Centralize atomic temp-file + `rename` JSON load/save helpers inside `crates/core`, route all four callers through those helpers, and replace manual `button_prompts` parsing in `crates/cli/src/commands.rs` with `prompts::Choice::from_id`.
- **Invariant:** No caller writes `settings.json` directly with `fs::write`.

### `#396` — Stage 8.03 AOT Recompiler (`crates/recomp` / `recomp/`)
- **Scope:** Ahead-of-time (AOT) recompiler with **no JIT**, keeping an interpreter fallback path for unlifted instructions and dynamic dispatch.
- **Licensing (`M18`):** Strict GPL-2.0 allowlist only; **never** import or vendor `bbnet20` GPL v3 code.
- **Address ranges:** All guest address ranges must be configurable; do **not** hardcode `0x7020000000`.
- **Output isolation (`M9`):** Generated outputs live outside the repository clone at `<dev root>/Games/Uncharted-Universal/recomp-out/`.
- **CI gate:** Synthetic CI unit tests verify lifting/fallback without shipping or requiring any game bytes.

### `#408` — Stage 8.04 Apple Metal Renderer (`apple/`)
- **Scope:** Metal renderer under `apple/` exposed behind a narrow C ABI (`M20`) for clean Rust/Swift integration.
- **Licensing:** GPL-2.0-or-later allowlist + `NOTICE` attribution; **never** import `gpu/bbnet20` GPL v3 sources.
- **Verification:** Synthetic Metal probe rendering a triangle and performing texture checksum readback in headless/CI-capable checks; U1/U2/U3 title-menu visual validation remains tagged `needs-owner-device`.
- **Game data:** Strictly zero bundled game bytes (`M9`, `M16`, `M18`, `M20`).

### `#409` — Stage 8.05 macOS Bundle & 3 Thin Unsigned iOS `.ipa`s (SideStore)
- **macOS packaging targets:**
  - `packaging/macos/bundle.sh`
  - `packaging/macos/Info.plist`
  - `packaging/rust_faces.sh`
  - `.github/workflows/build.yml`
  - `tools/write_ci_manifest.py`
- **Release contract:** Publish `uncharted-macos.zip` alongside Linux and Windows artifacts, drop obsolete `1.x` comments, and document ad-hoc vs real Developer ID signing.
- **iOS packaging contract:** Produce 3 per-game thin unsigned iOS `.ipa` archives (`iphoneos`, `arm64`) staged in `Dropbox/_transfers/Uncharted-Universal/ios/` for SideStore installation with a free Apple ID.
- **Entitlement constraint:** Do **not** request `increased-memory-limit` or `extended-virtual-addressing` entitlements incompatible with free Apple ID signing.

### `#410` — Stage 8.06 Apple `GameController` Mapping & Touch Hiding
- **Scope:** Unified Mac & iOS controller mapping using Apple `GameController` covering:
  - Xbox
  - PlayStation (`GCDualShockGamepad` / `GCDualSenseGamepad`)
  - Switch Pro
  - Joy-Con pair / single
  - MFi
  - Generic extended gamepad
- **UX invariants:**
  - Automatically hide touch controls when a physical controller connects.
  - Support hot-plug connect/disconnect without restarting.
  - All iOS own screens must be navigable by controller alone (`M16`).
- **CI gate:** Device-free unit test exercises mapping, hot-plug state transitions, and touch-overlay visibility.

### `#441` — Stage 8.12 Detected Button Prompts on Mac & iOS
- **Detection:** Map `GCXboxGamepad`, `GCDualShockGamepad`, `GCDualSenseGamepad`, Switch Pro / Joy-Con, and fall back MFi/generic controllers to Xbox glyphs; Mac supports keyboard key glyphs.
- **Behavior:** Support mid-game switching and manual user override.
- **Provenance (`M9`, `M16`):** Prompt atlases are generated at setup time from the user's dump (never shipped in repo/bundles) and rendered by the Metal renderer.

### `#523` — Stage 8.13 iOS/iPadOS Per-Game First-Boot Resumable Download
- **Bridge:** Uses `save-relay#305` via `bindings/ios/SaveRelay.swift` with shared Dropbox OAuth/PKCE and Keychain (`#251`).
- **Exact prompt:** `"Would you like to download the rest of the game files?"`
- **Resumability:** Maintain checkpoint metadata, verify expected byte size and SHA-256, resume `.part` files with HTTP `Range`, and atomically move verified files into place.
- **Compliance:** Zero bundled game assets (`M9`, `M15`, `M16`, `M18`).

---

## Wave 5 — 3-App `save-relay` Pin, Android 7.06/7.08, Win32 OOM/Flaky Build & Doc Drift

### `#252` — Stage 9.03 `save-relay` in Released macOS App (2026-12-19 Amendment)
- **Targets:** `packaging/macos/bundle.sh`, `packaging/rust_faces.sh`, `Contents/Resources/licenses/`.
- **Amendment (`#1148`):** Build 3 separate per-game `.app` bundles (`uncharted-1.json`, `uncharted-2.json`, `uncharted-3.json`) pinned to `v1.0.0-rc.3` (`a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`).
- **Scope update:** The earlier iOS `#251` round-trip requirement is removed (`not_planned`).

### `#1148` — Pin `save-relay` `v1.0.0-rc.3` Across 3 Isolated Uncharted Apps
- **Pin:** `save-relay` `v1.0.0-rc.3`, release commit `1bb84b888f43c531afe3181b0888098979df71cb`, `upstream_commit` `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`.
- **Isolation (`#1022`):** Strictly one manifest per bundle with isolated save folders:
  - U1: `SAVEDATA01*/**`
  - U2: `SAVEDATA02*/**`
  - U3: `SAVEDATA03*/**`
- **Cleanup & security:**
  - Update `android/LICENSES.md` from `v1.0.0-rc.2` (`961513cb`) to `v1.0.0-rc.3`.
  - Remove or quarantine uncompiled `android/save_relay_bridge.cpp`.
  - Audit `SharedTokenProvider` and `org.uncharted.universal.permission.READ_SHARED_TOKEN`.
  - Maintain zero required `universal-libs` dependency.
  - Stage `#852` gamefiles migration hooks.

### `#853` — Android `android::apk::native` Stage 7.06 Display Adaptation & 16 KB Page-Size Guard
- **DisplayAdaptation gap:** `android_bridge.cpp:702` discards `DisplayAdaptation` (`safe_area`, `fov`, `movie_fit_rect`, `target_render_size`, `needs_restart`, `touch_overlay`), hardcodes `1280x720`, and lacks `WindowMetrics` insets and `InputDeviceListener` hot-plug wiring.
- **Page-size guard (`SPEC.md:58`):** Fail closed unless `sysconf(_SC_PAGESIZE) == 4096` in both `android_bridge.cpp` and `android/apk/src/entry.rs` (16 KB kernels are explicitly unsupported).

### `#536` — Stage 7.08 Android Google Tensor / Mali Vulkan 1.3 Support
- **Vendors:** Support Google Tensor (`ARM` vendor `0x13B5`, e.g., Pixel Fold 1 Tensor G2 / Mali-G710) alongside Snapdragon (`Qualcomm` `0x5143`, Turnip via `libadrenotools` with no silent stock fallback).
- **Required Vulkan 1.3 features/extensions:** `dynamicRendering`, `synchronization2`, `timelineSemaphore`, `bufferDeviceAddress`, `VK_KHR_swapchain`.
- **Verification:** Cover capability validation in both C++ and Rust unit tests.

### `#626` — `x86_64-pc-windows-gnullvm` Workspace Test OOM Mitigation
- **Failure mode:** `cargo test --workspace --target x86_64-pc-windows-gnullvm --no-fail-fast` triggers `rustc-LLVM ERROR: out of memory` (`exit code 0xc0000409`) at `CARGO_BUILD_JOBS=8` on a shared 32 GB host (`image`, `windows`, `uncharted_core`).
- **Verified workaround:** Cap `CARGO_BUILD_JOBS=4` (passes cleanly with 46 `test result: ok`).

### `#628` — Windows `packaging/windows/package.sh` Flaky `rayon v1.12.0` Isolation
- **Failure mode:** One-off `only metadata stub found for dylib std` failure during `rayon v1.12.0` build when concurrent `cargo`/`rustc` jobs shared `CARGO_TARGET_DIR` (rerun 8 minutes later exited `0`).
- **Hardening:** Use an isolated `CARGO_TARGET_DIR` and log/verify `rustc --print sysroot` before packaging.

### `#850` — Documentation Drift Reconciliation (`SPEC.md`, `PIPELINE.md`, `ROADMAP.md`, `trophies.rs`)
- `SPEC.md:15`: update stale `src/` reference to `crates/runtime`.
- `SPEC.md:88`: document Windows CMake-invokes-Cargo build order.
- `PIPELINE.md:6`: remove stale pre-Rust pipeline note.
- `SPEC.md:49`: replace deleted `packaging/windows/make_uncharted_art.py` with `launcher/uncharted_art.py`.
- `SPEC.md:61`: record `bbnet` provenance as `Wozzardman/shadp2p` + local `bbport:` TUS edits in `np_tus.cpp`.
- `SPEC.md:63`, `ROADMAP.md:20,264`, `crates/core/src/trophies.rs:2,18`: update shipped trophies (`#12`) and selectable `5120x2160` (`#158`, `app/src/vm/settings.rs:33`) out of the After-1.0 Won't list.

---

## Verification Commands

```bash
python3 tools/check_wave66_settings_json_apple_recomp_metal_sidestore_and_prompts.py --root . --json --strict
python3 tools/check_wave66_mac_android_3app_relay_706_708_win32_oom_and_spec.py --root . --json --strict
python3 -m unittest tests/test_wave66_settings_json_apple_recomp_metal_sidestore_and_prompts.py
python3 -m unittest tests/test_wave66_mac_android_3app_relay_706_708_win32_oom_and_spec.py
```

## Acceptance Gates
- Both checkers return `wave: 66`, `clean: true`, `error_count: 0`, `warning_count: 0`, exit code `0` under `--strict` once repo targets are updated.
- Both unittest suites define exactly `24` `test_*` methods each (`48` total) and pass with `0` failures and `0` skips.
