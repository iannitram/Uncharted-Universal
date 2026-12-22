# Wave 55 Plan — U2 Train Physics, Campaign Rendering, `videodec2`, FSR/TAA, and Overlay Localization

> **Train / Branch:** Wave Train 25 (`swarm/wave55-roadmap-build-train`, stacked on `swarm/wave54-roadmap-build-train` @ `d04c91d59d13e08670bb31d77e127ce2d5dd1595`, PR `#1172`).
>
> **License:** `GPL-2.0-only`. Zero copyrighted game assets or title IDs permitted anywhere in docs, scripts, fixtures, or commits.
>
> **Scope (12 issues across Neon Waves 2–3):**
> - **Wave 2 (`tools/check_wave55_u2_train_physics_streaming_and_pad_menu.py`):** `#115`, `#117`, `#109`, `#624`, `#167`
> - **Wave 3 (`tools/check_wave55_campaign_rendering_videodec_fsr_and_ru.py`):** `#144`, `#129`, `#128`, `#63`, `#64`, `#108`, `#70`

---

## 1. Wave 2 — U2 Train Performance, 30 Hz Physics, Streaming Soak, Windows Driver Hygiene, and Pad Menu

### 1.1 `#115` — U2 Jungle Train Performance (`~23 FPS` vs `45–60 FPS` elsewhere)
- **Target Modules:** `gpu/shadps4/video_core/buffer_cache/`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`, `crates/runtime/src/thread.rs` (roadmap 3.13), `tools/soak.sh`, `tools/ab.sh`.
- **Failure Mechanism:** Sustained frame-time collapse on the moving jungle train chapter at default `1080p` settings (~`23 FPS` average) compared against `45–60 FPS` baseline in adjacent U2 chapters. Likely contributors are draw-submission overhead, synchronous buffer/image readbacks, or CPU guest-thread waits.
- **Telemetry Schema (`audit_u2_jungle_train_perf`):**
  ```json
  {
    "resolution": "1080p",
    "default_settings": true,
    "frame_stats_env": "BB_FRAME_STATS=1",
    "before_avg_fps": 23.0,
    "after_avg_fps": 28.5,
    "before_p1_low_fps": 17.0,
    "after_p1_low_fps": 22.0,
    "baseline_other_chapters_fps": 50.0,
    "after_other_chapters_fps": 49.5,
    "bottleneck": {
      "draw_count": 1420,
      "buffer_or_image_readbacks": 18,
      "cpu_thread_waits": 4,
      "component": "buffer_cache"
    },
    "same_machine": true,
    "harness": "tools/ab.sh"
  }
  ```
- **Acceptance Gates:**
  - `before_avg_fps`, `after_avg_fps`, `before_p1_low_fps`, `after_p1_low_fps`, `baseline_other_chapters_fps`, `after_other_chapters_fps` must all be finite positive numbers (non-bool).
  - Named bottleneck attribution (`draw_count`, `buffer_or_image_readbacks`, `cpu_thread_waits`, and component in `buffer_cache`, `vk_rasterizer.cpp`, or `crates/runtime::thread`).
  - `after_avg_fps >= before_avg_fps * 1.20` (`>= 20%` gain on the same machine).
  - `after_p1_low_fps >= before_p1_low_fps` (no p1-low regression).
  - `after_other_chapters_fps >= baseline_other_chapters_fps * 0.98` (no loss elsewhere in Uncharted 2).

### 1.2 `#117` — Steam Deck 30 Hz Jump Velocity Anomaly
- **Target Modules:** `crates/runtime/src/time.rs` (roadmap 3.02), `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`.
- **Failure Mechanism:** At `vblank_hz == 30` in Steam Deck Gaming Mode, traversal jumps (`rock_to_rope`, `box_climb`) exhibit abnormal vertical/horizontal launch velocity spikes across U1 and U2, correlated with guest frame-time deltas or raycaster copy timing (`BB_READBACKS`).
- **Telemetry Schema (`audit_steam_deck_jump_velocity`):**
  - Requires `vblank_hz == 30`.
  - Requires per-title (`u1`, `u2`) and per-scenario (`rock_to_rope`, `box_climb`) replay counts with `attempts >= 20`.
  - Passes when either:
    - `abnormal_launch_count == 0` with aligned `BB_READBACKS` / `crates/runtime::time` / `buffer_cache.cpp` raycaster-copy marker, OR
    - Explicit bisected `culprit_commit` (40-hex SHA referencing `#87` or `#133`) plus integer `followup_fix_issue`.

### 1.3 `#109` — U2 `iSubMesh < m_numSubMeshInstances` Streaming Assertion Soak
- **Target Modules:** `crates/runtime/src/memory/` (roadmap 3.12, formerly `runtime_memory.c`), `crates/runtime/src/loader/` (roadmap 3.16, formerly `src/probe.c`), `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`.
- **Failure Mechanism:** Assertion crash `iSubMesh < m_numSubMeshInstances` during asset streaming at `60 Hz` (`vblank_hz == 60`). Masking or deleting the assertion hides EOP/resource-lifetime memory corruption.
- **Telemetry Schema (`audit_u2_streaming_submesh_soak`):**
  - Requires **both** `cold_shader_cache` and `warm_shader_cache` runs with `vblank_hz == 60`, `duration_seconds >= 1800` each, `assertion_failures == 0`, `save_load_cycles >= 1`, `regional_revisions_checked >= 1`.
  - Requires explicit `root_cause_component` referencing one of `runtime_memory.c`, `crates/runtime::memory`, `probe.c`, `crates/runtime::loader`, or `buffer_cache.cpp`.
  - **Hard Fail:** `assert_suppressed == true` OR any supplied diff hunk that removes/comments out `iSubMesh < m_numSubMeshInstances`.

### 1.4 `#624` — Windows `live-controllers` ViGEmBus Installer Hygiene
- **Target Modules:** Windows controller test harness and CI/developer automation docs.
- **Failure Mechanism:** Automated scripts invoking `pip install vgamepad` or launching elevated MSI installers hang headless runners with `consent.exe` / `msiexec.exe` prompts and leave open `MsiInstaller` Event ID `1040` transactions and `pip-install-*` `vigem` temp directories.
- **Contract (`audit_vigembus_installer_hygiene`):**
  - Automated step commands must NOT contain `pip install vgamepad` or `msiexec`.
  - Requires pre-flight `sc query ViGEmBus`; if error `1060` / missing driver, step status MUST be `"blocked_missing_owner_driver"`.
  - `msi_event_1040_count == msi_event_1042_count` (zero unmatched transactions).
  - Zero lingering `msiexec.exe` or `consent.exe` processes.
  - Zero leftover `pip-install-*` `vigem` temp directories.

### 1.5 `#167` — Full-Screen Game Mode Controller Menu (`after-1.0`)
- **Target Modules:** `gpu/shim/bbport_overlay.cpp`, `crates/runtime/src/pad/`, `crates/core/src/saves.rs` (roadmap 1.17).
- **Scope Boundary:** `SPEC.md` classifies full-screen Game Mode menu under `Won't` for `1.0`. Must have `target_milestone == "After 1.0"` unless `spec_amended_first == True`.
- **Required Controller-Only Capabilities (all 6):**
  1. `resume_quit_switch_u1_u2_u3`
  2. `saves_relay_backup_ps4_import`
  3. `trophies_page`
  4. `live_quick_settings_three_cards`
  5. `sdl3_gyro_aim_u1_u2_u3`
  6. `opt_in_dualsense_triggers_haptics_lightbar`

---

## 2. Wave 3 — Campaign Rendering, `videodec2`, FSR/TAA, and Overlay Russian Localization

### 2.1 `#144` — U2 RDNA 2 / RDNA 4 Black Weapons
- **Target Modules:** `gpu/shadps4/shader_recompiler/`, `gpu/shadps4/video_core/`.
- **Hardware Matrix:** RDNA 2 (`RX 6600`) and RDNA 4 (`RX 9070 XT`).
- **Acceptance Gate (`audit_u2_rdna_black_weapons`):** Either a verified RenderDoc weapon-draw shader/material fix on RDNA 2+ (`status == "fixed_verified"`) OR confirmed duplicate linkage to `#130` with upstream `Supermedo/uncharted_pc#363` cross-referenced (`status == "duplicate_of_130"`).

### 2.2 `#129` — U2 / U3 Aim & Zoom Depth-of-Field Blur
- **Target Modules:** `crates/core/src/run_env.rs` (roadmap 1.15), `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `gpu/shadps4/video_core/texture_cache/`.
- **Hardware Matrix:** Radeon 780M Desktop Mode.
- **Sweep Contract (`audit_u2_u3_aim_dof_blur`):**
  - Covers all 4 combinations of `(BB_TINY_READBACK, BB_READBACK_SMALL_BUFFERS)` in `{(0,0), (1,0), (0,1), (1,1)}`.
  - Requires either a clean knob combination wired into `crates/core::run_env` with unit test coverage OR a frame-captured stale-depth fix in `buffer_cache.cpp` / `texture_cache/`.
  - Requires explicit U3 disposition: `"shared_fix"` or `"split_followup_issue"` (with integer `u3_followup_issue`).

### 2.3 `#128` — U1 Ch. 2/6/14 Blue Textures & Post-Ch. 6 Lower-Half Motion Stripes
- **Target Modules:** `gpu/shadps4/video_core/texture_cache/`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`.
- **Acceptance Gate (`audit_u1_blue_textures_and_stripes`):**
  - Captures `image_format`, `swizzle`, and `ExpandImage` copy initialization for chapters 2, 6, and 14 on Radeon 780M RADV.
  - `new_format_warnings == 0` and `game_assets_committed == False`.
  - Explicit disposition of post-Ch. 6 lower-half motion stripes: `"fixed_same_cause"` or `"split_followup_issue"` (with integer `stripes_followup_issue`).

### 2.4 `#63` — Early-U3 Missing Climbable Geometry (Blocks `#78`)
- **Target Modules:** `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/vector_memory.cpp`.
- **Acceptance Gate (`audit_u3_missing_geometry_cross_vendor`):**
  - Requires hardware traces from **both** `amd` and `nvidia` vendors, each including `aa_off_comparison == True`, non-empty `diagnostic_log_summary`, and `game_assets_committed == False`.

### 2.5 `#64` — U3 `videodec2` 60 Hz Cutscene Freeze (Blocks `#78`)
- **Target Modules:** `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp`.
- **Acceptance Gate (`audit_u3_videodec2_60hz_cutscenes`):**
  - `cutscenes_tested >= 2`, `vblank_hz == 60`.
  - `pause_resume_tested == True`, `scene_change_tested == True`.
  - `max_av_drift_ms <= 50.0` (finite, non-negative).
  - `video_freeze_stalls == 0` while audio advances.
  - `explicit_guest_error_codes == True` (decode errors propagate guest error codes instead of stalling or crashing).

### 2.6 `#108` — Oct 19 FSR 3.1 / TAA Ghosting Tracker
- **Target Modules:** GPU upscaler device allow-list and TAA configuration.
- **Acceptance Gate (`audit_oct19_fsr_taa_tracker`):**
  - Allow-list verification for both `RADV PHOENIX` and `RADV STRIX_HALO`.
  - U3 TAA ghosting sweep run with `fsr_enabled == False` and matching separation-sweep methodology.
  - Parked outdoor separation-cap save status recorded.
  - Upstream follow-up PR `#40` tracked.

### 2.7 `#70` — `bbport_overlay.cpp` Russian Localization Hygiene
- **Target Modules:** `gpu/shim/bbport_overlay.cpp`.
- **Contract (`audit_bbport_overlay_russian_literals`):**
  - Scans ImGui widget calls (`ImGui::Checkbox`, `ImGui::BeginCombo`, `ImGui::Text`, `ImGui::TextWrapped`, `ImGui::Button`, `ImGui::SeparatorText`, `ImGui::SliderFloat`, `ImGui::RadioButton`).
  - Flags any user-visible English menu literal from the tracked unlocalized list (FSR 4 checkboxes, `"Preset"`, TAA text, `"Sharpening (RCAS)"`, `"Output resolution"`, `"Live resolution changes"`, `"Apply and restart the game"`, `"Other"`, `"FPS counter in the corner"`) that is NOT wrapped in `T("en", "ru")`.
  - Enforces exact `%` printf format-specifier sequence parity between the `en` and `ru` strings inside every `T(en, ru)` call.
  - Enforces a stable `###id` suffix on stateful widgets (`ImGui::Begin`, `ImGui::Checkbox`, `ImGui::BeginCombo`, `ImGui::SliderFloat`, `ImGui::Button`) so `bbport.ini` keys never change between `BB_LANGUAGE=1` and `BB_LANGUAGE=8`.
