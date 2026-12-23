# Wave 71 Blueprint — U2 Sniper, Readbacks, VRAM Locks, and Train Perf

Scope: verification blueprint for **Neon** Waves 2–3 of Wave Train 41 (`Wave 71`) on `iannitram/Uncharted-Universal` (`GPL-2.0-only`), covering **14 issues**: Wave 2 (`#430, #191, #140, #112, #111, #157, #130`) and Wave 3 (`#154, #115, #117, #109, #158, #624, #167`).

All anchors match `full_5cab`. Static/fixture audits run offline without game dumps or elevated installers; hardware checks stay `needs-owner-device` or `after-1.0`.

## Wave 2 — Sniper, Readbacks, VRAM, Flip Locks, Pacing, and NaN Guard

Auditor: `tools/check_wave71_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py` (`WAVE = 71`, `ISSUES = (430, 191, 140, 112, 111, 157, 130)`). Tests: `tests/test_wave71_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py` (`24` tests).

| Issue | Theme | Live Anchors | Audited Invariants | Gate |
| :--- | :--- | :--- | :--- | :--- |
| `#430` | U2 Ch. 22 sniper gate-hold | `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs` | `gate_on_102`, `gate_off_102`, `gate_on_100`, `gate_off_100`, `animate_100`, `GuestRegs`, `OnceLock` | Bridge wave (`needs-owner-device`) |
| `#191` | U3 `BB_TINY_READBACK` | `gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shim/bbport_toggles.h` | `ReadbackImageToHost` zero guard, `scheduler.Record`, `TinyReadback`, `BB_TINY_READBACK`, `bb_setjmp`/`bb_longjmp` | A/B FPS/p99 (`needs-owner-device`) |
| `#140` | VRAM budget & probation | `gpu/shadps4/video_core/renderer_vulkan/vk_vram.h`, `gpu/shadps4/video_core/buffer_cache/arena_probation.h`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `crates/core/src/tune.rs` | `AllocateImageWithFallback`, `ImageAllocPolicy`, `ImageAllocPath`, `Reclaim(`, `RelaxedBudget`, `HostFallback`, `FreeArenaRun`, `DeferGuestCopy`, `BB_SCALAR_COPY64_DEFER` | 780M VRAM (`needs-owner-device`) |
| `#112` | U2 death/cutscene freezes | `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `vk_image_readback.h`, `ReadbackImageToHost`, `Presenter::PrepareFrame`, `DrainDrawPipe`, `PopPendingOperations()` | 30-min soak (`needs-owner-device`) |
| `#111` | Readback pacing & GC | `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `ProcessDownloadImages`, `BB_GC_PRESSURE_PERCENT`, `critical_gc_memory`, `NoteSmallWrittenBuffers`, `BB_COPY64_EOP_READBACK` | Ch. 3 replay (`needs-owner-device`) |
| `#157` | U2 Ch. 2 FPS & profile | `gpu/shim/bbgpu.cpp`, `crates/core/src/profile.rs` | `ActiveRenderSize`, `ParseResolution`, `BB_GAME_RES`, `BB_WINDOW_SIZE`, `parse_cpu_model`, `host_device_strings`, `detect_host` | `BB_FRAME_STATS=1` (`needs-owner-device`) |
| `#130` | `U-BLACKPIX` NaN guard | `gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp`, `gpu/shim/bbport_nan_guard.h`, `gpu/third_party/sirit/include/sirit/sirit.h` | `ExportNanGuard()`, `NanGuardMode()`, `OpIsNan` before `OpFClamp`, `65504.0f`, `BB_NAN_GUARD`, `sirit.h` `OpNClamp` | Kill/pickup (`needs-owner-device`) |

## Wave 3 — Flashlight, Train Perf, 30 Hz, `iSubMesh`, 5K2K, ViGEmBus, and Overlay

Auditor: `tools/check_wave71_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py` (`WAVE = 71`, `ISSUES = (154, 115, 117, 109, 158, 624, 167)`). Tests: `tests/test_wave71_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py` (`24` tests).

| Issue | Theme | Live Anchors | Audited Invariants | Gate |
| :--- | :--- | :--- | :--- | :--- |
| `#154` | U2 flashlight depth-compare | `gpu/CMakeLists.txt`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `image-sample-dref-grad-test`, `../tests/test_image_sample_dref_grad.cpp`, rasterizer present | GPU captures (`needs-owner-device`) |
| `#115` | U2 train draw-prep & cache | `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp` | `PrepareVertexInputs`, `BuildVertexInputDescriptors`, `MergeAddressRanges`, `FindAddressRangeIndex`, `CreateAndRegister*Pipeline`, `EnsureWorkerPipeline`, `PrepareComputePipeline`, `SuspendFaultRecovery` | FPS >= +20% (`needs-owner-device`) |
| `#117` | Deck `30 Hz` persistence | `crates/core/src/launch_settings.rs`, `crates/core/src/run_env.rs` | `write_to_map`, `for_launch`, `load_for_launch`, `"frame_rate"`, `BUTTON_PROMPT_CHOICES`, `MAX_BENCHMARK_SECONDS` | 30 Hz climbs (`needs-owner-device`) |
| `#109` | U2 `iSubMesh` bounds | `gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h`, `gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h` | `BuildVertexInputDescriptors`, `abort_on_unknown`, `eUndefined`, `FormatInvalid`, `AddressRange`, `MergeAddressRanges`, `FindAddressRangeIndex` | Streaming soak (`needs-owner-device`) |
| `#158` | `5120x2160` (`5K2K`) bounds | `gpu/shim/bbport_render_size.h`, `app/src/vm/settings.rs`, `crates/core/src/render_size.rs` | `640..=7680`, `360..=4320`, `kMaxExtent = 16384`, `RenderBounds`, `AlignedRender`, `ParseResolution`, `Stored`, `with_card` | Display UI (`after-1.0`) |
| `#624` | ViGEmBus & pad classify | `crates/core/src/launcher_input.rs`, `crates/runtime/src/pad/host.rs` | `STICK_THRESHOLD`, `PromptStyle`, `classify`, `0x054c`, `0x057e`, `0x045e`, `from_android_device`, `BUTTON_COUNT`, `BUTTON_TOUCHPAD` | MSI cleanup (`needs-owner-device`) |
| `#167` | Game Mode overlay & pad | `app/src/input.rs`, `gpu/shim/bbport_overlay.h`, `gpu/shim/bbport_overlay.cpp` | `STICK_THRESHOLD` import, `Style::classify`, `SDL_Event`, `SDL_Window`, `BB_LANGUAGE` | Menu shell (`after-1.0`) |

## Synthetic Negative-Test Strategy

Both suites run in-process without `subprocess`, loading each auditor via `importlib.util` (`sys.modules[spec.name] = module` before `exec_module`). Each suite executes `24` `test_*` methods:

1. **Clean baselines**: synthetic fixture (`ok=True`, `clean=True`, zero findings) and conditional live-repo audit when `(LIVE_ROOT / "Cargo.toml").is_file()`.
2. **CLI contract**: `--root`, `--repo-root`, `--json`, and `--strict` via `AUDITOR.main(...)` with captured stdout checking JSON schema keys and exit codes (`0` clean, `1` failure/strict).
3. **Teaching header (`#23`)**: checks lines 1–4 of each auditor (`SPDX-License-Identifier: GPL-2.0-only`, `Teaching guide`, `How it fits`, `What to read next`).
4. **Negative mutations**: deletes or corrupts anchor files/tokens across all 14 issues, including inverted `OpFClamp`-before-`OpIsNan` ordering for `#130` and missing `OpNClamp` in `sirit.h`.

## Post-Stack Base-File Follow-Ups

1. Record Wave 71 artifacts and `48/48` test results in `docs/wave-trains-status.md` after integration.
2. Keep `#158` (`5120x2160` Display UI preset) and `#167` (Game Mode controller shell) scoped as `after-1.0`.
3. For `#624`, CI lanes never run elevated `ViGEmBus` MSI installers; verify driver presence read-only.
4. Run `#191`, `#111`, `#115`, and `#157` hardware benchmarks with explicit `BB_READBACK_SMALL_BUFFERS=0` baselines and `BB_FRAME_STATS=1`.
