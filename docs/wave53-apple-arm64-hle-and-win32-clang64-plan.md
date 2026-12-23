# Wave 53 Execution Blueprint: Apple ARM64 HLE, iOS Static Archives, Windows CLANG64/`gnullvm` & Probe Patches

> **Scope:** Wave Train 23 (`Wave 53`, branch `swarm/wave53-roadmap-build-train`, stacked on `#1170` @ `856c4e62f8ed78be7c0731d116ec5c8668a39053`).
> **Issues Covered:** Wave 2 (`#929`, `#928`, `#880`, `#878`, `#874`, `#873`) & Wave 3 (`#639`, `#641`, `#626`, `#628`, `#619`, `#877`, `#911`).
> **License:** `GPL-2.0-only`. Contains zero proprietary assets or game magic bytes.
> **Companion Checkers & Tests:**
> - `tools/check_wave53_apple_vendor_arm64_hle_and_ios_static.py`
> - `tests/test_wave53_apple_vendor_arm64_hle_and_ios_static.py`
> - `tools/check_wave53_windows_clang64_and_probe_patches.py`
> - `tests/test_wave53_windows_clang64_and_probe_patches.py`

---

## Part 1 — Wave 2: Apple Vendored `bbcpu`/`bloodborne-recomp` Dedup, Non-`x86_64` ARM64 HLE & iOS Static `.a`

### 1.1 Semantic Deduplication & `BB_NO_JIT` Bloodborne Gating (`#929`, `#928`)

#### Duplicate C Stubs & ELF64 Parsers to Consolidate
1. **4x duplicated `runtime_low_map` / `bb_image_base` stubs:**
   - `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c:22`
   - `apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c:24-29`
   - `tests/recomp/host.c:22-27`
   - `tests/apple_nojit/backend_bbcpu.c:15-20`
   - **Fix:** Extract a single canonical test/host stub header (e.g. `apple/vendor/bbcpu/include/bbcpu_low_map_stub.h`) or link a shared `bbcpu_host_stub.c` object so `void *runtime_low_map(...)` is defined once per link target.
2. **3x duplicated `Elf64_Ehdr` / `Elf64_Phdr` parsers:**
   - `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c:30`
   - `apple/vendor/bloodborne-recomp/tools/recomp/scan.c:21-26`
   - `tests/recomp/host.c:32-64`
   - **Fix:** Move minimal bounds-checked `Elf64_Ehdr`/`Elf64_Phdr` structs and segment iteration into a shared C header consumed by `bbrecomp.c`, `scan.c`, and `tests/recomp/host.c`.
3. **Shared instruction semantics helpers (`#929`):**
   - Extract `cc_of`, string-op (`movs`/`stos`/`cmps`), and common SIMD lane helpers shared across:
     - `apple/vendor/bbcpu/src/cpu/interp.c`
     - `apple/vendor/bbcpu/src/cpu/jit_arm64.c`
     - `apple/vendor/bbcpu/src/cpu/record.c`
     - `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c`
4. **iOS `BB_NO_JIT 1` gating & Bloodborne leftovers (`#928`):**
   - Gate ~2,450 lines of `jit_arm64.c` behind `#if !defined(BB_NO_JIT) || !BB_NO_JIT` so iOS builds never compile executable-page emission code.
   - Gate or strip 64 Bloodborne `hooked_00`..`hooked_63` / Sickroom-lamp leftovers and `BB_RECOMP_ANNOTATIONS` references under non-Bloodborne / `BB_NO_JIT 1` builds so Uncharted-Universal ships zero dead game-specific hooks.

---

### 1.2 Non-`x86_64` ARM64 HLE Resolvers, `guest!` ABI Macro & Apple `bbcpu` Bridge (`#880`, `#878`)

1. **Lift `#[cfg(target_arch = "x86_64")]` HLE gates (`#880`):**
   - Audit and lift x86-only gates across `crates/runtime`:
     - `crates/runtime/src/abi.rs` (`abi::runtime_resolve` must not unconditionally return `None` under `#[cfg(not(target_arch = "x86_64"))]`).
     - `crates/runtime/src/content.rs`
     - `crates/runtime/src/sync.rs`
     - `crates/runtime/src/fiber.rs`
     - `crates/runtime/src/thread.rs`
     - `crates/runtime/src/pad/hooks.rs`
     - `crates/runtime/src/pad/u2sniper.rs`
2. **Cross-arch `guest!` ABI macro (`#880`, `#878`):**
   - Define one shared macro:
     - `extern "sysv64"` on `target_arch = "x86_64"`
     - `extern "C"` (AAPCS64) on `target_arch = "aarch64"`
   - Eliminate per-module ad-hoc `#[cfg(target_arch = "x86_64")]` duplicate function signatures.
3. **`memory::abi` & `AppleHost` exposure (`#878`):**
   - Expose `pub mod abi` exporting `runtime_low_map`, `runtime_disabled_optimizations`, and `runtime_disabled_optimizations2` on `target_os = "macos"` and `target_os = "ios"` backed by `AppleHost`.
4. **`bbcpu` hostcall & trap wiring (`#878`):**
   - Wire `bbcpu_hostcall` accepting `BbHostArgs` and dispatching into `abi::runtime_resolve`.
   - Wire `bbcpu_set_trap_handler` accepting `BbGuestRegs` to surface structured guest faults instead of silent aborts.
   - Replace hardcoded `std::process::exit(3)` in `crates/runtime/src/loader/entry.rs:1198-1205` on non-`x86_64` Apple targets with `AppleHost` execution via `bbcpu`.
5. **Linkage & Hardened Runtime (`#878`):**
   - Link `libuu_bbcpu.a`, `libuu_zydis.a`, `-framework GameController`, and `libSDL3` in `apple/build_ios.sh` and macOS build scripts.
   - Reconcile `jit_arm64.c` `MAP_JIT` (`pthread_jit_write_protect_np`) with macOS Hardened Runtime entitlements (`com.apple.security.cs.allow-jit`), keeping `BB_NO_JIT 1` as the strict iOS default.

---

### 1.3 iOS Static Archive (`.a`) Emission & Pre-Patching Gates (`#874`, `#873`)

1. **Static archive emission for SideStore iOS (`#874`):**
   - Extend `crates/recomp/src/pipeline.rs` to support `-target arm64-apple-ios15.0` with `-isysroot` and emit a static archive (`.a` via `ar rcs`) with static `bb_recomp_init` registration rather than `-dynamiclib`.
   - Never `dlopen` an unsigned `.dylib` on SideStore iOS.
   - Keep `apple/check_ios.sh` passing and respect the `64 MiB` `.ipa` size cap.
   - Pass `BB_RECOMP_LIB` on macOS where dynamic loading of signed/local recomp libraries is supported.
2. **Mandatory pre-recompile patching pipeline (`#873`):**
   - In `crates/recomp/src/main.rs`, run all of the following **before** invoking `uu-scan` / `uu-bbrecomp` so `bbcpu_recomp_hash` matches the runtime image:
     1. `dump::check`
     2. `games::check_revision` (M11)
     3. `prepare::uses_own_eboot`
     4. `link::link_modules` (`libc.prx` / `libSceFios2.prx`)
     5. `render_size::patch_image`
     6. `patches::compile`
3. **iOS recipe update (`#873`):**
   - Replace stale `[BUILD_IOS_APP, INSTALL_BY_CABLE]` in `crates/core/src/recipe.rs:160` (`recipe_for(Os::Ios)`) with SideStore `.ipa` build + Dropbox payload staging steps.

---

## Part 2 — Wave 3: Windows CLANG64/`gnullvm`, Stage 3.17e C Retirement & 7 `src/probe.c` Patches

### 2.1 Windows CLANG64 Packaging & `gnullvm` Target-Triple Parity (`#639`, `#641`)

1. **Ship the real CLANG64 runtime (`#639`):**
   - `packaging/windows/package.sh` must copy the stripped ~`213 MB` CLANG64 `out/uncharted-run.exe` into `bin/` instead of the ~`2 MB` MSVC `target/release/uncharted-run.exe` Cargo face binary.
   - Run an `ldd` DLL closure scan over `bin/uncharted-run.exe`, verify `vulkan-1.dll` and `SDL3.dll` imports, and execute a `--probe` smoke check.
2. **Align target triples (`#641`):**
   - Align `packaging/rust_faces.sh`, `packaging/windows/package.sh`, and `packaging/rust_licences.py` on explicit `x86_64-pc-windows-gnullvm` instead of defaulting to `CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS` or host-inferred `"$rust_host"`.

### 2.2 `gnullvm` OOM Cap & `rayon` `dylib std` Race Isolation (`#626`, `#628`)

1. **Shared-host OOM protection (`#626`):**
   - Document and enforce `CARGO_BUILD_JOBS=4` (or `2` on constrained CI runners) in `packaging/windows/README.md` for `cargo test --workspace --target x86_64-pc-windows-gnullvm` to prevent `rustc-LLVM ERROR: out of memory`.
2. **Cargo target-dir isolation (`#628`):**
   - Set a dedicated `CARGO_TARGET_DIR` inside `packaging/windows/package.sh` so concurrent `cargo build` invocations cannot race on `rayon` `dylib std` metadata stubs.

### 2.3 Stage 3.17e Unlinked C Deletion & Win32 `cbindgen` Boundary (`#619`, `#877`)

1. **Delete 5 unlinked Stage 3.17e C files (`#619`):**
   - `src/runtime_memory.c`
   - `src/runtime_fiber.c`
   - `src/runtime_thread.c`
   - `src/cpu_patch.c`
   - `src/red_zone.c`
2. **M20 boundary & `_WIN32` header test (`#877`):**
   - Record an explicit M20 exception marker or retirement decision inside `crates/runtime/c/uncharted_run_main.c`.
   - Add an explicit `_WIN32` guard assertion inside `crates/runtime/tests/header.rs` matching `crates/runtime/cbindgen.toml`.

### 2.4 Porting 7 Gameplay-Critical `src/probe.c` Patches & Linux GPU Packaging (`#911`)

1. **Port all 7 gameplay-critical guest patches from `src/probe.c` into `crates/runtime/src/loader/entry.rs`:**
   - `patch_collection_skip`
   - `patch_eop_tick_wait`
   - `patch_job_sleep`
   - `patch_null_binding_handler`
   - `patch_job_lock_wait`
   - `patch_u1_sticky`
   - `patch_job_descriptor_guard`
2. **Linux runtime & packaging parity (`#911`):**
   - Ensure `crates/runtime/build.rs` and `crates/runtime/src/loader/entry.rs` preserve Linux `-no-pie` linkage and `mallopt(M_ARENA_MAX, 1)` arena capping.
   - Ensure `packaging/linux/package.sh` builds with `UNCHARTED_GPU_BUILD` enabled instead of shipping `bb-probe`.
   - Plan relocation of `src/import_names.inc` into the Rust runtime crate during final `src/probe.c` retirement.
