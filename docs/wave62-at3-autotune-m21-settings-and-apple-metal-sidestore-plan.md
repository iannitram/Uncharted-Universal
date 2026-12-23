# Wave 62 Build Plan: AT3 Benchmark, Auto-Tune, Crash Help, Per-Game Saves, M21 Resolution, Settings Atomicity, and Apple Recomp / Metal / SideStore / Save-Relay

- **Repository**: `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Date**: `2026-12-20`
- **Stacked Base PR**: `#1179` (`swarm/wave61-roadmap-build-train` @ `59eec43e0aa937b1df19fe075b457d16e3ec8e80`)
- **Scope**: 14 open issues across **Wave 2** (`#173, #166, #165, #1022, #433, #436, #921`) and **Wave 3** (`#396, #408, #409, #410, #441, #523, #252`)
- **Artifacts**:
  1. `docs/wave62-at3-autotune-m21-settings-and-apple-metal-sidestore-plan.md`
  2. `tools/check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py`
  3. `tests/test_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (24 tests)
  4. `tools/check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py`
  5. `tests/test_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (24 tests)
- **Game-Data & License Hygiene**: No retail PS4 title IDs (referred to as `<TITLE_ID>`), no legacy dump directory names (referred to as `<legacy_bb_dump_root>`), no bundled game assets or dump bytes, and no forbidden copyleft v3 code (`bbnet20` or equivalent) anywhere in docs, tools, or tests. All deliverables comply with `GPL-2.0-only`.

## Symmetric 14-Issue Matrix

| Issue | Subsystem & Files | Root Cause / Drift | Target Contract | Auditor & Test Hook |
| :--- | :--- | :--- | :--- | :--- |
| `#173` | Wave 2 AT3 Benchmark (`crates/runtime/src/benchmark.rs`, `crates/runtime/src/pad.rs`, `crates/core/src/tune.rs`) | No deterministic in-runtime benchmark mode (`BB_BENCHMARK`) or machine-readable JSON frame-time output for auto-tune calibration. | Parse `BB_BENCHMARK=<seconds>`, drive deterministic scripted camera input via `pad`, emit `benchmark.json` with all 8 keys (`game`, `seconds`, `settings`, `frame_ms` `{p50,p95,p99}`, `avg_fps`, `vram_peak_mib`, `stalls_over_40ms`, `ended` `"ok"`/`"crash"`), and enforce `<= 5%` repeatability gate in `tune.rs`. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_173_benchmark`); 4 tests |
| `#166` | Wave 2 M5 Auto-Tune & Dump Check (`crates/core/src/tune.rs`, `crates/core/src/dump.rs`, `crates/core/src/recipe.rs`, `app/src/vm/settings.rs`) | Missing outcome-card presets, `< 6 GB` VRAM guardrails, integrated-GPU warning, header-only M11 dump refusals, and location-scoped toggles. | Expose 3 outcome cards (`Handheld 30`, `Balanced 60`, `Max quality`) + `Custom`; block frame gen & 4K below `6144` MiB VRAM and warn on iGPU when dGPU exists (`--probe`); header-only `dump::check` M11 refusals for wrong revision (`1.02` vs `01.00`), Itemzflow SELF/ELF mismatch, and merged DLC; location-scoped fix toggles via `where.json` & `recipe`. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_166_autotune`); 4 tests |
| `#165` | Wave 2 Crash Help & Telemetry (`crates/runtime/src/savedata.rs`, `crates/runtime/src/loader/entry.rs` or `fault.rs`, `crates/core/src/logs.rs`, `crates/core/data/known_issues.json`) | Crash diagnostics lack save-location metadata, one-line signatures, enriched `KnownIssue` fields, and `playthrough.jsonl` appends. | Emit `where.json` on save with title/subtitle/detail only (zero raw game data, M9); log single-line crash signature; extend `KnownIssue` & `known_issues.json` with `toggle`, `build`/`fixed_in`, and `issue_url`/`link`; append `{build, game, location, preset, avg_fps}` to `playthrough.jsonl`. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_165_crash_help`); 4 tests |
| `#1022` | Wave 2 Per-Game Save Isolation (`crates/core/src/saves.rs`, `packaging/save-relay/uncharted-{1,2,3}.json`) | Risk of cross-game save directory sharing or overly broad `save-relay` glob patterns (`uncharted_pc` `#83` parity gap). | Isolate save folders strictly per game (`u1`/`u2`/`u3` or `SAVEDATA01*`/`02*`/`03*`) in `saves.rs` and scope each `packaging/save-relay/uncharted-{1,2,3}.json` exclusively to its own game's prefix. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_1022_save_isolation`); 3 tests |
| `#433` | Wave 2 M21b Safe-Area HUD (`crates/core/src/aspect.rs`, `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`, `docs/resolution.md`) | 2D HUD, menus, pause, and map can stretch or clip across non-16:9 aspect ratios without safe-area anchoring. | Compute non-stretched `safe_area` rect in `aspect.rs` across `6:5`, `3:2`, `16:9`, and `16:10`; consume `safe_area` in `gpu/` UI/post-pass without stretching; document M21b safe-area anchoring in `docs/resolution.md`. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_433_safe_area_hud`); 3 tests |
| `#436` | Wave 2 M21e Live Resize / Fold (`crates/runtime/src/display.rs`, `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, `docs/resolution.md`) | Live window resize and Pixel Fold cover (`2092x1080`) to unfolded (`2208x1840`) transitions risk swapchain crashes or blurry un-prompted scaling. | Perform immediate presenter-only rescale on live resize / fold transition; emit debounced `needs_restart` / restart prompt for full re-render without crashing swapchain recreation; document in `docs/resolution.md`. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_436_live_resize`); 3 tests |
| `#921` | Wave 2 Atomic `settings.json` & `Choice::from_id` (`crates/core/src/launch_settings.rs`, `language.rs`, `app/src/settings_store.rs`, `settings_file.rs`, `crates/cli/src/commands.rs`) | Four diverging `settings.json` write paths, non-atomic direct `fs::write` in `settings_file.rs`, and duplicate prompt choice parsing in CLI. | Centralize atomic `.tmp` + `rename` writer in `crates/core`; eliminate direct `fs::write(path, ...)` overwrite in `app/src/settings_file.rs`; reuse shared `prompts::Choice::from_id` in `crates/cli/src/commands.rs`. | `check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py` (`audit_921_settings_atomic`); 3 tests |
| `#396` | Wave 3 Stage 8.03 macOS `arm64` Recompiler (`crates/recomp/src/lib.rs`, `docs/apple/feasibility-211.md`) | Hardcoded Bloodborne guest base (`0x7020000000`), in-repo generated C output, or forbidden copyleft v3 / offset-table contamination risks. | Parameterize guest base mapping; emit generated C/libraries outside the repo clone (`recomp-out`/external dir); reject `bbnet20`/forbidden copyleft v3 code and BB annotations; maintain synthetic macOS CI test coverage with zero game bytes. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_396_recomp_arm64`); 4 tests |
| `#408` | Wave 3 Stage 8.04 `apple/` Metal Renderer (`apple/metal_probe.mm` or `renderer_metal.mm`, `docs/apple/feasibility-211.md`) | No verified Metal backend behind narrow M20 C ABI or synthetic checksum probe; risk of `gpu/bbnet20` adoption. | Vendor Metal renderer behind narrow M20 C ABI; include synthetic offscreen triangle + texture checksum probe; maintain allowlist SPDX + revision ledger; zero `gpu/bbnet20` adoption. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_408_metal_renderer`); 3 tests |
| `#409` | Wave 3 Stage 8.05 macOS App & 3 iOS `.ipa`s (`packaging/macos/bundle.sh`, `tools/write_ci_manifest.py`, `apple/export_ipas.sh`) | Stale `linux,windows`-only CI manifest / `"the Mac app is 1.x"` drift; missing thin per-game unsigned iOS `.ipa` SideStore pipeline. | Include `macos` (`uncharted-macos.zip`) alongside `linux,windows` in `write_ci_manifest.py`; emit 3 thin per-game unsigned `.ipa`s (`u1`, `u2`, `u3`) with versioned names to `Dropbox/_transfers/Uncharted-Universal/ios/` for 7-day free-Apple-ID SideStore signing without paid memory/VA entitlements. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_409_macos_ios_packaging`); 4 tests |
| `#410` | Wave 3 Stage 8.06 `GameController` & Touch Auto-Hide (`crates/runtime/src/pad.rs` or `apple/controller.mm`, `apple/touch_overlay.mm`) | Incomplete controller family mapping, restart requirement on hot-plug, or overlapping touch controls on iOS. | Map all 6 `GameController` families (Xbox, PlayStation, Switch Pro, Joy-Con pair/single, MFi, generic extended-gamepad); handle mid-game hot-plug without restart; hide iOS touch controls while controller connected & restore on disconnect; allow controller-only iOS UI navigation while Mac launcher keeps `gilrs`. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_410_gamecontroller`); 3 tests |
| `#441` | Wave 3 Stage 8.12 Dynamic Button Prompts (`crates/core/src/prepare.rs`, `crates/runtime/src/pad.rs`, `apple/prompts.mm`) | Static or missing button prompt switching across Apple `GameController` classes; risk of committing bundled game artwork. | Switch prompts dynamically from `GCXboxGamepad`, `GCDualShockGamepad`, `GCDualSenseGamepad`, and Switch Pro/Joy-Con (MFi/unknown defaults to Xbox; Mac keyboard input switches to keys); expose manual override on Mac & iOS; generate prompt sheets at setup from user's prepared data with zero bundled art. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_441_dynamic_prompts`); 3 tests |
| `#523` | Wave 3 Stage 8.13 iOS First-Boot Download (`apple/first_boot_download.swift` or `SaveRelay.swift`) | Thin `.ipa` lacks resumable first-boot data download flow or risks introducing a duplicate Dropbox OAuth app. | Show missing-data prompt `"Would you like to download the rest of the game files?"` operable by touch or controller alone; reuse single `save-relay` Dropbox OAuth/PKCE Keychain token; checkpoint per-file size + SHA-256 manifest with HTTP `Range` `.part` byte-offset resume; zero bundled `.ipa` game assets. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_523_ios_first_boot_download`); 3 tests |
| `#252` | Wave 3 Stage 9.03 Mac 3-App `save-relay` `v1.0.0-rc.3` (`packaging/macos/bundle.sh`, `packaging/rust_faces.sh`, `crates/core/src/launch.rs`) | Mac launch path still hits `LocalRelay` `"save-relay is not in this build yet"` stub or lacks pinned `v1.0.0-rc.3` bundles & Keychain auth. | Bundle 3 separate `.app`s (`uncharted-1.json`, `uncharted-2.json`, `uncharted-3.json`) pinned to `save-relay` `v1.0.0-rc.3` (`a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`) with license notices under `Contents/Resources/licenses/`; run pre-launch pull & post-quit push; store auth in macOS Keychain; fall back to local saves offline; retire `#251` iOS round-trip blocker. | `check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py` (`audit_252_mac_save_relay`); 4 tests |

## Wave 2 Implementation Blueprints

### `#173` — AT3 Runtime Benchmark Mode (`BB_BENCHMARK=<seconds>`)
- **Mechanism**: Parse `BB_BENCHMARK` at runtime startup in `crates/runtime/src/benchmark.rs`. Clamp/validate positive duration in seconds; reject zero or non-numeric strings cleanly with a warning.
- **Deterministic Input**: Route scripted camera rotation/panning through `crates/runtime/src/pad.rs` (or `crates/runtime/src/pad/mod.rs`) using a fixed seed / frame-indexed table so consecutive runs produce repeatable paths.
- **Output Schema (`benchmark.json`)**: Emit all 8 required keys: `game`, `seconds`, `settings`, `frame_ms` (object containing `p50`, `p95`, `p99`), `avg_fps`, `vram_peak_mib`, `stalls_over_40ms`, and `ended` (`"ok"` or `"crash"`).
- **Auto-Tune Consumption**: `crates/core/src/tune.rs` consumes `benchmark.json` and enforces a `<= 5%` repeatability variance gate between reference runs before promoting a preset.
- **Practitioner Trap**: Frame-time percentiles must be computed on sorted per-frame wall durations after discarding the first warm-up shader compile frame only if explicitly documented; crashes mid-run must still flush `ended: "crash"` via drop/panic hook.

### `#166` — M5 Auto-Tune, `< 6 GB` VRAM Gates, Dump Check & Location Toggles
- **Outcome Cards**: `crates/core/src/tune.rs` and `app/src/vm/settings.rs` define exactly 3 outcome cards (`Handheld 30`, `Balanced 60`, `Max quality`) plus `Custom`.
- **Hardware Gates**: Refuse frame generation and 4K output choices when detected VRAM is below `6144` MiB (`6` GB). During `--probe`, emit an explicit warning if an integrated GPU is selected while a discrete GPU is present.
- **Header-Only M11 Dump Check**: `crates/core/src/dump.rs` inspects only headers (never retaining dump bytes) and returns actionable refusals for wrong revision (`1.02` vs `01.00`), Itemzflow SELF/ELF mismatch, and merged DLC layouts.
- **Location Toggles**: `crates/core/src/recipe.rs` maps chapter entries matched against `where.json` so fixes can be toggled per location without flipping global flags.

### `#165` — Crash Help: `where.json`, Crash Signature, Extended `KnownIssue` & `playthrough.jsonl`
- **M9 Privacy Boundary**: `crates/runtime/src/savedata.rs` writes `where.json` containing only `title`, `subtitle`, and `detail` strings—zero raw save payloads or game data.
- **Crash Signature**: `crates/runtime/src/loader/entry.rs` (or `crates/runtime/src/fault.rs`) emits a single-line deterministic crash signature to the session log on fault/panic.
- **Extended `KnownIssue`**: Both `crates/core/src/logs.rs` and `crates/core/data/known_issues.json` carry `toggle`, `build` (or `fixed_in`), and `issue_url` (or `link`) in addition to `{id, game, contains, message}`.
- **Session Telemetry**: Append JSON-lines entries to `playthrough.jsonl` containing `build`, `game`, `location`, `preset`, and `avg_fps`.

### `#1022` — Per-Game Save Folder Isolation (`uncharted_pc` `#83` Parity)
- **Directory Isolation**: `crates/core/src/saves.rs` routes each game to its own isolated directory (`u1`/`u2`/`u3` or `SAVEDATA01*`, `SAVEDATA02*`, `SAVEDATA03*`), preventing cross-game collisions.
- **Relay Manifests**: `packaging/save-relay/uncharted-1.json`, `uncharted-2.json`, and `uncharted-3.json` each restrict include patterns strictly to their own game prefix (`SAVEDATA01*` / `u1`, etc.) with zero wildcard leakage across sibling games.

### `#433` — M21b Safe-Area Anchoring for 2D HUD, Menus, Pause & Map
- **Aspect Math**: `crates/core/src/aspect.rs` computes a non-stretched `safe_area` rectangle for `6:5`, `3:2`, `16:9`, and `16:10` targets, preserving aspect ratio and centering the UI box.
- **GPU Consumption**: `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h` (or `vk_presenter.cpp`) reads `safe_area` for the UI/post-pass rather than stretching 2D HUD, menus, pause screens, and maps to raw viewport bounds.
- **Documentation**: `docs/resolution.md` explicitly covers M21b safe-area anchoring rules and aspect examples.

### `#436` — M21e Live Window Resize & Pixel Fold Transition
- **Presenter-Only Rescale**: `crates/runtime/src/display.rs` and `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp` handle live window resizes and Pixel Fold cover (`2092x1080`) to unfolded (`2208x1840`) transitions immediately via presenter rescale without tearing down the entire render pipeline mid-frame.
- **Debounced Restart Prompt**: Emit a debounced `needs_restart` flag/prompt recommending a full restart for crisp native re-render while preventing swapchain recreation crashes during rapid drag/fold events.

### `#921` — Atomic `settings.json` Writer & Shared `Choice::from_id`
- **Single Atomic Path**: Centralize `.tmp` write + `fs::rename` atomic persistence in `crates/core/src/launch_settings.rs` (or a shared helper imported by `language.rs`, `app/src/settings_store.rs`, and `app/src/settings_file.rs`). Flag any raw direct `fs::write(path, ...)` overwrite in `app/src/settings_file.rs`.
- **Shared Parsing**: `crates/cli/src/commands.rs` calls shared `prompts::Choice::from_id` instead of duplicating ad-hoc string-matching branches.

## Wave 3 Implementation Blueprints

### `#396` — Stage 8.03: macOS `arm64` AOT Recompiler (`crates/recomp`)
- **Guest Base Parameterization**: `crates/recomp/src/lib.rs` (or `pipeline.rs`) accepts a configurable guest base address rather than hardcoding the legacy `0x7020000000` Bloodborne mapping.
- **Out-of-Tree Generation**: Generated C sources and compiled libraries are written to an external working directory (e.g., `recomp-out` outside the repo clone), never committed into the repository tree.
- **Clean-Room Hygiene**: Reject `bbnet20`, forbidden copyleft v3 code, and Bloodborne annotations/offset tables. Maintain synthetic macOS CI test coverage with zero game bytes.

### `#408` — Stage 8.04: `apple/` Metal Renderer Behind Narrow M20 C ABI
- **Narrow C ABI**: `apple/metal_probe.mm` (or `apple/renderer_metal.mm` and `apple/CMakeLists.txt`) isolates Metal behind the narrow M20 C ABI so the core runtime has zero direct Objective-C++/Metal header coupling.
- **Synthetic Probe**: Include an offscreen triangle + texture checksum probe verifying deterministic pixel output without retail game assets.
- **Ledger & Exclusions**: Track allowlist SPDX headers and upstream revision ledger in `docs/apple/feasibility-211.md` with zero `gpu/bbnet20` adoption.

### `#409` — Stage 8.05: Released macOS `arm64` App & 3 Thin Unsigned iOS `.ipa`s
- **CI Manifest**: `tools/write_ci_manifest.py` emits `macos` (`uncharted-macos.zip`) alongside `linux` and `windows`, retiring stale `"the Mac app is 1.x"` or `linux,windows`-only assumptions.
- **iOS SideStore Pipeline**: `apple/export_ipas.sh` (or `apple/build_ios.sh`) outputs 3 thin per-game unsigned `.ipa`s (`u1`, `u2`, `u3`) with versioned filenames targeting `Dropbox/_transfers/Uncharted-Universal/ios/` for 7-day free-Apple-ID SideStore signing without requiring paid `increased-memory-limit` or `extended-virtual-addressing` entitlements.

### `#410` — Stage 8.06: `GameController` 6-Layout Mapping, Hot-Plug & iOS Touch Auto-Hide
- **6 Controller Families**: Map Xbox, PlayStation, Switch Pro, Joy-Con (pair/single), MFi, and generic extended-gamepad profiles through `GameController` while preserving `gilrs` in the Mac launcher.
- **Hot-Plug & Touch Overlay**: Support mid-game connect/disconnect without restarting; auto-hide iOS touch controls (`apple/touch_overlay.mm` or `apple/ios_shell.mm`) when a physical controller attaches and restore them on disconnect; ensure iOS shell screens are fully navigable by controller alone.

### `#441` — Stage 8.12: Dynamic Button Prompts Without Bundled Art
- **Automatic Family Detection**: Switch prompt glyphs based on `GCXboxGamepad`, `GCDualShockGamepad`, `GCDualSenseGamepad`, and Switch Pro/Joy-Con categories; default MFi/unknown controllers to Xbox and switch to keyboard keys after Mac keyboard input.
- **Override & Zero Bundled Art**: Provide a manual override setting on Mac & iOS, and generate prompt sheets at setup time from the user's prepared game data (`crates/core/src/prepare.rs`, `apple/prompts.mm`)—never bundling game artwork in the repository or release.

### `#523` — Stage 8.13: iOS/iPadOS First-Boot Resumable Dropbox Download
- **First-Boot UX**: Display `"Would you like to download the rest of the game files?"` when prepared data is missing, operable by touch or controller alone.
- **Token Reuse & Resume**: Reuse the single `save-relay` Dropbox OAuth/PKCE Keychain token (zero duplicate OAuth apps). Maintain a checkpointed per-file size + SHA-256 manifest and resume interrupted transfers via HTTP `Range` requests into `.part` files across force-close or iOS eviction. Keep `.ipa` archives free of game assets.

### `#252` — Stage 9.03: Mac 3-App `save-relay` `v1.0.0-rc.3` Integration
- **3 Pinned Bundles**: Package 3 separate `.app` bundles (`uncharted-1.json`, `uncharted-2.json`, `uncharted-3.json`) pinned to `save-relay` `v1.0.0-rc.3` (`a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`) with license notices under `Contents/Resources/licenses/`.
- **Lifecycle & Security**: Replace the `LocalRelay` `"save-relay is not in this build yet"` stub with pre-launch pull and post-quit push; store auth secrets strictly in macOS Keychain (never plaintext files or logs); fall back cleanly to local saves when offline; mark retired `#251` iOS round-trip blocker removed.

## Verification Commands

```bash
python3 tools/check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py --repo-root . --json
python3 tools/check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py --repo-root . --issues 173,166,165,1022,433,436,921 --strict
python3 -m unittest tests/test_wave62_at3_autotune_crash_saves_m21_and_settings_json.py

python3 tools/check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py --repo-root . --json
python3 tools/check_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py --repo-root . --issues 396,408,409,410,441,523,252 --strict
python3 -m unittest tests/test_wave62_apple_recomp_metal_sidestore_prompts_and_relay.py
```
