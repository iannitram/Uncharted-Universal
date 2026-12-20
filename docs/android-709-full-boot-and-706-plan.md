# Android Stages 7.06 / 7.08 / 7.09 Full Boot, 4 KB Page-Size Guard & Controller Plan

**Branch:** `swarm/wave46-roadmap-build-train` (stacked on `swarm/wave45-roadmap-build-train` @ `f382527ad73d85075ee1968aabdd60dccdb54a03`, PR `#1163`)  
**Tracking Issues:** `#620` (Stage 7.09), `#853` (Stage 7.06 & 4 KB page-size guard), `#536` (Stage 7.08)  
**Companion Auditor:** `tools/check_android_boot_and_controller_709.py`  
**Regression Tests:** `tests/test_wave46_android_boot_and_controller_709.py`  
**License:** `GPL-2.0-only`

---

## 1. Current Baseline (Already Verified on `swarm/wave45-roadmap-build-train`)

- **Thin APKs & first-boot handoff (`7.01`–`7.05`, `7.07`):** Per-game thin APKs for U1/U2/U3 (`org.uncharted.universal.{u1,u2,u3}`), Dropbox Google SSO + `SharedTokenProvider.java`, resumable `game.tar` download/extraction (`GameDownload.java`, `GameDownloadJob.java`), Save Relay JNI (`android/apk/native/save_relay_jni.c`, `android/save_relay_bridge.cpp`), and dynamic display metrics (`android/apk/src/display.rs`).
- **Fail-closed 4096-byte kernel page-size guard (`#853` Finding 2 — landed in Trains 6–7):**
  - Train 6 (`3e999b6f888bbbabb10901a2a56e3e0489dc548c`): tightened `QueryPageSize()` from `ps < 4096` to `ps != 4096` in `android/synthetic/fex_smoke.cpp` and `android/synthetic/fexcore_smoke_entry.cpp`.
  - Train 7 (`b9c43d0a16bdf5294c1ad1a0c0d38852bdfa49e5`): added `const long page_size = sysconf(_SC_PAGESIZE); if (page_size != 4096)` fail-closed check with `ANativeActivity_finish` in `android/apk/native/android_bridge.cpp` (`android_main`), and added `REQUIRED_PAGE_SIZE_BYTES = 4096`, `validate_page_size(page_size: i64)`, and `BootstrapError::UnsupportedPageSize` wired into `bootstrap_session` in `android/apk/src/entry.rs`.
- **Remaining Open Work:** Stages 7.09 (`#620`), 7.06 (`#853` Finding 1), and 7.08 (`#536` hardware validation & Turnip/Mali parity) remain open before full per-game Android controller sessions run on device.

---

## 2. Stage 7.09 (`#620`) — Full Game Boot on `arm64-v8a`

### 2.1 Cross-Compile `libbbgpu.so` in `gpu/CMakeLists.txt`
- Add `ANDROID` target configuration for `arm64-v8a` (NDK r30, API 33–35).
- Enable `VK_KHR_android_surface` and accept `ANativeWindow*` for swapchain presentation across both Adreno/Turnip (`0x5143`) and Tensor Mali-G710 (`0x13b5`).
- Emit shared library target `libbbgpu.so` with clean symbol visibility matching `gpu/bbgpu.h`.

### 2.2 Link `libFEXCore`, `libSDL3`, and `libbbgpu.so` in `android/scripts/build_apks.sh`
- Link `libuncharted_android_apk.so` against real `libFEXCore`, `libSDL3`, and `libbbgpu.so` instead of diagnostics-only stubs.
- Package `lib/arm64-v8a/libFEXCore.so`, `lib/arm64-v8a/libSDL3.so`, and `lib/arm64-v8a/libbbgpu.so` inside all three thin APKs (`u1`, `u2`, `u3`) while preserving the M9 invariant (`bundled_game_assets = false`).

### 2.3 Wire PS4 ELF/SELF Guest Boot in `android/apk/native/android_bridge.cpp`
- When `game_files_present=1` and Stage 7.04 handoff reports ready (`decision=3`), transition out of the diagnostics frame (`Surface frame rendered`) into the guest loader path:
  1. Resolve the per-game executable: `eboot.bin` (U1), `big2-ps4_Shipping.elf` (U2), or `big3-ps4_Shipping.elf` (U3).
  2. Load required companion modules: `sce_module/libc.prx` and `sce_module/libSceFios2.prx`.
  3. Map guest memory, bind PS4 NID HLE trampolines to `crates/runtime` + `libbbgpu.so`, and enter FEXCore JIT execution.

---

## 3. Stage 7.06 (`#853` Finding 1) — DisplayAdaptation, Cutout Insets & Controller Hotplug

### 3.1 Consume `DisplayAdaptation` & `WindowMetrics` Cutout Insets
- Expose C-ABI getters from `android/apk/src/display.rs` for:
  - `safe_area`
  - `fov`
  - `movie_fit_rect`
  - `target_render_size`
  - `needs_restart` (debounced on fold/unfold transitions)
  - `touch_overlay`
- Query Android `WindowMetrics` display cutout insets in Java/JNI and pass them into `android/apk/src/display.rs` via `android/apk/native/android_bridge.cpp`.
- Replace hardcoded `1280x720` in `android/apk/native/android_bridge.cpp` with `target_render_size` from `DisplayAdaptation`.

### 3.2 Controller Hotplug & Focus Navigation
- Register `InputManager.InputDeviceListener` in `android/apk/java/org/uncharted/universal/Home.java` / `Screen.java` (or `GameActivity.java`) to dispatch connect/disconnect events to `uncharted_apk_session_connect_gamepad` / disconnect callbacks.
- Toggle `touch_overlay` visibility based on controller presence.
- Add controller focus and D-pad/button navigation to `Home.java` and `Screen.java` alongside existing touch `OnClickListener` handlers so first-boot and sync screens are navigable by controller alone.

---

## 4. Fail-Closed 4 KB Kernel Page-Size Guard (`#853` Finding 2)

| File | Required Guard | Train 6/7 Status |
| --- | --- | --- |
| `android/apk/native/android_bridge.cpp` | `sysconf(_SC_PAGESIZE)` with `!= 4096` fail-closed + `ANativeActivity_finish` | Landed in Train 7 (`b9c43d0a`) |
| `android/apk/src/entry.rs` | `REQUIRED_PAGE_SIZE_BYTES = 4096` + `validate_page_size` in `bootstrap_session` | Landed in Train 7 (`b9c43d0a`) |
| `android/synthetic/fex_smoke.cpp` | `QueryPageSize()` rejects `ps != 4096` (not just `ps < 4096`) | Landed in Train 6 (`3e999b6f`) |
| `android/synthetic/fexcore_smoke_entry.cpp` | `QueryPageSize()` rejects `ps != 4096` (not just `ps < 4096`) | Landed in Train 6 (`3e999b6f`) |

Auditor rule: keep dynamic detection in `tools/check_android_boot_and_controller_709.py` so any regression back to `ps < 4096` or removal of `validate_page_size` / `sysconf(_SC_PAGESIZE)` fails `--strict`.

---

## 5. Stage 7.08 (`#536`) — Snapdragon (Turnip) vs Google Tensor (ARM Mali)

- **Qualcomm Snapdragon / Adreno (`0x5143`):**
  - Select `BB_ANDROID_DRIVER_BUNDLED` / `BB_ANDROID_DRIVER_CUSTOM` via `libadrenotools` (`android/driver_loader.cpp` + `android/apk/src/driver.rs`).
  - Fail closed on missing/unverified Turnip driver; never silently fall back to unvalidated stock Adreno.
- **Google Tensor / ARM Mali (`0x13b5`, e.g., Pixel Fold 1 Tensor G2 / Mali-G710):**
  - Select `BB_ANDROID_DRIVER_SYSTEM` (`libvulkan.so`).
  - Explicitly validate required Vulkan 1.3 / shadPS4 device features and extensions; fail closed with a plain diagnostic if required features are missing.
- **Unknown vendor ID:** fail closed with an explicit unsupported-vendor diagnostic.

---

## 6. Verification & Acceptance Checklist

1. Run `python3 tools/check_android_boot_and_controller_709.py --root . --json` (report mode exits `0`).
2. Run `python3 -m unittest tests.test_wave46_android_boot_and_controller_709` (all tests pass).
3. On-device (`needs-owner-device`):
   - Confirm Pixel Fold (`36101FDHS000X9`, Tensor G2 / Mali-G710, 4 KB kernel) passes `#536` Vulkan 1.3 feature check, boots U1/U2/U3 past diagnostics via `#620`, and completes `#853` Stage 7.06 controller session + fold/unfold transition.
   - Confirm a Snapdragon/Adreno device passes Turnip `libadrenotools` fail-closed loading (`0x5143`).
   - Confirm a 16 KB kernel device fails closed at startup with the 4096-byte FEXCore diagnostic.
