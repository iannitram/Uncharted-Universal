# Wave 61 (Wave Train 31): Apple ARM64, iOS Static Archive, Android Relay Boot, and Governance Plan

- **Repository**: `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Date**: `2026-12-20`
- **Base / Stack**: PR `#1178` (`swarm/wave60-roadmap-build-train` @ `05efd9bfe47c330510e140d562ddab64c875cb82`)
- **Scope**: 14 open issues across Waves 4–5 (`#929, #928, #880, #878, #874, #873, #695` and `#916, #852, #917, #620, #821, #671, #23`)
- **Token Policy**: No raw 5-digit `<TITLE_ID>` identifiers and no `<legacy_bb_dump_root>` paths appear anywhere in this blueprint or its companion auditors/tests.

## 1. Issue-by-Attribute Matrix

| Issue | Subsystem & Files | Root Cause / Drift | Target Contract | Auditor & Test Hook |
| :--- | :--- | :--- | :--- | :--- |
| `#929` | Vendored `bbcpu` / `bloodborne-recomp` (`bbrecomp.c`, `fuzz_recomp.c`, `scan.c`, `tests/recomp/host.c`, `tests/apple_nojit/backend_bbcpu.c`) | 4x duplicated `runtime_low_map`/`bb_image_base` stubs and 3x duplicated C `Elf64_Ehdr`/`Elf64_Phdr` parsers | Single shared stub header/helper and single shared loader (`prepare::load_image` or shared C helper) | `check_issue_929` / `test_issue_929_*` |
| `#928` | Vendored `bbcpu` x86 helpers & iOS `BB_NO_JIT` (`interp.c`, `jit_arm64.c`, `record.c`, `bbrecomp.c`) | Duplicated `cc_of`/string-op/SIMD/FP helpers; ~2,450-line `jit_arm64.c` and 64 Bloodborne `hooked_NN`/`BB_RECOMP_ANNOTATIONS` compiled unconditionally on iOS | Shared x86 helper header/unit; `#if !defined(BB_NO_JIT)` / `#ifndef BB_NO_JIT` gates around `jit_arm64.c` and Bloodborne stubs | `check_issue_928` / `test_issue_928_*` |
| `#880` | Cross-arch HLE resolvers & `guest!` ABI (`crates/runtime/src/abi*`, `crates/runtime/src/hle/*`, `apple/*`, `android_fex*`) | `#[cfg(target_arch = "x86_64")]` gates exclude `abi::runtime_resolve` modules; `guest!` hardcodes `extern "sysv64"`; missing `AppleHost` `memory::abi` and off-x86 trap/FEX hooks | Arch-conditional `guest!` (`extern "C"` AAPCS64 on `aarch64`); off-x86 `abi::runtime_resolve` coverage; `AppleHost` `memory::abi` and `bbcpu_set_trap_handler`/`android_fex` enabled | `check_issue_880` / `test_issue_880_*` |
| `#878` | Apple `arm64` runtime bridge & linking (`crates/runtime/src/loader/entry.rs`, `apple/build_ios.sh`, `packaging/rust_faces.sh`, `docs/apple/signing.md`) | Unconditional stub exit `3` on Apple `aarch64`; missing `BbHostArgs` bridge, runtime exports, static libs, `GameController` framework, and `MAP_JIT` signing doc parity | Wired `BbHostArgs` HLE bridge; exported `runtime_low_map`, `runtime_disabled_optimizations`, `runtime_disabled_optimizations2`; `libuu_bbcpu.a`/`libuu_zydis.a`/`libSDL3`/`-framework GameController`; accurate `MAP_JIT` Hardened Runtime notes | `check_issue_878` / `test_issue_878_*` |
| `#874` | iOS SideStore static archive vs macOS `.dylib` (`crates/recomp/src/pipeline.rs`, `recomp.c`, `apple/check_ios.sh`) | `pipeline.rs` emits only `.dylib`; SideStore forbids unsigned `Frameworks/` or non-system `otool -L` dylibs | Emit `-target arm64-apple-ios15.0` static `.a` archive exporting `bb_recomp_init` for iOS while keeping `BB_RECOMP_LIB` `.dylib` wiring on macOS | `check_issue_874` / `test_issue_874_*` |
| `#873` | `prepare` / `uu-recomp` M11 gate & pre-patch parity (`crates/recomp/*`, `crates/core/src/prepare.rs`, `crates/cli/*`) | `uu-recomp` bypasses `dump::check`, `games::check_revision`, `uses_own_eboot`, `link_modules`, `render_size::patch_image`, `patches::compile`; `recipe_for(Os::Ios)` returns legacy placeholder | Run full M11 & pre-patch sequence before `bbcpu_recomp_hash`; replace legacy `["build ios app", "install by cable"]` recipe | `check_issue_873` / `test_issue_873_*` |
| `#695` | Apple CI workflow `paths:` filters (`.github/workflows/apple-ios.yml`, `.github/workflows/apple-gpu.yml`, `docs/ci-workflows-unblock-patch.md`) | Missing path triggers allow runtime/core/Cargo/GPU changes to skip Apple CI checks | Trigger on `crates/runtime/src/**`, `crates/runtime/Cargo.toml`, `crates/core/**`, `Cargo.toml`, `Cargo.lock`, `apple/**`, and `gpu/**` (for `apple-gpu.yml`) | `check_issue_695` / `test_issue_695_*` |
| `#916` | Android downloader redundancy & Vulkan driver (`GameDownload.java`, `DropboxAuth.java`, `GameDownloadJob.java`, `crates/core/src/game_download.rs`, `android/apk/native/android_bridge.cpp`) | Triple-stack downloaders, dead `Stage704DownloadState`/`CBridgeGameFilesBackend`/`GameDownloadJob` (`JOB_ID = 704`), unwired `Relay.pushSaves`, bypassed `bb_android_open_vulkan_driver` | Single Save Relay downloader stack; remove dead `JOB_ID = 704` & `CBridgeGameFilesBackend`; wire `Relay.pushSaves` and `bb_android_open_vulkan_driver` | `check_issue_916` / `test_issue_916_*` |
| `#852` | Stage `7.04` Save Relay transport compliance (`GameDownload.java`, `android/components.lock.json`, `save-relay#305`/`#324` ruling 2026-11-23) | Custom Java `HttpURLConnection` downloader bypasses Save Relay JNI FFI; orphaned `CBridgeGameFilesBackend`; lockfile drift from `v1.0.0-rc.3` | Route through `save_relay_download_game_files` / `save_relay_game_files_status` JNI FFI; pin `android/components.lock.json` to `v1.0.0-rc.3` | `check_issue_852` / `test_issue_852_*` |
| `#917` | Android Save Relay bridge & manifest dedup (`android/save_relay_bridge.cpp`, `android/apk/src/save_relay.rs`, `GameInfo.java`, `game.rs`, `android/scripts/build_apks.sh`) | Uncompiled duplicate `save_relay_bridge.cpp`; 4x hardcoded manifests; hardcoded `/home/deck/dev/save-relay`; duplicated `libadrenotools` CMake logic | Single `save_relay.rs` (`bb_android_save_relay_*`), single-source `packaging/save-relay/uncharted-{1,2,3}.json`, env-parameterized Save Relay path, shared `libadrenotools` CMake | `check_issue_917` / `test_issue_917_*` |
| `#620` | Stage `7.09` Android full game boot (`android/scripts/build_apks.sh`, `android/apk/native/android_bridge.cpp`) | Stops at synthetic smoke probe instead of linking/booting `libbbgpu.so`, `libFEXCore`, `libSDL3` on `arm64-v8a` | Cross-compile/link `libbbgpu.so` (`VK_KHR_android_surface`/`ANativeWindow`), `libFEXCore`, `libSDL3`; dispatch real PS4 ELF/SELF + PRX + NID HLE when `game_files_present=1` | `check_issue_620` / `test_issue_620_*` |
| `#821` | Repo & bug-report template hygiene (`.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, `install.sh`, `shell.nix`, `packaging/linux/build_dlss.sh`) | Stale `spacepepperoni` / `uncharted_Linux` refs, removed Python launcher refs, unhandled `--report`, deleted `native_probe/` | Update owner/repo refs to `iannitram/Uncharted-Universal`, remove deleted launcher/`native_probe` refs, handle or drop `--report` | `check_issue_821` / `test_issue_821_*` |
| `#671` | `prepare` file counts & doc truth (`crates/core/src/prepare.rs`, `crates/cli/*`, `src/probe.c`, `packaging/windows/README-Uncharted.txt`) | Omits `install.json` (8 vs 9 on U1; 6 vs 7 on U2/U3); stale `prepare.py` ref; claims unsupported `1.02` update folder for raw mouse | Include `install.json` in prepared counts (9 U1, 7 U2/U3); reference `uncharted-universal prepare`; state `01.00` only per `games::SUPPORTED` | `check_issue_671` / `test_issue_671_*` |
| `#23` | Standing `Goals & rules` invariants (repo-wide scanned files) | Potential leaks of `<TITLE_ID>`, `<legacy_bb_dump_root>`, MIT/Apache Craft license bleed, `> 20W` Phoenix TDP, `> 60 FPS` uncap, or unlabeled metrics | Strictly `GPL-2.0-only`, zero forbidden game-data tokens, `<= 20W` Phoenix budget, `60 FPS` design ceiling, and explicit `measured` vs `read` labels | `check_issue_23` / `test_issue_23_*` |

## 2. Wave 4 Implementation Blueprints (Apple / ARM64 / iOS Static / CI)

### `#929` Vendored `bbcpu` / `bloodborne-recomp` Deduplication
- Extract `runtime_low_map` and `bb_image_base` stub definitions out of `bbrecomp.c`, `fuzz_recomp.c`, `tests/recomp/host.c`, and `tests/apple_nojit/backend_bbcpu.c` into one shared header/helper included by all 4 translation units.
- Consolidate the 3 C `Elf64_Ehdr`/`Elf64_Phdr` parsers (`bbrecomp.c`, `scan.c`, `tests/recomp/host.c`) behind a single shared loader helper or defer directly to `prepare::load_image`.
- **Trap**: Guard any exported stub symbol with weak linkage or `static inline` where unit tests link multiple objects together to avoid duplicate-symbol linker errors on Mach-O (`ld64`).

### `#928` Vendored `bbcpu` x86 Helper Dedup & iOS `BB_NO_JIT` Gating
- Move duplicated `cc_of`, string-op, SIMD, and FP helper bodies from `interp.c`, `jit_arm64.c`, `record.c`, and `bbrecomp.c` into a shared internal header/module.
- Gate `jit_arm64.c` (~2,450 lines) and the 64 Bloodborne `hooked_NN` / `BB_RECOMP_ANNOTATIONS` stubs under `#if !defined(BB_NO_JIT)` (or `#ifndef BB_NO_JIT`) so iOS non-JIT builds drop dead JIT and unrelated game hooks from the final Mach-O binary.
- **Trap**: Ensure preprocessor guards wrap the entire definition block without breaking `extern` declarations referenced by unconditional dispatch tables.

### `#880` Non-`x86_64` HLE Resolvers & Cross-Arch `guest!` ABI
- Remove overly broad `#[cfg(target_arch = "x86_64")]` gates blocking `abi::runtime_resolve` submodules (`sync`, `content`, `pad`, `ajm`, `audio`, `kernel`, `services`, `rtc`, `time`, `file`, `savedata`).
- Replace hardcoded `extern "sysv64"` inside the `guest!` macro with arch-conditional ABI selection (`extern "sysv64"` on `x86_64`, `extern "C"` AAPCS64 on `aarch64`).
- Implement `AppleHost` `memory::abi` and ensure `bbcpu_set_trap_handler` / `android_fex` gameplay hooks remain compiled off `x86_64`.

### `#878` Apple `arm64` Runtime Bridge & Linking
- Replace the unconditional stub exit `3` in `crates/runtime/src/loader/entry.rs` on Apple `aarch64` with the `BbHostArgs` HLE bridge.
- Export `runtime_low_map`, `runtime_disabled_optimizations`, and `runtime_disabled_optimizations2` for both `macos` and `ios`.
- Link `libuu_bbcpu.a`, `libuu_zydis.a`, `libSDL3`, and `-framework GameController` in `apple/build_ios.sh` and `packaging/rust_faces.sh`.
- Keep `docs/apple/signing.md` aligned with Hardened Runtime `com.apple.security.cs.allow-jit` (`MAP_JIT`) entitlement requirements on macOS vs `BB_NO_JIT` on iOS.

### `#874` iOS SideStore Static Archive (`.a`) vs macOS `.dylib`
- In `crates/recomp/src/pipeline.rs` and `recomp.c`, add a static archive output target for iOS (`-target arm64-apple-ios15.0`) emitting `.a` with `bb_recomp_init` symbol registration.
- Preserve macOS `.dylib` loading via `BB_RECOMP_LIB`.
- **Constraint**: `apple/check_ios.sh` rejects unsigned `Frameworks/` bundles and non-system `otool -L` dylibs required by SideStore.

### `#873` `prepare` / `uu-recomp` M11 Gate & Pre-Patch Parity
- Invoke `dump::check`, `games::check_revision` (M11), `uses_own_eboot`, `link_modules` (`libc.prx`, `libSceFios2.prx`), `render_size::patch_image`, and `patches::compile` *before* computing `bbcpu_recomp_hash`.
- Replace the legacy `recipe_for(Os::Ios)` placeholder `["build ios app", "install by cable"]` with the real static-archive iOS packaging steps.

### `#695` Apple CI Workflow `paths:` Filters
- In `.github/workflows/apple-ios.yml` and `.github/workflows/apple-gpu.yml`, ensure `paths:` includes `crates/runtime/src/**`, `crates/runtime/Cargo.toml`, `crates/core/**`, `Cargo.toml`, `Cargo.lock`, `apple/**`, and `gpu/**` (for `apple-gpu.yml`).
- Keep `docs/ci-workflows-unblock-patch.md` consistent with active workflow filters.

## 3. Wave 5 Implementation Blueprints (Android Relay / Boot / Hygiene)

### `#916` Android Triple-Stack Downloader Redundancy & Native Driver Wiring
- Collapse redundant `GameDownload.java` / `DropboxAuth.java` (`games/u1/.installed`), `crates/core/src/game_download.rs`, and dead `Stage704DownloadState` / `CBridgeGameFilesBackend` (`games/uncharted-1/game-files.json`) plus dead `GameDownloadJob.java` (`JOB_ID = 704`).
- Wire `Relay.pushSaves` and route `android/apk/native/android_bridge.cpp` through `bb_android_open_vulkan_driver`.

### `#852` Stage `7.04` Save Relay Game-File Transport Compliance
- Per the `2026-11-23` ruling (`save-relay#305` / `#324`), remove custom `HttpURLConnection` game-file downloading in `GameDownload.java` and delegate to `save_relay_download_game_files` / `save_relay_game_files_status` JNI FFI.
- Delete orphaned `CBridgeGameFilesBackend` and pin `android/components.lock.json` to `v1.0.0-rc.3`.

### `#917` Android Save Relay Bridge & 4x Manifest Deduplication
- Remove uncompiled duplicate `android/save_relay_bridge.cpp` in favor of `android/apk/src/save_relay.rs` (`bb_android_save_relay_*`).
- Consolidate the 4 hardcoded manifests (`GameInfo.java`, `save_relay_bridge.cpp`, `save_relay.rs`, `game.rs`) onto single-source `packaging/save-relay/uncharted-{1,2,3}.json`.
- Replace hardcoded `/home/deck/dev/save-relay` in `android/scripts/build_apks.sh` with an environment variable and deduplicate `libadrenotools` CMake wiring.

### `#620` Stage `7.09` Android Full Game Boot
- Cross-compile and link `arm64-v8a` `libbbgpu.so` (`VK_KHR_android_surface` / `ANativeWindow`), `libFEXCore`, and `libSDL3` in `android/scripts/build_apks.sh` and `android/apk/native/android_bridge.cpp`.
- Dispatch real PS4 ELF/SELF + PRX + NID HLE trampolines when `game_files_present=1` instead of stopping at the synthetic smoke probe.

### `#821` Repository & Bug-Report Template Hygiene
- Update `.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, and `install.sh` to remove `spacepepperoni` / `uncharted_Linux`, removed Python launcher `Advanced -> Copy log for GitHub`, and unhandled `--report`.
- Remove deleted `native_probe/` from `shell.nix` and deleted `launcher/uncharted_launcher.py` from `packaging/linux/build_dlss.sh`.

### `#671` `prepare` File Count & Documentation Truth
- Include `install.json` in `prepare` output counts (`9` files on U1, `7` files on U2/U3 rather than `8` / `6`).
- Update `src/probe.c` (if present) from deleted `prepare.py` to `uncharted-universal prepare`.
- Correct `packaging/windows/README-Uncharted.txt` so it does not claim raw mouse requires an unsupported `1.02` update folder (`games::SUPPORTED` covers `01.00` only).

### `#23` Standing `Goals & rules` Invariants
- Enforce zero raw 5-digit `<TITLE_ID>` tokens and zero `<legacy_bb_dump_root>` tokens.
- Prevent MIT/Apache Craft license bleed into `GPL-2.0-only` authored files.
- Enforce `<= 20 W` Phoenix handheld power budget, `60 FPS` design ceiling, and explicit `measured` vs `read` labeling in benchmark/power reports.

## 4. Verification Commands

```bash
python3 -m unittest discover -s tests -p "test_wave61_*.py" -v
python3 tools/check_wave61_apple_vendor_arm64_hle_ios_static_and_ci_filters.py --repo-root . --strict
python3 tools/check_wave61_android_relay_downloader_boot_and_project_hygiene.py --repo-root . --strict
```
