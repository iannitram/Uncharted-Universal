# Uncharted-Universal Handoff (2026-12-16 — Post-Wave-2 Merged, Wave 3 Partially Pushed & Spec Staged)

## Hard Rules (Must Follow)
1. **No game data:** Never commit game data, dumps, extracted assets, keys, firmware, or offsets (`tools/check_no_game_data.sh` must pass).
2. **Privacy:** Never write the owner's personal first or last name anywhere; always write `"the owner"`.
3. **Branch safety:** Never push raw unreviewed commits directly to `main`, never force-push, and never delete branches (use PRs + Carbon review + `merge_pull_request`).
4. **Protected files:** Do not edit `.github/workflows/`; never add secrets. (`SPEC.md` and `PIPELINE.md` were explicitly approved on `2026-12-16`; any new Must/Won't change requires owner approval.)
5. **Licensing:** Preserve `GPL-2.0-only` (and upstream `SPDX-License-Identifier`) licence headers.
6. **`bloodborne-native/*` GPL-3.0 quarantine:** Never pull commits after `2026-12-15T11:08Z` into this `GPL-2.0-only` repo.

---

## 2026-12-16 Owner Rulings (Staged on `gemini/spec-approve-2026-12-16`, Ready for PR/Merge)
1. **iOS / iPadOS Retired:** *"Take ios builds off the table. Ios dev has been too much of a pain-in-the-ass to be a hobby."* — iOS/iPadOS `.ipa` / SideStore / Simulator device builds are retired from `1.0` and `1.x` (`SPEC.md` `Won'ts`); **macOS (Apple silicon)** remains in `1.0` (`M15`, `M16`, `M18`).
2. **Controller (`M16`) Approved:** *"Controller Approved"* — full controller play, hotplug, controller-driven launcher, and setup-generated Xbox/PlayStation/Nintendo button prompts across all four `1.0` devices (AMD handheld, Strix Halo tablet, RTX 3090 Ti desktop, and Mac).
3. **Save Relay (`M18`) Approved for `1.0` (Upstream-Trackable):** *"Yes. Use the save relay repo. Don't write it from scratch. Incorporate it such a manner that will make bringing in upstream save relay fixes/commits/easier. But 1.0, yes"* — incorporate `iannitram/save-relay` through clean upstream-trackable boundaries (pinned release locks/C-FFI/CLI contracts verified by `relay/contract.rs`) so upstream fixes pull in directly.
4. **Android (`M17`, `1.x`) Approved with Dropbox & Google Drive via `save-relay`:** *"Android/thin/resuable - Dropbox/Google Drive downloads. Yes. That's part of the save relay code (you may need to rewrite the code and roadmaps for this.)"* — three thin per-game APKs pulling resumable game-file downloads from Dropbox or Google Drive via `iannitram/save-relay` (`#852`).
5. **`SPEC.md` & `PIPELINE.md` Approved (`2026-12-16`):** Flipped to **approved `2026-12-16`** on branch `gemini/spec-approve-2026-12-16`, lifting the `Track 3` freeze for `M15` (Mac), `M16` (Controller), and `M18` (Save Relay).

---

## Live GitHub State (Verified 2026-12-16 End-of-Session)

### Merged on `main` (`a0b61b673fd51190bf0064703ddee6f1049b3c80`)
- **Audit & Wave 1 (`#1033`–`#1043`):** Merged into `main` (`#1024`–`#1030`, `#634`, `#696`–`#707`, `#710`, `#716`, `#717`, `#719`, `#724`, `#727`, `#861`, `#869`, `#907`).
- **Wave 2 (`#1046`, `#1052`, and rebased Mixdown PR `#1060` superseding `#1044`, `#1045`, `#1047`–`#1051`):** Merged into `main` (`#642`, `#664`, `#669`, `#670`, `#672`, `#674`, `#685`, `#686`, `#688`–`#690`, `#715`, `#718`, `#721`–`#723`, `#725`, `#726`, `#728`, `#780`, `#784`, `#864`, `#865`, `#868`, `#871`, `#879`, `#881`, `#889`, `#890`, `#892`, `#898`, `#902`, `#910`, `#1016`, `#1031`).

### Pushed on Branches (NOT Merged into `main`)
- **`gemini/spec-approve-2026-12-16`** — Ready to open PR, Carbon-review, and merge into `main`. Contains approved `SPEC.md`, `PIPELINE.md`, updated `ROADMAP.md`, `CHANGELOG.md`, `HANDOFF.md`, and `docs/code-map.md`.
- **Wave 3 Car 1 (`#667`, `#668`, `#885`, `#887`, `#891`, `#897`, `#899`, `#903`, `#904`, `#908`) — 32 of 40 files pushed & `0`-byte verified:**
  - `gemini/w3-c1-slice-1` (`8db108d3aca63bc51dba783c96c77f42a599a908`) — **DONE (`0`-byte diff, 2 files):** `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` (split cleanly at `Rasterizer::DispatchIndirect`), `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer_tail.inc`.
  - `gemini/w3-c1-slice-2` (`2d6db6ac934d2288b94e711e69a630488028196c`) — **DONE (`0`-byte diff, 10 files):** `src/probe.c`, `gpu/CMakeLists.txt`, `tests/test_sampler.cpp`, `crates/runtime/src/benchmark.rs`, `tests/test_pipeline_cache_claims.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.h`, `gpu/shadps4/video_core/texture_cache/sampler.cpp`, `tests/test_overlay_layout.cpp`, `gpu/shadps4/video_core/texture_cache/sampler.h`, `gpu/shim/bbport_overlay_layout.h`.
  - `gemini/w3-c1-slice-3` (`8c984729cf22cc1871a0b5831bac9bad76569668`) — **DONE (`0`-byte diff, 10 files):** `gpu/shadps4/video_core/amdgpu/liverpool.cpp`, `tests/test_m21_simulated_windows.cpp`, `crates/runtime/src/pad/hooks.rs`, `tests/test_op_nclamp.cpp`, `gpu/shim/bbgpu.cpp`, `crates/runtime/include/uncharted_runtime.h`, `tests/test_slot_vector.cpp`, `gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp`, `gpu/shim/core/signals.h`, `gpu/shadps4/shader_recompiler/frontend/decode.h`.
  - `gemini/w3-c1-slice-4` (`0e4f701a4cd05b480e7792424c3c4bd80771af15`) — **PARTIAL (1 of 9 files pushed):** `crates/runtime/src/services.rs` is pushed (`43 insertions, 2 deletions`); the other 8 files were still in `/tmp/work_w3_car1` when the sandbox container restarted during pause.
  - `gemini/w3-c1-slice-5` (`cec1ccb99d809cc8e3057ab81542f38dda2b0571`) — **DONE (`0`-byte diff, 9 files):** `gpu/shadps4/video_core/texture_cache/texture_cache.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp`, `crates/runtime/src/benchmark_run.rs`, `gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp`, `crates/core/src/tune.rs`, `crates/runtime/src/loader/hooks.rs`, `crates/core/src/run_env.rs`, `gpu/shadps4/common/slot_vector.h`, `tests/test_gpu_runtime_stubs.cpp`.
  - `gemini/wave3-car1-track1-mixdown` (`b332d26f0ca70ea3767505027a718ed36e57a2a3`) — Still at the Wave 2 mixdown base; do NOT merge slices into it until Slice 4's remaining 8 files are complete.

### Lost During Sandbox Container Restart (Need Re-Apply in Next Chat)
The sandbox container restarted while paused, wiping `/tmp/work_w3_car1` and `/tmp/work_w3_car2`. Nothing already pushed to GitHub was lost. Re-apply these two small sets cleanly on top of the pushed slices:
1. **Remaining 8 files of `gemini/w3-c1-slice-4`** (check `git diff main..gemini/w3-c1-slice-4` for `services.rs`, already pushed):
   - `gpu/shim/bbport_overlay.cpp` (`#899` M21e narrow/portrait scaling for `BbOverlay::Menu()` and `ResizeBanner()`)
   - `tests/test_pm4_wait_reg_mem.cpp` (`#891` `PendingFenceValue` shortcut test)
   - `gpu/shadps4/video_core/renderer_vulkan/vk_camera_motion.cpp` (`#668` follow-camera hook)
   - `gpu/shadps4/video_core/texture_cache/texture_cache.h` (`#904` / `#667` cache headers)
   - `crates/core/tests/run_env.rs` (`#668` `BB_BENCHMARK` env tests)
   - `tests/test_motion_shaders.cpp` (`#903` / `#887` shader validation test)
   - `crates/core/tests/bench.rs` (`#668` `Ended::NoGameplay` tests)
   - `gpu/shim/common/assert.cpp` (`#667` driver-DLL VEH filtering)
2. **Wave 3 Car 2 (`#912`, Refs `#619`) — 7 files** (branch `gemini/wave3-car2-912-eop-and-smoke-tests` off `gemini/wave3-car1-track1-mixdown`):
   - `crates/runtime/src/loader/entry.rs` (wire `patch_eop_tick_wait`)
   - `crates/runtime/src/loader/hooks.rs` (port `patch_eop_tick_wait` via `iced_x86` + unit tests)
   - `crates/runtime/tests/uncharted_run.rs` (4 integration tests)
   - `tests/test_boot_smoke.py`, `tests/test_eop_matcher.c`, `tests/test_probe.py`, `tests/test_runtime.c` (decouple from `src/`)

---

## Immediate Next Steps (Next Chat)
1. **Finish `gemini/w3-c1-slice-4`:** Re-apply the 8 remaining files above on `gemini/w3-c1-slice-4` (preserving `services.rs`), merge `gemini/w3-c1-slice-1..5` into `gemini/wave3-car1-track1-mixdown`, run `cargo fmt --check`, `cargo clippy --workspace --all-targets --all-features -- -D warnings`, full `cargo test`, C/Python tests, and `tools/check_no_game_data.sh`.
2. **Open, Carbon-review & merge Wave 3 Car 1 PR** (`gemini/wave3-car1-track1-mixdown` -> `main`, `Closes #667, #668, #885, #887, #891, #897, #899, #903, #904, #908`).
3. **Re-apply, push, Carbon-review & merge Wave 3 Car 2 PR** (`#912`, `Refs #619`, 7 files above) into `main`.
4. **Open, Carbon-review & merge `gemini/spec-approve-2026-12-16` -> `main`** so approved `SPEC.md`, `PIPELINE.md`, `ROADMAP.md`, `CHANGELOG.md`, `HANDOFF.md`, and `docs/code-map.md` are live on `main`.

---

## Remaining Unblocked Work to 1.0 (After Wave 3 + Spec Approval Merge)

### 1. Track 1 Remaining (`M1`–`M14`, `M19`–`M21`)
- **`R1.28` (Hubs & Shader Preload):** `#856` (GUI Build Hub serving & pairing code), `#857` (remaining `bundle.txt`/`fleet.txt` publishing hooks), `#905` (M12 end-to-end `shaders/` + `shader_preload`).
- **`R1.29` (Localization, Docs & Installer):** `#882` (M10 dynamic Rust/Slint localization across `.po` catalogues), `#806` (`install.sh`), `#729`, `#821`–`#850` (docs), `#1023`.
- **`R1.30` (Runtime Remaining):** `#714`, `#720`, `#876` (`cfg(uncharted_loader)` gating), `#173` (device run).
- **`R1.31` (`src/` Deletion / M20):** `#911` (port remaining `src/probe.c` patches to `uncharted-run` & cut desktop play/packaging over from `bb-probe`), `#883` (`tools/gpu_capabilities.c`), `#877` (`uncharted_run_main.c`), `#803`, `#639`, `#641`, `#619` (delete remaining `src/`).
- **`R1.33` (Remaining `M8` GPU Bugs):** `#108`, `#128`–`#130`, `#140`, `#144`, `#154`, `#155`, `#160`, `#733`–`#800`.
- **`R1.34` (Linux LGPL-2.1 FFmpeg):** `#896`.

### 2. Track 3 Unblocked (`M15` Mac Apple Silicon, `M16` Prompts, `M18` Save Relay 1.0)
- **`R3.01` (`M16` Dump Icon-Sheet Prompt Generator):** `#863`, `#439` (`3.23`).
- **`R3.02` (`M15` Mac Recompiler & Packaging):** `#396`, `#862`, `#873`–`#875`, `#878`, `#880` (`8.03`, macOS Apple silicon scope — no iOS `.ipa` builds).
- **`R3.03` (`M15` Mac Route A Metal Renderer):** `#408`, `#884`, `#886`, `#888`, `#893`, `#894`, `#901`, `#906` (`8.04`, macOS ARM64).
- **`R3.04` (`M15`/`M16`/`M18` Mac App, GameController & Upstream-Trackable Save Relay):** `#409` (Mac app half), `#410` (Mac GameController), `#441` (Mac Metal button prompts), `#252` (`9.03` Mac Save Relay), `#859`, `#860`, and 4-device `9.02` Save Relay round trip.

### 3. Owner-Only & Post-1.0 (`1.x`)
- **`.github/workflows/` edits (owner-only):** `#913` (`ci_unittest.py` workflow wiring), `#872` (release `manifest.json` upload), `#909`, and removing/retiring `apple-ios.yml` if desired.
- **Track 2 (`needs-owner-device`):** `5.01` (Strix Halo), `5.02` (AMD handheld), `6.02` (RTX 3090 Ti desktop), `8.05`/`8.06`/`9.02` (Mac + 4-device Save Relay round trip), `10.01` (final design pass).
- **Track 4 (`1.x` Android & Won'ts):** `R4.01`–`R4.02` (Android thin APKs + `#852` rewriting custom `GameDownload.java` onto upstream-trackable `iannitram/save-relay` resumable Dropbox & Google Drive downloads + `#536`/`#895` Tensor/Mali + `#620` full Android game boot), `R4.03` (`8.08` Mac 1-hr soak, `8.10` Mac M21 resize, `#158`, `#167`, `#900`).
