# Wave 67 Neon Plan — Waves 2–3 (14 Issues)

Scope: engineering and verification blueprint for **Neon** Waves 2–3 of Wave Train 37 (`Wave 67`) on `iannitram/Uncharted-Universal`, covering **14 issues** (Wave 2: `#430, #191, #140, #112, #111, #157, #130`; Wave 3: `#154, #115, #117, #109, #158, #624, #167`).

All paths and symbols below are verified against live commits and tree listings on `iannitram/Uncharted-Universal`. Automated static/fixture audits run without game dumps or elevated driver installs; hardware-dependent acceptance remains explicitly gated as `needs-owner-device`.

## Wave 2 — Sniper Gate-Hold, Readbacks, VRAM, Flip Locks, Pacing, and NaN Guard

| Issue | Theme | Verified Live Modules | Static / Fixture Auditor | Remaining Hardware Gate |
| --- | --- | --- | --- | --- |
| `#430` | U2 Ch. 22 Monastery sniper gate-hold & spawn fix | `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs` | `check_issue_430` verifies all 1.00/1.02 gate open/close/animate hook registrations and non-empty `u2sniper.rs` | Play U2 Monastery bridge wave on device (`needs-owner-device`) |
| `#191` | U3 `BB_TINY_READBACK` & `BB_READBACK_SMALL_BUFFERS` cost | `gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shim/bbport_toggles.h` | `check_issue_191` verifies `ReadbackImageToHost` zero-size guard, `TextureCache::TinyReadback`, and explicit `BB_TINY_READBACK` gating | 3-run A/B (FPS, 1% low, p99, aim blur, weapon textures) on handheld + desktop (`needs-owner-device`) |
| `#140` | Small-card VRAM budget & buffer-arena probation | `gpu/shadps4/video_core/renderer_vulkan/vk_vram.h`, `gpu/shadps4/video_core/buffer_cache/arena_probation.h`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `crates/core/src/tune.rs` | `check_issue_140` verifies `AllocateImageWithFallback`, `ImageAllocPolicy`, `Reclaim`, `RelaxedBudget`, `HostFallback`, and `DeferGuestCopy` | Measure 540p/720p VRAM usage on Radeon 780M (`needs-owner-device`) |
| `#112` | U2 freezes at deaths, cutscenes, tower puzzles (flip/GPU locks) | `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `check_issue_112` verifies presenter uses shared `ReadbackImageToHost` and rasterizer drains draw pipe before `PopPendingOperations()` | 30-min U2 soak at 60 Hz with deaths, reloads, and cutscene skips (`needs-owner-device`) |
| `#111` | U3 & U1 Ch. 3 bouncing/sinking characters vs. readback pacing | `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `check_issue_111` verifies `ProcessDownloadImages`, `BB_GC_PRESSURE_PERCENT`, `NoteSmallWrittenBuffers`, and `BB_COPY64_EOP_READBACK` | Replay U3 Ch. 2/3 & U1 Ch. 3 at 30/60 Hz (Mailbox & FIFO) (`needs-owner-device`) |
| `#157` | U2 Ch. 2 jungle glitch-fix FPS cost & profile bounds | `gpu/shim/bbgpu.cpp`, `crates/core/src/profile.rs` | `check_issue_157` verifies `ActiveRenderSize` uses shared `BbRenderSizeParse::ParseResolution` and `profile.rs` exposes host detection helpers | Profile `BB_FRAME_STATS=1` on/off on AMD handheld (`needs-owner-device`) |
| `#130` | `U-BLACKPIX` black pixel mass on kills / treasure pickups | `gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp`, `gpu/shim/bbport_nan_guard.h`, `gpu/third_party/sirit/include/sirit/sirit.h` | `check_issue_130` verifies `BbNanGuard::ExportNanGuard()`, `OpIsNan` before `OpFClamp`, and `65504.0f` mode-2 limit | Reproduce kill + treasure pickup across U1/U2/U3 on Radeon 780M (`needs-owner-device`) |

### Wave 2 Invariants & Key Findings

1. **`#430` (Monastery Gate Hooks):** Hook registration in `crates/runtime/src/pad/hooks.rs` was corrected in commit `2b0cf9f3` so both 1.00 and 1.02 gate open/close signatures dispatch to `super::u2sniper::{gate_on_100, gate_off_100, gate_on_102, gate_off_102}` alongside `animate_100`.
2. **`#191` (Explicit Readback Gating):** `TextureCache::TinyReadback` reads `BB_TINY_READBACK` (off unless `'1'`). Because `BB_READBACK_SMALL_BUFFERS` historically defaulted on when unset, measurement runs must set `BB_READBACK_SMALL_BUFFERS=0` explicitly for the off baseline until defaults are finalized.
3. **`#140` (VRAM Fallback Ordering):** `Vulkan::Vram::AllocateImageWithFallback` enforces a deterministic sequence: direct allocation → reclaim (non-aggressive then aggressive) → explicit-legacy abort → relaxed budget → host fallback → failure. `arena_probation.h` tracks deferred unmap safety.
4. **`#112` (Readback & Pipe Ordering):** `DumpRaw` in `vk_presenter.cpp` delegates to `ReadbackImageToHost` (copy into host VMA buffer, barrier, deferred priority op) instead of duplicating inline VMA teardown logic. `vk_rasterizer.cpp` calls `DrainDrawPipe` prior to `scheduler.PopPendingOperations()` on unpipelined draws.
5. **`#111` (Readback & GC Pressure):** On < 8 GB GPUs, `BB_GC_PRESSURE_PERCENT` raises the pressure threshold to avoid thrashing active scene textures every 5 s while `NoteSmallWrittenBuffers` + `BB_COPY64_EOP_READBACK` pace scalar-copy visibility.
6. **`#157` (Resolution & Profile Hygiene):** `bbgpu.cpp` shares `BbRenderSizeParse::ParseResolution` for `BB_GAME_RES` and `BB_WINDOW_SIZE`. `crates/core/src/profile.rs` isolates Linux `/proc/cpuinfo` and `/etc/os-release` detection in `detect_host`.
7. **`#130` (NaN Guard Ordering):** `spirv_emit_context.cpp` applies `OpSelect(OpIsNan, 0.0, value)` *before* `OpFClamp` (mode 2 clamps `+-Inf` to `+-65504.0f`) because `OpFClamp` can return either bound for NaN inputs.

## Wave 3 — Flashlight, Train Perf, 30 Hz Physics, `iSubMesh`, 5K2K, ViGEmBus, and Overlay

| Issue | Theme | Verified Live Modules | Static / Fixture Auditor | Remaining Hardware Gate |
| --- | --- | --- | --- | --- |
| `#154` | U2 flashlight / torch projection (Ch. 2 & 4) | `gpu/CMakeLists.txt`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `check_issue_154` verifies `image-sample-dref-grad-test` target and `../tests/test_image_sample_dref_grad.cpp` remain wired | Before/after screenshots on RTX 3090 Ti & AMD (`needs-owner-device`) |
| `#115` | U2 jungle train ~23 FPS draw-prep & pipeline cache | `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp` | `check_issue_115` verifies `PrepareVertexInputs` uses shared helpers and pipeline cache deduplicates creation under `SuspendFaultRecovery` | Replay U2 jungle train with `BB_FRAME_STATS=1`, >= 20% FPS gain (`needs-owner-device`) |
| `#117` | Steam Deck `30 Hz` jump/climb velocity anomaly | `crates/core/src/launch_settings.rs`, `crates/core/src/run_env.rs` | `check_issue_117` verifies `Display::write_to_map`, `Display::for_launch`, `load_for_launch`, and `"frame_rate"` persistence | 20 attempts each of rock-to-rope and box climbs at 30 Hz Deck mode (`needs-owner-device`) |
| `#109` | U2 `iSubMesh < m_numSubMeshInstances` streaming assert | `gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h`, `gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h` | `check_issue_109` verifies `BuildVertexInputDescriptors` safe `abort_on_unknown` early return and `MergeAddressRanges` bounds | 30-min U2 streaming soak with cold/warm shader caches (`needs-owner-device`) |
| `#158` | `5120x2160` (`5K2K`) ultrawide preset & parser bounds | `gpu/shim/bbport_render_size.h`, `app/src/vm/settings.rs`, `crates/core/src/render_size.rs` | `check_issue_158` verifies `kMaxWidth = 7680`, `kMaxHeight = 4320` (accommodating `5120x2160`), `ParseMode::AlignedRender`, and `Stored` embedding `Display` | Confirm `5120x2160` U2 Ch. 2 boot logs on Windows 3090 Ti & Linux (`after-1.0`) |
| `#624` | Windows ViGEmBus MSI hygiene & controller classification | `crates/core/src/launcher_input.rs`, `crates/runtime/src/pad/host.rs` | `check_issue_624` verifies shared `PromptStyle::classify`, vendor IDs (`0x054c`, `0x057e`, `0x045e`), and `from_android_device` | Owner cleanup of half-open MSI/UAC on 3090 Ti; no elevated installs in CI (`needs-owner-device`) |
| `#167` | Game Mode full-screen controller overlay & launcher nav | `app/src/input.rs`, `gpu/shim/bbport_overlay.h`, `gpu/shim/bbport_overlay.cpp` | `check_issue_167` verifies `app/src/input.rs` consumes shared `STICK_THRESHOLD` and `Style::classify`, and overlay files exist | Full Game Mode controller-only menu shell (`after-1.0`) |

### Wave 3 Invariants & Operational Notes

1. **`#154` (Depth-Compare Sampling):** `image-sample-dref-grad-test` guards depth-compare sampling with gradients in the shader recompiler, a primary regression vector for projected spotlight/flashlight shadows.
2. **`#115` (Draw-Prep & Pipeline Compile Deduplication):** `vk_draw_prep.cpp` reuses `BuildVertexInputDescriptors`, `MergeAddressRanges`, and `FindAddressRangeIndex` with `thread_local` scratch vectors. `vk_pipeline_cache.cpp` routes both worker and GPU-thread compilations through `CreateAndRegisterGraphicsPipeline` / `CreateAndRegisterComputePipeline` with claim serialization so duplicate compiles do not stall the jungle train sequence.
3. **`#117` (30 Hz Policy Consistency):** `launch_settings.rs` centralizes `"frame_rate"` serialization and `"auto"` resolution normalization via `Display::for_launch` and `load_for_launch`.
4. **`#109` (Speculative Worker Safety):** When `abort_on_unknown == false`, `BuildVertexInputDescriptors` returns `false` on `vk::Format::eUndefined` for non-invalid guest formats so draw-prep workers defer cleanly instead of asserting on partially written guest `V#` descriptors.
5. **`#158` (`5K2K` Bounds Readiness):** `bbport_render_size.h` already admits `5120x2160` (`640..=7680` × `360..=4320`, `5120 % 8 == 0`, `2160 % 4 == 0`). Issue remains `after-1.0` for UI exposure on the Display page.
6. **`#624` (Driver Installer Safety):** Issue `#624` is a Windows test-machine operational finding (an aborted `vgamepad` pip install left an elevated `ViGEmBus` MSI transaction and `consent.exe` UAC prompt active). Automated lanes MUST never run elevated driver installers; they check `sc query ViGEmBus` and mark live-controller steps blocked when absent.
7. **`#167` (Shared Input Semantics):** `app/src/input.rs` imports `STICK_THRESHOLD` and delegates vendor/name classification to `PromptStyle::classify`, keeping desktop, Android, and future Game Mode overlay navigation consistent.

## Verification Gates

1. `python3 tools/check_wave67_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py --json` — must exit `0` with 0 errors across all 7 Wave 2 issues.
2. `python3 tools/check_wave67_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py --json` — must exit `0` with 0 errors across all 7 Wave 3 issues.
3. `python3 -m unittest tests/test_wave67_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py` — 24 tests passing.
4. `python3 -m unittest tests/test_wave67_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py` — 24 tests passing.
5. Standing repo hygiene: SPDX-2.0 line-1 headers, no forbidden license/module substrings, no raw 5-digit title IDs, and no translation-call macros.
