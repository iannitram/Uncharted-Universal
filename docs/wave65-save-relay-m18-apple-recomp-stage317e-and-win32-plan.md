# Wave 65 Plan — Save Relay M18, Apple Recompiler, Stage 3.17e, and Win32 Parity

- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Base:** `swarm/wave64-roadmap-build-train` @ `4f9634626a4c9dc67c465da765668452a041e344` (PR `#1182`)
- **Train:** Wave Train 35 (`Wave 65`), Waves 2 and 3 (Neon Builder)
- **Date:** 2026-12-20

## Scope & Issue Matrix

### Wave 2 — M18 Save Relay, Recompiler CLI/Build, Apple CI/No-JIT, Dropbox Staging, & Docs Sync

| Issue | Area | Auditor | Key Verification Targets |
| --- | --- | --- | --- |
| `#249` | M18 Save Relay | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | 3-app topology (`Uncharted 1/2/3`), `packaging/save-relay/uncharted-{1,2,3}.json`, `v1.0.0-rc.3` lock pin, `crates/core/src/launch.rs` pre-Play pull / post-quit push with `BB_SAVEDATA_DIRS` & conflict/offline fallback, `ROADMAP.md` / `docs/wave-trains-status.md` no longer `"reference-only"` and notes `#251` retired (`not_planned`). |
| `#946` | `crates/recomp::main` | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | No hardcoded `DEFAULT_GAME_DIR` or `guard::expand_home`; resolves dump folder & standalone `eboot.bin` via `uncharted_core`; supports `--flag=value` & rejects missing flag value before next `--flag`; `crates/core/src/link.rs` exports `recomp_inputs_from_image` and `main.rs` calls it single-pass. |
| `#944` | `crates/recomp::build` | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | `cc` build-dep gated to Apple target in `crates/recomp/Cargo.toml`; `pub mod guard;` exposed unconditionally in `crates/recomp/src/lib.rs`; no dead `UU_RECOMP_LIB_DIR` emission in `build.rs`; no `EXPECTED_API_VERSION` vs duplicate `API_VERSION` drift. |
| `#860` | iOS `BB_NO_JIT` corpus | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | `tests/recomp/fixture.rs`, `tests/recomp/host.c`, and `crates/recomp/tests/e2e.rs` cover TLS/TCB loads, nested `guest -> host -> guest` callbacks, and `setjmp`/`longjmp` unwinding; workflow runs `iphonesimulator` `BB_NO_JIT` tests and `check.yml` builds `uncharted_recomp` for `aarch64-apple-ios`. |
| `#859` | Apple CI, bbcpu, & licenses | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | `apple-ios.yml` triggers on `crates/runtime/src/**`, `Cargo.toml`, `Cargo.lock` and smoke-tests `u1`, `u2`, `u3` without `continue-on-error: true`; `tests/apple_nojit/run.sh` uses vendored `apple/vendor/bbcpu` (`UU_BBCPU_*`); `host.c` has no local `runtime_low_map` stub; `bundle.sh` passes `--target aarch64-apple-darwin` to `rust_licences.py`; `rust_licences.py` includes `uncharted_recomp`; `licence_check.py` scans `crates/recomp` and `tests/recomp` (preventing forbidden copyleft license bleed); `tools/ci_unittest.py` supports `macos`. |
| `#858` | iOS Dropbox stager & FFI | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | Stager runs/requires `prepare` outputs and emits `"game"` in `GameAssetManifest`; C header & `RelayHost.swift` expose resumable download entry points; `URLSessionNetwork` streams to `.part` files without `transfer.body.append(data)`; `Info.plist.in` declares `CFBundleURLTypes`/`CFBundleURLSchemes`; `SceneDelegate.swift` handles `scene(_:openURLContexts:)` -> `save_relay_sign_in_finish`. |
| `#848` | `PIPELINE.md` & `ARCHITECTURE.md` | `check_wave65_m18_relay_apple_recomp_nojit_dropbox_and_pipeline.py` | Removes stale `2026-11-06`, legacy C/C++/Python, skeleton CLI, planned-only adoption, and Adreno-only Android claims in `PIPELINE.md` (adds Tensor/Mali); updates `docs/ARCHITECTURE.md` from GTK4/Tkinter and deleted `runtime_*.c` files to Slint `app/` and `crates/runtime/src/*.rs`. |

### Wave 3 — Apple ADR 0006, Safety Comments, Portability Boundary, Stage 3.17e, & Win32 Packaging

| Issue | Area | Auditor | Key Verification Targets |
| --- | --- | --- | --- |
| `#834` | `docs/apple/*` & `ADR 0006` | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | `feasibility-211.md` supersedes Xcode-cable install, unexecuted Metal probe, and shadPS4-vendor claims via `ADR 0006`, SideStore unsigned `.ipa`, Route A `lumen-emu`, and `tests/apple_metal/`; `peer-findings-2026-11.md` and `metal-peers.md` cite `macgametest/nathan-drake-collection-macos` and `PEERS.md`; `renderer_metal` marked Route B stop-rule fallback. |
| `#829` | `pad` `// SAFETY:` | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | Every `unsafe` block / `unsafe fn` call site in `crates/runtime/src/pad/hooks.rs` and `crates/runtime/src/pad/u2sniper.rs` has a `// SAFETY:` comment within 3 lines above or inside the block. |
| `#827` | `std::os::*` boundary | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | No direct `std::os::` imports in `crates/runtime/src/file.rs`, `crates/runtime/src/file/tests.rs`, or `crates/runtime/src/trophy.rs` (must route through `crate::os::*`); `crates/recomp/src/guard.rs` guards `std::os::unix::fs::symlink` behind `#[cfg(unix)]` (or documents scoped exception). |
| `#619` | Stage 3.17e C deletion | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | Deletes `src/runtime_memory.c`, `src/runtime_fiber.c`, `src/runtime_thread.c`, `src/cpu_patch.c`, `src/red_zone.c`, `src/runtime_benchmark.c`, `src/compat_win.c`, `src/runtime.h`; `crates/runtime/src/benchmark.rs` and `os.rs`/`fiber.rs` provide benchmark glue, `bb_setjmp`/`bb_longjmp`, and positioned `pread`/`pwrite`; `gpu/CMakeLists.txt` `uncharted-run` links zero `src/*.c` files. |
| `#877` | M20 boundary & `_WIN32` ABI | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | Either `crates/runtime/c/uncharted_run_main.c` is retired or an explicit M20 boundary ruling is documented; `crates/runtime/cbindgen.toml` sets `"target_os = windows" = "_WIN32"`; `uncharted_runtime.h` guards the 6 fiber/thread exports with `defined(__linux__) || defined(_WIN32)`; `crates/runtime/tests/header.rs` asserts `_WIN32` guard. |
| `#911` | Retire `bb-probe` & 7 patches | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | Retires `src/probe.c` and `tools/gpu_capabilities.c`; Linux packaging builds with `UNCHARTED_GPU_BUILD` (`libbbgpu`); `resolve_runtime` selects `uncharted-run`; Linux `-no-pie` + `mallopt` (`M_ARENA_MAX`, `M_MMAP_THRESHOLD`); Windows `MiniDumpWriteDump` / `BB_STRICT_HANDLES` / TEB bounds; 7 gameplay patches in `crates/runtime/src/loader/`. |
| `#639` | Windows GPU-linked zip | `check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py` | `packaging/windows/package.sh` copies/strips `out/uncharted-run.exe` into `$dest/bin/uncharted-run.exe` (not unlinked cargo stub), scans it with `ldd`, verifies `vulkan-1.dll` / `SDL3` imports; `crates/cli/src/commands.rs` `resolve_runtime` resolves `bin/uncharted-run.exe` on Windows. |

## Verification Strategy

- Pure Python 3 stdlib static auditors with frozen `Finding` dataclass, per-issue `check_issue_<N>(root)`, `audit_repo(root)`, `build_report(root)`, and CLI supporting `--root`, `--json`, and `--strict`.
- Unit test suites (`24` tests each, `48` total): 1 baseline clean-tree test, 21 per-issue tests (2 negative/edge-case + 1 clean fix), and 2 CLI contract tests.
