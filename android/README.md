# Android Dependencies & Synthetic Verification

This directory holds the pinned Android dependency lock, patch series,
dependency build orchestration, thin per-game APK packaging, native bridges, and
synthetic smoke harnesses for Uncharted Universal (issues `#207`, `#208`,
`#209`, `#210`, `#247`, `#250`, `#819`, `#851`, `#854`, `#855`, `#917`,
`#1148`).

## Contents

- `components.lock.json` — Pinned revisions for `fex` (FEXCore),
  `mesa-turnip` (Mesa freedreno Vulkan KGSL), `libadrenotools`, `sdl3`, and
  `save-relay` (`v1.0.0-rc.3`, source-build fallback
  `--no-default-features --features ffi` via `upstream_commit`
  `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50` or `SAVE_RELAY_SOURCE_DIR`),
  along with target host/NDK/SDK requirements (`linux-x86_64`, NDK `r30`,
  SDK platform `35`, build-tools `35.0.1`, Android API `33`, ABI `arm64-v8a`).
- `apk/` — Thin per-game Android APK templates and sources for Uncharted 1, 2,
  and 3 (`u1`, `u2`, `u3`: `AndroidManifest.xml.in`, `Cargo.toml`, `README.md`,
  `java/`, `native/`, `res/`, `src/`), paired with
  `packaging/save-relay/uncharted-{1..3}.json`. There is no unified legacy
  `android/apk/AndroidManifest.xml`; each per-game APK renders
  `apk/AndroidManifest.xml.in`.
- `patches/` — Ordered patch series for FEX (`patches/fex/`, 3 patches) and
  Mesa Turnip KGSL (`patches/mesa/`, 23 patches). See `patches/README.md`.
- `LICENSES.md` — Upstream license notices and donor-reference boundaries.
- `scripts/build_dependencies.sh` — Preflight, lock/patch verification, and
  full NDK r30 dependency + synthetic smoke build orchestration.
- `scripts/setup_ndk_sdk.sh` — Idempotent Linux `x86_64` bootstrap helper for
  Android NDK `r30`, `platforms;android-35`, and `build-tools;35.0.1`.
- `scripts/build_apks.sh` — Builds the three thin per-game APKs (U1, U2, U3)
  from `android/apk/` and `packaging/save-relay/uncharted-{1..3}.json`, using
  the `save-relay` source-build fallback (`--no-default-features --features ffi`
  at `upstream_commit` `a6ce1ee9`) when no prebuilt `libsave_relay.a` asset is
  published.
- `scripts/stage_dropbox_game.sh` — Stages a game directory from Dropbox into
  the Android layout expected by the per-game APKs, gated on `--prepared-dir`
  (`install.json`, `boot-linked.bin`, `content.bin`, `patches.bin`) with an
  explicit `--allow-raw-dump` override (`#854` Finding 2).
- `scripts/export_apks.sh` — Local-only atomic `.partial` → final exporter for
  `uncharted-u[123]-*.apk` to
  `${UU_ANDROID_EXPORT:-$HOME/Dropbox/_transfers/Uncharted-Universal/android}`
  (mirrors `apple/export_ipas.sh`; refuses to run in CI).
- `scripts/run_host_cpp_tests.sh` — Host C++17 runner compiling and executing
  `tests/test_android_vulkan_loader.cpp`, `android/test_save_relay_bridge.cpp`,
  and optional `android/test_save_relay_real.cpp` (`#855`).
- `scripts/check_apk_release_naming.sh` — Validates canonical release APK
  filenames (`^uncharted-(u1|u2|u3)-[0-9A-Za-z._-]+\.apk$`) and optional
  64-hex-char `.sha256` sidecars (`#854`).
- `scripts/verify_fex_smoke.sh` — Builds and runs the C++20 synthetic FEX
  guest smoke harness on host, cross-builds for Android `arm64-v8a` when `NDK`
  is configured, and executes on-device when `adb` has a connected target.
- `scripts/test_preflight_and_setup.sh` — Offline unit/integration tests for
  `build_dependencies.sh` (`--check-lock`, `--preflight`) and
  `setup_ndk_sdk.sh` (`--dry-run`, idempotency).
- `driver_loader.{h,cpp}` — Adreno/Turnip Vulkan driver loader seam (`#210`,
  `BSD-2-Clause` from `bylaws/libadrenotools`).
- `fex_bridge.{h,cpp}` — Android FEX guest bridge (`#209`).
- `apk/native/save_relay_jni.c` — Active JNI bridge connecting the per-game
  Android APKs to `libsave_relay`.
- `save_relay_bridge.{h,cpp}` — Legacy C++ save-relay bridge (**currently
  uncompiled / pending retirement per `#917`**).
- `synthetic/` — Authored synthetic smoke targets (`smoke.c`, `fex_smoke.*`,
  `fexcore_smoke_entry.cpp`).
- `test_save_relay_bridge.cpp`, `test_save_relay_real.cpp`,
  `test_wave17_driver_loader.cpp`, `test_wave17_mesa_patch.py`,
  `test_wave18_java_download_sync.py`, `test_wave19_keystore_provider_push.py`,
  `test_wave19_turnip_game_dir.py` — Android bridge, driver loader, patch,
  Java download/sync, keystore/provider/push, and Turnip game-dir tests.

## 1. Lockfile & Patch Verification (`--check-lock`)

Validate `components.lock.json` schema/pins, `LICENSES.md` coverage, and all
patch files under `android/patches/` (non-empty, valid UTF-8, LF line endings,
strictly ordered numbering, and parsed by `git apply --numstat`) without
requiring NDK/SDK or `WORK`:

```bash
bash android/scripts/build_dependencies.sh --check-lock
```

## 2. Environment Preflight (`--preflight`)

Run lock/patch validation plus host build-tool checks (`git`, `cmake`, `ninja`,
`python3` with `venv`/`ensurepip`, `curl`, `pkg-config`, `bison`, `flex`,
`file`, `readelf`) and verify Android NDK `r30` + SDK `platforms;android-35` +
`build-tools;35.0.1`:

```bash
bash android/scripts/build_dependencies.sh --preflight
```

If host C/C++ build tools such as `bison` and `flex` live inside the
`craft-build` container, run preflight inside it:

```bash
distrobox enter craft-build -- bash -c "cd '$PWD' && bash android/scripts/build_dependencies.sh --preflight"
```

Exit codes: `0` when ready to build, `2` when host tools or NDK/SDK components
are missing, `3` when `components.lock.json` or `android/patches/` fail
validation.

## 3. Bootstrap Android NDK r30 & SDK 35 (`setup_ndk_sdk.sh`)

Preview the exact download/install plan without touching disk or network:

```bash
bash android/scripts/setup_ndk_sdk.sh --dry-run
```

Install idempotently into `~/Android` (requires `curl`, `unzip`, and `java`
JDK/JRE 17+ for `sdkmanager`):

```bash
bash android/scripts/setup_ndk_sdk.sh --target "$HOME/Android" --accept-licenses
export NDK="$HOME/Android/android-ndk-r30"
export SDK="$HOME/Android/sdk"
bash android/scripts/build_dependencies.sh --preflight
```

## 4. Full Dependency & Smoke Build

Once preflight passes, build all pinned dependencies and link the synthetic
Android binaries into an external `WORK` directory (nothing is built inside the
repository):

```bash
WORK=/tmp/uncharted-android-work \
NDK="$HOME/Android/android-ndk-r30" \
SDK="$HOME/Android/sdk" \
bash android/scripts/build_dependencies.sh
```

If an Android device is attached over `adb`, `build_dependencies.sh` also pushes
and runs the synthetic smoke binaries under `/data/local/tmp/uncharted-android-smoke`.

## 5. Synthetic FEX Smoke, Host C++ Tests & Script Self-Tests

Run the synthetic FEX smoke verification (host C++20 unconditionally; Android
`arm64-v8a` cross-build + `adb` execution when `NDK` / device are present):

```bash
bash android/scripts/verify_fex_smoke.sh
```

Inside `craft-build`:

```bash
distrobox enter craft-build -- bash -c "cd '$PWD' && bash android/scripts/verify_fex_smoke.sh"
```

Run the host C++17 unit tests (Vulkan driver loader and `save-relay` native bridge):

```bash
bash android/scripts/run_host_cpp_tests.sh
```

Run the offline script self-tests (lock/patch negative cases, preflight
diagnostics, `--dry-run`, and idempotency):

```bash
bash android/scripts/test_preflight_and_setup.sh
```

## 6. Per-Game APKs (`u1`, `u2`, `u3`), `save-relay` Pin & Native Bridges

The Android launcher ships as three thin per-game APKs (Uncharted 1, 2, and 3:
`u1`, `u2`, `u3`) templated from `android/apk/AndroidManifest.xml.in` (there is
no unified `android/apk/AndroidManifest.xml`) and configured by
`packaging/save-relay/uncharted-{1..3}.json`.

- **Build APKs (`build_apks.sh`):** invokes the per-game APK build; because no
  prebuilt Android static archive is published on `save-relay` `v1.0.0-rc.3`
  (`#682`, `#1148`), `android/components.lock.json` pins `build_from_source: true`
  with:

  ```bash
  cargo build --release --lib --no-default-features --features ffi --target aarch64-linux-android
  ```

  against `upstream_commit` `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50` (or
  `SAVE_RELAY_SOURCE_DIR` when building offline).
- **Stage game files (`stage_dropbox_game.sh`):** stages prepared per-game
  files (`--prepared-dir <dir>` containing `install.json`, `boot-linked.bin`,
  `content.bin`, `patches.bin`, with `--allow-raw-dump` override) from Dropbox
  into the Android app layout.
- **Scan & verify APKs:** run `python3 tools/check_apk_no_game_data.py <apk>`
  to reject forbidden game data, unexpected ELF/SELF headers, and zip-slip
  entries, and run `bash android/scripts/check_apk_release_naming.sh --require-sha256 <dir>`
  to validate canonical release filenames and checksum sidecars.
- **Export APKs locally (`export_apks.sh`):** atomically exports finished
  `uncharted-u[123]-*.apk` files to the local Dropbox transfer folder (never CI).
- **Native bridge status:** `android/apk/native/save_relay_jni.c` is the active
  JNI bridge; `android/save_relay_bridge.{h,cpp}` is currently uncompiled and
  pending retirement per `#917`. `android/driver_loader.{h,cpp}` and
  `android/fex_bridge.{h,cpp}` remain the Vulkan Turnip loader (`#210`) and FEX
  bridge (`#209`) seams.
