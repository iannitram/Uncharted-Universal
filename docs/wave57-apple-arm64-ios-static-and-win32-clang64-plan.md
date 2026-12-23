# Wave 57 Plan — Apple ARM64 / iOS Static Archives & Windows CLANG64 / Stage 3.17e / `cbindgen`

> **License:** `GPL-2.0-only` (strict repository license; no incompatible license headers or proprietary game assets).
> **Train:** Wave Train 27 (`swarm/wave57-roadmap-build-train`, stacked on `swarm/wave56-roadmap-build-train` @ `94508d15512b7ffaffffc59bb6dcde4d8e07ec7f`, PR `#1174`).
> **Date:** `2026-12-20`
> **Scope:** Neon Wave 2 (`#929, #928, #880, #878, #874, #873, #695`) and Neon Wave 3 (`#639, #641, #626, #628, #619, #877, #911`).
> **Companion Checkers:**
> - `tools/check_wave57_apple_vendor_arm64_hle_and_ios_static.py` (`tests/test_wave57_apple_vendor_arm64_hle_and_ios_static.py`)
> - `tools/check_wave57_windows_clang64_stage317e_and_cbindgen.py` (`tests/test_wave57_windows_clang64_stage317e_and_cbindgen.py`)

---

## 1. Purpose & Non-Destructive Audit Model

Wave 57 Waves 2–3 consolidate static-analysis verification and execution blueprints for **14 open issues** spanning two critical platform axes:

1. **Wave 2 — Apple Silicon / iOS Static Recompilation & Cross-Arch HLE (`#929, #928, #880, #878, #874, #873, #695`):** Eliminating duplicate C runtime/ELF helpers in vendored `bbcpu` and `bloodborne-recomp`, isolating iOS `BB_NO_JIT` builds from `jit_arm64.c`, extending HLE resolvers and guest ABI wrappers across ARM64, reconciling macOS Hardened Runtime `MAP_JIT` signing, emitting iOS static archives (`.a`), wiring `uu-recomp` pre-patch gates, and ensuring Apple CI workflow path filters trigger on runtime/core/GPU changes.
2. **Wave 3 — Windows CLANG64 / `gnullvm`, Stage 3.17e C Retirement & Win32 `cbindgen` (`#639, #641, #626, #628, #619, #877, #911`):** Guaranteeing Windows packages ship the CLANG64 GPU-enabled runtime (`out/uncharted-run.exe` → `bin/uncharted-run.exe`), aligning Rust faces on `x86_64-pc-windows-gnullvm`, capping `CARGO_BUILD_JOBS` against OOM, isolating `CARGO_TARGET_DIR` against `rayon` dylib stub races, deleting unlinked legacy `src/*.c` units, resolving the `crates/runtime/c/uncharted_run_main.c` M20 boundary and `_WIN32` `cbindgen` guards, and retiring `src/probe.c` only after all 7 gameplay-critical patches reach parity in Rust.

Both Wave 57 checkers follow the repository's non-strict default CLI contract (`rc == 0` with JSON findings report so `ci_unittest.py` stays green prior to refactors; `--strict` exits `1` when any finding is reported).

---

## 2. Wave 2 Blueprint — Apple ARM64, HLE ABI & iOS Static (`#929, #928, #880, #878, #874, #873, #695`)

### 2.1 `#929` — Apple Recomp Stub & ELF64 Dedup
- **Files:** `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c`, `apple/vendor/bloodborne-recomp/tools/recomp/scan.c`, `apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c`, `tests/recomp/host.c`, `tests/apple_nojit/backend_bbcpu.c`, `crates/core/src/prepare.rs`.
- **Checks:**
  - `RECOMP_DUP_LOW_MAP_OR_IMAGE_BASE`: Flag `> 1` strong definition of `runtime_low_map(` or `uint64_t bb_image_base` across the four C files unless consolidated into a shared stub header or marked weak.
  - `RECOMP_DUP_ELF64_TYPEDEF`: Flag `> 1` inline `typedef struct ... Elf64_Ehdr` / `Elf64_Phdr` declaration across `bbrecomp.c`, `scan.c`, and `tests/recomp/host.c` instead of sharing a single ELF64 header or delegating to `crates/core/src/prepare.rs` (`load_image`).
- **Acceptance Gate:** Exactly one authoritative definition of `runtime_low_map` / `bb_image_base` per link unit (or `__attribute__((weak))` / shared stub), and one shared ELF64 header definition.

### 2.2 `#928` — `bbcpu` x86 Helpers & iOS No-JIT Gating
- **Files:** `apple/vendor/bbcpu/src/cpu/interp.c`, `apple/vendor/bbcpu/src/cpu/jit_arm64.c`, `apple/vendor/bbcpu/src/cpu/record.c`, `apple/vendor/bbcpu/src/cpu/recomp.c`, `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c`, `crates/recomp/build.rs`.
- **Checks:**
  - `BBCPU_DUP_CC_OF_HELPER`: Flag `> 1` local `static int cc_of(` condition-code helper instead of sharing one inline helper in `cpu_internal.h`.
  - `BBCPU_IOS_UNCONDITIONAL_JIT_TU`: Flag unconditional compilation of `jit_arm64.c` in `crates/recomp/build.rs` when targeting `ios` (`aarch64-apple-ios` / `target_os == "ios"`).
  - `BBCPU_BLOODBORNE_HOOK_LEFTOVERS`: Flag Bloodborne-specific leftovers (`BB_RECOMP_ANNOTATIONS`, `Sickroom`, `hooked_`) in `apple/vendor/bbcpu/src/cpu/recomp.c`.
- **Acceptance Gate:** Single `cc_of` helper, `jit_arm64.c` excluded from iOS builds, zero Bloodborne-specific hook arrays in `recomp.c`.

### 2.3 `#880` — Non-`x86_64` HLE Resolvers & Guest ABI
- **Files:** `crates/runtime/src/abi.rs`, `crates/runtime/src/lib.rs`, `crates/runtime/src/pad.rs`, `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs`, `crates/runtime/include/uncharted_runtime.h`.
- **Checks:**
  - `HLE_RUNTIME_RESOLVE_X86_ONLY`: Flag `runtime_resolve` returning `None` behind `#[cfg(not(target_arch = "x86_64"))]`.
  - `HLE_LIB_X86_ONLY_MODULE_GATE`: Flag `#[cfg(target_arch = "x86_64")]` gating `mod content` or `mod sync` in `crates/runtime/src/lib.rs`.
  - `HLE_HOOKS_X86_ONLY_ABI`: Flag `extern "win64"` in pad hook files without cross-arch `guest!` (`sysv64` on `x86_64`, `C` AAPCS64 elsewhere) or `bbcpu_set_trap_handler` / `android_fex` registration.
  - `HLE_HEADER_RESOLVERS_X86_GATED`: Flag `runtime_content_resolve` or `runtime_audio_resolve` trapped inside `#if defined(__x86_64__)` in `crates/runtime/include/uncharted_runtime.h`.
- **Acceptance Gate:** Cross-arch HLE resolver visibility, `content`/`sync` compiled on all targets, ABI-portable pad hooks, and un-gated C header resolver declarations.

### 2.4 `#878` — Apple ARM64 Bridge, Links & Hardened Runtime
- **Files:** `crates/runtime/src/loader/entry.rs`, `crates/runtime/src/memory.rs`, `crates/runtime/src/memory/apple.rs`, `apple/build_ios.sh`, `packaging/rust_faces.sh`, `apple/vendor/bbcpu/src/cpu/jit_arm64.c`, `docs/apple/signing.md`.
- **Checks:**
  - `APPLE_ENTRY_EXIT3_STUB`: Flag unconditional non-`x86_64` `exit(3)` / `ExitCode::from(3)` fallback in `crates/runtime/src/loader/entry.rs` when `macos`/`ios` `aarch64` lacks an Apple loader entry.
  - `APPLE_MEMORY_ABI_MISSING`: Verify `runtime_low_map` and `runtime_disabled_optimizations` C-ABI exports cover `macos` and `ios` in `memory.rs` / `memory/apple.rs`.
  - `APPLE_BUILD_MISSING_BBCPU_OR_GAMECONTROLLER`: Verify `apple/build_ios.sh` and `packaging/rust_faces.sh` link `libuu_bbcpu.a`, `libuu_zydis.a`, `-framework GameController`, and `SDL3`.
  - `APPLE_MACOS_HARDENED_RUNTIME_MAP_JIT_CONFLICT`: Verify `jit_arm64.c` and `docs/apple/signing.md` reconcile Hardened Runtime `MAP_JIT` / `BB_NO_JIT` semantics.

### 2.5 `#874` — Recomp iOS Static Archive (`.a`)
- **Files:** `crates/recomp/src/pipeline.rs`, `apple/vendor/bbcpu/src/cpu/recomp.c`, `crates/core/src/launch.rs`, `packaging/macos/bundle.sh`.
- **Checks:**
  - `RECOMP_PIPELINE_DYLIB_ONLY`: Flag `-dynamiclib` / `.dylib`-only linking in `crates/recomp/src/pipeline.rs` without iOS static archive `.a` (`arm64-apple-ios15.0` / `ar` / `libtool -static`) support.
  - `RECOMP_C_DLOPEN_ONLY`: Flag `dlopen`-only `bbcpu_recomp_load` in `recomp.c` without static `bb_recomp_init` registration support.
  - `RECOMP_MACOS_BB_RECOMP_LIB_UNWIRED`: Verify `BB_RECOMP_LIB` resolution is wired in `crates/core/src/launch.rs` and `packaging/macos/bundle.sh`.

### 2.6 `#873` — Prepare Recipe & Pre-Patch Gates
- **Files:** `crates/recomp/src/main.rs`, `crates/core/src/prepare.rs`, `crates/core/src/recipe.rs`.
- **Checks:**
  - `UU_RECOMP_BYPASSES_PREPATCH_GATES`: Verify `crates/recomp/src/main.rs` enforces `check_revision` (`games::check_revision` / `dump::check`), `uses_own_eboot`, `link_modules` (`libc.prx` / `libSceFios2.prx`), and pre-recompile `render_size` + `patches` application.
  - `PREPARE_IGNORES_TARGET_RECIPE`: Verify `crates/core/src/prepare.rs` parameterizes by `recipe_for` / `Target` and emits `GameAssetManifest`.
  - `RECIPE_IOS_OBSOLETE_CABLE_STEP`: Flag obsolete `INSTALL_BY_CABLE` / `"install by cable"` on `Os::Ios` in `crates/core/src/recipe.rs`.

### 2.7 `#695` — Apple CI Workflow Path Filters
- **Files:** `.github/workflows/apple-ios.yml`, `.github/workflows/apple-gpu.yml`.
- **Checks:**
  - `APPLE_IOS_WORKFLOW_MISSING_PATHS`: Verify `apple-ios.yml` `paths:` covers `crates/runtime/src/**` (or `crates/runtime/**`), `crates/core/**`, `Cargo.toml`, and `Cargo.lock`.
  - `APPLE_GPU_WORKFLOW_MISSING_PATHS`: Verify `apple-gpu.yml` `paths:` covers `apple/**` and `gpu/**`.

---

## 3. Wave 3 Blueprint — Windows CLANG64, Stage 3.17e & Win32 `cbindgen` (`#639, #641, #626, #628, #619, #877, #911`)

### 3.1 `#639` — Windows Zip CLANG64 Runtime Selection
- **Files:** `packaging/windows/package.sh`, `crates/cli/src/commands.rs`.
- **Checks:**
  - `WIN_ZIP_CARGO_FACE_INSTEAD_OF_CLANG64`: Flag copying the MSVC/cargo stub `target/release/uncharted-run.exe` (or `target/*/release/uncharted-run.exe`) instead of `out/uncharted-run.exe` into `bin/uncharted-run.exe`, and ensure `bin/uncharted-run.exe` is scanned by `ldd` for runtime DLLs.
  - `CLI_RESOLVE_RUNTIME_PREFERS_BB_PROBE`: Flag `resolve_runtime` preferring `bin/bb-probe.exe` ahead of `bin/uncharted-run.exe`.

### 3.2 `#641` — Windows Rust Faces `gnullvm` Target Alignment
- **Files:** `packaging/windows/package.sh`, `packaging/rust_faces.sh`, `SPEC.md`.
- **Checks:**
  - `WIN_FACES_MSVC_TARGET_DRIFT`: Flag `CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS` or host-MSVC `rustc -vV` fallback without explicit `x86_64-pc-windows-gnullvm` `--target` alignment across faces and `rust_licences.py --target` (unless an explicit owner MSVC ruling marker appears in `SPEC.md`).

### 3.3 `#626` — `gnullvm` Test OOM Job Cap
- **Files:** `.github/workflows/check.yml`, `packaging/windows/README.md`, `Cargo.toml`.
- **Checks:**
  - `GNULLVM_TEST_OOM_UNBOUNDED_JOBS`: Flag `CARGO_BUILD_JOBS` `> 4` (e.g. `CARGO_BUILD_JOBS=8`) or uncapped `cargo test --workspace --target x86_64-pc-windows-gnullvm` without job cap (`<= 4`) or `[profile.dev.package."*"]` debuginfo cap.

### 3.4 `#628` — Windows Package `rayon` Target Isolation
- **Files:** `packaging/windows/package.sh`.
- **Checks:**
  - `WIN_PACKAGE_SHARED_TARGET_DIR_RACE`: Verify `packaging/windows/package.sh` isolates `CARGO_TARGET_DIR` (or uses an explicit lock/isolation guard) to prevent concurrent shared-host `rayon` `"only metadata stub found for dylib std"` corruption.

### 3.5 `#619` — Stage 3.17e Legacy C Deletion
- **Files:** `src/runtime_memory.c`, `src/runtime_fiber.c`, `src/runtime_thread.c`, `src/cpu_patch.c`, `src/red_zone.c`, `src/runtime_benchmark.c`, `src/compat_win.c`, `gpu/CMakeLists.txt`, `build.sh`, `crates/runtime/src/`.
- **Checks:**
  - `STAGE317E_LEGACY_SRC_C_PRESENT_OR_LINKED`: Flag existence or build-script linkage of those legacy C files.
  - `STAGE317E_RUST_SETJMP_OR_BENCH_MISSING`: Verify `crates/runtime` owns both benchmark glue and `bb_setjmp`/`bb_longjmp`.

### 3.6 `#877` — Win32 `cbindgen` & `uncharted_run_main.c` Boundary
- **Files:** `crates/runtime/c/uncharted_run_main.c`, `gpu/CMakeLists.txt`, `crates/runtime/cbindgen.toml`, `crates/runtime/include/uncharted_runtime.h`, `crates/runtime/tests/header.rs`.
- **Checks:**
  - `WIN_UNCHARTED_RUN_C_MAIN_SHIPPED`: Flag `crates/runtime/c/uncharted_run_main.c` existence or compilation in `gpu/CMakeLists.txt` without an explicit M20 ADR/`SPEC.md` boundary ruling.
  - `CBINDGEN_MISSING_WIN32_DEFINE_OR_GUARDS`: Verify `cbindgen.toml` `[defines]` includes `"target_os = windows" = "_WIN32"`, verify `uncharted_runtime.h` guards `runtime_thread_tcb_offset` with `defined(__linux__) || defined(_WIN32)` (not Linux-only), and verify `crates/runtime/tests/header.rs` tests `_WIN32` guards.

### 3.7 `#911` — `src/probe.c` Retirement & 7 Gameplay-Critical Patches
- **Files:** `src/probe.c`, `tools/gpu_capabilities.c`, `src/import_names.inc`, `build.sh`, `gpu/CMakeLists.txt`, `packaging/linux/package.sh`, `packaging/windows/package.sh`, `packaging/rust_faces.sh`, `crates/runtime/build.rs`, `crates/runtime/src/loader/`.
- **Checks:**
  - `PROBE_C_DUAL_LOADER_OR_LINUX_NO_GPU`: Flag unretired `src/probe.c`, `tools/gpu_capabilities.c`, or `src/import_names.inc`, references in build/packaging scripts, or missing `UNCHARTED_GPU_BUILD` in Linux/face packaging.
  - `PROBE_C_MISSING_HOST_PARITY_OR_7_PATCHES`: Verify Linux `-no-pie` + `mallopt` (`M_ARENA_MAX`, `M_MMAP_THRESHOLD`), Windows `vectored_fault` scope (`GetModuleHandleEx`, `BB_STRICT_HANDLES`, `MiniDumpWriteDump` / `crash.dmp`, TEB stack bounds), and all **7** patches from `src/probe.c`:
    1. `patch_collection_skip`
    2. `patch_eop_tick_wait`
    3. `patch_job_sleep`
    4. `patch_null_binding_handler`
    5. `patch_job_lock_wait`
    6. `patch_u1_sticky`
    7. `patch_job_descriptor_guard`

---

## 4. Verification Matrix

| Checker | Issues | CLI Default | CLI `--strict` | Test Suite |
| --- | --- | --- | --- | --- |
| `tools/check_wave57_apple_vendor_arm64_hle_and_ios_static.py` | `#929, #928, #880, #878, #874, #873, #695` | `rc == 0` (JSON report) | `rc == 0` clean / `1` findings | `tests/test_wave57_apple_vendor_arm64_hle_and_ios_static.py` (`24` tests) |
| `tools/check_wave57_windows_clang64_stage317e_and_cbindgen.py` | `#639, #641, #626, #628, #619, #877, #911` | `rc == 0` (JSON report) | `rc == 0` clean / `1` findings | `tests/test_wave57_windows_clang64_stage317e_and_cbindgen.py` (`22` tests) |

Note: No runtime Python code is introduced; both scripts are developer/CI static-analysis checkers using Python 3 stdlib only.
