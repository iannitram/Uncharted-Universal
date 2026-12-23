# Wave 67 — Russian Overlay, RDNA 4, DOF, U1 Tex, U3 Geom, videodec2, FSR 3.1 & Acceptance Plan

Builder: **Helium** | Wave Train: **37 (`Wave 67`)** | Scope: **Waves 4–5 (14 issues)**
Baseline commit audited: `013968125466fed56f8553ccbd9ed1682e9fc52d`

## 1. Wave 4 — Rendering, Localization, Media & Upscaling (7 Issues)

| Issue | Title / Scope | Live Repository Anchor(s) | Invariant / Check | Hardware Acceptance Gate |
| --- | --- | --- | --- | --- |
| `#70` | Russian overlay menu (`BB_LANGUAGE=8`) | `gpu/shim/bbport_overlay.cpp`, `app/lang/{de,es,fr,it,ja,pt,zh-CN}/LC_MESSAGES/uncharted-app.po` | `BB_LANGUAGE` compared against `"8"` in `bbport_overlay.cpp`; `T(en, ru)` wraps labels with fixed `###id` suffixes; launcher `.po` catalogs remain intact. | Launch with `BB_LANGUAGE=8` and `BB_LANGUAGE=1`; verify all ~15 remaining English literals render in Russian without clipping at 1280×800 and produce identical `bbport.ini` keys. |
| `#144` | U2 weapons render black on AMD RDNA 4 | `gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp`, `gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp`, `tools/fetch_fsr4_assets.sh`, `crates/core/src/tune.rs` | FSR 4 / RDNA 4 backend files and asset fetcher remain present and non-empty. | RenderDoc capture of a weapon draw on RX 9070 XT (RDNA 4) / RX 6600; verify whether duplicate of `#130` or separate shader/material path. |
| `#129` | U2-DOF aiming blur & U3 zoom blur | `crates/core/src/run_env.rs`, `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`, `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` | `run_env.rs` declares `BB_TINY_READBACK`, `BB_READBACK_SMALL_BUFFERS`, and `BB_SCALAR_COPY64_DEFER`; scene-resolution and rasterizer sources present. | Radeon 780M Desktop Mode aiming test toggling `BB_TINY_READBACK` and `BB_READBACK_SMALL_BUFFERS`; record clean combo and split U3 zoom blur if root cause differs. |
| `#128` | U1-TEX blue textures & lower-half stripes | `gpu/shadps4/video_core/texture_cache/tile_manager.cpp`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h` | Core texture-cache tiling, cache management, and Liverpool-to-Vulkan format mapping files remain present. | Capture failing draw in U1 chapters 2/6 on Radeon 780M (RADV); log exact image format and swizzle; split stripe artifact if cause differs. |
| `#63` | U3 missing geometry & corruption | `gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h`, `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` | `vk_vertex_input.h` exposes `BuildVertexInputDescriptors` and `abort_on_unknown` for safe speculative worker deferral. | Verify climbable geometry renders cleanly in early U3 chapters on both AMD and NVIDIA with screenshot/log evidence attached (blocks `#78`). |
| `#64` | U3 `videodec2` 60 Hz video freezes | `gpu/VENDOR.txt`, `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp`, `packaging/licence_check.py`, `packaging/windows/build_ffmpeg.sh` | Vendor manifest, `videodec2_impl.cpp`, and `packaging/licence_check.py` (`mingw-w64-clang-x86_64-`, `short_name`) present; LGPL-2.1 FFmpeg boundary enforced. | Run affected U3 cutscenes at 60 Hz across pause/resume and scene changes; verify frame-stat log shows continuous PTS progression (blocks `#78`). |
| `#108` | FSR 3.1 allow-list & TAA ghosting | `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`, `gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp` | TAA sharpen compute shader and temporal upscaler pass remain present and non-empty. | Confirm RADV `STRIX_HALO` / `PHOENIX` FSR 3.1 default-on check and record U3 TAA ghosting measurement with FSR off. |

### Wave 4 Static Auditor & Test Suite
- Auditor: `tools/check_wave67_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py`
- Tests: `tests/test_wave67_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py` (24 `unittest` methods)
- CLI: `python3 tools/check_wave67_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py --json`

## 2. Wave 5 — VBO Stability, Acceptance, Android, MSYS2 & Code Map (7 Issues)

| Issue | Title / Scope | Live Repository Anchor(s) | Invariant / Check | Remaining Acceptance / Follow-up |
| --- | --- | --- | --- | --- |
| `#160` | U3 Sully follow mission vertex explosion | `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h` | `buffer_cache.cpp` retains `DeferGuestCopy` / `BB_SCALAR_COPY64_DEFER`; `vk_address_range.h` retains `MergeAddressRanges` and `FindAddressRangeIndex`. | Replay Sully follow mission on RTX 3090 Ti (Windows) and Linux handheld; record save/build proving no vertex streaks. |
| `#77` | `M-U2` Uncharted 2 1.0 acceptance | `ROADMAP.md`, `crates/core/src/games.rs`, `crates/runtime/src/benchmark.rs` | Roadmap, game registry, and runtime benchmark modules remain intact. | Full SteamOS Game Mode 20 W playthrough to credits (`BB_FRAME_STATS=1`, `playthrough.jsonl`); blocked by `#109` and `#62`. |
| `#78` | `M-U3` Uncharted 3 1.0 acceptance | `ROADMAP.md`, `crates/core/src/saves.rs`, `crates/core/src/run_env.rs` | Roadmap, saves module, and `run_env.rs` (`BB_TINY_READBACK`, `BB_TOGGLE2`) remain intact. | Full SteamOS Game Mode 20 W playthrough to credits (`BB_FRAME_STATS=1`, `playthrough.jsonl`); blocked by `#63` and `#64`. |
| `#250` | Android Stage 7.05 save-relay | `android/apk/src/save_relay.rs`, `android/apk/java/org/uncharted/universal/Relay.java`, `android/apk/AndroidManifest.xml.in`, `android/components.lock.json` | Manifest template retains `@PACKAGE_NAME@`, `@APP_LABEL@`, `@GAME_ID@`, `uncharted-@GAME_ID@`, and `@PACKAGE_NAME@.saverelay.token`. | Device round-trip save sync (Android ↔ desktop) and `SharedTokenProvider` co-install audit across the 3 thin per-game APKs. |
| `#851` | Android docs & manifest cleanup | `android/README.md`, `android/LICENSES.md`, `android/apk/README.md`, `android/scripts/build_apks.sh` | Active docs and APK build script exist; superseded static `android/apk/AndroidManifest.xml` and `android/apk/manifests/u{2,3}/AndroidManifest.xml` stay removed. | Align remaining `driver.rs` test package paths and verify `android/README.md` / `android/apk/README.md` stay synchronized with save-relay and `build_apks.sh`. |
| `#930` | Shared MSYS2 CLANG64 dep manifest | `msys2-env.sh`, `.github/workflows/build.yml`, `.github/workflows/check.yml`, `packaging/windows/README.md`, `packaging/windows/build_ffmpeg.sh` | Root `msys2-env.sh`, workflow/README `mingw-w64-clang-x86_64-` entries, and `LGPL-2.1` marker in `build_ffmpeg.sh` remain present. | Follow-up PR extracts the shared pacman list into `packaging/windows/msys2-deps.txt` + `packaging/windows/install_msys2_deps.sh` sourced by both CI workflows (`make` and `nasm` parity). |
| `#823` | Code-map & module docstring sync | `docs/code-map.md`, `crates/core/src/launch.rs`, `crates/cli/src/main.rs` | `docs/code-map.md` lists `hub_bundle.rs`, `hub_discover.rs`, and `hub_service.rs`; removed `docs/maps/overview.md` stays absent. | Refresh stale `launch.rs` (`run.py` / `runtime_services.c`) and `cli/src/main.rs` (`playtest` usage line) docstrings in a dedicated Rust doc commit. |

### Wave 5 Static Auditor & Test Suite
- Auditor: `tools/check_wave67_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py`
- Tests: `tests/test_wave67_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py` (24 `unittest` methods)
- CLI: `python3 tools/check_wave67_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py --json`

## 3. Standing Rules & CI Hygiene
1. Every Python file starts with `# SPDX-License-Identifier: GPL-2.0-only`.
2. Auditors are pure stdlib Python and perform zero process spawning, zero network calls, and zero repository mutations.
3. No raw title IDs, game dump directory names, upstream fork slugs, or forbidden license tags appear in scripts, tests, or documentation.
4. Both test suites verify live-repository pass, synthetic-fixture pass, positive/negative mutations for all 7 assigned issues per wave, CLI `--json` exit codes `0` and `1`, and standing-rules hygiene.
