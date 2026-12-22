# Wave 52 Plan: `src/probe.c`/Loader Retirement, Intra-Crate Runtime FFI, `bbport_settings` & `bbnet` Convergence

> **Wave Train:** 22 (`Wave 52`, branch `swarm/wave52-roadmap-build-train`)
> **Refs:** `#1014`, `#959`, `#1000`, `#963`
> **License:** `GPL-2.0-only`
> **Companion Checker:** `tools/check_wave52_probe_intra_ffi_and_bbport_settings.py`
> **Companion Tests:** `tests/test_wave52_probe_intra_ffi_and_bbport_settings.py`

## 1. Scope & Objectives

This blueprint coordinates four coupled cleanup and build-graph convergence items across `src/`, `crates/runtime/`, `gpu/shim/`, and `gpu/CMakeLists.txt`:

1. **`#1014` — `src/probe.c` duplication & Bloodborne leftover retirement (Stage 3.17e):** eliminate duplicated SFO/patch/fault/pattern-scanner logic in `src/probe.c`, remove the Win32-only `VirtualAlloc` trap inside `install_guest_hooks`, and clear Bloodborne fallback titles/comments and `RestartPlan::RunSh` from `crates/runtime`.
2. **`#959` — Intra-crate `extern "C"` FFI, `AppContent`, & `abi/host.rs` deduplication:** replace C-ABI indirection inside `crates/runtime` with direct `crate::` Rust calls, move split `libSceAppContent` exports into `content.rs`, route `invitation_term` through `dialog_term(INVITATION)`, and collapse duplicate `resolve_chain`/`report_modules` tables in `crates/runtime/src/abi/host.rs`.
3. **`#1000` — `bbport_settings` convergence:** align `gpu/shim/bbport_settings.{h,cpp}` with the Rust launcher/core single sources of truth (`crates/core/src/profile.rs` and `app/src/vm/settings.rs`), and remove dead Bloodborne effects and `bbport.ini` persistence.
4. **`#963` — `bbnet` optionality & link-flag deduplication:** gate `bbnet` behind `option(BB_ONLINE "Enable shadp2p/bbnet online networking" OFF)` in `gpu/CMakeLists.txt` and `#ifdef BB_ONLINE` in `gpu/shim/bbgpu.cpp`, and consolidate 3-way `atrac9` and Windows linker flags.

---

## 2. Workstream Breakdown

### 2.1 `#1014` — `src/probe.c` & `crates/runtime` Leftovers

| Location | Finding | Target State |
| --- | --- | --- |
| `src/probe.c:570` | `sfo_value` duplicates SFO parsing (`00 50 53 46` header handling) already owned by `crates/core` | Retire `src/probe.c` parser; delegate SFO reads to `crates/core` |
| `src/probe.c:608` | `apply_patches` duplicates runtime patching | Remove duplicate C patcher after Stage 3.17e cutover |
| `src/probe.c:349` | `movbe_decode` duplicates guest instruction decode | Retire in favor of Rust runtime decoder |
| `src/probe.c:423,483` | `runtime_fault_recover` duplicates fault recovery | Keep a single Rust fault-recovery handler |
| `src/probe.c` | Three pattern scanners (`find_masked`, `find_pattern`, `find_unique_pattern`) | Consolidate or retire with `src/probe.c` |
| `src/probe.c:749-758` | `#ifdef _WIN32` `VirtualAlloc` inside `install_guest_hooks` breaks Linux `BB_GUEST_HOOKS` | Use cross-platform mapping (`mmap` on POSIX) or retire `install_guest_hooks` |
| `crates/runtime/src/loader/entry.rs:191-204,268-375` | `RestartPlan::RunSh` invokes `execlp("bash", "bash", "run.sh", ...)` | Remove `RestartPlan::RunSh`; restart via native runner path |
| `crates/runtime/src/loader/entry.rs:920,940` | `"Bloodborne"` fallback window/game title | Use `Uncharted` / metadata-derived title with neutral fallback |
| `savedata.rs` / `uncharted_runtime.h:398` | `"Bloodborne sound flag"` comment | Rewrite comment to describe the actual Uncharted sound flag |
| `crates/runtime/src/lib.rs:24,54-62` | `"no game loader yet"` doc comment and crate-wide `#![allow(unused_variables)]` | Update module docs and remove crate-wide `#![allow(unused_variables)]` |

**Checker codes (`issue: 1014`):** `PROBE_DUPLICATE_RUNTIME_LOGIC`, `RUNTIME_RUNSH_OR_BLOODBORNE_FALLBACK`, `RUNTIME_LIB_UNUSED_VARS_ALLOW`.

### 2.2 `#959` — Intra-Crate `extern "C"` FFI, `AppContent`, & `abi/host.rs`

| Location | Finding | Target State |
| --- | --- | --- |
| `crates/runtime/src/services.rs:1306-1331` | `runtime_file_open`, `runtime_file_read`, `runtime_file_close` declared via `extern "C"` under `#[cfg(uncharted_loader)]` (disabling `playgo_chunk_count()` in non-loader builds) | Call `crate::` file helpers directly |
| `crates/runtime/src/trophy.rs:714-743,806-808` | `UserDirFn` / `runtime_file_user_dir` C-ABI indirection | Call `crate::` user-dir helper directly |
| `crates/runtime/src/pad/hooks.rs:458-479` | `extern "C" fn runtime_ndgi_set` for intra-crate hook wiring | Convert to direct `pub(crate) fn` |
| `crates/runtime/src/services.rs:1528-1539,1735-1738` | `sceAppContentAddcontMount`, `sceAppContentAddcontEnqueueDownload`, `sceAppContentDownloadDataGetAvailableSpaceKb` split from `content.rs` | Move all `libSceAppContent` exports into `crates/runtime/src/content.rs` |
| `crates/runtime/src/services.rs:760-766` | `invitation_term` mutates `DIALOGS[INVITATION]` directly | Delegate to `dialog_term(INVITATION)` |
| `crates/runtime/src/abi/host.rs:128-241` | Duplicate 18-module `resolve_chain` and 12-module `report_modules` tables | Collapse to a single authoritative module table |

**Checker codes (`issue: 959`):** `RUNTIME_INTRA_CRATE_EXTERN_C`, `SPLIT_APPCONTENT_IN_SERVICES`, `DIRECT_INVITATION_DIALOG_MUTATION`, `DUPLICATE_ABI_HOST_RESOLVE_CHAIN`.

### 2.3 `#1000` — `bbport_settings` Convergence

| Location | Finding | Target State |
| --- | --- | --- |
| `gpu/shim/bbport_settings.cpp:427` | `DetectDeviceProfile` duplicates `crates/core/src/profile.rs:145` (`detect_with_os_release`) | Pass resolved profile from Rust; remove duplicate C++ detector |
| `gpu/shim/bbport_settings.h:83-85` | 4-entry `OutputWidths[] = {1280, 1920, 2560, 3840}` diverges from 8 `RESOLUTIONS` in `app/src/vm/settings.rs:25-34` (`1280`, `1600`, `1920`, `2560`, `2880`, `3200`, `3840`, `5120`) | Align `OutputWidths` with all 8 launcher widths (including `1600x900`, `2880x1620`, `3200x1800`, `5120x2160`) |
| `gpu/shim/bbport_settings.{h,cpp}` | `vblank_hz == 45`, `StereoAnaglyph = 4`, `bbport.ini` persistence | Remove legacy `bbport.ini` persistence and keep Rust settings authoritative |
| `gpu/shim/bbport_settings.{h,cpp}` & `tests/test_settings_roundtrip.cpp` | Dead Bloodborne `Effects[]` (`cheat_no_death`, `cheat_rally_no_decay`, `tweak_no_rally`, `tweak_ragdoll`, `effect_chromatic_aberration`) and `model_lod` | Delete dead entries and update `test_settings_roundtrip.cpp` |

**Checker codes (`issue: 1000`):** `BBPORT_OUTPUT_WIDTHS_MISMATCH`, `BBPORT_DEAD_BLOODBORNE_EFFECTS`, `BBPORT_DUPLICATE_DEVICE_PROFILE`.

### 2.4 `#963` — `bbnet` Optionality & Link-Flag Consolidation

| Location | Finding | Target State |
| --- | --- | --- |
| `gpu/CMakeLists.txt:248,297` | Unconditional `bbnet` linkage pulls OpenSSL, protobuf, and miniupnpc into offline builds | Add `option(BB_ONLINE "Enable shadp2p/bbnet online networking" OFF)` and guard `add_subdirectory`/`target_link_libraries` with `if(BB_ONLINE)` |
| `gpu/shim/bbgpu.cpp:395` | Unconditional `bbnet_register()` call | Guard with `#ifdef BB_ONLINE` (or `#if defined(BB_ONLINE)`) |
| `gpu/CMakeLists.txt:336-386`, `crates/runtime/build.rs`, `build.sh:197-205` | 3-way `atrac9` and Windows `-Wl,--disable-high-entropy-va` / 16 MiB stack link flags | Consolidate flags to a single authoritative build definition |

**Checker codes (`issue: 963`):** `BBNET_UNCONDITIONAL_CMAKE_LINK`, `BBNET_UNGUARDED_SHIM_REGISTER`.

---

## 3. Sequencing & Verification Gates

1. Run `python3 tools/check_wave52_probe_intra_ffi_and_bbport_settings.py --json` before and after each cleanup PR.
2. Execute `python3 -m unittest tests/test_wave52_probe_intra_ffi_and_bbport_settings.py`.
3. Once all four workstreams reach zero findings, switch CI enforcement to `--strict`.
4. Ensure no copyrighted assets or non-`GPL-2.0-only` license headers are introduced.
