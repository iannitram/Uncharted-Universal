# Wave 71 Engineering & Verification Plan (Waves 4–5)

<!-- SPDX-License-Identifier: GPL-2.0-only -->

Wave 71 consolidates 14 static-audit and acceptance anchors across **Wave 4** (`#70, #144, #129, #128, #63, #64, #108`) and **Wave 5** (`#160, #77, #78, #250, #851, #930, #823`) on `iannitram/Uncharted-Universal` (`GPL-2.0-only`). It upgrades the earlier Wave 67 plain-list checkers to the modern `#23` structured JSON auditor contract with teaching headers, `--root`/`--repo-root` aliases, `--json`, `--strict`, and paired 24-test `unittest` suites.

## Scope and Deliverable Pairings

| Slice | Issues | Auditor | Test Suite |
| :--- | :--- | :--- | :--- |
| Wave 4 (Rendering & Locale) | `#70, #144, #129, #128, #63, #64, #108` | `tools/check_wave71_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py` | `tests/test_wave71_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py` |
| Wave 5 (VBO, Acceptance & Packaging) | `#160, #77, #78, #250, #851, #930, #823` | `tools/check_wave71_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py` | `tests/test_wave71_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py` |

## Wave 4 Anchor Matrix (Rendering, Locale, Video, Upscaling)

| Issue | Primary Anchors | Invariants Audited |
| :--- | :--- | :--- |
| `#70` | `gpu/shim/bbport_overlay.cpp`; `app/lang/{de,es,fr,it,ja,pt,zh-CN}/LC_MESSAGES/uncharted-app.po` | Overlay maps `BB_LANGUAGE` to `"8"` for Russian; all 7 launcher `.po` catalogs declare matching `Language: <locale>` headers. |
| `#144` | `gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp`; `fsr411/fsr411.cpp`; `tools/fetch_fsr4_assets.sh`; `crates/core/src/tune.rs` | AMD RDNA 4 / FSR 4 runtime sources carry `FSR4`/`fsr4` anchors, `fetch_fsr4_assets.sh` references `fsr4_shaders`, and `tune.rs` stays populated. |
| `#129` | `crates/core/src/run_env.rs`; `scene_resolution.h`; `vk_rasterizer.cpp`; `buffer_cache.cpp` | Readback env toggles (`BB_TINY_READBACK`, `BB_READBACK_SMALL_BUFFERS`, `BB_SCALAR_COPY64_DEFER`) and `kPresetScales`/`PresetScale` remain wired. |
| `#128` | `tile_manager.cpp`; `texture_cache.cpp`; `liverpool_to_vk.h` | U1 texture tiling/detiling (`TileManager`, `Detile`), cache (`TextureCache`), and `LiverpoolToVK` format mapping stay intact. |
| `#63` | `vk_vertex_input.h`; `vk_draw_prep.cpp`; `texture_cache.cpp` | U3 geometry helper exposes `BuildVertexInputDescriptors` and `abort_on_unknown`; draw prep and texture cache stay non-empty. |
| `#64` | `gpu/VENDOR.txt`; `videodec2_impl.cpp`; `packaging/licence_check.py`; `packaging/windows/build_ffmpeg.sh` | `videodec2` implementation (`AVCodec`), vendor notice (`GPL-2.0`), MSYS2 prefix normalization (`mingw-w64-clang-x86_64-`, `short_name`), and `LGPL-2.1` FFmpeg build. |
| `#108` | `host_shaders/taa_sharpen.comp`; `vk_temporal_upscaler.cpp` | RCAS sharpen shader keeps `local_size_x = 8` and FP16 `+Inf` clamp `65504.0`; temporal upscaler retains `taa_sharpen` and `RCAS`. |

## Wave 5 Anchor Matrix (VBO, Acceptance, Android, MSYS2, Code-Map)

| Issue | Primary Anchors | Invariants Audited |
| :--- | :--- | :--- |
| `#160` | `buffer_cache.cpp`; `vk_address_range.h` | Buffer cache preserves `DeferGuestCopy` and `BB_SCALAR_COPY64_DEFER`; address-range helper keeps `MergeAddressRanges` and `FindAddressRangeIndex`. |
| `#77` | `ROADMAP.md`; `crates/core/src/games.rs`; `crates/runtime/src/benchmark.rs` | `M-U2` acceptance anchors stay present with `pub enum Game` and benchmark module declarations. |
| `#78` | `ROADMAP.md`; `crates/core/src/saves.rs`; `crates/core/src/run_env.rs` | `M-U3` acceptance anchors preserve `saves.rs` helpers and `BB_TINY_READBACK`/`BB_TOGGLE2` runtime toggles. |
| `#250` | `android/apk/src/save_relay.rs`; `Relay.java`; `components.lock.json`; `AndroidManifest.xml.in` | Stage 7.05 save-relay keeps `SAVE_SLOT_MIN`, `package org.uncharted.universal;`, `"arm64-v8a"`, and all 5 manifest placeholders. |
| `#851` | `android/README.md`; `LICENSES.md`; `apk/README.md`; `scripts/build_apks.sh` | Docs and build script stay populated; retired static manifests (`AndroidManifest.xml` and `manifests/{u2,u3}/AndroidManifest.xml`) stay absent. |
| `#930` | `msys2-env.sh`; `.github/workflows/{build,check}.yml`; `packaging/windows/{README.md,build_ffmpeg.sh}` | Shared MSYS2 CLANG64 env (`MSYS2_ROOT`), `mingw-w64-clang-x86_64-` package specs across CI/docs, and `LGPL-2.1` FFmpeg build script. |
| `#823` | `docs/code-map.md`; `crates/core/src/launch.rs`; `crates/cli/src/main.rs` | Code map indexes `hub_bundle.rs`, `hub_discover.rs`, `hub_service.rs`; launch/CLI modules stay populated; retired `docs/maps/overview.md` stays absent. |

## Modern `#23` Auditor Contract

Every Wave 71 Python script starts with the 4-line `#23` header: `SPDX-License-Identifier: GPL-2.0-only`, `What it does`, `How it fits`, and `What to read next`. Both auditors are strictly standard-library, avoid `subprocess`, and expose `audit_repo(root: Path) -> dict[str, Any]` returning:

- `wave` (`71`), `issues` (tuple of 7 integers serialized as a JSON list),
- `total_findings`, `error_count`, `warning_count`,
- `ok` (`error_count == 0`), `clean` (`total_findings == 0`),
- `by_issue` (stringified issue ID counts), and `findings` (list of `{issue, severity, path, message}`).

Both CLIs accept `--root` / `--repo-root`, `--json`, and `--strict`. Exit code is `1` when `error_count > 0` or when `--strict` is set and `not clean`; otherwise `0`.

## Synthetic Negative-Test Strategy

Each test suite carries exactly **24** `test_*` methods in `unittest.TestCase`:

1. **Dynamic module loading** registers `sys.modules[spec.name] = module` before `exec_module` so dataclasses and type hints resolve cleanly across Python 3.10–3.13.
2. **Baseline fixture and live-repo verification** assert `clean is True`, `ok is True`, zero errors, zero warnings, and valid JSON schema on both a minimal synthetic temp tree and the real repository checkout when `Cargo.toml` is present.
3. **CLI and `#23` header checks** run `main()` in-process with `contextlib.redirect_stdout(io.StringIO())` across `--root`, `--repo-root`, `--json`, and `--strict`.
4. **Per-issue negative mutations** cover missing files, empty files, dropped tokens (e.g., `BB_LANGUAGE`, `fsr4_shaders`, `65504.0`, `DeferGuestCopy`, `@PACKAGE_NAME@`, `hub_service.rs`), and reappearance of retired paths (`android/apk/AndroidManifest.xml`, `android/apk/manifests/{u2,u3}/AndroidManifest.xml`, `docs/maps/overview.md`).

## Post-Stack Base-File Follow-Ups

- Confirm CI wires both Wave 71 auditors into `.github/workflows/check.yml` alongside Wave 70 scripts once merged.
- Keep `tools/fetch_fsr4_assets.sh` and `packaging/windows/build_ffmpeg.sh` aligned with upstream `GPL-2.0` / `LGPL-2.1` distribution checks.
- On real hardware, pair these static gates with visual capture runs for Russian overlay glyphs (`#70`), RDNA 4 black-weapon regression (`#144`), U2/U3 DOF blur (`#129`), U1 tile striping (`#128`), U3 geometry/video playback (`#63`/`#64`), RCAS ghosting (`#108`), and Sully follow-mission vertices (`#160`).
- Re-verify Android Stage 7.05 APK build outputs against `android/apk/AndroidManifest.xml.in` after any launcher package rename (`#250`, `#851`).
- Regenerate `docs/code-map.md` whenever `hub_*` modules or top-level crates are added or renamed (`#823`).
- Avoid raw Slint tr macro strings in audit docs and scripts; refer to them in prose as the Slint tr macro where localization flows are discussed.
