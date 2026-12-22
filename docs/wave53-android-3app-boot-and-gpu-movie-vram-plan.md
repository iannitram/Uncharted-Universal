# Wave 53 (Wave Train 23): Android 3-App Boot, `save-relay` `v1.0.0-rc.3`, & GPU Movie/Flip/VRAM/Apple-CI Plan

- **Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Target Branch:** `swarm/wave53-roadmap-build-train`
- **Date:** `2026-12-20`
- **Scope:** Wave 4 (`#916`, `#852`, `#917`, `#1148`, `#250`, `#620`, `#536`, `#853`) and Wave 5 (`#592`, `#675`, `#191`, `#140`, `#695`)
- **Companion Checkers & Tests:**
  - `tools/check_wave53_android_3app_relay_and_full_boot.py`
  - `tests/test_wave53_android_3app_relay_and_full_boot.py`
  - `tools/check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py`
  - `tests/test_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py`

---

## 1. Wave 4 — Android Triple-Stack Consolidation, `save-relay` `v1.0.0-rc.3` 3-App Migration, Stage 7.09 Full Boot, Stage 7.08 Dual Driver, & Stage 7.06 Insets/Hotplug/4KB Guard

Issues covered: **`#916`, `#852`, `#917`, `#1148`, `#250`, `#620`, `#536`, `#853`**.

### 1.1 Eliminating the Android Triple-Stack Downloader (`#916`, `#852`, `#917`, `#250`)

Current Android download/install logic is split across three disconnected stacks:

1. **Java direct-HTTP stack (`GameDownload.java` + `DropboxAuth.java`):** Issues direct HTTPS calls to `https://content.dropboxapi.com/2/files/download`, unpacks archives via `extractTar`, and embeds a hardcoded `APP_KEY` in `DropboxAuth.java`.
2. **Rust core downloader (`crates/core/src/game_download.rs`):** Writes partial chunks under `.uu-download/part/` and maintains a separate marker convention.
3. **Unlinked native/C++ relay bridge (`Stage704DownloadState`, `CBridgeGameFilesBackend`, `android/save_relay_bridge.cpp` — `1,417` lines):** Present on disk but not wired into `android/scripts/build_apks.sh` or `gpu/CMakeLists.txt`.

**Concrete Actions:**
- Remove direct `content.dropboxapi.com/2/files/download` HTTP requests and `extractTar` duplication from `android/apk/java/org/uncharted/universal/GameDownload.java`; route game-file acquisition through the `save-relay` JNI bridge.
- Delete dead `android/apk/java/org/uncharted/universal/GameDownloadJob.java` and remove every remaining `JOB_ID = 704` scheduling reference.
- Reconcile the install-marker split between `files/games/u<1..3>/.installed` and `game-files.json` under `files/games/uncharted-<1..3>/u<n>data/` so Java, Rust, and C++ agree on a single canonical ready state.
- Either compile and link `android/save_relay_bridge.cpp` through `android/scripts/build_apks.sh` / `gpu/CMakeLists.txt` or retire it once the `save-relay` JNI entrypoints replace it. No uncompiled orphan bridge may remain.
- Remove hardcoded `/home/deck/dev/save-relay` paths from `android/scripts/build_apks.sh`.
- Route `android/apk/native/android_bridge.cpp` Vulkan loader probing exclusively through `bb_android_open_vulkan_driver` rather than calling `dlopen("libvulkan.so", ...)` directly.

### 1.2 `save-relay` `v1.0.0-rc.3` 3-App Isolation & Licensing (`#917`, `#1148`)

- Pin `save-relay` to **`v1.0.0-rc.3`** (`1bb84b888f43c531afe3181b0888098979df71cb`) across all 4 platform locks (Linux, Windows, macOS/iOS, Android).
- Update `android/LICENSES.md` from `v1.0.0-rc.2` (`961513cb`) to `v1.0.0-rc.3` (`1bb84b888f43c531afe3181b0888098979df71cb`) and confirm `GPL-2.0-only` compatibility for the repository.
- Ship strictly **one** per-game manifest per standalone APK bundle:
  - U1 APK → `packaging/save-relay/uncharted-1.json`
  - U2 APK → `packaging/save-relay/uncharted-2.json`
  - U3 APK → `packaging/save-relay/uncharted-3.json`
- Make `SharedTokenProvider` authorities and permissions co-install-safe per application ID so U1, U2, and U3 can all be installed side-by-side on the same Android device.
- Keep `Cargo.toml` free of any hard dependency on `universal-libs`.

### 1.3 Stage 7.09 Full Game Boot on Pixel Fold (`#620`)

Target device: **Pixel Fold (`36101FDHS000X9`)**.

- Cross-compile `arm64-v8a` `libbbgpu.so` with `VK_KHR_android_surface` and `ANativeWindow` swapchain support.
- Link `libFEXCore`, `libSDL3`, and `libbbgpu.so` in `android/scripts/build_apks.sh`.
- Replace the `"Surface frame rendered"` diagnostics stub in `android/apk/native/android_bridge.cpp` when `game_files_present=1` with real PS4 ELF/SELF handoff into FEXCore:
  - U1: `eboot.bin`
  - U2: `big2-ps4_Shipping.elf`
  - U3: `big3-ps4_Shipping.elf`
  - Common runtime PRX modules: `sce_module/libc.prx` and `sce_module/libSceFios2.prx`.

### 1.4 Stage 7.08 Dual-Vendor Vulkan Driver Policy (`#536`)

In `android/driver_loader.cpp`:
- **Qualcomm Adreno (`0x5143`):** Fail-closed Turnip loading via `libadrenotools` when custom driver selection is required.
- **Google Tensor G2 / ARM Mali-G710 (`0x13B5`):** Validated `BB_ANDROID_DRIVER_SYSTEM` path opening system `libvulkan.so` rather than assuming Adreno/Turnip.

### 1.5 Stage 7.06 Display Insets, Controller Hotplug, & 4KB Page Guard (`#853`)

- Propagate `DisplayAdaptation` returned by `uncharted_apk_session_on_display_change` and `WindowMetrics` cutout insets at `android/apk/native/android_bridge.cpp:702` instead of discarding the return value or hardcoding `1280x720`.
- Register `InputDeviceListener` in `android/apk/java/org/uncharted/universal/Home.java` to drive `connect_gamepad` hotplug events.
- Wire controller focus navigation in `Home.java` and `Screen.java`.
- Enforce a fail-closed `sysconf(_SC_PAGESIZE) == 4096` startup check before launching FEXCore or guest code.

---

## 2. Wave 5 — GPU Deferred-Flip Race, Intro Movie Crop, U3 Readback Cost, VRAM Budget/Probation, & Apple CI Path Filters

Issues covered: **`#592`, `#675`, `#191`, `#140`, `#695`**.

### 2.1 Deferred-Flip GPU-Thread Handoff & 30-Min Soak Gate (`#592`)

- **Verified `2026-12-17` RTX 3090 Ti live result:** `PrepareEopFlipInline` GPU-thread deferral is active at `gpu/shadps4/video_core/amdgpu/liverpool.cpp:448-454`. A `148 s` U2 run with `BB_SCALAR_COPY64_DEFER=1`, `BB_UPSCALER=dlss`, and `3440x1440` exited `0` with `0` crashes and `0` faults.
- **Landing invariant:** `SignalFlip` in `liverpool.cpp` must hand off through `PrepareEopFlipInline` instead of calling `draw_scheduler.Flush` directly on the landing thread.
- **Next Gate:** Run a **30-minute (`1800 s`)** unattended U1/U2 cutscene soak verifying zero deadlocks, zero GPU faults, and zero regressions against `#112`.

### 2.2 U1 Intro Movie `1835x1032` Right-Edge Dark-Column Crop (`#675`)

- **Verified `2026-12-17` RTX 3090 Ti measurement:** During U1 intro movie playback in an `1835x1032` client window, the presenter reads an `1840x1032` pitched buffer derived from a `1920x1088` macroblock-padded H.264 decode. Unclamped sampling yields `0.0` mean RGB across `x=1823..1834` (a ~`12–13 px` right-edge dark column), whereas gameplay (`shot-220s.png`) fills all `1835x1032` pixels (`40.8..44.8` mean RGB).
- **Fix Geometry:**
  - Crop `1920x1088` macroblock-padded H.264 frames to active `1920x1080` (`macroblock_bottom_pad_px = 8`, `uv_scale_y = 1080 / 1088`).
  - Clamp horizontal UV extent by `active_w / pitched_w` (e.g., `1835 / 1840` for `unclamped_right_dark_px = 5` pitched texels, vs `1920 / 1920` when unpadded).
  - Enforce explicit `active_width` / `1080` / `movie_fit_rect` handling in `gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp` and/or `gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp`.

### 2.3 U3 Readback Toggle Cost & Default-Parity Fix (`#191`)

- Benchmark `BB_TINY_READBACK` and `BB_READBACK_SMALL_BUFFERS` with **3 runs OFF** and **3 runs ON** in Cartagena square / Chateau fight, recording `avg_fps`, `low_1pct_fps`, and `p99_ms`.
- Default-ON recommendation threshold: `fps_drop_pct <= 5.0%` (`((off_avg_fps - on_avg_fps) / off_avg_fps) * 100.0`).
- **Config mismatch fix:** `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp` (`NoteSmallWrittenBuffers`) currently treats unset `BB_READBACK_SMALL_BUFFERS` as enabled, whereas `crates/core/src/run_env.rs` presents "Automatic" defaults by leaving the variable unset. Make `run_env.rs` emit an explicit `"0"` or `"1"` for Uncharted 3 (or align `vk_rasterizer.cpp` default semantics) so UI/runtime state never diverges.

### 2.4 Small-Card VRAM Budget & Fence-Gated Arena Probation (`#140`)

- Adopt `drakolordx7` `gpu/shadps4/video_core/renderer_vulkan/vk_vram.h` small-card VRAM budget tracking alongside `gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp`.
- Require `Mevlock` fence-gated buffer-arena probation (`probation` / `reclaim` / `fence`) before unmapping reclaimed arena memory, validated at `540p` and `720p` on Radeon 780M.

### 2.5 Apple CI Workflow Path Filters (`#695`)

Read-only audit scope (do not modify workflows from the checker):
- `.github/workflows/apple-ios.yml` must include `crates/runtime/**` (or `crates/runtime/src/**`), `crates/core/**`, `Cargo.toml`, and `Cargo.lock` in `paths:`.
- `.github/workflows/apple-gpu.yml` must include `apple/**` and `gpu/**` in `paths:`.

---

## 3. Finding Code Matrix

| Checker | Issue | Finding Code |
| --- | --- | --- |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#852` | `ANDROID_CUSTOM_JAVA_DROPBOX_DOWNLOADER` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#916` | `ANDROID_DEAD_GAME_DOWNLOAD_JOB_PRESENT` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#916` | `ANDROID_BRIDGE_BYPASSES_DRIVER_LOADER` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#917` / `#1148` | `ANDROID_LICENSES_STALE_RC2_PIN` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#917` | `ANDROID_HARDCODED_DECK_RELAY_PATH` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#917` / `#250` | `UNCOMPILED_SAVE_RELAY_BRIDGE_ORPHAN` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#1148` | `FORBIDDEN_UNIVERSAL_LIBS_DEPENDENCY` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#620` | `ANDROID_BUILD_APKS_MISSING_BBGPU_OR_FEXCORE` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#620` | `ANDROID_BRIDGE_DIAGNOSTICS_STUB_ON_PLAY` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#536` | `ANDROID_DRIVER_LOADER_MISSING_TENSOR_MALI_0X13B5` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#853` | `ANDROID_BRIDGE_DISCARDS_DISPLAY_ADAPTATION` |
| `check_wave53_android_3app_relay_and_full_boot.py` | `#853` | `ANDROID_HOME_MISSING_INPUT_DEVICE_LISTENER` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#592` | `DEFERRED_FLIP_MISSING_INLINE_GPU_HANDOFF` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#675` | `MOVIE_DECODE_UNCLAMPED_1088_OR_PITCH_STRIDE` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#191` | `U3_SMALL_BUFFER_READBACK_IMPLICIT_ON_MISMATCH` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#140` | `VRAM_BUDGET_HEADER_MISSING` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#140` | `BUFFER_ARENA_PROBATION_MISSING_FENCE_GATE` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#695` | `APPLE_IOS_WORKFLOW_MISSING_RUNTIME_OR_CARGO_PATHS` |
| `check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py` | `#695` | `APPLE_GPU_WORKFLOW_MISSING_APPLE_OR_GPU_PATHS` |
