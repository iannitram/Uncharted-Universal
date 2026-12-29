# Render resolution and ultrawide

How the port renders above 1080p, how the games' size and aspect ratio are changed, and how
the speaker layout reaches the games. The Windows native loader can choose a render size at
startup. The variables below also support explicit settings.

## Automatic sizing (M21a)

The native loader (`uncharted-run` and `bb-probe`) asks SDL for the game's initial window size in
pixels before constructing the Vulkan presenter. Fullscreen uses the display's pixels. An explicit
`BB_WINDOW_SIZE` sets the initial windowed size. The default window follows the primary display's
aspect and fits inside its usable area and the previous 1920x1080 initial size.

`crates/core` uses the window's aspect to select an aligned render size. A `BB_RESOLUTION` value
requests a preferred size through the same checks. The loader checks the rounded render-heap
growth against the executable's GPU arena, which must stay below 4096 MiB, and the available
direct memory. It also uses the established pixel limits of 2880x1620 for Uncharted 1 (or an
unspecified game) and 3200x1800 for Uncharted 2 and 3. If the requested size exceeds a limit,
the render size shrinks along the same aspect. The selected dimensions drive the game's display
block, Vulkan's scene and movie inputs, and the memory sizes.

An explicit `BB_GAME_RES`, including `1920x1080`, takes precedence. The compatibility options
`BB_RENDER_RES`, `BB_RENDER_720P` and `--patches` use their existing launch paths. Automatic sizing
is a startup decision. The presenter fits the chosen render to later window sizes.

Automated coverage uses synthetic windows and boot images for 6:5, about 3:2, 16:9, 16:10, and the
Fold cover aspect. Real-game visuals, HUD, FOV, movies, resize behavior and upscalers still need
their M21 checks. Projector and Strix Halo gameplay checks are `needs-owner-device`.

Automatic growth beyond the original movie frame size requires all three known movie operations: allocation/stride, initial offset and decode-size check. An incomplete pattern leaves the image unchanged and uses the existing fallback. Malformed `BB_RESOLUTION` preferences fall back to measured window dimensions.

## Render resolution (`BB_GAME_RES=WxH`)

The three games draw at a fixed 1920x1080. Their renderer reads one display configuration
block (width, height, aspect, a few tile counts) that a startup function fills with
constants. `crates/runtime/src/display.rs` finds that function by its code in every executable
(1.00 and 1.02 of Uncharted 1, 2 and 3) and rewrites the immediates, so the game allocates
and renders everything at the new size. Output is a real higher resolution, not an enlarged
1080p picture. Checked on Uncharted 2 1.02 at 2560x1440 against the same scene at 1080p
scaled to a 2560x1440 window: edges, rope and cloth are sharp where the scaled picture is
soft.

What had to follow the size:

- **GPU memory budget.** The game keeps a table of its memory pools in module data (entries of
  id, type, size). It checks that each type adds up to a constant. The render target heaps
  are entry 133 (497 MiB, 561 in Uncharted 3) and entry 132 (140 MiB) of type 6, inside the
  GPU pool (entry 3 of type 2, 2988 MiB), whose total is validated against `0x120000000`.
  The launcher computes how much each render target heap grows from the pixel count
  (`BB_GAME_RT_MB`, `BB_GAME_RT2_MB`), gives up the pool's unreserved remainder
  (`BB_GAME_FREE_MB`, entry 14) if needed, and raises the direct memory the same amount
  (`BB_DMEM_MB`). `display.rs` applies the amounts to the table and the constant.
- **A 4 GiB limit.** The pool is one arena whose size the game stores in 32 bits. At 1440p
  the heaps need about 720 MiB (497 plus about 215). At 4K they would need about 1400 MiB and
  250 MiB more in the second heap, and the pool cannot grow that far (see Limits).
- **Movies.** The movie player gives the decoder four 4 MiB frame buffers and the games read
  decoded frames at their display size. `BB_GAME_MOVIE_MB` enlarges the slots and the check on
  their size (a masked search finds the five places in each executable), the HLE decoder
  (`videodec2_impl.cpp`) scales each frame into a canvas of the display size with the movie's
  shape kept (bars on ultrawide), and the compose compute shader's constants (1/1920,
  1/1088) are rewritten to 1/W, 1/H when the SPIR-V is built (`vk_shader_util.cpp`). The
  chroma plane follows luma rows padded to 64.

Variables (all optional, the launcher fills the amounts):

| Variable | Meaning |
|---|---|
| `BB_GAME_RES=WxH` | render and display size |
| `BB_GAME_RT_MB`, `BB_GAME_RT2_MB`, `BB_GAME_FREE_MB`, `BB_DMEM_MB` | memory budget (see above) |
| `BB_GAME_MOVIE_MB` | movie frame buffer slot size, a multiple of 2 |
| `BB_GAME_SKIP=0x38,0x18` | display configuration fields to leave at 1920x1080 (diagnosis) |

Tests: the `display` unit tests in `crates/runtime/src/display.rs` (patch on a synthetic image) and
`crates/runtime/tests/display_env.rs` (display memory budget, launcher sizes).

## Ultrawide

`BB_GAME_RES` with a wider shape, for example `2560x1080` or `3440x1440`, also writes the
aspect ratio the game uses for its projection. The 3D view widens (more at the sides, the
vertical field of view is kept) and does not stretch. Menus keep their 16:9 layout in the
middle with the backdrop filling the width. Movies play with bars at the sides. The launcher
picks the width from a height and a shape (16:9, 21:9, 32:9) or follows the window or screen.

For 2D HUD, menus, pause, and map passes redirected in `gpu/` (`M21b`), `bbgpu_safe_area`
(matching `uncharted_runtime_safe_area` / `aspect::safe_area`) computes the centered 16:9
safe-area rectangle inside the output frame. `UiComposition::Anchor` and `Rasterizer` anchor
16:9 UI viewports, scissors, and screen-space push constants into that safe area without
stretching across 6:5, 3:2, 16:9, 16:10, and 17.4:9.

## Limits

- Checked on Uncharted 2 1.02: 2560x1440, 2880x1620, 3200x1800 and 3440x1440 render correctly,
  3840x2160 does not start. At 4K the render target heaps need more than the 4 GiB arena
  leaves (the texture heap would have to shrink by over 500 MiB, and the movie player's
  memory check then fails). The launcher stops at 5.8 million pixels (3200x1800). Raising it
  needs the arena's 32-bit size handled in the game's code.
- Uncharted 1 and 3 were checked at 2560x1440 (U1: menus, the opening movie and cutscenes;
  U3: the pub fight; U3 also at 3200x1800 and 3840x1620) and 1.00 only at the title menu of U2.
  One white blob appeared on a character in the 3840x1620 U3 shot (a flash like the one in the
  README's known problems, not confirmed as resolution related).
- Fixed-size effects of the games (bloom radii, shadow maps) do not grow with the picture.
- Movies were played at 2560x1440, 3440x1440 and (Uncharted 1, opening movie and cutscenes) 3200x1800.

## 5K2K Ultrawide, M21e Live Resize, and Pixel Fold Transitions (#158, #436)

- **5K2K Ultrawide (`5120x2160`, 21:9 / 64:27):** tracked post-1.0 under `#158`. Internal render resolution remains capped below the 32-bit 4 GiB GPU arena ceiling (output scales/fits to `5120x2160` with Hor+ 3D projection, centered 16:9 HUD safe area via `bbgpu_safe_area`, and pillarboxed pre-rendered movies).
- **M21e Live Presenter Resize & Debounced Restart Prompt:** window and fold/unfold resize events are tracked by `ResizeMonitor::observe_extent` in `crates/runtime/src/display.rs` and `aspect::resize_needs_restart` in `crates/core/src/aspect.rs`. Minor size changes refit the presenter live; aspect-ratio or render-budget crossings show a debounced restart prompt so the player can apply new `BB_GAME_RES` memory allocations cleanly.
- **Pixel Fold Inside/Outside Transitions (`#436`, `#536`, `#537`):** Android thin APKs detect live transitions between the inside unfolded display (`2208x1840`, 6:5) and outside cover display (`2092x1080` / `1080x2092`, ~17.4:9), updating safe-area anchoring and aspect math without stretching.

