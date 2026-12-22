# Wave 60 Execution Plan: Runtime Probe, GPU Wave64/PGO, and Active Docs Convergence

- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Date:** `2026-12-20`
- **Base Branch / Commit:** `swarm/wave59-roadmap-build-train` @ `12a618ca85706cbf4d5d0c544fe1aadc0c77cb72` (PR `#1177`)
- **Wave Train:** Wave Train 30 (`Wave 60`), **Neon Builder (Waves 2 & 3)**
- **Covered Issues:** `14` total
  - **Wave 2 (`7` issues):** `#1014`, `#1000`, `#963`, `#959`, `#953`, `#938`, `#932`
  - **Wave 3 (`7` issues):** `#967`, `#909`, `#895`, `#838`, `#837`, `#833`, `#832`

## Executive Summary

Wave 60 locks in two high-leverage convergence tracks on top of Wave 59 (`12a618ca85706cbf4d5d0c544fe1aadc0c77cb72`):

1. **Wave 2 (Runtime Probe, Settings, Build Gating, Intra-Crate FFI, Errno, Core Identity & CLI Fixtures):** Retires leftover `src/probe.c` duplication and Bloodborne/deleted-script strings (`#1014`), removes duplicate profile/table/INI/`Effects[]`/`model_lod` code in `gpu/shim/bbport_settings.{h,cpp}` (`#1000`), gates `bbnet` behind `BB_ONLINE=OFF` and deduplicates `bb-probe`/`atrac9`/Windows stack flags (`#963`), eliminates intra-crate `extern "C"` roundtrips and split `AppContent`/`resolve_chain` definitions (`#959`), consolidates FreeBSD `errno` and TLS slots into `crates/runtime/src/errno.rs` (`#953`), unifies `BB_GAME_DIR` lookup and SCE ELF64/SELF dynamic-table parsing in `crates/core` (`#938`), and shares `crates/cli/tests/common/mod.rs` fixtures while removing stub-era `NOT_BUILT` exit-code `3` assertions (`#932`).
2. **Wave 3 (GPU SideQueue, PGO & Test Execution, Wave64 16-Lane Subgroup, Triage & Active Docs):** Consolidates `BufferCache` `SideQueue` `eErrorDeviceLost` handling, `DeferGuestCopy`, and `UploadCopies` branches (`#967`), enforces `BB_PGO_MAX_UNMATCHED`, `pgo/merged.profdata` refresh tracking, and full execution of Linux/Windows GPU unit tests including `shader-preload-test` and `shim-boundary-test` (`#909`), removes hardcoded 32-lane assumptions in `LowerWave64BallotPass` with a 16-lane subgroup test (`#895`), fixes inaccurate triage claims in `docs/shadps4-triage.md` and `vk_presenter.cpp` (`#838`), achieves exact header parity between `gpu/shim/bbport_core_boundary.h` and `docs/shadps4-core-delta.md` (`#837`), clears pre-Universal drift across 7 active `docs/` pages (`#833`), and aligns `docs/MODS.md`, `docs/ru/MODS.md`, `docs/continue-screen.md`, and `docs/keyboard-prompts.md` (`#832`).

Both Wave 2 and Wave 3 are guarded by stdlib-only Python 3 drift auditors using character-level brace-balanced body extraction (`_extract_braced_body`) and strict single-mutation `unittest` suites (`24` tests each, `48` total).

---

## Wave 2: Probe, Shim Settings, `bbnet`, FFI, Errno, Core & CLI Tests

`ISSUES = (1014, 1000, 963, 959, 953, 938, 932)`

### `#1014` — `src/probe.c` Retirement & Deleted Script / Bloodborne Leftovers
- **Root-Cause Locations:** `src/probe.c`, `crates/runtime/src/loader/entry.rs`, `crates/runtime/src/lib.rs`, `crates/runtime/src/services.rs`, `crates/runtime/include/uncharted_runtime.h`
- **Target Converged Invariant:**
  - `src/probe.c` is retired (Stage 3.17e). If still present, it must not duplicate `sfo_value`, `apply_patches`, `movbe_decode`, `runtime_fault_recover` / `runtime_fault.c`, redundant C pattern scanners (`find_masked`, `find_pattern`, `find_unique_pattern`), or an inline `#ifdef _WIN32` `VirtualAlloc` loop inside `install_guest_hooks` (must call `near_image_memory`).
  - `crates/runtime/src/loader/entry.rs` removes `RestartPlan::RunSh`, `"run.sh"`, `"run.py"`, `execlp("bash"`, `"Bloodborne"` fallback title strings, and duplicate `param.sfo` (`\0PSF`) parsing in favor of `uncharted_core::sfo`.
  - `crates/runtime/src/lib.rs` drops `#![allow(unused_variables)]` and `"no game loader yet"`.
  - `crates/runtime/src/services.rs` drops `"run.py sets it"` / `run.py` in `BB_LOADEXEC_FILE` messages.
  - `crates/runtime/include/uncharted_runtime.h` drops `"Bloodborne sound flag"`.
- **Revisit / Regression Trigger:** Any new fallback launcher path reintroducing `run.sh`/`run.py` or a standalone C SFO/scanner copy.

### `#1000` — `gpu/shim/bbport_settings.{h,cpp}` Deduplication & Dead Bloodborne Symbols
- **Root-Cause Locations:** `gpu/shim/bbport_settings.h`, `gpu/shim/bbport_settings.cpp`, `tests/test_settings_roundtrip.cpp`
- **Target Converged Invariant:**
  - Remove `DetectDeviceProfile` duplication (canonical source: `crates/core/src/profile.rs::detect_with_os_release`).
  - Replace the stale 4-entry `OutputWidths[]` table so resolution presets align with `app/src/vm/settings.rs`'s 8 `RESOLUTIONS` (`5120x2160`, `1600x900`, `2880x1620`, `3200x1800` included).
  - Remove `vblank_hz == 45`, `StereoAnaglyph`, `bbport.ini` persistence, and dead Bloodborne symbols (`Effects[`, `EffectCount`, `cheat_no_death`, `cheat_rally_no_decay`, `tweak_no_rally`, `tweak_ragdoll`, `model_lod`, `startup_model_lod`, `startup_effects`, `patches/Bloodborne.xml`, `scripts/patches.py`).
  - Clean `tests/test_settings_roundtrip.cpp` of dead `model_lod`, `effects`, and `EffectCount` roundtrip assertions.
- **Revisit / Regression Trigger:** Any divergence between C++ shim resolution tables and Slint/TS `RESOLUTIONS`, or any reintroduction of `bbport.ini`.

### `#963` — `BB_ONLINE=OFF` `bbnet` Gating & `bb-probe` / `atrac9` Build Deduplication
- **Root-Cause Locations:** `gpu/CMakeLists.txt`, `gpu/shim/bbgpu.cpp`, `crates/runtime/build.rs`, `build.sh`
- **Target Converged Invariant:**
  - `gpu/CMakeLists.txt` declares `option(BB_ONLINE ... OFF)` and gates `target_link_libraries(bbgpu ... bbnet)` inside `if(BB_ONLINE)`.
  - `gpu/shim/bbgpu.cpp` gates `bbnet_register()` inside `#if defined(BB_ONLINE) && BB_ONLINE`.
  - Remove duplicate `add_executable(bb-probe` alongside `uncharted-run` in `gpu/CMakeLists.txt`.
  - Centralize `atrac9` compilation and Windows `--disable-high-entropy-va` / `16777216` stack flags so they are not duplicated three ways across `gpu/CMakeLists.txt`, `crates/runtime/build.rs`, and `build.sh`.
- **Revisit / Regression Trigger:** Enabling `bbnet` unconditionally or adding a new `atrac9` compile rule in a third build script.

### `#959` — `crates/runtime` Intra-Crate `extern "C"` FFI, `AppContent` & `resolve_chain`
- **Root-Cause Locations:** `crates/runtime/src/services.rs`, `crates/runtime/src/trophy.rs`, `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/host.rs`, `crates/runtime/src/content.rs`, `crates/runtime/src/abi/host.rs`
- **Target Converged Invariant:**
  - Remove intra-crate `extern "C"` declarations for `runtime_file_open`, `runtime_file_read`, `runtime_file_close`, and `runtime_ndgi_set`.
  - Replace raw C-pointer calls to `runtime_savedata_pick` and `uncharted_benchmark_pad`, and remove `UserDirFn` / `runtime_trophy_bind` C callback self-threading.
  - Eliminate `#[cfg(not(uncharted_loader))]` stubbing `playgo_chunk_count` to `None`.
  - Place `sceAppContentAddcontMount`, `sceAppContentAddcontEnqueueDownload`, and `sceAppContentDownloadDataGetAvailableSpaceKb` in `crates/runtime/src/content.rs` (not `services.rs`).
  - `fn invitation_term` delegates directly to `dialog_term(INVITATION)`.
  - `crates/runtime/src/abi/host.rs` defines a single shared module table instead of duplicating `resolve_chain` / `report_modules` across `cfg(uncharted_loader)` and `cfg(not(uncharted_loader))`.
- **Revisit / Regression Trigger:** Adding new Rust-to-Rust `extern "C"` shims inside `crates/runtime`.

### `#953` — Consolidated FreeBSD `errno` Module & Single `ERRNO` TLS Slot
- **Root-Cause Locations:** `crates/runtime/src/errno.rs`, `crates/runtime/src/file/guest.rs`, `crates/runtime/src/file.rs`, `crates/runtime/src/kernel.rs`, `crates/runtime/src/sync.rs`
- **Target Converged Invariant:**
  - `crates/runtime/src/errno.rs` is the sole internal errno module, exporting `errno_slot`, FreeBSD constants, the `0x8002_0000` SCE wrapper, and host-to-guest conversion reusing `os::errno_from_win32`.
  - No duplicate `thread_local!` `ERRNO` or `GUEST_ERRNO` declarations outside `errno.rs`.
  - No private `extern "C" { fn runtime_errno` in `file/guest.rs`, no duplicate `mod errno` in `sync.rs`, and no independent `0x8002_0000` / `from_host_code` tables outside `errno.rs`.
- **Revisit / Regression Trigger:** Any new module defining its own thread-local errno slot or duplicating SCE error-base bitmasking.

### `#938` — Unified `BB_GAME_DIR`, Shared `Game` Identity & SCE ELF64/SELF Dedup
- **Root-Cause Locations:** `crates/core/src/prepare.rs`, `crates/core/src/setup.rs`, `app/src/load.rs`, `android/apk/src/game.rs`, `crates/core/src/link.rs`, `crates/core/src/patches.rs`, `crates/core/src/dump.rs`
- **Target Converged Invariant:**
  - `prepare.rs` (`locate`) and `setup.rs` (`dump_folder`) share a single canonical `BB_GAME_DIR_U1..3` -> `BB_GAME_DIR` lookup without independent loops or redundant `dump_dir` pass-through in `app/src/load.rs`.
  - `android/apk/src/game.rs` references shared `uncharted_core` / generated game metadata rather than hardcoding divergent `"big2-ps4_Shipping.elf"` / `"big3-ps4_Shipping.elf"` tables.
  - No duplicate `PT_SCE_DYNLIBDATA` / `DT_SCE_JMPREL` parsers across `prepare.rs` and `link.rs`.
  - No uncalled/divergent `fn eboot_segments` subtracting `EBOOT_BASE` in `patches.rs`.
  - No duplicate SELF entry-flag (`0x800`) loops across `dump.rs` and `prepare.rs`.
- **Revisit / Regression Trigger:** Adding a new game executable name or ELF/SELF segment flag outside `crates/core`.

### `#932` — Shared `crates/cli` Test Fixtures & Removal of `NOT_BUILT` Exit Code `3`
- **Root-Cause Locations:** `crates/cli/tests/common/mod.rs`, `crates/cli/tests/cli.rs`, `crates/cli/tests/hub_loopback.rs`, `crates/cli/src/setup.rs`, `crates/cli/src/commands/tests.rs`
- **Target Converged Invariant:**
  - `crates/cli/tests/common/mod.rs` exists and is imported via `mod common;`.
  - No duplicate local `struct TempDir` or `struct Temp` definitions in `cli.rs`, `hub_loopback.rs`, or `setup.rs`.
  - No stub-era `NOT_BUILT` exit-code `3` acceptance assertions (`1 | 3`, `== NOT_BUILT ||`, or status `3` acceptance on `prepare` / `steam-add`).
- **Revisit / Regression Trigger:** Copy-pasting temp directory helpers in new CLI integration tests.

---

## Wave 3: GPU SideQueue, PGO, Wave64 16-Lane, Triage & Active Docs

`ISSUES = (967, 909, 895, 838, 837, 833, 832)`

### `#967` — `BufferCache` `SideQueue` `eErrorDeviceLost` Helper, `DeferGuestCopy` & `UploadCopies`
- **Root-Cause Locations:** `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`
- **Target Converged Invariant:**
  - `DownloadOnSideQueue`, `ReadBackOnFaultThread`, and `ExecuteLanding` route through a shared `SideQueue` submit/wait helper with uniform `eErrorDeviceLost` / `Vulkan::DeviceLost` handling (no raw `side.queue.submit` without `eErrorDeviceLost`, no 3x copy-pasted `TimelineSemaphoreSubmitInfo` + `side.queue.submit` blocks).
  - `BufferCache::DeferGuestCopy` removes unused `bool guest_part` / `bool gated` default-false dead branches and duplicated `landing_queue` arena-clamping logic vs `DeferGuestCopyBatch`.
  - `BufferCache::UploadCopies` contains at most one `BbToggle::Disabled(BbToggle::DeferredUploads)` check (no duplicate consecutive guard).
- **Revisit / Regression Trigger:** Adding another `SideQueue` submit path without routing through the shared helper.

### `#909` — `BB_PGO_MAX_UNMATCHED`, `pgo/merged.profdata` Refresh & Full GPU Test Execution
- **Root-Cause Locations:** `.github/workflows/build.yml`, `build.sh`, `gpu/CMakeLists.txt`, `docs/ci-workflows-unblock-patch.md`
- **Target Converged Invariant:**
  - `.github/workflows/build.yml` explicitly sets `BB_PGO_MAX_UNMATCHED=` in the Windows release build step (or `build.sh` / `docs/ci-workflows-unblock-patch.md` enforces a default ceiling when unset) and tracks `pgo/merged.profdata` refresh cadence.
  - `build.sh` removes `${tests[@]:0:13}` slice truncation so all 14 previously skipped Linux GPU unit tests execute: `tiny-readback-test`, `small-readback-test` / `small-readback-batch-test`, `macro-mip-tiling-test`, `vram-fallback-test`, `vram-probation-test`, `clear-state-and-submit-waits-test`, `bind-state-cache-test`, `nv-perf-diag-test`, `signal-flip-gate-test`, `u2-stall-guards-test`, `video-pacing-test`, `runtime-resize-test`, `videodec-recovery-test`, `movie-scaling-test`.
  - `shader-preload-test` and `shim-boundary-test` are built and executed on both Linux and Windows (not left `EXCLUDE_FROM_ALL` unexecuted).
- **Revisit / Regression Trigger:** Reintroducing array slicing in `build.sh` or adding an `EXCLUDE_FROM_ALL` test target without an explicit runner invocation.

### `#895` — `LowerWave64BallotPass` 16-Lane Tensor/Mali Subgroup Support
- **Root-Cause Locations:** `gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp`, `gpu/CMakeLists.txt`, `build.sh`
- **Target Converged Invariant:**
  - Replace hardcoded 32-lane assumptions (`num_threads <= 32`, `Imm32(5)` bitshift, `Imm32(31)` lane mask) with `num_threads <= profile.subgroup_size`, `std::countr_zero(profile.subgroup_size)` (or `subgroup_size`-derived shift), and `profile.subgroup_size - 1`, supporting `subgroup_size == 16` ballot aggregation.
  - Register and run a unit test target covering `LowerWave64BallotPass` with `subgroup_size = 16` in `gpu/CMakeLists.txt` and `build.sh`.
- **Revisit / Regression Trigger:** Any new wave64 lowering pass assuming 32-lane warp width.

### `#838` — `docs/shadps4-triage.md` & `vk_presenter.cpp` Comment Accuracy
- **Root-Cause Locations:** `docs/shadps4-triage.md`, `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`
- **Target Converged Invariant:**
  - Remove false claims `"screenshot and ImGui overlay removed as a port trim"`, `"#4818 pending upstream"`, and deleted C runtime reference `runtime_file.c`.
  - Document `BbOverlay`, `DumpRaw` / `BB_FRAME_DUMP_TRIGGER`, `bbgpu_movie_fit_rect` / `bbgpu_notify_resize`, `BbStereo`, landed `#4818`/`#5118`/`#5737`/`#5761`/`#5524`, `BB_GC_BUDGET_CAP_MB` in `texture_cache.cpp`, `vk_instance.cpp` (`VertexInputDynamicDenied`, `LowLatency::PrepareDevice`, `BB_GPU_CHECKPOINTS`), `vk_rasterizer.cpp` (`ScaleMotionBlur`, `bbgpu_safe_area`), and `vk_pipeline_cache.cpp` (`BbShaderPreload::CacheIdentity`).
- **Revisit / Regression Trigger:** Landing a new `video_core` hook without updating `docs/shadps4-triage.md`.

### `#837` — `docs/shadps4-core-delta.md` Parity with `AllowedShimHeaders`
- **Root-Cause Locations:** `gpu/shim/bbport_core_boundary.h`, `docs/shadps4-core-delta.md`
- **Target Converged Invariant:**
  - Every `"bbport_*.h"` / `"bbgpu*.h"` header listed inside `AllowedShimHeaders` in `gpu/shim/bbport_core_boundary.h` (including `bbport_stereo.h`, `bbport_dlss_policy.h`, and `bbport_core_boundary.h`) is documented in `docs/shadps4-core-delta.md`.
  - No stale header appears in `docs/shadps4-core-delta.md`'s boundary section if it is absent from `AllowedShimHeaders`.
- **Revisit / Regression Trigger:** Adding or removing a shim header in `AllowedShimHeaders` without updating `docs/shadps4-core-delta.md`.

### `#833` — Active `docs/` Pages Pre-Universal Drift Cleanup
- **Root-Cause Locations:** `docs/README.md`, `docs/BUILDING_LINUX.md`, `docs/LINUX_BUILD.md`, `docs/PKG.md`, `docs/maps/overview.md`, `docs/MODS.md`, `docs/resolution.md`
- **Target Converged Invariant:**
  1. `docs/README.md`: Does not call `SPEC.md` `"approved spec"` while `SPEC.md` says `"Approval: pending"`.
  2. `docs/BUILDING_LINUX.md`: No unflagged `iannitram/uncharted_pc.git`, `git checkout linux`, `out/bb-probe`, or `BB_EXE`.
  3. `docs/LINUX_BUILD.md`: No unflagged `cd ~/uncharted_pc` or `run.sh`.
  4. `docs/PKG.md`: Replaces deleted `tests/test_pkg.py` with Rust `crates/core` pkg test reference.
  5. `docs/maps/overview.md`: No unflagged `src/runtime*.c`, `run.sh`, `sync-upstream.yml`, or nonexistent `docs/maps/loader.md`.
  6. `docs/MODS.md`: Removes `"The launcher now has a Mods group"`, `bbport/mods`, `~/.local/share/bbport`, and `patches/Bloodborne.xml`.
  7. `docs/resolution.md`: Covers Linux M21a startup render-size behavior and documents `01.02` vs `01.00` (`games::SUPPORTED`).
- **Revisit / Regression Trigger:** Copying legacy `uncharted_pc` or Bloodborne instructions into active documentation without an explicit historical marker.

### `#832` — `docs/MODS.md`, `docs/ru/MODS.md`, `docs/continue-screen.md` & `docs/keyboard-prompts.md`
- **Root-Cause Locations:** `docs/MODS.md`, `docs/ru/MODS.md`, `docs/continue-screen.md`, `docs/keyboard-prompts.md`
- **Target Converged Invariant:**
  - `docs/MODS.md` and `docs/ru/MODS.md` drop `<legacy_bb_dump_root>`, `CUSA<5-digit-id>`, `AppVer="01.09"` / `1.09`, `bash run.sh`, `play u1 --dump`, `out/mod-game-`, `BB_MODS_CONFIG`, and `"Third-party patches"` UI group claims; `docs/MODS.md` documents `crates/core/src/mods.rs` JSON overlay status and `uncharted-universal patches --patches-dir`.
  - `docs/continue-screen.md` drops `"waiting for the owner's 'approved' on #288"` and `"written by the Python launcher"`, and documents the Stage `2.04`–`2.06` Slint implementation.
  - `docs/keyboard-prompts.md` drops `runtime_pad.c`, `Tk keysym`, and any empty trailing `## Steam Deck buttons (Linux fork)` section.
- **Revisit / Regression Trigger:** Translating outdated English mod docs into `docs/ru/MODS.md` without updating both together.

---

## CLI Verification Commands

```bash
# Wave 2 auditor (strict mode & JSON output)
python3 tools/check_wave60_probe_shim_settings_bbnet_ffi_errno_and_cli_tests.py --root . --strict --json
python3 -m unittest -v tests/test_wave60_probe_shim_settings_bbnet_ffi_errno_and_cli_tests.py

# Wave 3 auditor (strict mode & JSON output)
python3 tools/check_wave60_gpu_sidequeue_pgo_wave64_triage_and_active_docs.py --root . --strict --json
python3 -m unittest -v tests/test_wave60_gpu_sidequeue_pgo_wave64_triage_and_active_docs.py
```

Exit codes:
- With `--strict`: returns `1` if any `ERROR` or `DRIFT` finding exists; `0` otherwise.
- Without `--strict`: returns `1` only if any `ERROR` finding exists; `0` otherwise.
