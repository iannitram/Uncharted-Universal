# Wave 79 Plan: U2 Sniper, GPU Readbacks, Train Physics, 5K2K & ViGEm

- **Wave Train:** 49 / Wave 79 (Waves 7 & 8)
- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Base commit:** `main` @ `eafb3804dd97ed62c44d20b321741c7a6f9d5786`
- **Scope:** 14 issues across 2 stdlib-only auditors and 48 unit tests (24 per suite)

## Objectives

Wave 79 adds read-only static checks for two stability tracks without modifying runtime code on `main`:

1. **Wave 7 (`#430`, `#191`, `#140`, `#112`, `#111`, `#157`, `#130`)** — U2 sniper gating hooks, GPU image readback guards, VRAM image fallback and arena probation, draw-pipe drain, GC pressure thresholds, active render-size parsing, and SPIR-V NaN-guard ordering.
2. **Wave 8 (`#154`, `#115`, `#117`, `#109`, `#158`, `#624`, `#167`)** — U3 lighting depth-ref gradient test wiring, draw-prep and pipeline cache recovery hooks, launch settings and benchmark caps, vertex input/address range headers, 5K2K render-size bounds, launcher gamepad prompt classification, and overlay plumbing.

Both tools emit the shared JSON report (`wave`, `issues`, `total_findings`, `error_count`, `warning_count`, `ok`, `clean`, `by_issue`, `findings`) and exit `0` under `--strict --json` on a clean tree.

## Wave 7 Check Matrix

| Issue | Files | Key Invariants |
| --- | --- | --- |
| `#430` | `crates/runtime/src/pad/hooks.rs`, `u2sniper.rs` | `gate_on_102`, `gate_off_102`, `gate_on_100`, `gate_off_100`, `animate_100`, `GuestRegs`, `OnceLock` |
| `#191` | `vk_image_readback.h`, `texture_cache.cpp`, `bbport_toggles.h` | `ReadbackImageToHost`, empty-extent guard, `scheduler.Record`, `TinyReadback`, `BB_TINY_READBACK`, `bb_setjmp`/`bb_longjmp` |
| `#140` | `vk_vram.h`, `arena_probation.h`, `buffer_cache.cpp`, `tune.rs` | `AllocateImageWithFallback`, `ImageAllocPolicy`/`Path`, `Reclaim(`, `RelaxedBudget`, `HostFallback`, `FreeArenaRun`, `DeferGuestCopy`, `BB_SCALAR_COPY64_DEFER` |
| `#112` | `vk_presenter.cpp`, `vk_rasterizer.cpp` | `vk_image_readback.h`, `ReadbackImageToHost`, `Presenter::PrepareFrame`, `DrainDrawPipe`, `scheduler.PopPendingOperations()` |
| `#111` | `texture_cache.cpp`, `vk_rasterizer.cpp` | `ProcessDownloadImages`, `BB_GC_PRESSURE_PERCENT`, `critical_gc_memory`, `NoteSmallWrittenBuffers`, `BB_COPY64_EOP_READBACK` |
| `#157` | `gpu/shim/bbgpu.cpp`, `crates/core/src/profile.rs` | `ActiveRenderSize`, `BbRenderSizeParse::ParseResolution`, `BB_GAME_RES`, `BB_WINDOW_SIZE`, `parse_cpu_model`, `host_device_strings`, `detect_host` |
| `#130` | `spirv_emit_context.cpp`, `bbport_nan_guard.h`, `sirit.h` | `bbport_nan_guard.h`, `ExportNanGuard`, `NanGuardMode`, `OpIsNan` strictly before `OpFClamp`, `65504.0f`, `BB_NAN_GUARD`, `OpNClamp` |

## Wave 8 Check Matrix

| Issue | Files | Key Invariants |
| --- | --- | --- |
| `#154` | `gpu/CMakeLists.txt`, `vk_rasterizer.cpp` | `image-sample-dref-grad-test` -> `../tests/test_image_sample_dref_grad.cpp`, non-empty rasterizer |
| `#115` | `vk_draw_prep.cpp`, `vk_pipeline_cache.cpp` | `PrepareVertexInputs`, `BuildVertexInputDescriptors`, `MergeAddressRanges`, `FindAddressRangeIndex`, pipeline registration/worker hooks, `SuspendFaultRecovery` |
| `#117` | `launch_settings.rs`, `run_env.rs` | `write_to_map`, `for_launch`, `load_for_launch`, `"frame_rate"`, `BUTTON_PROMPT_CHOICES`, `MAX_BENCHMARK_SECONDS` |
| `#109` | `vk_vertex_input.h`, `vk_address_range.h` | `BuildVertexInputDescriptors`, `abort_on_unknown`, `vk::Format::eUndefined`, `FormatInvalid`, `struct AddressRange`, `MergeAddressRanges`, `FindAddressRangeIndex` |
| `#158` | `bbport_render_size.h`, `app/src/vm/settings.rs`, `render_size.rs` | `640..=7680` x `360..=4320`, `kMaxExtent = 16384`, `0 < min < max <= max_ext`, `ParseMode::RenderBounds`/`AlignedRender`, `ParseResolution`, `Stored`, `Display`, `with_card` |
| `#624` | `launcher_input.rs`, `crates/runtime/src/pad/host.rs` | `STICK_THRESHOLD`, `PromptStyle`, `classify`, `0x054c`/`0x057e`/`0x045e`, `from_android_device`, `BUTTON_COUNT`, `BUTTON_TOUCHPAD` |
| `#167` | `app/src/input.rs`, `bbport_overlay.h`, `bbport_overlay.cpp` | `STICK_THRESHOLD` import, `Style::classify(vendor, mapped_name, os_name)`, `SDL_Event`/`SDL_Window`, `BB_LANGUAGE` |

## Verification

Run from `<dev root>/Uncharted-Universal`:

- `python3 -m unittest tests/test_wave79_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py tests/test_wave79_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py`
- `python3 tools/check_wave79_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py --root . --strict --json`
- `python3 tools/check_wave79_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py --root . --strict --json`
