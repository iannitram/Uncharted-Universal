# Wave 54 Plan: Apple Metal Release, SideStore First-Boot, & Campaign Soak Acceptance

- **Target branch:** `swarm/wave54-roadmap-build-train`
- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Owner:** Helium (Builder B) — Waves 4 & 5
- **Covered issues (16 total):**
  - **Wave 4 (Apple Stage 8.03–8.13 & 9.03):** `#396`, `#408`, `#409`, `#410`, `#441`, `#523`, `#252`
  - **Wave 5 (Campaign Gameplay/GPU Stability & Handheld 1.0 Acceptance):** `#430`, `#112`, `#111`, `#157`, `#154`, `#160`, `#130`, `#77`, `#78`
- **License boundary:** Strictly `GPL-2.0-only`. Never adopt non-GPL-2.0 `bbnet20` code, Bloodborne annotations, signatures, or offset tables. Never commit game bytes, ELF/SELF blobs, offsets, or prompt sprite sheets to the repository or release artifacts (M9).

---

## Wave 4: Apple Metal Release, SideStore `.ipa`s, Prompts, First-Boot & Mac 3-App Save Relay

### Scope & Primary Issue Contracts

| Issue | Stage | Core Deliverable | Non-Negotiable Constraints |
| --- | --- | --- | --- |
| `#396` | 8.03 | AOT recompiler on Mac (`crates/recomp` + C ABI behind `crates/runtime`, M20) | Outputs one native library per game (U1, U2, U3) to external `<dev root>/Games/Uncharted-Universal/recomp-out/`, never into repo (M9). Parameterize fixed guest base mappings (no hardcoded `0x7020000000` Bloodborne mapping; Gate 2). Allowlisted `GPL-2.0-only` files only; never `bbnet20`. |
| `#408` | 8.04 | Metal renderer vendored under `apple/` (ADR 0006) behind narrow C ABI (Gate 2, M20) | Synthetic offscreen Metal triangle + texture checksum probe (plan step 4). U1/U2/U3 draw through Metal to title menus. Never `gpu/bbnet20`. |
| `#409` | 8.05 | Mac arm64 app (`packaging/macos/bundle.sh` → `uncharted-macos.zip`) + 3 separate per-game thin unsigned iOS `.ipa`s (`iphoneos`, `arm64`) | `tools/write_ci_manifest.py` must emit `macos` alongside `linux,windows`. Retire stale `"Mac app is 1.x"` / `"probe on macOS until 3.16"` comments. Export 3 versioned thin `.ipa`s to `Dropbox/_transfers/Uncharted-Universal/ios/` for SideStore (free Apple ID, 7-day re-sign). **Forbid** `com.apple.developer.kernel.increased-memory-limit` and `com.apple.developer.kernel.extended-virtual-addressing` entitlements in `apple/ios/Entitlements.plist`. |
| `#410` | 8.06 | `GameController` input mapping & iOS touch overlay auto-hide | Map Xbox (`GCXboxGamepad`), PlayStation (`GCDualShockGamepad`, `GCDualSenseGamepad`), Nintendo (Switch Pro, Joy-Con pair/single), MFi, and generic `GCExtendedGamepad`. Hide iOS touch controls (`isHidden`) while a controller is connected and restore on disconnect; support mid-game hot-plug. |
| `#441` | 8.12 | Dynamic button prompt family switching | Auto-switch between `playstation`, `nintendo`, `xbox` (fallback for MFi/generic), and `keyboard` (on Mac after keyboard input), with explicit manual override. Generate prompt sheets at setup from the owner's dump; never ship prompt sheets in the repo or releases (M9). |
| `#523` | 8.13 | iOS resumable first-boot file download (`apple/ios/FirstBootDownload.swift`) | First boot without prepared files presents exact prompt: `"Would you like to download the rest of the game files?"` (controller + touch usable). Reuse `save-relay`'s Dropbox OAuth/PKCE Keychain token (`bindings/ios/SaveRelay.swift`). Checkpoint per-file `{size, sha256}` and HTTP `Range: bytes=<offset>-` `.part` byte-offset resume; verify size + SHA-256 before atomic move. |
| `#252` | 9.03 | Save relay in released Mac app (2026-12-19 `#1148` amendment) | Ship **3 separate per-game `.app` bundles** matching `packaging/save-relay/uncharted-{1..3}.json`. Pin `iannitram/save-relay` `v1.0.0-rc.3` (`upstream_commit` `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`, license notice in `Contents/Resources/licenses/`). Eliminate `LocalRelay`'s `"save-relay is not in this build yet (roadmap 9.01)"` stub in `crates/core/src/relay.rs`. Retired `#251` iOS round-trip criterion is removed. |

### Button Prompt Family Resolution Contract (`resolve_apple_button_prompt_family`)

1. If `manual_override` is provided and is not `None` / `"auto"`: validate lowercase value is in `{"xbox", "playstation", "nintendo", "keyboard"}` (raise `ValueError` otherwise) and return it immediately.
2. Else if `last_input_was_keyboard_on_mac` is `True`: return `"keyboard"`.
3. Else inspect `controller_class` and `product_category` case-insensitively:
   - `GCDualSenseGamepad`, `GCDualShockGamepad`, `DualSense`, `DualShock`, `PlayStation` → `"playstation"`
   - `Switch Pro`, `Joy-Con`, `JoyCon`, `Nintendo` → `"nintendo"`
   - `GCXboxGamepad`, `Xbox`, `MFi`, `GCExtendedGamepad`, generic, or unknown → `"xbox"`

### Resumable First-Boot HTTP `Range` Math (`compute_resumable_download_plan`)

For each manifest file `{path, size, sha256}` compared against `disk_state[path] = {verified_size, verified_sha256, part_bytes}`:

- **Complete:** `verified_size == size` and `verified_sha256.lower() == sha256.lower()` → skip download (`complete_files`).
- **Corrupt / Reset:** any partial verification metadata present that mismatches `{size, sha256}`, or `part_bytes > size` → discard `.part`, schedule full download from offset `0` (`corrupt_reset_files`, adds `size` to `remaining_bytes`).
- **Resume:** `0 < part_bytes < size` with no verification mismatch → issue `Range: bytes={part_bytes}-` (`resume_range_requests`, adds `size - part_bytes` to `remaining_bytes`).
- **Fresh:** `part_bytes == 0` with no verification metadata → schedule full download from offset `0` (`fresh_files`, adds `size` to `remaining_bytes`).

---

## Wave 5: Campaign Gameplay/GPU Stability & Handheld 1.0 Acceptance

### Scope & Primary Issue Contracts

| Issue | Area | Core Deliverable | Verification Gate |
| --- | --- | --- | --- |
| `#430` | U2 Monastery sniper | Audit Mevlock fixes (`e8d4a6b`, `fc5be37`, `f0458df`, `76781d2`) in `crates/runtime/src/pad/u2sniper.rs` | Tunnel-gate hold counts only live NPCs and forces behind-gate sniper onto bridge side. |
| `#112` | M2 U2 freezes | Lock-order / wait audit across `gpu_modified_ranges` / `IsRegionGpuModified` in `buffer_cache.{h,cpp}`, flip/label handling in `liverpool.cpp`, and `landing_gate.h` | 30-minute soak at 60 Hz across deaths, cutscenes, and tower puzzles with zero deadlock. |
| `#111` | M3 vine swing bounce/sink | U3 Ch 2–3 already wired via `BB_READBACK_SMALL_GATE` / `BB_COPY64_EOP_READBACK` (`dca99bb`) — **do not reimplement U3 toggle**. Focus on U1 Ch 3 coverage. | 4-mode pacing matrix (`30 Hz`/`60 Hz` × `Mailbox`/`FIFO`) with `bounce_or_sink == False` and `<= 5.0 FPS` loss vs `main` at 60 Hz. |
| `#157` | U2 Ch 2 FPS drop | Since 0.3.9 (`#123` default ON), U2 jungle dropped `120 → 55 FPS` (`15–20 FPS` on handhelds). Profile with `BB_FRAME_STATS=1`. | Scope/gate glitch-fix cost by location in `crates/core/src/run_env.rs` and `gpu/shadps4/video_core/`. |
| `#154` | U2 Ch 2 & 4 lighting | Flashlight/torch projection sampling in `vk_rasterizer.cpp`. | No missing/broken spot-light projection in cave/tunnel chapters. |
| `#160` | U3 Sully follow | Vertex explosion (NaN / stale vertex buffer) guard in `vk_rasterizer.cpp`. | Zero vertex spike artifacts during Sully follow sequence. |
| `#130` | `U-BLACKPIX` | Kill/treasure particle blend & unfilled post-process buffer clamp in `vk_rasterizer.cpp`. | Zero black-pixel / corrupted post-process flashes on kill or treasure pickup. |
| `#77` | M-U2 1.0 acceptance | 26-chapter handheld acceptance run at 20 W SteamOS Game Mode | Recorded via `playthrough.jsonl` (`crates/core/src/logs.rs`, `#170`) with `build`, `chapter` (`1..26`), `preset_hz` (`30`/`60`), `avg_fps > 0`, `assertions == 0`, mid-game `save_reload_ok == True`, final-chapter `credits_rolled == True`. |
| `#78` | M-U3 1.0 acceptance | 22-chapter handheld acceptance run at 20 W SteamOS Game Mode | Recorded via `playthrough.jsonl` (`crates/core/src/logs.rs`, `#170`) with `build`, `chapter` (`1..22`), `preset_hz` (`30`/`60`), `avg_fps > 0`, `assertions == 0`, mid-game `save_reload_ok == True`, final-chapter `credits_rolled == True`. |

### 4-Mode Pacing Matrix (`evaluate_four_mode_pacing_matrix`)

| Mode | Refresh (Hz) | Present Mode | Pass Criterion |
| --- | --- | --- | --- |
| 1 | `30` | `mailbox` | `avg_fps >= 29.0`, `bounce_or_sink == False` |
| 2 | `30` | `fifo` | `avg_fps >= 29.0`, `bounce_or_sink == False` |
| 3 | `60` | `mailbox` | `baseline_fps - avg_fps <= 5.0`, `bounce_or_sink == False` |
| 4 | `60` | `fifo` | `baseline_fps - avg_fps <= 5.0`, `bounce_or_sink == False` |

All 4 modes must be present; any missing mode, bounce/sink event, 30 Hz dip below `29.0 FPS`, or 60 Hz loss above `max_fps_loss` (`5.0` default) fails acceptance.

---

## Finding Code Matrix

### Checker 1: `tools/check_wave54_apple_metal_sidestore_and_prompts.py`

| Finding Code | Issue | Target Path(s) | Trigger Condition |
| --- | --- | --- | --- |
| `HARDCODED_BLOODBORNE_0X7020000000_MAPPING` | `#396` | `crates/recomp/*` | Hardcoded `0x7020000000` appears without config parameterization (`guest_base`, `config`, `param`, `GuestAddressConfig`, `mapping_config`, `env`). |
| `FORBIDDEN_BBNET20_ADOPTION` | `#396` | `crates/recomp/*`, `apple/*` | Non-GPL-2.0 `bbnet20` reference appears without an explicit prohibition keyword on that line. |
| `APPLE_METAL_SYNTHETIC_PROBE_MISSING` | `#408` | `apple/metal_probe.mm`, `apple/metal/*` | Metal probe file/dir exists but lacks synthetic offscreen triangle/texture + checksum verification. |
| `MACOS_RELEASE_MANIFEST_OR_BUNDLE_STALE_1X` | `#409` | `tools/write_ci_manifest.py`, `packaging/macos/bundle.sh` | CI manifest omits `macos` alongside `linux`/`windows`, or `bundle.sh` retains stale `"Mac app is 1.x"` / `"probe on macOS until 3.16"` comments. |
| `IOS_FREE_APPLE_ID_FORBIDDEN_ENTITLEMENT` | `#409` | `apple/ios/Entitlements.plist` | Plist declares `increased-memory-limit` or `extended-virtual-addressing` (incompatible with free Apple ID SideStore signing). |
| `APPLE_GAMECONTROLLER_OR_TOUCH_HIDE_MISSING` | `#410` | `apple/ios/ControllerBridge.swift`, `apple/ios/TouchOverlay.swift` | Controller/overlay source exists but omits `GCController`/`GameController` or touch auto-hide (`isHidden`/`touch_hidden`). |
| `IOS_FIRSTBOOT_PROMPT_OR_RANGE_RESUME_MISSING` | `#523` | `apple/ios/FirstBootDownload.swift` | File exists but omits exact prompt `"Would you like to download the rest of the game files?"`, HTTP `Range`, `.part` offset resume, or SHA-256 verification. |
| `MACOS_SAVE_RELAY_LOCAL_STUB_OR_3APP_MISSING` | `#252` | `crates/core/src/relay.rs`, `packaging/macos/bundle.sh` | `LocalRelay` keeps `"save-relay is not in this build yet"` stub, or `bundle.sh` omits `uncharted-1.json`..`uncharted-3.json` or `Contents/Resources/licenses`. |

### Checker 2: `tools/check_wave54_campaign_sniper_locks_gpu_and_acceptance.py`

| Finding Code | Issue | Target Path(s) | Trigger Condition |
| --- | --- | --- | --- |
| `U2_MONASTERY_SNIPER_GATE_HOLD_UNVERIFIED` | `#430` | `crates/runtime/src/pad/u2sniper.rs` | File exists without live-NPC tunnel-gate / bridge-side spawn tracking or Mevlock `e8d4a6b` audit marker. |
| `GPU_MODIFIED_RANGES_FLIP_LOCK_ORDER_UNGUARDED` | `#112` | `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `gpu/shadps4/video_core/amdgpu/landing_gate.h` | Files exist without `gpu_modified_ranges`/`IsRegionGpuModified`/lock-order guard markers. |
| `U2_GLITCH_FIX_GLOBAL_FPS_PENALTY_UNGATED` | `#157` | `crates/core/src/run_env.rs` | File exists without location/chapter-scoped glitch-fix cost or `BB_FRAME_STATS` gating marker. |
| `CAMPAIGN_GPU_LIGHT_VERTEX_OR_PARTICLE_GUARD_MISSING` | `#154` | `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | File exists without all three markers: flashlight/spotlight/torch sampling, vertex NaN/stale-buffer guard, and particle blend/post-process clamp. |
| `PLAYTHROUGH_JSONL_ACCEPTANCE_LOGGER_MISSING` | `#77` | `crates/core/src/logs.rs` | File exists without `playthrough.jsonl` record fields (`preset`, `avg_fps`, and `location` or `chapter`). |

---

## Execution & Rollback

1. Run Wave 4 checker in advisory mode, then `--strict` after staging Wave 4 code changes:
   `python3 tools/check_wave54_apple_metal_sidestore_and_prompts.py --repo-root . --json --strict`
2. Run Wave 5 checker in advisory mode, then `--strict` after staging Wave 5 code changes:
   `python3 tools/check_wave54_campaign_sniper_locks_gpu_and_acceptance.py --repo-root . --json --strict`
3. Run both `unittest` suites:
   `python3 -m unittest tests/test_wave54_apple_metal_sidestore_and_prompts.py tests/test_wave54_campaign_sniper_locks_gpu_and_acceptance.py`
4. Keep all checker/test code strictly pure Python 3 stdlib with zero `subprocess` calls and zero proprietary game data.
