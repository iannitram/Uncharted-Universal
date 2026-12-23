# M21b GPU Safe-Area Anchoring, M21e Live Resize / Fold-Unfold & 5K2K Display Plan

> **Wave Train 17 — Wave 4** (`#433`, `#436`, `#158`)
> Base branch context: `swarm/wave46-roadmap-build-train` @ `3ef278eba77552e9cc27cc93d342ee531421edf6` (PR `#1164`).
> Companion auditor: `tools/check_m21_gpu_safe_area_and_resize.py` | Unit tests: `tests/test_wave47_m21_gpu_safe_area_and_resize.py`.

## 1. M21b — GPU Safe-Area HUD, Menus, Pause & Map Anchoring (`#433`)

### Verified Repository State
- `crates/core/src/aspect.rs` (introduced in commit `97b6c817`): defines the pure 16:9 safe-area math (`aspect::safe_area`) and `NATIVE_TOLERANCE_PERCENT` (1%).
- `crates/runtime/src/display.rs` (updated in commit `9a188743`, `Refs #433`): exposes `uncharted_runtime_safe_area(width, height) -> RuntimeRect` with verified unit tests for:
  - `2208x1840` (`6:5`, Pixel Fold unfolded) → `RuntimeRect { x: 0, y: 299, width: 2208, height: 1242 }`
  - `2266x1488` (`~3:2`, iPad mini) → `RuntimeRect { x: 0, y: 107, width: 2266, height: 1274 }`
  - `2160x1440` (exact `3:2`) → `RuntimeRect { x: 0, y: 112, width: 2160, height: 1215 }`
  - `1920x1080` (`16:9`) → `RuntimeRect { x: 0, y: 0, width: 1920, height: 1080 }`
  - `2560x1600` (`16:10`) → `RuntimeRect { x: 0, y: 80, width: 2560, height: 1440 }`
  - `2092x1080` (`17.4:9`, Pixel Fold cover) → `RuntimeRect { x: 86, y: 0, width: 1920, height: 1080 }`
  - Zero dimensions → `RuntimeRect::default()` without panicking.
- `gpu/shadps4/video_core/renderer_vulkan/ui_composition.h` (updated in commits `9a188743` and `3a154def`): provides `SafeRect`, `Transform`, `IsSixteenByNine`, and `UiComposition::Anchor` to anchor 16:9 HUD, menus, pause, and map coordinates inside the centered 16:9 safe area without stretch.
- `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` & `vk_rasterizer.h`: consumes `bbgpu_safe_area(redirect.width, redirect.height)` in `BeginRenderingFull`, computes `target_scale` and `target_offset`, preserves them in `begin_memo`, and applies both in `DrawRecord`, `DrawIndirectRecord`, and `UpdateViewportScissorState` (viewports and scissors).
- `gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp`: `RunUiOnly` fits the UI blit using `bbgpu_movie_fit_rect` and clears bars to opaque black when offset/cropped.
- `docs/resolution.md` and `tests/test_ui_composition.cpp`: document and assert the anchored safe-area math across `6:5`, `3:2`, `16:9`, `16:10`, and `17.4:9`.

### Target 2D Safe-Area Matrix (Zero Stretch)

| Profile | Surface Size | Cutout Insets `(L, T, R, B)` | Mode | Safe-Area Rect `(x, y, w, h)` | Uniform Scale vs `1920x1080` |
| --- | --- | --- | --- | --- | --- |
| Pixel Fold unfolded (`6:5`) | `2208x1840` | `(0, 0, 0, 0)` | `letterbox` | `(0, 299, 2208, 1242)` | `1.1500x` |
| Exact `3:2` | `2160x1440` | `(0, 0, 0, 0)` | `letterbox` | `(0, 112, 2160, 1215)` | `1.1250x` |
| iPad mini (`~3:2`) | `2266x1488` | `(0, 0, 0, 0)` | `letterbox` | `(0, 107, 2266, 1274)` | `1.1802x` |
| Standard `16:9` | `1920x1080` | `(0, 0, 0, 0)` | `exact` | `(0, 0, 1920, 1080)` | `1.0000x` |
| Handheld / Laptop `16:10` | `2560x1600` | `(0, 0, 0, 0)` | `letterbox` | `(0, 80, 2560, 1440)` | `1.3333x` |
| Pixel Fold cover (`17.4:9`) | `2092x1080` | `(0, 0, 0, 0)` | `pillarbox` | `(86, 0, 1920, 1080)` | `1.0000x` |
| 5K2K Ultrawide (`64:27` / `21:9`) | `5120x2160` | `(0, 0, 0, 0)` | `pillarbox` | `(640, 0, 3840, 2160)` | `2.0000x` |

### Remaining Closure Work for `#433`
1. Propagate optional Android/display cutout insets `(left, top, right, bottom)` into `bbgpu_safe_area` / `uncharted_runtime_safe_area` so notched or camera-hole surfaces clamp the usable bounds before centering the 16:9 HUD rect.
2. Extend `tests/test_ui_composition.cpp` to also assert `5120x2160` (`640, 0, 3840, 2160`).
3. Verify on-device screenshots (owner-device gate: `needs-owner-device`) for HUD, menus, pause, and map at `6:5`, `3:2`, `16:9`, and `16:10`.

## 2. M21e — Live Window Resize & Pixel Fold Cover/Unfold Transitions (`#436`)

### Problem Statement
The game engine allocates render targets at startup for a fixed guest resolution. Live desktop window resizing and Pixel Fold hinge transitions between the closed cover display (`2092x1080`, `~17.4:9`, `2,259,360` px) and the unfolded inner display (`2208x1840`, `6:5`, `4,062,720` px) change both the aspect class and the pixel budget (`1.798x` increase).

### Two-Phase Transition Architecture
1. **Immediate Presenter-Only Rescale (Frame N):**
   - `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp` detects the swapchain extent change / `VK_ERROR_OUT_OF_DATE_KHR` and recreates only the swapchain and presenter viewport/scissor without stalling or reallocating guest render targets.
   - `crates/runtime/src/display.rs` recomputes `uncharted_runtime_safe_area(next_w, next_h)` so the 2D HUD/menu anchor tracks the new surface immediately.
   - Presenter scale factors:
     - `presenter_scale_x = next_w / prev_w`
     - `presenter_scale_y = next_h / prev_h`
   - For Pixel Fold `2092x1080` → `2208x1840`:
     - `presenter_scale_x = 2208 / 2092 ≈ 1.0554`
     - `presenter_scale_y = 1840 / 1080 ≈ 1.7037`
     - New safe area: `(0, 299, 2208, 1242)` (letterboxed `16:9`).
2. **Debounced `needs_restart` Prompt (Full Target Re-Allocation):**
   - A resize transition sets `needs_restart = true` when either:
     - The aspect ratio class changes (e.g., wide `> 16:9` ↔ narrow `< 16:9`, or relative aspect delta `> 5%`), **or**
     - The pixel budget ratio `max(prev_px, next_px) / min(prev_px, next_px) >= 1.25`.
   - Debounce resize events (e.g., `300 ms`) during continuous window dragging so the prompt only fires once the user settles on a new size.
   - `android/apk/src/display.rs` handles Android configuration/surface resize notifications and surfaces the `needs_restart` banner without losing save state.

### Remaining Closure Work for `#436`
1. Wire a single `needs_restart` flag/callback from `crates/runtime/src/display.rs` and `vk_presenter.cpp` to the launcher/overlay UI.
2. Add debounce timer logic in `android/apk/src/display.rs` and desktop resize observers.
3. Validate live cover → unfold → cover transitions on a physical Pixel Fold (`needs-owner-device`).

## 3. 5K2K Ultrawide (`5120x2160`) Display Validation (`#158`)

### Context & Constraints
- `#158` is labeled `after-1.0` (upstream `Supermedo/uncharted_pc#664`): many 40-inch 5K2K ultrawide monitors run natively at `5120x2160` (`64:27`, `21:9` class, `11,059,200` px).
- `app/src/vm/settings.rs` (`RESOLUTIONS`) and `BB_RESOLUTION=5120x2160` govern launcher selection, while `crates/core/src/render_size.rs` validates supported guest dimensions and `gpu/shim/bbport_overlay.cpp` presents the in-game settings UI.

### Validation Checklist for `#158`
1. **Launcher UI:** Confirm `5120x2160` appears in `RESOLUTIONS` in `app/src/vm/settings.rs` and writes `BB_RESOLUTION=5120x2160` (plus matching `BB_GAME_RES`).
2. **Core Render-Size Validation:** Confirm `crates/core/src/render_size.rs` accepts `5120x2160` without clamping down to `3200x1800` or `3840x2160`.
3. **In-Game Overlay:** Confirm `gpu/shim/bbport_overlay.cpp` displays/preserves `5120x2160` rather than resetting to a hardcoded smaller list.
4. **Safe-Area Behavior:** At `5120x2160`, the 3D scene renders across the full `64:27` frame while the 16:9 HUD/menu safe area centers at `(640, 0, 3840, 2160)` (`2.0x` uniform scale vs `1920x1080`, zero stretch).
5. **Hardware Sign-Off:** Launch Uncharted 2 chapter 2 at `5120x2160` on RTX 3090 Ti (Windows) and Linux handheld, confirming the render size in the runtime log.

## 4. Verification Status & Caveats
- Exact safe-area integer math matches `crates/runtime/src/display.rs` tests from commit `9a188743` and `gpu/shadps4/video_core/renderer_vulkan/ui_composition.h`.
- Run `python3 tools/check_m21_gpu_safe_area_and_resize.py --root . --json` for read-only status reporting (exits `0`), or with `--strict` to enforce zero open gaps (exits `1` when gaps remain).
- Live repo inspection in this sandbox was performed via GitHub MCP REST commit/issue history (`search_code` hit rate limit); run the auditor directly against a local checkout in CI to confirm exact line-level presence of every marker.
