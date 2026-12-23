# Wave 58 Plan: AT3 Benchmark, Auto-Tune, Crash Help, Saves, M21, `settings.json`, and Apple Metal / SideStore / Prompts / Save Relay

> **Wave Train:** 28 (`swarm/wave58-roadmap-build-train` stacked on `swarm/wave57-roadmap-build-train` @ `d8ab3bd358466077efa4fecefbaa5213af5f13e9`, PR `#1175`)
> **Date:** `2026-12-20`
> **License:** `GPL-2.0-only`
> **Owner:** Neon (Waves 2–3)
> **Issues Covered (`14`):** Wave 2 (`#173, #166, #165, #1022, #433, #436, #921`) + Wave 3 (`#396, #408, #409, #410, #441, #523, #252`)

---

## 1. Scope & File Inventory

| Wave | Plan / Checker / Test File | Issues | `unittest` Count |
| --- | --- | --- | ---: |
| 2 | `docs/wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md` | `#173, #166, #165, #1022, #433, #436, #921, #396, #408, #409, #410, #441, #523, #252` | — |
| 2 | `tools/check_wave58_at3_autotune_saves_m21_and_settings_json.py` | `#173, #166, #165, #1022, #433, #436, #921` | — |
| 2 | `tests/test_wave58_at3_autotune_saves_m21_and_settings_json.py` | `#173, #166, #165, #1022, #433, #436, #921` | `24` |
| 3 | `tools/check_wave58_apple_metal_sidestore_prompts_and_relay.py` | `#396, #408, #409, #410, #441, #523, #252` | — |
| 3 | `tests/test_wave58_apple_metal_sidestore_prompts_and_relay.py` | `#396, #408, #409, #410, #441, #523, #252` | `24` |

Both checkers export `WAVE = 58`, `SCHEMA_VERSION = 1`, `ISSUES`, `CHECKER_ISSUES = ISSUES`, `run_audit(repo_root: Path)`, and `main(argv=None) -> int`. Default mode prints JSON and exits `0` even when findings exist; `--strict` exits `1` when findings exist and `0` when clean.

---

## 2. Wave 2 Blueprint (`#173, #166, #165, #1022, #433, #436, #921`)

### 2.1 `#173` — AT3 Benchmark Mode & `benchmark.json` Report
- **Targets:** `crates/runtime/src/pad.rs`, `gpu/shim/` (`BB_FRAME_STATS`), `crates/core/src/run_env.rs`, `crates/core/src/launch.rs`.
- **Contract:**
  - `BB_BENCHMARK` env flag triggers a deterministic scripted camera path in `crates/runtime/src/pad.rs` (zero user input required).
  - `gpu/shim/` emits frame timing and peak VRAM counters under `BB_FRAME_STATS`.
  - `benchmark.json` report contains: `game`, `seconds`, `settings`, `frame_ms` (with `p50`, `p95`, `p99`), `avg_fps`, `vram_peak_mib`, `stalls_over_40ms`, and `ended`.
- **Finding Codes:** `BENCH_MISSING_ENV_FLAG`, `BENCH_MISSING_FRAME_STATS`, `BENCH_MISSING_REPORT_FIELDS`.

### 2.2 `#166` — Auto-Tune Cards, VRAM Gate, Dump Check & Location Toggles
- **Targets:** `crates/core/src/tune.rs`, `crates/core/src/dump.rs`, `crates/core/src/recipe.rs`, `app/src/vm/settings.rs`.
- **Contract:**
  - Outcome cards: `Handheld 30`, `Balanced 60`, `Max quality`.
  - VRAM gate: GPUs below `6 GiB` (`6144` MiB) disable frame generation and 4K.
  - Integrated-GPU warning via `--probe` when a discrete GPU is also available.
  - Plain-language dump refusal for `1.02` vs `1.00` and Itemzflow SELF header check without storing game bytes (`<TITLE_ID>` / `<game_dump_root>` placeholders only in docs).
  - Location-scoped glitch/flicker toggles read `where.json`.
- **Finding Codes:** `AUTOTUNE_MISSING_CARDS`, `AUTOTUNE_MISSING_VRAM_GATE`, `AUTOTUNE_MISSING_IGPU_WARNING`, `AUTOTUNE_MISSING_DUMP_REFUSAL`, `AUTOTUNE_MISSING_LOCATION_TOGGLES`.

### 2.3 `#165` — Crash Help, `where.json`, `known_issues.json` & Playthrough Log
- **Targets:** `crates/runtime/src/savedata.rs`, `crates/runtime/src/crash.rs`, `crates/core/data/known_issues.json`, `crates/core/src/logs.rs`, `app/src/vm/after_crash.rs`.
- **Contract:**
  - `savedata.rs` writes `where.json` chapter metadata on save.
  - `crash.rs` emits a one-line crash signature.
  - `known_issues.json` and `logs.rs` carry `KnownIssue` fields: `id`, `game`, `contains`, `message`, `toggle`, `fixed_in_build`, `issue_url`, plus a `playthrough.jsonl` writer.
  - `after_crash.rs` offers a one-click workaround and duplicate-linked bug report flow.
- **Finding Codes:** `CRASH_MISSING_WHERE_JSON`, `CRASH_MISSING_SIGNATURE`, `CRASH_MISSING_KNOWN_ISSUE_SCHEMA`, `CRASH_MISSING_AFTER_CRASH_FLOW`.

### 2.4 `#1022` — Per-Game Save Folder Isolation
- **Targets:** `crates/core/src/saves.rs`, `crates/core/src/launch.rs`.
- **Contract:**
  - `u1`, `u2`, and `u3` resolve isolated per-game save directories (never sharing a flat save root across titles).
  - Preserves or migrates legacy `#83` per-game folder layout cleanly.
- **Finding Codes:** `SAVES_FLAT_SHARED_ROOT`, `SAVES_MISSING_LEGACY_MIGRATION`.

### 2.5 `#433` — M21b GPU Safe-Area HUD Anchoring
- **Targets:** `crates/core/src/aspect.rs`, `gpu/shim/` (2D UI/post passes), `docs/resolution.md`.
- **Contract:**
  - HUD, menus, pause, and map anchor to the safe-area rectangle across `6:5`, `3:2`, `16:9`, and `16:10` without stretching.
- **Finding Codes:** `M21B_MISSING_SAFE_AREA_RATIOS`, `M21B_MISSING_UI_ANCHORING`.

### 2.6 `#436` — M21e Live Resize & Pixel Fold Restart Prompt
- **Targets:** `crates/runtime/src/display.rs`, `gpu/shim/` presenter.
- **Contract:**
  - Live window resize and Pixel Fold transitions (`2092x1080` ↔ `2208x1840`) perform immediate presenter-only rescale and expose a restart-for-full-rerender prompt state.
- **Finding Codes:** `M21E_MISSING_LIVE_RESIZE_RESCALE`, `M21E_MISSING_FOLD_RESTART_PROMPT`.

### 2.7 `#921` — Four-Way `settings.json` Atomic Consolidation
- **Targets:** `crates/core/src/launch_settings.rs`, `crates/core/src/language.rs`, `app/src/settings_store.rs`, `app/src/settings_file.rs`, `crates/cli/src/commands.rs`.
- **Contract:**
  - Flag non-atomic `fs::write` in `app/src/settings_file.rs`.
  - Require centralized atomic `.tmp` + `rename` `settings.json` helper in `crates/core`.
  - Require `prompts::Choice::from_id` reuse in `crates/cli/src/commands.rs`.
- **Finding Codes:** `SETTINGS_NON_ATOMIC_WRITE`, `SETTINGS_MISSING_ATOMIC_HELPER`, `SETTINGS_MISSING_CHOICE_FROM_ID`.

---

## 3. Wave 3 Blueprint (`#396, #408, #409, #410, #441, #523, #252`)

### 3.1 `#396` — Apple Stage 8.03 Per-Game AOT Recomp Library & Gates
- **Targets:** `crates/recomp/` (or `apple/` recomp build bridge), `crates/runtime/`, allowlist/notice docs.
- **Contract:**
  - macOS `arm64` per-game AOT library generation outside the repo clone.
  - Parameterized guest base (flags hardcoded Bloodborne guest address).
  - Zero `bbnet20` / GPL v3 adoption.
  - C ABI boundary with no per-title shared-layer patches.
  - Authored synthetic CI tests with zero game bytes.
- **Finding Codes:** `RECOMP803_HARDCODED_GUEST_BASE`, `RECOMP803_FORBIDDEN_GPLV3_OR_BBNET20`, `RECOMP803_MISSING_OUT_OF_TREE_OR_C_ABI`.

### 3.2 `#408` — Apple Stage 8.04 Metal Renderer & Synthetic Probe
- **Targets:** `apple/` Metal renderer, allowlist/notice docs.
- **Contract:**
  - C ABI boundary (`M20`), synthetic offscreen triangle + texture checksum probe, allowlist revision + SPDX `GPL-2.0` notice record, and zero `gpu/bbnet20` linkage.
- **Finding Codes:** `METAL804_MISSING_PROBE_OR_C_ABI`, `METAL804_BBNET20_LINKAGE`, `METAL804_MISSING_SPDX_NOTICE`.

### 3.3 `#409` — Apple Stage 8.05 Mac Release & iOS Thin SideStore `.ipa`
- **Targets:** `packaging/macos/bundle.sh`, `packaging/macos/Info.plist`, `tools/write_ci_manifest.py`, `apple/` iOS SideStore packaging metadata.
- **Contract:**
  - `write_ci_manifest.py` publishes `macos` alongside `linux` and `windows`.
  - Flags stale `"Mac app is 1.x"` probe-only text.
  - 3 per-game thin unsigned `.ipa` SideStore metadata with zero paid `increased-memory-limit` or `extended-virtual-addressing` entitlements for free-Apple-ID sideloading.
- **Finding Codes:** `APPLE805_MANIFEST_MISSING_MACOS`, `APPLE805_STALE_MAC_PROBE_TEXT`, `APPLE805_PAID_IOS_ENTITLEMENT`, `APPLE805_MISSING_THREE_THIN_IPAS`.

### 3.4 `#410` — Apple Stage 8.06 `GameController` Mapping & Touch Auto-Hide
- **Targets:** `crates/runtime/src/pad.rs` (or `pad/apple.rs`), `apple/` iOS touch overlay.
- **Contract:**
  - Supports `Xbox`, `PlayStation`, `Switch Pro`, `Joy-Con` pair/single, `MFi`, and generic extended gamepad.
  - Mid-game hot-plug handling.
  - Touch-overlay auto-hide when controller is connected and controller-only navigation on iOS app screens.
- **Finding Codes:** `APPLE806_MISSING_CONTROLLER_PROFILES`, `APPLE806_MISSING_HOTPLUG_OR_AUTOHIDE`.

### 3.5 `#441` — Apple Stage 8.12 Button Prompts & Setup-Time Sheets
- **Targets:** `apple/` prompt switcher & Metal texture cache, `crates/runtime/src/pad/apple.rs` (or `pad.rs`).
- **Contract:**
  - Auto-switches on `GCXboxGamepad`, `GCDualShockGamepad`, `GCDualSenseGamepad`, and Switch Pro/Joy-Con product categories.
  - MFi/unknown defaults to Xbox; Mac keyboard switches on key input; manual `button_prompts` override exists.
  - Setup-time sheet generation with zero shipped game art and Metal renderer prompt texture-cache redraw hook.
- **Finding Codes:** `APPLE812_MISSING_PROMPT_FAMILIES`, `APPLE812_MISSING_OVERRIDE_OR_CACHE_HOOK`.

### 3.6 `#523` — Apple Stage 8.13 iOS First-Boot Resumable Save Relay Download
- **Targets:** `apple/` iOS app shell, `SaveRelay.swift` / C FFI bridge.
- **Contract:**
  - First-boot missing-files prompt: `"Would you like to download the rest of the game files?"` (touch + controller operable).
  - Reuses shared `save-relay` Dropbox PKCE / Keychain token.
  - Per-file size + SHA-256 manifest verification.
  - HTTP `Range` `.part` byte-offset resumable download with atomic move.
- **Finding Codes:** `IOS813_MISSING_FIRSTBOOT_PROMPT`, `IOS813_MISSING_PKCE_KEYCHAIN_REUSE`, `IOS813_MISSING_RESUMABLE_SHA256`.

### 3.7 `#252` — Mac Stage 9.03 Save Relay 3-App Bundles & Component Lock
- **Targets:** `packaging/macos/bundle.sh`, `packaging/rust_faces.sh`, `packaging/save-relay/uncharted-1.json`..`uncharted-3.json`, component lock & notices.
- **Contract:**
  - Locks `iannitram/save-relay` at `v1.0.0-rc.3` (commit `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`).
  - Installs notice under `Contents/Resources/licenses/`.
  - Uses macOS Keychain credential storage.
  - No `LocalRelay` `"save-relay is not in this build yet"` stub in release bundles.
  - Produces **3 separate per-game `.app` bundles** per the `2026-12-19` `#1148` amendment (with `#251` iOS round-trip reference retired).
- **Finding Codes:** `MAC903_MISSING_RELAY_LOCK`, `MAC903_MISSING_LICENSE_OR_KEYCHAIN`, `MAC903_STUB_LOCAL_RELAY`, `MAC903_MISSING_THREE_APP_BUNDLES`.

---

## 4. Verification Contract

- Pure stdlib Python (`pathlib`, `re`, `json`, `argparse`, `unittest`).
- Zero `sub` + `process` imports or literals, zero literal GPL v3 identifiers, zero literal `<TITLE_ID>` values, zero literal `<game_dump_root>` paths.
- Every finding reports `code`, `issue`, `message`, and optional `path`/`details`.
