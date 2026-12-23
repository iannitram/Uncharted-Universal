# Wave 79 Plan — Russian Overlay, RDNA4 FSR4/DoF, VideoDec2, FSR 3.1 TAA Sharpen, 20W Handheld, U2/U3 Acceptance, Android, MSYS2, and Code Map

- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Base Anchor:** `main` @ `eafb3804dd97ed62c44d20b321741c7a6f9d5786`
- **Wave Train:** Wave Train 49 / Wave 79 (Waves 9 and 10)
- **Scope:** 14 issues, 2 strict read-only auditors, 48 unit tests (24 per suite, 0 skips)

## Objectives

Wave 79 consolidates structural and contract checks across two complementary slices without mutating runtime code:

1. **Wave 9 (`tools/check_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py`)** verifies localization overlay wiring, RDNA4 FSR4 assets and tuning hooks, DoF/readback runtime controls, U1 texture detiling, U3 vertex-input geometry guards, VideoDec2/FFmpeg licensing metadata, and TAA sharpen compute shader markers.
2. **Wave 10 (`tools/check_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py`)** verifies 20W handheld scalar copy deferral and address-range merging, U2/U3 roadmap and acceptance scaffolding, Android save-relay template packaging and retired manifest cleanup, MSYS2 toolchain consistency, and code-map accuracy with retired doc removal.

## Wave 9 Invariants (`ISSUES = (70, 144, 129, 128, 63, 64, 108)`)

| Issue | Target Files | Required Tokens / Conditions |
| --- | --- | --- |
| `#70` | `gpu/shim/bbport_overlay.cpp`; `app/lang/{de,es,fr,it,ja,pt,zh-CN}/LC_MESSAGES/uncharted-app.po` | Overlay contains `BB_LANGUAGE` and `"8"`; `app/lang` exists; every listed locale PO file is non-empty and contains `Language: <locale>`. |
| `#144` | `gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp`; `gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp`; `tools/fetch_fsr4_assets.sh`; `crates/core/src/tune.rs` | `FSR4` and `fsr4`; `fsr4` and `vkCreate`; `fsr4_shaders`; `pub fn ` and `pub struct `. |
| `#129` | `crates/core/src/run_env.rs`; `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`; `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`; `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | `BB_TINY_READBACK`, `BB_READBACK_SMALL_BUFFERS`, `BB_SCALAR_COPY64_DEFER`; `kPresetScales` and `PresetScale`; `Draw` and `Dispatch`; `DeferGuestCopy`. |
| `#128` | `gpu/shadps4/video_core/texture_cache/tile_manager.cpp`; `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`; `gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h` | `TileManager` and `Detile`; `TextureCache` and `FindImage`; `LiverpoolToVK`. |
| `#63` | `gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h`; `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp`; `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` | `BuildVertexInputDescriptors` and `abort_on_unknown`; `BuildVertexInputDescriptors` and `VertexInput`; `texture_cache.cpp` exists and is non-empty. |
| `#64` | `gpu/VENDOR.txt`; `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp`; `packaging/licence_check.py`; `packaging/windows/build_ffmpeg.sh` | `shadPS4` and `GPL-2.0`; `videodec2` and `AVCodec`; `mingw-w64-clang-x86_64-` and `short_name`; `LGPL-2.1`. |
| `#108` | `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`; `gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp` | `local_size_x = 8` and `65504.0`; `taa_sharpen`, `RCAS`, and `TemporalUpscaler`. |

## Wave 10 Invariants (`ISSUES = (160, 77, 78, 250, 851, 930, 823)`)

| Issue | Target Files / Retired Paths | Required Tokens / Conditions |
| --- | --- | --- |
| `#160` | `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`; `gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h` | `DeferGuestCopy` and `BB_SCALAR_COPY64_DEFER`; `MergeAddressRanges` and `FindAddressRangeIndex`. |
| `#77` | `ROADMAP.md`; `crates/core/src/games.rs`; `crates/runtime/src/benchmark.rs` | `ROADMAP.md` and `benchmark.rs` non-empty; `games.rs` contains `pub enum Game`. |
| `#78` | `ROADMAP.md`; `crates/core/src/saves.rs`; `crates/core/src/run_env.rs` | `ROADMAP.md` and `saves.rs` non-empty; `run_env.rs` contains `BB_TINY_READBACK` and `BB_TOGGLE2`. |
| `#250` | `android/apk/src/save_relay.rs`; `android/apk/java/org/uncharted/universal/Relay.java`; `android/components.lock.json`; `android/apk/AndroidManifest.xml.in` | `SAVE_SLOT_MIN`; `package org.uncharted.universal;`; valid JSON object containing `"arm64-v8a"`; template placeholders `@PACKAGE_NAME@`, `@APP_LABEL@`, `@GAME_ID@`, `uncharted-@GAME_ID@`, `@PACKAGE_NAME@.saverelay.token`. |
| `#851` | `android/README.md`, `android/LICENSES.md`, `android/apk/README.md`, `android/scripts/build_apks.sh`; retired manifests | Docs and build script non-empty; `android/apk/AndroidManifest.xml`, `android/apk/manifests/u2/AndroidManifest.xml`, and `android/apk/manifests/u3/AndroidManifest.xml` must not exist. |
| `#930` | `msys2-env.sh`; `.github/workflows/build.yml`; `.github/workflows/check.yml`; `packaging/windows/README.md`; `packaging/windows/build_ffmpeg.sh` | `MSYS2_ROOT`; `mingw-w64-clang-x86_64-` across workflows and Windows README; `LGPL-2.1` in FFmpeg build script. |
| `#823` | `docs/code-map.md`; `crates/core/src/launch.rs`; `crates/cli/src/main.rs`; retired `docs/maps/overview.md` | `hub_bundle.rs`, `hub_discover.rs`, `hub_service.rs`; `launch.rs` and `main.rs` non-empty; `docs/maps/overview.md` must not exist. |

## Verification Contract

From `<dev root>/Uncharted-Universal`:

- `python3 tools/check_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py --root . --strict --json`
- `python3 tools/check_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py --root . --strict --json`
- `python3 -m unittest tests/test_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py tests/test_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py`

Both auditors emit `"error"` only for violations of the guaranteed live-tree invariants above, emit zero warnings on a clean tree, and return exit code `0` under `--strict --json`. Each test suite executes 24 `test_*` methods with zero skips and validates `#23` header hygiene, pure stdlib usage, and mutation sensitivity across every issue.
