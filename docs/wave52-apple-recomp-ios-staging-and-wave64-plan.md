# Wave 52 Plan: Apple `crates/recomp`, iOS Dropbox Payload/Streaming/OAuth, GPU `SideQueue`, Wave64 16-Lane & PGO Test Suite

- **Wave Train:** 22 (`Wave 52`)
- **Target Branch:** `swarm/wave52-roadmap-build-train`
- **Repository:** `iannitram/Uncharted-Universal`
- **License:** `GPL-2.0-only`
- **Date:** `2026-12-20`
- **Wave 4 Issues:** `#946`, `#944`, `#860`, `#858`
- **Wave 5 Issues:** `#967`, `#895`, `#909`
- **Companion Checkers & Tests:**
  - `tools/check_wave52_apple_recomp_and_ios_payload_ffi.py`
  - `tests/test_wave52_apple_recomp_and_ios_payload_ffi.py`
  - `tools/check_wave52_gpu_sidequeue_wave64_and_pgo_tests.py`
  - `tests/test_wave52_gpu_sidequeue_wave64_and_pgo_tests.py`

---

## 1. Wave 4 — Apple `crates/recomp` & iOS Payload/Streaming/OAuth (`#946`, `#944`, `#860`, `#858`)

### 1.1 `#946` — Single-Load Image Parse & Game-Directory Resolution in `crates/recomp/src/main.rs`

**Current state / risks**
- `crates/recomp/src/main.rs:28` hardcodes `DEFAULT_GAME_DIR = "~/Games/shadps4 games/CUSA02320"`, bypassing multi-title resolution and per-game environment overrides.
- The CLI reads and parses the PS4 executable image three separate times:
  1. `load_image(&bytes)` followed by `recomp_inputs(&bytes)`
  2. `load_image(&bytes)` followed by `Module::read(&bytes)`
  3. A third `load_image(&bytes)` paired with an unused `sha256_hex` helper

**Target design**
1. Replace the hardcoded `DEFAULT_GAME_DIR` with environment-driven resolution using `BB_GAME_DIR` (and title overrides `BB_GAME_DIR_U1`, `BB_GAME_DIR_U2`, `BB_GAME_DIR_U3`) combined with `uncharted_core::prepare::uses_own_eboot` to determine whether a selected title ships its own `eboot.bin` or shares the collection loader.
2. Parse the executable image exactly once into `&Image`:
   - Introduce `recomp_inputs_from_image(&Image)` to derive recompilation inputs directly from the parsed image.
   - Introduce `Module::from_image(&Image)` to construct the module graph without re-parsing raw bytes.
   - Delete the redundant `load_image` calls and unused `sha256_hex` helper.

**Checker finding codes (`check_recomp_cli_single_load_and_game_dir`)**
- `RECOMP_HARDCODED_CUSA_GAME_DIR`
- `RECOMP_TRIPLE_IMAGE_LOAD`

---

### 1.2 `#944` — Non-Apple `cc` Build-Dep Gating, Guard Tests & Dead Symbols

**Current state / risks**
- `crates/recomp/Cargo.toml:28` lists `cc = "1"` under unconditional `[build-dependencies]`, forcing a C toolchain dependency on non-Apple CI hosts where the Apple static archive is not compiled.
- Pure-Rust logic in `guard.rs` and `pipeline.rs` is blocked behind crate-wide Apple gating instead of compiling and running unit tests on Linux/non-Apple CI.
- `crates/recomp/build.rs:138` emits dead `cargo:rustc-env=UU_RECOMP_LIB_DIR=`.
- `crates/recomp/src/lib.rs:24` duplicates an unused `pub const API_VERSION: u32 = 4`.

**Target design**
1. Move `cc = "1"` under `[target.'cfg(target_vendor = "apple")'.build-dependencies]` in `crates/recomp/Cargo.toml`.
2. Gate only the Apple archive/FFI compilation units on `cfg(target_vendor = "apple")` so `guard.rs` and `pipeline.rs` unit tests run natively on non-Apple CI hosts.
3. Remove the dead `cargo:rustc-env=UU_RECOMP_LIB_DIR=` directive from `crates/recomp/build.rs`.
4. Remove the duplicate unused `pub const API_VERSION: u32 = 4` from `crates/recomp/src/lib.rs`.

**Checker finding codes (`check_recomp_non_apple_cc_and_dead_consts`)**
- `RECOMP_UNCONDITIONAL_CC_BUILD_DEP`
- `RECOMP_DEAD_UU_LIB_DIR_ENV`
- `RECOMP_DUPLICATE_API_VERSION`

---

### 1.3 `#860` — iOS `BB_NO_JIT` Synthetic Execution Corpus & `iphonesimulator` Archive

**Current state / risks**
- `crates/recomp/tests/e2e.rs` lacks synthetic `BB_NO_JIT` execution tests covering the hardest ABI/control-flow boundaries on iOS:
  1. Thread-local storage loads via `fs:[0]` / `gs:[disp]` (`bbcpu_is_tcb_load`).
  2. Re-entrant nested `guest -> host -> guest` callbacks through `bbcpu_call`.
  3. Non-local `setjmp`/`longjmp` frame unwinding across translated guest frames.
- `crates/recomp/build.rs:144-148` skips `BB_NO_JIT` static archive builds for `iphonesimulator`, preventing simulator execution tests from validating translated code.

**Target design**
1. Extend `crates/recomp/tests/e2e.rs` with three deterministic, zero-asset synthetic `BB_NO_JIT` tests:
   - `tcb_load`: verifies `fs:[0]` and `gs:[disp]` loads match `bbcpu_is_tcb_load`.
   - `reentrant_callback`: verifies nested `guest -> host -> guest` `bbcpu_call` preserves caller registers and stack alignment.
   - `setjmp_longjmp_unwind`: verifies `setjmp`/`longjmp` restores guest frame state cleanly across translated frames.
2. Enable `iphonesimulator` static archive (`BB_NO_JIT`) compilation in `crates/recomp/build.rs`.

**Checker finding codes (`check_recomp_ios_nojit_e2e_corpus`)**
- `RECOMP_E2E_MISSING_TLS_TCB_CASE`
- `RECOMP_E2E_MISSING_REENTRANT_CALLBACK_CASE`
- `RECOMP_E2E_MISSING_SETJMP_LONGJMP_CASE`
- `RECOMP_BUILD_SKIPS_IPHONESIMULATOR_NOJIT`

---

### 1.4 `#858` — Mac-Hub iOS Dropbox Payload Stager, Disk-Backed Streaming & OAuth Callback

**Current state / risks**
- `RelayHost.swift` (`:76`, `:103-104`, `:141-154`) appends downloaded bytes into memory via `transfer.body.append(data)`, which causes OOM termination for multi-GiB game payloads on iOS.
- `save-relay/include/save_relay.h` lacks a resumable HTTP range-download C FFI entry point (`save-relay#324`).
- `apple/ios/Info.plist.in` does not register `CFBundleURLTypes` / `CFBundleURLSchemes` for the `uncharted-universal` custom OAuth redirect scheme.
- `apple/ios/SceneDelegate.swift` does not implement `scene(_:openURLContexts:)` to forward PKCE OAuth callbacks back into the relay session.

**Target design**
1. Mac-hub stager emits a `GameAssetManifest` containing the `"game"` key with chunked streaming SHA-256 digests so iOS verifies payloads incrementally without buffering full archives in RAM.
2. Replace `transfer.body.append(data)` in `RelayHost.swift` with disk-backed `FileHandle` streaming paired with `save_relay.h` resumable HTTP range-download C FFI (`save_relay_download` accepting destination `file_path` and resumable offset).
3. Register `CFBundleURLTypes` / `CFBundleURLSchemes` (`uncharted-universal`) in `apple/ios/Info.plist.in`.
4. Implement `scene(_:openURLContexts:)` in `apple/ios/SceneDelegate.swift` to forward PKCE OAuth redirect URLs to the active Dropbox auth controller.

**Checker finding codes (`check_ios_dropbox_staging_streaming_and_oauth`)**
- `RELAY_HOST_IN_MEMORY_BODY_APPEND`
- `SAVE_RELAY_HEADER_MISSING_RESUMABLE_DOWNLOAD_FFI`
- `IOS_PLIST_MISSING_OAUTH_URL_TYPES`
- `IOS_SCENEDELEGATE_MISSING_OPEN_URL_CONTEXTS`

---

## 2. Wave 5 — GPU `SideQueue`, Wave64 16-Lane & `build.sh` PGO/Test Coverage (`#967`, `#895`, `#909`)

### 2.1 `#967` — `BufferCache` 3-Way `SideQueue` `DeviceLost` & `DeferGuestCopy`/`UploadCopies` Dedup

**Current state / risks**
- `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp` duplicates `SideQueue` submit/wait logic across three paths:
  - `DownloadOnSideQueue` (`:360`) omits `eErrorDeviceLost` / `Vulkan::DeviceLost` handling.
  - `ReadBackOnFaultThread` (`:538`) and `ExecuteLanding` (`:858`) handle `DeviceLost`.
- `DeferGuestCopy` (`:580`) retains dead `bool guest_part = false` / `bool gated = false` flags alongside `DeferGuestCopyBatch` (`:654`).
- `UploadCopies` (`:2181`, `:2197`) performs a duplicate consecutive `!BbToggle::Disabled(BbToggle::DeferredUploads)` check in the same function scope.

**Target design**
1. Extract a shared `SubmitAndWaitSideQueue` helper that uniformly catches `vk::Result::eErrorDeviceLost` / `Vulkan::DeviceLost` and call it from `DownloadOnSideQueue`, `ReadBackOnFaultThread`, and `ExecuteLanding`.
2. Collapse `DeferGuestCopy` dead flags into `DeferGuestCopyBatch` (single implementation path).
3. Remove the duplicate consecutive `!BbToggle::Disabled(BbToggle::DeferredUploads)` check in `UploadCopies`.

**Checker finding codes (`check_buffer_cache_sidequeue_and_upload_dedup`)**
- `SIDEQUEUE_DOWNLOAD_MISSING_DEVICE_LOST`
- `DEFER_GUEST_COPY_DEAD_FLAGS_DUPLICATION`
- `UPLOAD_COPIES_DUPLICATE_DEFERRED_TOGGLE`

---

### 2.2 `#895` — `LowerWave64BallotPass` Parameterized for 16-Lane Subgroups (Tensor G2 / Mali-G710)

**Current state / risks**
- `gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp:87-175` hardcodes 32-lane Vulkan subgroups:
  - Early return on `num_threads <= 32`
  - Bit shift `Imm32(5)` and mask `BitwiseAnd(..., 31)`
  - Implicit assumption of 2 words per 64-lane ballot

**Target design**
Parameterize `LowerWave64BallotPass` on `subgroup_size` (`16`, `32`, or `64`):

| `subgroup_size` | `lane_shift` | `lane_mask` | `words_per_wave64` | Target Hardware Example |
| --- | ---: | ---: | ---: | --- |
| `16` | `4` | `15` (`0x0f`) | `4` | Google Tensor G2 / ARM Mali-G710 |
| `32` | `5` | `31` (`0x1f`) | `2` | Apple / NVIDIA / Desktop RDNA wave32 |
| `64` | `6` | `63` (`0x3f`) | `1` | Native AMD GCN / RDNA wave64 |

Replace the early return with `num_threads <= subgroup_size`, derive `lane_shift = log2(subgroup_size)`, `lane_mask = subgroup_size - 1`, and loop over `words_per_wave64 = 64 / subgroup_size`.

**Checker finding codes (`check_wave64_ballot_16lane_generalization`)**
- `WAVE64_HARDCODED_32LANE_EARLY_RETURN`
- `WAVE64_HARDCODED_SHIFT5_MASK31`

---

### 2.3 `#909` — `build.sh` Full 37+ Linux GPU C++ Test Suite & `BB_PGO_MAX_UNMATCHED`

**Current state / risks**
- `build.sh:210-225` executes only a partial slice `${tests[@]:0:13}` of the declared `tests=(...)` array, silently skipping 24+ compiled GPU C++ unit tests (including `tiny-readback-test`, `vram-probation-test`, `u2-stall-guards-test`, `runtime-resize-test`, and `movie-scaling-test`).
- `gpu/CMakeLists.txt:593,598` defines `shader-preload-test` and `shim-boundary-test`, which are omitted from `build.sh`.
- `build.sh:81-101` must consistently enforce `BB_PGO_MAX_UNMATCHED` when PGO profiles are enabled so stale profile mismatches fail fast.

**Target design**
1. Replace `${tests[@]:0:13}` with `"${tests[@]}"` in `build.sh` so all 37+ declared Linux GPU C++ unit tests execute.
2. Add `shader-preload-test`, `shim-boundary-test`, and any other `gpu/CMakeLists.txt` `add_executable(*-test ...)` targets to `build.sh`'s `tests=(...)` list.
3. Enforce `BB_PGO_MAX_UNMATCHED` whenever PGO profile matching runs in `build.sh`.

**Checker finding codes (`check_build_sh_pgo_and_all_gpu_tests`)**
- `BUILD_SH_PARTIAL_GPU_TEST_SLICE`
- `BUILD_SH_MISSING_CMAKE_GPU_TESTS`
- `BUILD_SH_MISSING_PGO_UNMATCHED_GUARD`
