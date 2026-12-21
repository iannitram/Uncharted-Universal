# Wave 65 (Wave Train 35) — Win32 `gnullvm`, GPU Vendor/Markers/Flip & Apple ARM64 / iOS Static AOT Plan

- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Stacked Base:** `swarm/wave64-roadmap-build-train` @ `4f9634626a4c9dc67c465da765668452a041e344` (PR `#1182`)
- **Train / Wave:** Wave Train 35 (`Wave 65`), Waves 4 & 5 (`14` issues total)
- **Auditors & Tests:**
  - Wave 4: `tools/check_wave65_win32_gnullvm_sirit_markers_shadowed_log_and_flip.py` + `tests/test_wave65_win32_gnullvm_sirit_markers_shadowed_log_and_flip.py` (`24` tests)
  - Wave 5: `tools/check_wave65_peers_apple_vendor_dedup_arm64_hle_and_ios_static.py` + `tests/test_wave65_peers_apple_vendor_dedup_arm64_hle_and_ios_static.py` (`24` tests)

---

## Wave 4 Scope — Win32 `gnullvm`, GPU Vendor Markers, Shadowed Log & Flip/Crop Safety

`ISSUES = (641, 845, 843, 842, 841, 592, 675)`

| Issue | Area | Required Contract | Primary Files |
| --- | --- | --- | --- |
| `#641` | Windows zip Rust faces & license inventory | Build `uncharted-app.exe` / `uncharted-universal.exe` explicitly with `--target x86_64-pc-windows-gnullvm`; remove MSVC host/flag assumptions; pass `--target x86_64-pc-windows-gnullvm` to `packaging/rust_licences.py`; remove unresolved `"or MSVC"` ambiguity in `SPEC.md`. | `packaging/windows/package.sh`, `packaging/rust_faces.sh`, `SPEC.md` |
| `#845` | `sirit` `OpNClamp` local patch markers | Add `bbport:` marker comments on `OpNClamp` / `GLSLstd450NClamp` edits and document the `#5257` (`5bdb6e6c`) local patch in `gpu/VENDOR.txt`, `docs/shadps4-triage.md`, and `docs/code-map.md` (or `docs/wave-trains-status.md`). | `gpu/third_party/sirit/include/sirit/sirit.h`, `gpu/third_party/sirit/src/instructions/extension.cpp`, `gpu/VENDOR.txt`, `docs/shadps4-triage.md`, `docs/code-map.md` |
| `#843` | Local `gpu/shadps4/` markers & triage sync | Add `bbport:` markers to `scene_resolution.h`, `taa_sharpen.comp`, `vk_pipeline_common.cpp`, `pm4_cmds.h`, `sampler.h`, and `sampler.cpp`; list `scene_resolution.h`, `taa_sharpen.comp`, and `sampler.cpp` in `docs/shadps4-triage.md`. | `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h`, `gpu/shadps4/video_core/host_shaders/taa_sharpen.comp`, `gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp`, `gpu/shadps4/video_core/amdgpu/pm4_cmds.h`, `gpu/shadps4/video_core/texture_cache/sampler.h`, `gpu/shadps4/video_core/texture_cache/sampler.cpp`, `docs/shadps4-triage.md` |
| `#842` | Shadowed `common/logging/log.h` drift | Keep `gpu/shim/common/logging/log.h` as the active non-`spdlog` override; remove unmarked `Common::Log::basename` / `class_arg` / `level_arg` / `fmt_arg` + `<spdlog/...>` drift in `gpu/shadps4/common/logging/log.h` (or mark `bbport:` and document shadowing in `docs/shadps4-triage.md` and `gpu/VENDOR.txt` without `<spdlog/` reliance). | `gpu/shadps4/common/logging/log.h`, `gpu/shim/common/logging/log.h`, `docs/shadps4-triage.md`, `gpu/VENDOR.txt` |
| `#841` | Four `gpu/shadps4/common/` headers sync | Add `bbport:` markers to `serdes.h` (`Remaining`/`CanRead`/`TryRead`), `slot_vector.h` (`SlotVectorReservePages`), and `lru_cache.h` (`invoke_result_t`); document all four headers (including `logging/log.h`) in `gpu/VENDOR.txt` and `docs/shadps4-triage.md`; drop stale `Totals: 192 changed files` and stale `159` / `299` line counts in `docs/apple/metal-renderer-inventory.md`. | `gpu/shadps4/common/serdes.h`, `gpu/shadps4/common/slot_vector.h`, `gpu/shadps4/common/lru_cache.h`, `gpu/VENDOR.txt`, `docs/shadps4-triage.md`, `docs/apple/metal-renderer-inventory.md` |
| `#592` | Deferred flip landing-thread race | Serialize `SignalFlip` / `SubmitExecution` / `PrepareFrame` while `LandingGate::Active()` using `recording_mutex` or GPU-thread handoff (`EnqueueFlipOnGpuThread`) + owner-thread assertion before `draw_scheduler.Flush` / `current_cmdbuf.end()`, preserving `#112` lock ordering. | `gpu/shadps4/video_core/amdgpu/liverpool.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, `gpu/shadps4/video_core/renderer_vulkan/landing_gate.h` |
| `#675` | U1 intro movie right-edge dark column | Crop macroblock-aligned `1920x1088` video decode output to active `1920x1080` display extent and distinguish macroblock row pitch/stride (`1840`) from unaligned window client width (`1835`) so odd-width windows do not sample dark padding columns. | `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp`, `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`, `gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h` |

---

## Wave 5 Scope — `PEERS.md`, Apple Vendor Dedup, ARM64 HLE & iOS Static AOT

`ISSUES = (847, 929, 928, 880, 878, 874, 873)`

| Issue | Area | Required Contract | Primary Files |
| --- | --- | --- | --- |
| `#847` | `PEERS.md` `#427` / `#450` & vendored provenance | Remove `## Shader scalar and conversion imports (#427, partial)` from `PEERS.md`; record `#427` and `#450` as imported/closed; list `Wozzardman/shadp2p` and `IFreemz/shadPS4-Bloodborne-DLSS-FSR` under `## Imported code` with revision/license provenance matching `gpu/VENDOR.txt`. | `PEERS.md`, `gpu/VENDOR.txt` |
| `#929` | `bloodborne-recomp` stub & ELF64 dedup | Consolidate `runtime_low_map` / `bb_image_base` to a single weak default or shared stub (not duplicated across all 4 files) and consolidate `Elf64_Ehdr` / `Elf64_Phdr` loader definitions into a single shared header/helper instead of 3 copies. | `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c`, `apple/vendor/bloodborne-recomp/tools/recomp/scan.c`, `apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c`, `tests/recomp/host.c`, `tests/apple_nojit/backend_bbcpu.c` |
| `#928` | `bbcpu` shared helpers & iOS `BB_NO_JIT` gating | Move `cc_of`, string-op width helpers, and SIMD/FP saturation helpers into a shared header (`cpu_internal.h` or `x86_semantics.h`); gate ARM64 JIT emission on `aarch64-apple-ios` via `crates/recomp/build.rs` or `#if !BB_NO_JIT`; remove or compile out unused `hooked_NN` / `BB_RECOMP_ANNOTATIONS` / `"Sickroom"` leftovers. | `apple/vendor/bbcpu/src/cpu/cpu_internal.h`, `apple/vendor/bbcpu/src/cpu/interp.c`, `apple/vendor/bbcpu/src/cpu/jit_arm64.c`, `apple/vendor/bbcpu/src/cpu/record.c`, `apple/vendor/bbcpu/src/cpu/recomp.c`, `apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c`, `crates/recomp/build.rs` |
| `#880` | Non-`x86_64` HLE, `guest!` macro & `memory::abi` | Remove unconditional `None` return in `runtime_resolve` under `#[cfg(not(target_arch = "x86_64"))]`; un-gate `content` and `sync` on `aarch64`; convert HLE modules to shared cross-arch `guest!` macro (`extern "sysv64"` / `extern "C"`) with `runtime_*_resolve`; support `macos`/`ios` in `memory::abi` over `AppleHost`; dispatch gameplay trap hooks cross-arch (`bbcpu_set_trap_handler` / `BbGuestRegs` / `android_fex`). | `crates/runtime/src/abi.rs`, `crates/runtime/src/lib.rs`, `crates/runtime/src/memory.rs`, `crates/runtime/src/pad/hooks.rs`, `crates/runtime/src/pad/u2sniper.rs`, `crates/runtime/src/pad.rs`, `crates/runtime/src/ajm.rs`, `crates/runtime/src/audio.rs`, `crates/runtime/src/kernel.rs`, `crates/runtime/src/services.rs`, `crates/runtime/src/rtc.rs`, `crates/runtime/src/time.rs`, `crates/runtime/src/file.rs`, `crates/runtime/src/savedata/guest.rs` |
| `#878` | Apple `arm64` `bbcpu` HLE bridge & runtime links | Implement Apple `aarch64` `BbHostArgs` / `bbcpu_hostcall` bridge in `loader/entry.rs` instead of exiting with status `3`; export `runtime_low_map`, `runtime_disabled_optimizations`, and `runtime_disabled_optimizations2` in `memory/apple.rs` (or `memory.rs`); link `libuu_bbcpu.a`, `libuu_zydis.a`, `-framework GameController`, and `SDL3`; guard `MAP_JIT` for macOS Hardened Runtime (`BB_NO_JIT` or `com.apple.security.cs.allow-jit`). | `crates/runtime/src/loader/entry.rs`, `crates/runtime/src/memory/apple.rs`, `apple/build_ios.sh`, `packaging/rust_faces.sh`, `apple/vendor/bbcpu/src/cpu/jit_arm64.c`, `docs/apple/signing.md` |
| `#874` | `crates/recomp` iOS static `.a` & `BB_RECOMP_LIB` | Support emitting static `.a` archives for `arm64-apple-ios15.0` / `iphonesimulator` (`xcrun --sdk ... --show-sdk-path` + `ar` / `libtool -static`); support static `bb_recomp_init` registration without `dlopen(getenv("BB_RECOMP_LIB"), ...)` on iOS; keep `.ipa` bundles thin and `Frameworks/`-free; resolve and pass `BB_RECOMP_LIB` on macOS. | `crates/recomp/src/pipeline.rs`, `apple/vendor/bbcpu/src/cpu/recomp.c`, `apple/build_ios.sh`, `apple/check_ios.sh`, `crates/core/src/launch.rs`, `packaging/macos/bundle.sh` |
| `#873` | `recipe`/`prepare` Apple AOT & `uu-recomp` M11 gates | Replace obsolete `"install by cable"` (`INSTALL_BY_CABLE`) in `recipe_for(Os::Ios)` with SideStore `.ipa` + Dropbox `GameAssetManifest` staging; enforce `dump::check`, `games::check_revision`, standalone `eboot.bin` (`uses_own_eboot`), `link_modules` (`libc.prx`, `libSceFios2.prx`), and `render_size::patch_image` + `patches::compile` before `bbcpu_recomp_hash`; bundle `uu-recomp` in `packaging/macos/bundle.sh` with bundle-relative lookup in `crates/recomp/src/tools.rs`. | `crates/core/src/recipe.rs`, `crates/core/src/prepare.rs`, `crates/recomp/src/main.rs`, `crates/recomp/src/tools.rs`, `packaging/macos/bundle.sh` |

---

## Execution & Verification Sequence

1. Run both Wave 65 auditors against the target repo root:
   - `python3 tools/check_wave65_win32_gnullvm_sirit_markers_shadowed_log_and_flip.py --root . --json --strict`
   - `python3 tools/check_wave65_peers_apple_vendor_dedup_arm64_hle_and_ios_static.py --root . --json --strict`
2. Run both unit test suites (24 tests each, 48 total):
   - `python3 -m unittest tests/test_wave65_win32_gnullvm_sirit_markers_shadowed_log_and_flip.py`
   - `python3 -m unittest tests/test_wave65_peers_apple_vendor_dedup_arm64_hle_and_ios_static.py`
3. Remediate Wave 4 items in order (`#641` -> `#845` -> `#843` -> `#842` -> `#841` -> `#592` -> `#675`), then Wave 5 items (`#847` -> `#929` -> `#928` -> `#880` -> `#878` -> `#874` -> `#873`), re-running strict audits after each batch.
4. Keep both auditors pure Python 3 stdlib, `GPL-2.0-only`, and free of banned substrings.

---

## Shared Auditor JSON Schema

Both auditors emit identical top-level JSON structure:

```json
{
  "wave": 65,
  "issues": [641, 845, 843, 842, 841, 592, 675],
  "total_findings": 0,
  "error_count": 0,
  "warning_count": 0,
  "clean": true,
  "by_issue": {
    "641": 0
  },
  "findings": []
}
```
