# Wave 75 Plan: RU Overlay, RDNA 4, DoF, videodec2, FSR 3.1, and Handheld / Platform Anchors

This document maps Wave 75 (Waves 9-10 of Train 45) across 14 tracked issues on
`iannitram/Uncharted-Universal` (`GPL-2.0-only`). Each issue is guarded by a
stdlib-only Python auditor and verified by 24 hermetic `unittest` checks.

## Wave 9 Auditor: Graphics, Localization, and Decoder Invariants

Auditor: `tools/check_wave75_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py`
Issues: `#70`, `#144`, `#129`, `#128`, `#63`, `#64`, `#108`

| Issue | Scope | Key Audited Paths | Required Invariants |
| --- | --- | --- | --- |
| `#70` | Russian overlay & launcher catalogs | `gpu/shim/bbport_overlay.cpp`; `app/lang/*/LC_MESSAGES/uncharted-app.po` | Overlay sets `BB_LANGUAGE` and `"8"`; all 7 locales (`de`, `es`, `fr`, `it`, `ja`, `pt`, `zh-CN`) carry `Language: <locale>`. |
| `#144` | AMD RDNA 4 / FSR 4 renderer & tune | `gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp`; `fsr411/fsr411.cpp`; `tools/fetch_fsr4_assets.sh`; `crates/core/src/tune.rs` | FSR 4 tokens (`FSR4`, `fsr4`, `vkCreate`), asset fetcher `fsr4_shaders`, and Rust tune exports (`pub fn `, `pub struct `). |
| `#129` | U2/U3 DoF readback & scene resolution | `crates/core/src/run_env.rs`; `scene_resolution.h`; `vk_rasterizer.cpp`; `buffer_cache.cpp` | `BB_TINY_READBACK`, `BB_READBACK_SMALL_BUFFERS`, `BB_SCALAR_COPY64_DEFER`, `kPresetScales`, `PresetScale`, `Draw`/`Dispatch`, `DeferGuestCopy`. |
| `#128` | U1 blue textures & stripe tiling | `tile_manager.cpp`; `texture_cache.cpp`; `liverpool_to_vk.h` | `TileManager`/`Detile`, `TextureCache`/`FindImage`, and `LiverpoolToVK` mapping header. |
| `#63` | U3 missing geometry vertex input | `vk_vertex_input.h`; `vk_draw_prep.cpp`; `texture_cache.cpp` | `BuildVertexInputDescriptors` and `abort_on_unknown`; draw-prep references `VertexInput`; non-empty `texture_cache.cpp`. |
| `#64` | `videodec2` pacing & LGPL FFmpeg | `gpu/VENDOR.txt`; `videodec2_impl.cpp`; `packaging/licence_check.py`; `packaging/windows/build_ffmpeg.sh` | `shadPS4`/`GPL-2.0` notice, `videodec2`/`AVCodec`, `mingw-w64-clang-x86_64-`/`short_name`, and `LGPL-2.1` FFmpeg build. |
| `#108` | FSR 3.1 allow-list & RCAS FP16 clamp | `host_shaders/taa_sharpen.comp`; `vk_temporal_upscaler.cpp` | `local_size_x = 8` and `65504.0` clamp; `taa_sharpen`, `RCAS`, and `TemporalUpscaler`. |

## Wave 10 Auditor: Handheld Acceptance, Android, MSYS2, and Code Map

Auditor: `tools/check_wave75_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py`
Issues: `#160`, `#77`, `#78`, `#250`, `#851`, `#930`, `#823`

| Issue | Scope | Key Audited Paths | Required Invariants |
| --- | --- | --- | --- |
| `#160` | Sully VBO buffer-cache deferral | `buffer_cache.cpp`; `vk_address_range.h` | `DeferGuestCopy` and `BB_SCALAR_COPY64_DEFER`; `MergeAddressRanges` and `FindAddressRangeIndex`. |
| `#77` | M-U2 acceptance & 20 W handheld | `ROADMAP.md`; `crates/core/src/games.rs`; `crates/runtime/src/benchmark.rs` | Non-empty `ROADMAP.md` and `benchmark.rs`; `games.rs` defines `pub enum Game`. |
| `#78` | M-U3 acceptance anchors | `ROADMAP.md`; `crates/core/src/saves.rs`; `crates/core/src/run_env.rs` | Non-empty `ROADMAP.md` and `saves.rs`; `run_env.rs` has `BB_TINY_READBACK` and `BB_TOGGLE2`. |
| `#250` | Android `save-relay` & manifest template | `android/apk/src/save_relay.rs`; `Relay.java`; `components.lock.json`; `AndroidManifest.xml.in` | `SAVE_SLOT_MIN`, `package org.uncharted.universal;`, `"arm64-v8a"`, and all 5 template placeholders (`@PACKAGE_NAME@`, `@APP_LABEL@`, `@GAME_ID@`, `uncharted-@GAME_ID@`, `@PACKAGE_NAME@.saverelay.token`). |
| `#851` | Android docs & retired manifests | `android/README.md`; `android/LICENSES.md`; `android/apk/README.md`; `android/scripts/build_apks.sh` | Docs/scripts exist and are non-empty; retired `AndroidManifest.xml` paths must not exist. |
| `#930` | MSYS2 CLANG64 & CI deps | `msys2-env.sh`; `.github/workflows/build.yml`; `check.yml`; `packaging/windows/README.md`; `build_ffmpeg.sh` | `MSYS2_ROOT`, `mingw-w64-clang-x86_64-` in CI/README, and `LGPL-2.1` in FFmpeg build script. |
| `#823` | Code map hub index & CLI anchors | `docs/code-map.md`; `crates/core/src/launch.rs`; `crates/cli/src/main.rs` | `hub_bundle.rs`, `hub_discover.rs`, `hub_service.rs`; non-empty `launch.rs`/`main.rs`; retired `docs/maps/overview.md` absent. |

## Verification Commands

Run both auditors in strict JSON mode against the repository root:

```sh
python3 tools/check_wave75_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py --root . --json --strict
python3 tools/check_wave75_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py --root . --json --strict
```

Run both hermetic unit test suites (48 tests total, 0 skips):

```sh
python3 -m unittest -v tests/test_wave75_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py
python3 -m unittest -v tests/test_wave75_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py
```

## Hygiene Contract

- All Python files carry `SPDX-License-Identifier: GPL-2.0-only` on line 1 and the three-line teaching guide on lines 2-4.
- Auditors and tests use Python standard library modules only, with zero subprocess calls and zero skipped tests.
- Reports expose `wave`, `issues`, `total_findings`, `error_count`, `warning_count`, `ok`, `clean`, `by_issue`, and `findings`.
- Exit code is `1` when `error_count > 0` or when `--strict` is set and `clean` is `False`; otherwise `0`.
