# Wave 54 Plan — Benchmark AT3, Auto-Tune, Crash Help, Save Isolation, M21 Safe Area/Resize, 5K2K & `settings.json` Consolidation

> **Wave Train:** 24 (`swarm/wave54-roadmap-build-train`, stacked on `swarm/wave53-roadmap-build-train` PR `#1171` @ `4d23acd277a0541225b8dca4d79af89cb338534b`)
> **License:** `GPL-2.0-only` (zero game bytes, zero ELF/SELF blobs, zero proprietary offsets)
> **Scope:** Waves 2 & 3 (`Refs #173, #166, #165, #1022, #433, #436, #158, #921`)
> **Checkers:**
> - `tools/check_wave54_benchmark_autotune_crash_and_saves.py` (`#173, #166, #165, #1022`)
> - `tools/check_wave54_m21_safe_area_resize_and_settings_json.py` (`#433, #436, #158, #921`)

---

## 1. Wave 2 — Benchmark AT3, Auto-Tune, Crash Help & Per-Game Save Folders (`#173, #166, #165, #1022`)

### 1.1 `#173` — AT3 Automated Benchmark (`BB_BENCHMARK=<seconds>`)

- **Runtime contract:** Setting `BB_BENCHMARK=<seconds>` boots the selected title, loads the newest save (or Chapter 1), drives the camera along a deterministic scripted path via `crates/runtime` `pad` (roadmap 3.10), collects frame-time and VRAM counters from `gpu/shim/` (`BB_FRAME_STATS`), writes `<saves folder>/benchmark.json`, and exits cleanly.
- **Exact `benchmark.json` schema:**
  ```json
  {
    "game": "u2",
    "seconds": 90,
    "settings": {},
    "frame_ms": { "p50": 16.4, "p95": 19.8, "p99": 24.0 },
    "avg_fps": 59.1,
    "vram_peak_mib": 5120,
    "stalls_over_40ms": 3,
    "ended": "ok"
  }
  ```
- **Validation & repeatability gate:**
  - `game` ∈ `{"u1", "u2", "u3"}`.
  - `seconds` is a positive integer (reject `bool`).
  - `settings` is a JSON object (`dict`).
  - `frame_ms` contains finite positive numbers with `0 < p50 <= p95 <= p99`.
  - `avg_fps` is finite and `> 0`.
  - `vram_peak_mib` and `stalls_over_40ms` are non-negative integers (reject `bool`).
  - `ended` ∈ `{"ok", "crash"}`.
  - Three consecutive runs on the same machine and settings must agree within **`5.0%`** spread:
    $$\text{spread\_pct} = \frac{\max(\text{avg\_fps}) - \min(\text{avg\_fps})}{\text{mean}(\text{avg\_fps})} \times 100 \le 5.0$$
- **Primary targets:**
  - `crates/runtime/src/benchmark.rs`
  - `crates/runtime/src/pad/mod.rs` (or `crates/runtime/src/pad.rs`)

### 1.2 `#166` — M5 Auto-Tune Cards, Hardware Gates, Dump Checks & Location Fixes

- **Three outcome cards + `"Custom"`:** `app` Settings (2.06) renders `Handheld 30` (`handheld_30`), `Balanced 60` (`balanced_60`), and `Max quality` (`max_quality`) plus `"Custom"`, fed by `crates/core` `tune` (1.27) and `uncharted-run --probe` (3.16).
- **`#171` hardware gates:**
  - Dedicated/available VRAM `< 6144 MiB` (`6 GiB`) disables frame generation (`allow_frame_gen = false`) and 4K choices (`allow_4k = false`).
  - When running on an integrated GPU while a discrete GPU is present, surface a fallback warning (`warn_igpu_fallback = true`).
- **`#172` pre-start header-only dump check (`crates/core/src/dump.rs`, roadmap 1.05):**
  - Refuses wrong CUSA, version `1.02` instead of `1.00`, and Itemzflow SELF/plain headers with plain-language remediation text.
  - Strict M9 privacy invariant: zero game/dump bytes retained or transmitted.
- **`#178` location-based fix toggles:**
  - Combines the `recipe` chapter list with `where.json` (`#168`) so U2 glitch fixes (~15–20 FPS cost) and the Nepal brightness flicker fix enable only where needed.
- **Primary targets:**
  - `crates/core/src/tune.rs`
  - `crates/core/src/dump.rs`

### 1.3 `#165` — Crash Help (`known_issues.json`, `where.json`, `playthrough.jsonl`)

- **`out/where.json` (`crates/runtime/src/savedata.rs`, roadmap 3.06):** Writes save title/subtitle/detail identifying the active chapter with zero game bytes.
- **One-line crash signature (`crates/runtime` `loader` / `uncharted-run`, roadmap 3.16):** Emits a deterministic single-line crash signature for matching.
- **`crates/core/data/known_issues.json` & `crates/core/src/logs.rs` (roadmap 1.26, `#175`):** Expand the stub `KnownIssue` struct (`{id, game, contains, message}`) to include:
  - workaround `toggle`
  - `fixed_in` / `build`
  - `issue_url` / `issue_link`
- **`out/playthrough.jsonl` (`#170`):** Appends structured entries recording build, game, location, preset, and average FPS.
- **Primary targets:**
  - `crates/core/src/logs.rs`
  - `crates/core/data/known_issues.json`
  - `crates/runtime/src/savedata.rs`

### 1.4 `#1022` — Per-Game Save Folder Isolation

- **Legacy provenance:** Tracks per-game save folder isolation carried forward from legacy `uncharted_pc` `#83` (`v0.3.11-linux.184`, commits `590d9cdd` and `3e8d574b`).
- **Contract:** Save directory resolution in `crates/core/src/saves.rs` (`relay_saves_dir` / per-game slot subdirectories) and `crates/runtime/src/savedata.rs` must isolate slots per game (`Game::`, `game.id`, `uncharted-1`/`u1`, `per_game`) rather than writing to a flat, unparameterized `"saves"` directory.
- **Primary targets:**
  - `crates/core/src/saves.rs`
  - `crates/runtime/src/savedata.rs`

---

## 2. Wave 3 — M21 Safe Area, Live Resize, `5120x2160` 5K2K & 4-Way `settings.json` Consolidation (`#433, #436, #158, #921`)

### 2.1 `#433` — M21b GPU Safe-Area HUD, Menu, Pause & Map Anchoring

- **Contract:** 2D HUD, menus, pause screens, and map overlays in `gpu/` UI/post passes anchor to the centered safe-area rectangle computed from `aspect.rs` per game so `6:5`, `3:2`, `16:9`, and `16:10` sit inside the safe area with zero stretch (`docs/resolution.md`).
- **Safe-area math (`compute_safe_area_hud_rect`, default `target_aspect = 16 / 9`):**
  | Surface | Ratio | Mode | Safe Rect `(x, y, w, h)` |
  | --- | --- | --- | --- |
  | `1920x1600` (`6:5`) | `1.200` | `letterbox` | `(0, 260, 1920, 1080)` |
  | `2160x1440` (`3:2`) | `1.500` | `letterbox` | `(0, 112, 2160, 1215)` |
  | `1920x1080` (`16:9`) | `1.778` | `exact` | `(0, 0, 1920, 1080)` |
  | `1280x800` (`16:10`) | `1.600` | `letterbox` | `(0, 40, 1280, 720)` |
  | `5120x2160` (`64:27`) | `2.370` | `pillarbox` | `(640, 0, 3840, 2160)` |
- **Primary targets:**
  - `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`
  - `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`

### 2.2 `#436` — M21e Live Resize & Pixel Fold Cover/Unfold Restart Prompt

- **Contract:** Handle live window resize events and Pixel Fold closed-cover (`2092x1080`) ↔ unfolded (`2208x1840`) transitions across `crates/runtime/src/display.rs` and `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`:
  - Immediate presenter-only rescale (`presenter_rescale_immediate = true` when dimensions change).
  - Prompt the user to restart for a full re-render (`offer_full_rerender_restart = true` when dimensions change).
  - Detect the exact Pixel Fold pair `{(2092, 1080), (2208, 1840)}` regardless of direction.
- **Primary targets:**
  - `crates/runtime/src/display.rs`
  - `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`

### 2.3 `#158` — `5120x2160` (5K2K Ultrawide) Display & Runtime Validation

- **Contract:** Display settings, `crates/core/src/render_size.rs` (roadmap 1.14), `app/src/vm/settings.rs` (roadmap 2.06), and `gpu/shim/bbport_overlay.cpp` must accept `5120x2160` (`BB_GAME_RES` / `BB_RESOLUTION`) without hard-capping width at `3200x1800`.
- **Primary targets:**
  - `app/src/vm/settings.rs`
  - `crates/core/src/render_size.rs`
  - `gpu/shim/bbport_overlay.cpp`

### 2.4 `#921` — Four-Way `settings.json` Atomic Consolidation

- **Problem:** Four separate readers/writers (`crates/core/src/language.rs`, `crates/core/src/launch_settings.rs`, `app/src/settings_store.rs`, and non-atomic `fs::write` in `app/src/settings_file.rs:59`) compete on `settings.json`, and `crates/cli/src/commands.rs` re-parses `button_prompts` instead of reusing `prompts::Choice::from_id`.
- **Target design:**
  - Consolidate read-modify-write persistence in `crates/core` using atomic write-to-`.tmp` + `rename`.
  - Remove non-atomic `fs::write` in `app/src/settings_file.rs` and eliminate duplicate writers across `app/src/settings_file.rs`, `app/src/settings_store.rs`, and `crates/core/src/language.rs`.
  - Reuse `prompts::Choice::from_id` in `crates/cli/src/commands.rs`.
- **Primary targets:**
  - `crates/core/src/launch_settings.rs`
  - `crates/core/src/language.rs`
  - `app/src/settings_store.rs`
  - `app/src/settings_file.rs`
  - `crates/cli/src/commands.rs`

---

## 3. Finding Code Matrix

### 3.1 `tools/check_wave54_benchmark_autotune_crash_and_saves.py`

| Issue | Finding Code | Severity / Trigger |
| --- | --- | --- |
| `#173` | `BENCHMARK_REPORT_MISSING_AT3_FIELDS` | `crates/runtime/src/benchmark.rs` missing `BB_BENCHMARK`, `benchmark.json`, `stalls_over_40ms`, `vram_peak_mib`, or `frame_ms` |
| `#173` | `BENCHMARK_PAD_SCRIPT_MISSING` | Existing `crates/runtime/src/pad/mod.rs` or `crates/runtime/src/pad.rs` lacks `benchmark` / `scripted` camera path hook |
| `#166` | `AUTOTUNE_MISSING_6GB_VRAM_FRAMEGEN_GATE` | `crates/core/src/tune.rs` lacks `6144` / `6 * 1024` / VRAM frame-gen gate |
| `#166` | `AUTOTUNE_MISSING_LOCATION_TOGGLE_HOOK` | `crates/core/src/tune.rs` lacks `where.json` / `location` / `chapter` toggle support |
| `#166` | `DUMP_CHECK_MISSING_102_OR_ITEMZFLOW_REFUSAL` | `crates/core/src/dump.rs` lacks `1.02` or `Itemzflow` refusal coverage |
| `#165` | `KNOWN_ISSUES_STUB_MISSING_TOGGLE_OR_LINK` | `crates/core/src/logs.rs` `KnownIssue` lacks `toggle`, `issue_url`/`issue_link`, or `fixed_in`/`build` |
| `#165` | `SAVEDATA_MISSING_WHERE_JSON_WRITER` | `crates/runtime/src/savedata.rs` lacks `where.json` writer |
| `#1022` | `FLAT_SHARED_SAVE_FOLDER_WITHOUT_PER_GAME_SUBDIR` | `crates/core/src/saves.rs` lacks per-game save folder isolation markers |

### 3.2 `tools/check_wave54_m21_safe_area_resize_and_settings_json.py`

| Issue | Finding Code | Severity / Trigger |
| --- | --- | --- |
| `#433` | `M21B_GPU_HUD_SAFE_AREA_ANCHOR_MISSING` | `vk_presenter.cpp` / `scene_resolution.h` lack `safe_area` / `hud_safe_rect` anchoring |
| `#436` | `M21E_RESIZE_RESTART_PROMPT_OR_RESCALE_MISSING` | `display.rs` / `vk_presenter.cpp` lack `restart` prompt paired with `rescale` / `ResizeMonitor` |
| `#158` | `DISPLAY_5120X2160_CAPPED_OR_MISSING` | Present display/runtime file lacks `5120` / `5120x2160` support or hard-caps width at `3200` |
| `#921` | `SETTINGS_FILE_NON_ATOMIC_FS_WRITE` | `app/src/settings_file.rs` uses `fs::write(` without `.tmp`/`rename` or `uncharted_core` delegation |
| `#921` | `DUPLICATE_SETTINGS_JSON_WRITERS` | `>= 2` files among `settings_file.rs`, `settings_store.rs`, `language.rs` independently write `settings.json` |
| `#921` | `CLI_DUPLICATE_BUTTON_PROMPTS_PARSER` | `crates/cli/src/commands.rs` mentions `button_prompts` without `Choice::from_id` |
