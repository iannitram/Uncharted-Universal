# Wave 61 (Wave Train 31): Runtime Safety, Stage 3.17e, Win32 Packaging & GPU Vendor/Flip Plan

- **Repository**: `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Date**: `2026-12-20`
- **Stacked Base**: PR `#1178` (`swarm/wave60-roadmap-build-train` @ `05efd9bfe47c330510e140d562ddab64c875cb82`)
- **Scope**: **14 open issues** across **Wave 2** (`#829, #827, #619, #877, #911, #639, #641`) and **Wave 3** (`#845, #843, #842, #841, #592, #675, #847`).
- **Artifacts**:
  - `docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md` (this blueprint)
  - `tools/check_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py` (Wave 2 pure-stdlib drift auditor)
  - `tests/test_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py` (Wave 2 hermetic `unittest` suite, 24 tests)
  - `tools/check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py` (Wave 3 pure-stdlib drift auditor)
  - `tests/test_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py` (Wave 3 hermetic `unittest` suite, 24 tests)

> **Game-data hygiene**: This document uses `<TITLE_ID>` and `<legacy_bb_dump_root>` placeholders only. No raw retail title IDs or dump directory names appear anywhere in Wave Train 31 artifacts.

---

## Symmetric 14-Issue Matrix

| Issue | Subsystem & Files | Root Cause / Drift | Target Contract | Auditor & Test Hook |
| --- | --- | --- | --- | --- |
| `#829` | Runtime `unsafe` hygiene: `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs` | `unsafe { ... }` blocks (including `u2sniper::on_frame` sites around lines 315, 320 and `u2sniper.rs` lines 132, 145, 149, 163, 193+) lack `// SAFETY:` justifications required by `docs/code-map.md:94`. | Every `unsafe {` block carries an immediately preceding (or first-inner-line) `// SAFETY:` comment stating its invariant. | `check_issue_829` (Wave 2) |
| `#827` | Portability boundary: `crates/runtime/src/file.rs`, `file/tests.rs`, `trophy.rs`, `crates/recomp/src/guard.rs`, general `crates/` | Direct `std::os::*` imports/paths (`unix`, `fd`, `raw`, `windows`, `linux`) bypass `platform`, `steam`, and `crates/runtime/src/os.rs` (`docs/code-map.md:94`). | Zero `std::os::` usage outside `platform`, `steam`, and `crates/runtime/src/os.rs`. | `check_issue_827` (Wave 2) |
| `#619` | Stage `3.17e` C runtime retirement: `src/runtime_{memory,fiber,thread}.c`, `src/cpu_patch.c`, `src/red_zone.c`, `src/runtime_benchmark.c`, `src/compat_win.c` | Lingering unlinked C runtime files and unported benchmark / Windows compat helpers duplicate or stall Rust ownership in `crates/runtime`. | Retired C/H files absent; `crates/runtime/src/benchmark.rs` owns benchmarking; `os.rs`/`fiber.rs` own `bb_setjmp`/`bb_longjmp` and `pread`/`pwrite`. | `check_issue_619` (Wave 2) |
| `#877` | Win32 M20 & `cbindgen` parity: `gpu/CMakeLists.txt`, `crates/runtime/cbindgen.toml`, `include/uncharted_runtime.h`, `tests/header.rs` | `uncharted_run_main.c` boundary undocumented/ungated; `_WIN32` conditional exports of the 16 `fiber`/`thread` symbols risk drifting silently on non-Windows CI. | `cbindgen.toml` maps `"target_os = windows" = "_WIN32"`; `uncharted_runtime.h` exposes all 16 exports under `#if defined(_WIN32)`; `tests/header.rs` asserts `_WIN32` parity. | `check_issue_877` (Wave 2) |
| `#911` | `bb-probe` & `gpu_capabilities` retirement: `src/probe.c`, `tools/gpu_capabilities.c`, `src/import_names.inc`, `crates/core/src/patches.rs` | Legacy C probe/capability/import-name files remain alongside Rust replacements; patch parity and EOP matcher tests must stay intact. | Legacy C files retired; Linux `UNCHARTED_GPU_BUILD` + `-no-pie`/`mallopt`, Win32 `vectored_fault`/`MiniDumpWriteDump`/16 MiB TEB stack, all 7 gameplay patches, and EOP matcher tests verified. | `check_issue_911` (Wave 2) |
| `#639` | Win32 GPU runtime packaging: `packaging/windows/package.sh`, `crates/cli/src/commands.rs` | Packaging risks staging the 2 MB stub `target/release/uncharted-run.exe` instead of CLANG64 GPU-linked `out/uncharted-run.exe`, skipping DLL closure or GPU probe checks. | Stage `out/uncharted-run.exe` to `bin/uncharted-run.exe`, run `ldd` DLL closure, check `vulkan-1.dll`/`--probe`, and align with `resolve_runtime`. | `check_issue_639` (Wave 2) |
| `#641` | Win32 Rust target-triple parity (`SPEC.md:95`): `packaging/windows/package.sh`, `packaging/rust_faces.sh`, `packaging/windows/rust_licences.py` | Missing `--target x86_64-pc-windows-gnullvm` lets `cargo build` fall back to host `x86_64-pc-windows-msvc` (`+crt-static` mismatch). | `package.sh` and `rust_faces.sh` pass `--target x86_64-pc-windows-gnullvm` consistently to `cargo build` and `rust_licences.py`. | `check_issue_641` (Wave 2) |
| `#845` | Sirit `OpNClamp` patch markers: `gpu/third_party/sirit/include/sirit/sirit.h`, `src/instructions/extension.cpp`, `gpu/VENDOR.txt`, `docs/shadps4-triage.md` | Local `OpNClamp`/`GLSLstd450NClamp` patch (`5bdb6e6c` / PR `#5257`) lacks `bbport:` markers and vendor/triage tracking. | Adjacent `bbport:` markers on `OpNClamp` in both Sirit files plus matching entries in `gpu/VENDOR.txt` and `docs/shadps4-triage.md`. | `check_issue_845` (Wave 3) |
| `#843` | Local `gpu/shadps4/` patches (5 areas): `scene_resolution.h`, `taa_sharpen.comp`, `vk_pipeline_common.cpp`, `pm4_cmds.h`, `sampler.{h,cpp}` | Locally added/edited `gpu/shadps4/` files risk silent loss on vendor bumps without `bbport:` markers and triage/vendor entries. | Every present file carries a `bbport:` marker and is tracked in both `docs/shadps4-triage.md` and `gpu/VENDOR.txt`. | `check_issue_843` (Wave 3) |
| `#842` | Shadowed `gpu/shadps4/common/logging/log.h` | Dead local `LOG_*` macro rewrites include unconfigured `<spdlog/...>` headers while shadowed across CMake targets by `gpu/shim/common/logging/log.h`. | No unconfigured `<spdlog/` includes in shadowed `gpu/shadps4/common/logging/log.h`; clean upstream-restored or delegating shim header with `bbport:` note. | `check_issue_842` (Wave 3) |
| `#841` | 4 modified `gpu/shadps4/common/` headers: `serdes.h`, `logging/log.h`, `slot_vector.h`, `lru_cache.h` | Missing `bbport:` markers, missing `VENDOR.txt`/`shadps4-triage.md` coverage, and stale counts in `docs/apple/metal-renderer-inventory.md`. | All 4 headers marked `bbport:`, tracked in `gpu/VENDOR.txt` and `docs/shadps4-triage.md`, and inventoried consistently. | `check_issue_841` (Wave 3) |
| `#592` | Deferred flip landing-thread race: `vk_scheduler.cpp`, `vk_presenter.cpp`, `gpu/shim/` | `LandingGate::Active()` -> `SignalFlip` -> `Presenter::PrepareFrame` -> `draw_scheduler.Flush` calls `current_cmdbuf.end()` from a landing thread concurrently with command-thread recording. | Marshal flip flush onto command thread or guard `draw_scheduler` / `current_cmdbuf.end()` with mutex/owner-thread assertion. | `check_issue_592` (Wave 3) |
| `#675` | U1 intro movie right-edge dark column: `videodec2` / `bbgpu_movie_fit_rect` | Macroblock-aligned stride (`1840x1032` / `1920x1088`) leaks ~13 px of padded pixels beyond visible display width (`1835x1032` / `1920`). | Crop display rect / UV width to visible `frame_width` (`1835` / `1920`) instead of padded pitch/stride (`1840`). | `check_issue_675` (Wave 3) |
| `#847` | `PEERS.md` sync (`#427`, `#450`, `shadp2p`, `DLSS-FSR`) | Stale `(#427, partial)` heading after `#427`/`#450` merged; missing `Wozzardman/shadp2p` and `IFreemz/shadPS4-Bloodborne-DLSS-FSR` under `## Imported code`. | Remove stale `(#427, partial)` heading; record both imported-code peers under `## Imported code` (or track delta in `docs/wave-trains-status.md`). | `check_issue_847` (Wave 3) |

---

## Wave 2 Implementation Blueprints (`#829, #827, #619, #877, #911, #639, #641`)

### `#829` — `// SAFETY:` comments on `unsafe` blocks
- **Scope**: `crates/runtime/src/pad/hooks.rs` (including `u2sniper::on_frame` call sites near lines 315 and 320) and `crates/runtime/src/pad/u2sniper.rs` (sites near lines 132, 145, 149, 163, 193+).
- **Scanner discipline**: Must use a Rust-lifetime-safe scanner so lifetimes like `'a`, `'static`, and `&'a mut T` are never misparsed as unclosed single-quoted character literals.
- **Pass criteria**: Every `unsafe {` block outside comments and string literals has a `// SAFETY:` comment in the immediately preceding non-empty comment/code block or on the first line inside the `{ ... }` body. `unsafe fn` declarations are checked for unannotated inner `unsafe {` blocks or missing safety documentation.
- **Trap**: Putting `// SAFETY:` separated by a blank line or placing an unrelated `// TODO:` comment between `// SAFETY:` and `unsafe {` breaks readability and trips strict audits.

### `#827` — Ban `std::os::*` outside platform boundaries
- **Scope**: `crates/runtime/src/file.rs`, `crates/runtime/src/file/tests.rs`, `crates/runtime/src/trophy.rs`, `crates/recomp/src/guard.rs`, plus recursive scan of `crates/**/*.rs`.
- **Allowlist**: Files whose relative path contains `platform`, `steam`, or is `crates/runtime/src/os.rs`.
- **Trap**: Comments or string literals mentioning `std::os::unix` must not trigger false positives; strip comments and string literals (preserving Rust lifetimes) before matching `std::os::`.

### `#619` — Stage `3.17e` C runtime retirement
- **Retired C/H files**: `src/runtime_memory.c`, `src/runtime_memory.h`, `src/runtime_fiber.c`, `src/runtime_fiber.h`, `src/runtime_thread.c`, `src/runtime_thread.h`, `src/cpu_patch.c`, `src/cpu_patch.h`, `src/red_zone.c`, `src/red_zone.h`, `src/runtime_benchmark.c`, `src/compat_win.c`.
- **Required Rust ownership**:
  - `crates/runtime/src/benchmark.rs` owns benchmarking.
  - `crates/runtime/src/os.rs` and/or `crates/runtime/src/fiber.rs` own Windows `bb_setjmp`/`bb_longjmp` and `pread`/`pwrite`.
- **Trap**: Removing `src/compat_win.c` before confirming Windows `pread`/`pwrite` and `bb_setjmp`/`bb_longjmp` live in `crates/runtime` breaks MinGW/CLANG64 linking.

### `#877` — Win32 M20 boundary & `_WIN32` `cbindgen` parity
- **Checked files**:
  - `gpu/CMakeLists.txt`: documents/gates `uncharted_run_main.c` boundary.
  - `crates/runtime/cbindgen.toml`: defines `"target_os = windows" = "_WIN32"`.
  - `crates/runtime/include/uncharted_runtime.h`: contains `#if defined(_WIN32)` block exposing all 16 `fiber`/`thread` exports (or explicitly cross-platform declarations).
  - `crates/runtime/tests/header.rs`: asserts `_WIN32` parity so Linux CI catches missing Windows FFI declarations.

### `#911` — `bb-probe` & `gpu_capabilities` retirement + 7 gameplay patches
- **Retired legacy files**: `src/probe.c`, `tools/gpu_capabilities.c`, `src/import_names.inc`.
- **Linux host parity**: `UNCHARTED_GPU_BUILD` and `-no-pie` / `mallopt`.
- **Windows host parity**: `vectored_fault`, `MiniDumpWriteDump`, and 16 MiB TEB stack configuration.
- **7 gameplay patches** (must exist in `crates/core/src/patches.rs` or `crates/runtime`):
  1. `patch_collection_skip`
  2. `patch_eop_tick_wait`
  3. `patch_job_sleep`
  4. `patch_null_binding_handler`
  5. `patch_job_lock_wait`
  6. `patch_u1_sticky`
  7. `patch_job_descriptor_guard`
- **Test parity**: Rust EOP matcher test coverage replaces `tests/test_eop_matcher.c`.

### `#639` — Windows GPU runtime packaging
- **Checked files**: `packaging/windows/package.sh` and `crates/cli/src/commands.rs`.
- **Contract**:
  - Stage CLANG64 GPU-linked `out/uncharted-run.exe` to `bin/uncharted-run.exe` (never copy the 2 MB stub `target/release/uncharted-run.exe`).
  - Run `ldd` DLL closure scanning against `bin/uncharted-run.exe`.
  - Check `vulkan-1.dll` / `--probe` capability gate.
  - `resolve_runtime` in `crates/cli/src/commands.rs` stays aligned with the staged `bin/uncharted-run.exe` layout.

### `#641` — Windows Rust target-triple parity (`SPEC.md:95`)
- **Checked files**: `packaging/windows/package.sh`, `packaging/rust_faces.sh`, `packaging/windows/rust_licences.py`.
- **Contract**: Explicit `--target x86_64-pc-windows-gnullvm` passed consistently across `cargo build` and `rust_licences.py`, with no silent `x86_64-pc-windows-msvc` / `+crt-static` fallback.

---

## Wave 3 Implementation Blueprints (`#845, #843, #842, #841, #592, #675, #847`)

### `#845` — Sirit `OpNClamp` local patch markers
- **Files**: `gpu/third_party/sirit/include/sirit/sirit.h`, `gpu/third_party/sirit/src/instructions/extension.cpp`, `gpu/VENDOR.txt`, `docs/shadps4-triage.md`.
- **Contract**: Local `OpNClamp` / `GLSLstd450NClamp` patch (`5bdb6e6c` / PR `#5257`) carries adjacent `bbport:` comments in both Sirit files and is recorded in `gpu/VENDOR.txt` and `docs/shadps4-triage.md`.

### `#843` — 5 local `gpu/shadps4/` additions/edits
- **Files**:
  - `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`
  - `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`
  - `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp`
  - `gpu/shadps4/video_core/amdgpu/pm4_cmds.h`
  - `gpu/shadps4/video_core/amdgpu/sampler.h` and `gpu/shadps4/video_core/amdgpu/sampler.cpp`
- **Contract**: Each present file carries a `bbport:` marker comment, and each file stem/name is tracked in `docs/shadps4-triage.md` and `gpu/VENDOR.txt`.

### `#842` — Shadowed `gpu/shadps4/common/logging/log.h`
- **Root cause**: Local `LOG_*` macro edits in `gpu/shadps4/common/logging/log.h` include `<spdlog/...>` even though CMake shadows the header with `gpu/shim/common/logging/log.h`.
- **Contract**: Remove unconfigured `<spdlog/` includes from `gpu/shadps4/common/logging/log.h` (restore clean upstream or delegate to shim) and document the shadow boundary with `bbport:`.

### `#841` — 4 modified `gpu/shadps4/common/` headers
- **Files**:
  - `gpu/shadps4/common/serdes.h`
  - `gpu/shadps4/common/logging/log.h`
  - `gpu/shadps4/common/slot_vector.h`
  - `gpu/shadps4/common/lru_cache.h`
- **Contract**: All 4 headers carry `bbport:` markers, are listed in `gpu/VENDOR.txt` and `docs/shadps4-triage.md`, and match inventory counts in `docs/apple/metal-renderer-inventory.md`.

### `#592` — Deferred flip landing-thread race
- **Files**: `gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, and `gpu/shim/`.
- **Root cause**: Calling `draw_scheduler.Flush` / `current_cmdbuf.end()` from the landing thread during `LandingGate::Active()` -> `SignalFlip` -> `Presenter::PrepareFrame` races with the GPU command thread recording into `current_cmdbuf`.
- **Contract**: Marshal flip flush to the command thread or guard `current_cmdbuf.end()` / `Flush` with a scheduler mutex or owner-thread assertion.

### `#675` — U1 intro movie ~13 px right-edge dark column
- **Root cause**: Macroblock-aligned pitch/stride (`1840x1032` / `1920x1088`) leaks ~13 px of padding past the visible display width (`1835x1032` / `1920`).
- **Contract**: `videodec2` / `bbgpu_movie_fit_rect` / crop UV logic clamps sampling to visible `frame_width` (`1835` / `1920`) rather than padded stride (`1840`).

### `#847` — `PEERS.md` sync
- **Contract**:
  - Remove stale `(#427, partial)` heading (`#427` and `#450` are merged/closed with all 5 commits + `shader-scalar-64-test`).
  - Under `## Imported code`, include both `Wozzardman/shadp2p` and `IFreemz/shadPS4-Bloodborne-DLSS-FSR`.
  - In partial fixtures without `PEERS.md`, verify companion delta coverage in `docs/wave-trains-status.md`.

---

## Verification Commands

```bash
# Wave 2 auditor (strict & JSON)
python3 tools/check_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py --repo-root . --strict
python3 tools/check_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py --repo-root . --json

# Wave 2 hermetic unittest suite (24 tests)
python3 -m unittest discover -s tests -p "test_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py" -v

# Wave 3 auditor (strict & JSON)
python3 tools/check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py --repo-root . --strict
python3 tools/check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py --repo-root . --json

# Wave 3 hermetic unittest suite (24 tests)
python3 -m unittest discover -s tests -p "test_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py" -v
```
