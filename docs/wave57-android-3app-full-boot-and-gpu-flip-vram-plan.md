# Wave 57 Plan — Android 3-App Full Boot & GPU Flip / VRAM / Vendor Deltas

- **Wave Train:** 27 (`Wave 57 — Waves 4–5`)
- **Repository:** `iannitram/Uncharted-Universal`
- **License:** `GPL-2.0-only`
- **Date:** `2026-12-20`
- **Scope:** 14 issues across Wave 4 (Android 3-app Save Relay, downloader migration, dual-vendor Vulkan, full boot, controller/insets/4 KB page guard) and Wave 5 (deferred flip scheduler ownership, U1 movie crop alignment, U3 readback default, small-card VRAM budget & arena probation, common header `bbport:` markers, `PEERS.md`, `SPEC.md` / `PIPELINE.md` / `trophies.rs` drift).

---

## Companion Auditors & Tests

| Stream | Issues | Checker | Test Suite |
| --- | --- | --- | --- |
| Wave 4 (Android 3-App & Full Boot) | `#916, #852, #917, #1148, #620, #536, #853` | `tools/check_wave57_android_3app_relay_downloader_and_boot.py` | `tests/test_wave57_android_3app_relay_downloader_and_boot.py` |
| Wave 5 (GPU Flip, Movie, VRAM & Docs) | `#592, #675, #191, #140, #841, #847, #850` | `tools/check_wave57_gpu_flip_movie_vram_and_vendor_deltas.py` | `tests/test_wave57_gpu_flip_movie_vram_and_vendor_deltas.py` |

Both checkers are pure Python 3 stdlib, default to CI-safe non-strict reporting (`exit 0` even with findings), and return `exit 1` under `--strict` whenever any finding is reported.

---

## Wave 4 — Android 3-App Save Relay, Downloader Migration & Full Boot

### `#916` — Android Triple-Stack Cleanup & Dead JobService
- **Target files:**
  - `android/apk/java/org/uncharted/universal/GameDownload.java`
  - `android/apk/java/org/uncharted/universal/DropboxAuth.java`
  - `android/apk/java/org/uncharted/universal/GameInfo.java`
  - `android/apk/java/org/uncharted/universal/GameDownloadJob.java`
  - `android/apk/java/org/uncharted/universal/Home.java`
  - `android/apk/native/android_bridge.cpp`
  - `android/apk/AndroidManifest.xml.in`
- **Audit findings:**
  - `ANDROID_JAVA_CUSTOM_DROPBOX_OR_TAR`: Remove direct Dropbox HTTP `/2/files/download`, custom `extractTar`, and hardcoded `APP_KEY` / `/oauth2/token` refresh logic from Java; delegate game-file transfers and OAuth refresh to Save Relay.
  - `ANDROID_INSTALL_LAYOUT_DIVERGENCE`: Unify the `.installed` marker (`GameInfo.java` / `android_bridge.cpp`) with the canonical `game-files.json` / `Stage704DownloadState` / `CBridgeGameFilesBackend` schema.
  - `ANDROID_DEAD_JOBSERVICE_OR_BYPASSED_DRIVER_LOADER`: Either wire `GameDownloadJob` (`JOB_ID = 704`) in the manifest with `<service android:name="org.uncharted.universal.GameDownloadJob">`, `RECEIVE_BOOT_COMPLETED`, and `RUN_USER_INITIATED_JOBS`, or retire the dead class cleanly; wire `Relay.pushSaves` in `Home.java`; replace any open-coded `dlopen("libvulkan.so")` or duplicated `ApplyPixelFoldOrientation` in `android_bridge.cpp` with `bb_android_open_vulkan_driver` and the shared display adapter.

### `#852` — Stage 704 Save Relay Game-Files Migration
- **Target files:**
  - `android/apk/native/save_relay.h`
  - `android/apk/native/save_relay_jni.c`
  - `android/apk/java/org/uncharted/universal/SaveRelay.java`
  - `crates/core/src/game_download.rs`
  - `crates/core/src/hub_android.rs`
- **JNI / FFI symbols required:**
  - `save_relay_download_game_files`
  - `save_relay_game_files_status`
- **Audit findings:**
  - `STAGE704_SAVE_RELAY_GAMEFILES_FFI_MISSING`: Expose both `save_relay_download_game_files` and `save_relay_game_files_status` end-to-end across `save_relay.h`, `save_relay_jni.c`, and `SaveRelay.java`.
  - `STAGE704_ORPHANED_CORE_DOWNLOADER_MODULES`: Ensure `crates/core/src/game_download.rs` (`download_resumable` / `.uu-download/part/`) and `crates/core/src/hub_android.rs` (`AndroidHubManifest`) are either wired into production callers or formally retired.

### `#917` — Save Relay Bridge Compilation & Manifest Deduplication
- **Target files:**
  - `android/save_relay_bridge.cpp`
  - `android/apk/src/save_relay.rs`
  - `android/apk/src/game.rs`
  - `android/apk/java/org/uncharted/universal/GameInfo.java`
  - `android/scripts/build_apks.sh`
  - `packaging/save-relay/uncharted-{1,2,3}.json`
  - `android/test_save_relay_bridge.cpp`
  - `tests/test_android_vulkan_loader.cpp`
- **Audit findings:**
  - `ANDROID_UNCOMPILED_SAVE_RELAY_BRIDGE`: `build_apks.sh` must compile `android/save_relay_bridge.cpp` rather than leaving dead `bb_android_save_relay_*` `extern "C"` stubs in `android/apk/src/save_relay.rs`.
  - `ANDROID_4X_DUPLICATED_MANIFEST_JSON`: Stop inline-duplicating Save Relay manifest JSON (`"saves_from":"launcher"` / `SAVEDATA0`) across `GameInfo.java`, `save_relay.rs`, and `game.rs`; bundle the canonical `packaging/save-relay/uncharted-{1,2,3}.json` files instead.
  - `ANDROID_BUILD_APKS_HARDCODED_PATH_OR_ADRENOTOOLS_DUP`: Remove hardcoded `/home/deck/dev/save-relay` paths and deduplicate `libadrenotools` CMake configuration in `build_apks.sh`.
  - `ANDROID_CPP_TESTS_UNWIRED`: Wire `test_save_relay_bridge.cpp` and `test_android_vulkan_loader.cpp` into a runnable host test target (`build.sh`, `android/scripts/run_host_cpp_tests.sh`, or `CMakeLists.txt`).

### `#1148` — Three-App Save Relay `v1.0.0-rc.3` & Isolation
- **Target files:**
  - `android/components.lock.json`
  - `apple/ios/components.lock.json`
  - `packaging/save-relay/upstream.json`
  - `android/LICENSES.md`
  - `packaging/save-relay/uncharted-1.json`
  - `packaging/save-relay/uncharted-2.json`
  - `packaging/save-relay/uncharted-3.json`
  - `android/apk/AndroidManifest.xml.in`
  - `Cargo.toml`
- **Audit findings:**
  - `SAVE_RELAY_STALE_RC2_PIN`: All four pin/notice files must reference `v1.0.0-rc.3` with zero stale `v1.0.0-rc.2` pins.
  - `SAVE_RELAY_3APP_ISOLATION_DRIFT`: Each game manifest must isolate its `#1022` save folder (`SAVEDATA01`, `SAVEDATA02`, `SAVEDATA03`) with zero cross-game wildcard contamination (`SAVEDATA0*`, `*`).
  - `ANDROID_3APP_PROVIDER_AUTHORITY_COLLISION`: Parameterize `SharedTokenProvider` `android:authorities` and `READ_SHARED_TOKEN` permission per game flavor (e.g., `${applicationId}.sharedtoken` / `${GAME_ID}`) so U1, U2, and U3 APKs can be co-installed without provider/permission conflicts.
  - `UNIVERSAL_LIBS_HARD_DEPENDENCY`: Root `Cargo.toml` must not declare a hard dependency on `universal-libs`.

### `#620` — Stage 709 Android Full Game Boot
- **Target files:**
  - `gpu/CMakeLists.txt`
  - `android/scripts/build_apks.sh`
  - `android/apk/native/android_bridge.cpp`
- **Audit findings:**
  - `ANDROID_709_CMAKE_LIBBBGPU_MISSING`: `gpu/CMakeLists.txt` must configure Android `arm64-v8a` `bbgpu` (`libbbgpu.so`) with `VK_KHR_android_surface`.
  - `ANDROID_709_APK_NATIVE_LIBS_MISSING`: `android/scripts/build_apks.sh` must stage `libbbgpu.so`, `libFEXCore`, and `libSDL3` into `lib/arm64-v8a/`.
  - `ANDROID_709_DIAGNOSTICS_STUB_BOOT`: When `game_files_present` is true, `android_bridge.cpp` must invoke the guest ELF/SELF loader (`libc.prx` / `libSceFios2.prx`) and FEXCore entry point instead of stopping at a diagnostics surface frame.

### `#536` — Stage 708 Dual-Vendor Vulkan (Snapdragon Adreno & Tensor Mali)
- **Target files:**
  - `android/driver_loader.cpp`
  - `android/apk/src/driver.rs`
- **Contract:**
  - **Qualcomm Adreno (`0x5143`):** Fail-closed Turnip loading via `BB_ANDROID_DRIVER_BUNDLED` / `BB_ANDROID_DRIVER_CUSTOM`; zero silent fallback to stock Adreno system driver.
  - **Google Tensor / ARM Mali (`0x13b5` / `0x13B5`):** Explicit `BB_ANDROID_DRIVER_SYSTEM` (`libvulkan.so`) path with Vulkan 1.3 feature and extension validation.
- **Audit finding:**
  - `ANDROID_708_DUAL_VENDOR_VULKAN_INCOMPLETE`

### `#853` — Stage 706 Controller, Display Insets & 4 KB Page-Size Guard
- **Target files:**
  - `android/apk/native/android_bridge.cpp`
  - `android/apk/src/entry.rs`
  - `android/apk/java/org/uncharted/universal/Home.java`
  - `android/apk/java/org/uncharted/universal/Screen.java`
- **Audit findings:**
  - `ANDROID_706_CONTROLLER_OR_DISPLAY_INSETS_DROPPED`: Consume `DisplayAdaptation` (`safe_area`, `fov`, `movie_fit_rect`, `target_render_size`, `needs_restart`, `touch_overlay`) and `WindowMetrics` insets without hardcoding `1280`x`720`; wire `InputDeviceListener` to `uncharted_apk_session_connect_gamepad` / `disconnect_gamepad` and keep controller focus navigation active in `Home.java` / `Screen.java`.
  - `ANDROID_16KB_PAGESIZE_GUARD_MISSING`: Enforce fail-closed `sysconf(_SC_PAGESIZE) == 4096` (or equivalent exact `4096` check) in `android_bridge.cpp` and `entry.rs` to reject 16 KB page-size Android 15+ kernels cleanly.

---

## Wave 5 — GPU Deferred Flip, Movie Crop, VRAM Budget & Vendor/Doc Deltas

### `#592` — GPU Deferred Flip Command-Buffer Ownership
- **Target files:**
  - `gpu/shadps4/video_core/amdgpu/liverpool.cpp`
  - `gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp`
  - `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`
  - `gpu/shadps4/video_core/landing_gate.h` (or matching path under `gpu/shadps4/video_core/`)
- **Synchronization contract:**
  - During `LandingGate::Active()`, deferred flips must NOT call `draw_scheduler.Flush()` or `current_cmdbuf.end()` concurrently from the landing thread.
  - Only `submit_mutex` is insufficient: command-buffer recording ownership must be handed back to the GPU command thread (or serialized under an explicit recording-ownership queue/lock).
- **Audit finding:**
  - `GPU_DEFERRED_FLIP_CROSS_THREAD_FLUSH_RACE`

### `#675` — U1 Movie Crop & Pitch Alignment
- **Target files:**
  - `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`
  - `gpu/shadps4/core/libraries/videodec/` (optional codec metadata)
  - `gpu/shadps4/video_core/scene_resolution.h` (optional shared crop helper)
- **Measurement target:**
  - Macroblock-aligned `1920x1088` `videodec2` surfaces must crop cleanly to active `1920x1080` pixels without sampling padded stride/pitch (`1840x1032` inside an `1835x1032` client window produced a ~13 px right-edge dark column).
- **Audit finding:**
  - `GPU_MOVIE_CROP_DARK_COLUMN_DRIFT`

### `#191` — U3 Small-Buffer Readback Default & Measurement Gate
- **Target files:**
  - `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` (`NoteSmallWrittenBuffers`)
  - `crates/core/src/run_env.rs` (or `crates/core/src/tune.rs`)
- **Owner ruling (`2026-11-02`):** *"Keep ours off until measured."*
- **Measurement gate:**
  - Either `BB_READBACK_SMALL_BUFFERS=0` is explicitly emitted for U3 (and/or unset is treated as OFF), OR Cartagena square / chateau fight frame-time measurements are recorded alongside the default toggle.
- **Audit finding:**
  - `U3_READBACK_UNSET_IMPLICITLY_ENABLED`

### `#140` — Small-Card VRAM Budget & Buffer-Arena Probation
- **Target files:**
  - `gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp` (or `vk_vram.h`)
  - `gpu/shadps4/video_core/buffer_cache/`
  - `gpu/shadps4/video_core/texture_cache/`
- **Design:**
  - Small-card VRAM pressure eviction (`drakolordx7` `vk_vram` budget tracking).
  - GPU-timeline buffer-arena unmap probation (`Mevlock` deferred unmap after GPU fence completion).
- **Audit finding:**
  - `GPU_VRAM_BUDGET_OR_ARENA_PROBATION_MISSING`

### `#841` — Common Header `bbport:` Markers & `VENDOR.txt`
- **Target files:**
  - `gpu/shadps4/common/serdes.h`
  - `gpu/shadps4/common/logging/log.h`
  - `gpu/shadps4/common/slot_vector.h`
  - `gpu/shadps4/common/lru_cache.h`
  - `gpu/VENDOR.txt`
  - `docs/shadps4-triage.md`
  - `docs/shadps4-core-delta.md`
- **Audit findings:**
  - `COMMON_HEADER_MISSING_BBPORT_MARKER`: Every one of the 4 locally modified common headers carries a `bbport:` marker.
  - `VENDOR_TXT_MISSING_COMMON_HEADER`: `gpu/VENDOR.txt` lists all 4 common headers.
  - `TRIAGE_DOC_MISSING_SERDES_OR_LOG_H`: `docs/shadps4-triage.md` and `docs/shadps4-core-delta.md` document `serdes.h` (`TryRead` / `CanRead`) and `logging/log.h`.

### `#847` — `PEERS.md` Heading & Vendored Forks
- **Target file:** `PEERS.md`
- **Audit findings:**
  - `PEERS_MD_STALE_427_PARTIAL`: Remove stale `(#427, partial)` heading marker.
  - `PEERS_MD_MISSING_SHADP2P_OR_IFREEMZ`: List both vendored upstream repositories: `Wozzardman/shadp2p` and `IFreemz/shadPS4-Bloodborne-DLSS-FSR`.

### `#850` — `SPEC.md`, `PIPELINE.md` & `trophies.rs` Delta Cleanup
- **Target files:**
  - `SPEC.md`
  - `PIPELINE.md`
  - `crates/core/src/trophies.rs`
- **Audit findings:**
  - `SPEC_MD_STALE_M20_OR_WONTS_CLAIMS`: Replace stale `host runtime (\`src/\`)` with `crates/runtime`, remove non-existent `packaging/windows/make_uncharted_art.py` reference, note Windows CMake->Cargo build order, document `Wozzardman/shadp2p` / `np_tus.cpp` instead of `"bbnet stays as upstream has it"`, and drop implemented items (`trophies to the launcher (#12)`, `5120x2160 (#158)`) from unimplemented Won'ts.
  - `PIPELINE_MD_STALE_SKELETON_CLI`: Remove stale `"skeleton CLI (every command still says not built)"` text.
  - `TROPHIES_RS_STALE_WONT_OR_C_COMMENT`: Remove stale `"showing trophies in the launcher is after 1.0"` and `src/runtime_trophy.c` comments from `crates/core/src/trophies.rs`.

---

## Execution & Acceptance Gates

1. Run both Wave 57 checkers in non-strict JSON mode against repo root to capture baseline findings without breaking CI:
   - `python3 tools/check_wave57_android_3app_relay_downloader_and_boot.py --json`
   - `python3 tools/check_wave57_gpu_flip_movie_vram_and_vendor_deltas.py --json`
2. Run both unit test suites (20+ tests each):
   - `python3 -m unittest tests/test_wave57_android_3app_relay_downloader_and_boot.py`
   - `python3 -m unittest tests/test_wave57_gpu_flip_movie_vram_and_vendor_deltas.py`
3. After each issue PR lands, re-run the corresponding checker with `--strict` to verify zero remaining drift for that issue.
4. Before release tagging, both Wave 57 checkers must pass `--strict` (`exit 0`, `finding_count == 0`).
