# Wave 75 Plan: U2 Sniper, Readbacks, Train Physics, 5K2K, and ViGEm

SPDX-License-Identifier: GPL-2.0-only

Wave 75 (Train 45, Waves 7–8) adds two offline, stdlib-only invariant auditors and 48 hermetic unit tests covering 14 tracked issues across `Uncharted-Universal`. No external tools, network access, or title assets are required.

## Wave 7 Issues (`check_wave75_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py`)

| Issue | Area | Primary Audited Paths | Key Invariants |
| --- | --- | --- | --- |
| `#430` | U2 Ch. 22 sniper gate hooks | `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs` | `gate_on_102`, `gate_off_102`, `gate_on_100`, `gate_off_100`, `animate_100`, `GuestRegs`, `OnceLock` |
| `#191` | U3 tiny readback gating | `gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shim/bbport_toggles.h` | `ReadbackImageToHost`, empty-extent guard, `scheduler.Record`, `TextureCache::TinyReadback`, `BB_TINY_READBACK`, `bb_setjmp`, `bb_longjmp` |
| `#140` | Small-card VRAM & arena probation | `gpu/shadps4/video_core/renderer_vulkan/vk_vram.h`, `gpu/shadps4/video_core/buffer_cache/arena_probation.h`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `crates/core/src/tune.rs` | `AllocateImageWithFallback`, `ImageAllocPolicy`, `ImageAllocPath`, `Reclaim(`, `RelaxedBudget`, `HostFallback`, `FreeArenaRun`, `BufferCache::DeferGuestCopy`, `BB_SCALAR_COPY64_DEFER`, non-empty `tune.rs` |
| `#112` | U2 freezes at deaths/cutscenes | `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `vk_image_readback.h`, `ReadbackImageToHost`, `Presenter::PrepareFrame`, `DrainDrawPipe`, `scheduler.PopPendingOperations()` |
| `#111` | Readback pacing & GC thresholds | `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `TextureCache::ProcessDownloadImages`, `BB_GC_PRESSURE_PERCENT`, `critical_gc_memory`, `NoteSmallWrittenBuffers`, `BB_COPY64_EOP_READBACK` |
| `#157` | U2 Ch. 2 FPS & resolution parser | `gpu/shim/bbgpu.cpp`, `crates/core/src/profile.rs` | `ActiveRenderSize`, `BbRenderSizeParse::ParseResolution`, `BB_GAME_RES`, `BB_WINDOW_SIZE`, `pub fn parse_cpu_model`, `pub fn host_device_strings`, `pub fn detect_host` |
| `#130` | U-BLACKPIX NaN guard ordering | `gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp`, `gpu/shim/bbport_nan_guard.h`, `gpu/third_party/sirit/include/sirit/sirit.h` | `bbport_nan_guard.h`, `ExportNanGuard()`, `NanGuardMode()`, `OpIsNan` strictly before `OpFClamp`, `65504.0f`, `BB_NAN_GUARD`, `OpNClamp` |

## Wave 8 Issues (`check_wave75_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py`)

| Issue | Area | Primary Audited Paths | Key Invariants |
| --- | --- | --- | --- |
| `#154` | Flashlight depth-compare test | `gpu/CMakeLists.txt`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` | `image-sample-dref-grad-test`, `../tests/test_image_sample_dref_grad.cpp`, non-empty `vk_rasterizer.cpp` |
| `#115` | U2 train draw-prep & pipelines | `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp` | `PrepareVertexInputs`, `BuildVertexInputDescriptors`, `MergeAddressRanges`, `FindAddressRangeIndex`, `CreateAndRegisterGraphicsPipeline`, `CreateAndRegisterComputePipeline`, `EnsureWorkerPipeline`, `PrepareComputePipeline`, `SuspendFaultRecovery` |
| `#117` | Steam Deck 30 Hz persistence | `crates/core/src/launch_settings.rs`, `crates/core/src/run_env.rs` | `pub fn write_to_map`, `pub fn for_launch`, `pub fn load_for_launch`, `"frame_rate"`, `BUTTON_PROMPT_CHOICES`, `MAX_BENCHMARK_SECONDS` |
| `#109` | U2 `iSubMesh` vertex/range bounds | `gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h`, `gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h` | `BuildVertexInputDescriptors`, `abort_on_unknown`, `vk::Format::eUndefined`, `AmdGpu::DataFormat::FormatInvalid`, `struct AddressRange`, `MergeAddressRanges`, `FindAddressRangeIndex` |
| `#158` | `5120x2160` 5K2K preset & bounds | `gpu/shim/bbport_render_size.h`, `app/src/vm/settings.rs`, `crates/core/src/render_size.rs` | `kMinWidth = 640`, `kMinHeight = 360`, `kMaxWidth = 7680`, `kMaxHeight = 4320`, `kMaxExtent = 16384`, `ParseMode::RenderBounds`, `ParseMode::AlignedRender`, `ParseResolution`, `pub struct Stored`, `pub display: Display`, `pub fn with_card`, `uncharted_core::launch_settings::Display`, non-empty `render_size.rs` |
| `#624` | ViGEmBus & pad classification | `crates/core/src/launcher_input.rs`, `crates/runtime/src/pad/host.rs` | `STICK_THRESHOLD`, `pub enum PromptStyle`, `pub fn classify`, `0x054c`, `0x057e`, `0x045e`, `from_android_device`, `BUTTON_COUNT`, `BUTTON_TOUCHPAD` |
| `#167` | Game Mode overlay & pad nav | `app/src/input.rs`, `gpu/shim/bbport_overlay.h`, `gpu/shim/bbport_overlay.cpp` | `use uncharted_core::launcher_input::STICK_THRESHOLD;`, `Style::classify(vendor, mapped_name, os_name)`, `SDL_Event`, `SDL_Window`, `BB_LANGUAGE` |

## Verification Commands

```bash
python3 tools/check_wave75_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py --root . --strict --json
python3 tools/check_wave75_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py --root . --strict --json
python3 -m unittest -v tests/test_wave75_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py
python3 -m unittest -v tests/test_wave75_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py
```

## Notes & Exit Codes

- Both auditors return `0` when `error_count == 0` (and `clean` under `--strict`), and `1` otherwise.
- Both accept `--root` (alias `--repo-root`), `--json`, and `--strict`.
- On `#130`, `OpIsNan` must appear strictly before `OpFClamp` in `spirv_emit_context.cpp` so NaN values are sanitized before clamping to `65504.0f`.
