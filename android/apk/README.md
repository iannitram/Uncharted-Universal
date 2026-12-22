# Android Per-Game Thin APKs (Stage 7.03, `#524`)

This directory holds the Android thin-APK shell, split into three separate per-game
apps (Uncharted 1, Uncharted 2, Uncharted 3) with **no bundled game assets (M9)**.
The APK UI is built with native Android Java views and JNI bridges rather than Slint:

- `AndroidManifest.xml.in`: single shared manifest template instantiated per game by
  `android/scripts/build_apks.sh` (`@PACKAGE_NAME@`, `@APP_LABEL@`, `@GAME_ID@`):
  - `u1`: `org.uncharted.universal.u1` (`Uncharted 1`, `game_id=u1`).
  - `u2`: `org.uncharted.universal.u2` (`Uncharted 2`, `game_id=u2`).
  - `u3`: `org.uncharted.universal.u3` (`Uncharted 3`, `game_id=u3`).
  Targets Android API 33–35 (`arm64-v8a`), requires Vulkan 1.1+, declares optional
  `android.hardware.gamepad`, handles foldable/orientation config changes (`configChanges`),
  enforces the `#1032` signature permission (`org.uncharted.universal.permission.READ_SHARED_TOKEN`)
  for cross-APK Save Relay token sharing, and sets `android:extractNativeLibs="true"`
  (`useLegacyPackaging=true`) as required by `android/driver_loader.cpp`.
- `java/org/uncharted/universal/`: Java launcher, download, and relay UI layer:
  `Home.java`, `Screen.java`, `GameActivity.java`, `GameInfo.java`, `GameDownload.java`,
  `GameDownloadJob.java`, `DropboxAuth.java`, `Relay.java`, and `SharedTokenProvider.java`.
- `java/org/saverelay/`: Java Save Relay bridge classes:
  `SaveRelay.java`, `SaveRelayHost.java`, and `SaveRelayResponse.java`.
- `native/`: C/C++ JNI and `NativeActivity` bridges:
  `android_bridge.cpp` (`NativeActivity`, JNI metadata, FEX/Vulkan driver probe, gamepad input,
  and Pixel Fold orientation handling), `save_relay_jni.c`, and `save_relay.h`.
- `res/`: Android resources compiled with `aapt2`:
  `values/styles.xml` (fullscreen cutout theme) and `xml/network_security_config.xml`.
- `src/lib.rs`: crate root exporting the Rust APK modules.
- `src/game.rs`: `AndroidGame` (`U1`, `U2`, `U3`), M9 no-bundled-assets enforcement, and the
  first-boot prompt state machine (`"Would you like to download the rest of the game files?"`)
  with gamepad navigation.
- `src/driver.rs`: Rust-side explicit fail-closed Turnip / system Vulkan driver selection,
  Snapdragon (Adreno) vs Google Tensor (Mali) classification, and identity validation mirroring
  `android/driver_loader.h` (`BbAndroidDriverMode`, `BbAndroidDriverConfig`). Never silently falls
  back to stock Adreno when a custom or bundled Turnip driver is selected.
- `src/gamepad.rs`: Android `KeyEvent` (`AKEYCODE_*`) and `MotionEvent` (`AMOTION_EVENT_AXIS_*`)
  adapter mapping controller D-pad, left stick (with Android's inverted Y axis), face buttons,
  and L1/R1 bumpers into shared launcher input codes (`0..=10`) and prompt styles (`Xbox`,
  `PlayStation`, `Nintendo`).
- `src/display.rs`: display geometry, foldable/Pixel Fold orientation and aspect-factor rules,
  and touch-overlay visibility state.
- `src/save_relay.rs`: Rust-side Save Relay integration helpers for Android thin APKs.
- `src/entry.rs`: Android entry (`android_main` under `#[cfg(target_os = "android")]`) and
  host-testable startup bootstrapper validating per-game package identity, M9 no-bundled-assets,
  and Turnip/Mali driver identity.

## Host checks & Android build

```bash
cargo test --manifest-path android/apk/Cargo.toml
cargo check --manifest-path android/apk/Cargo.toml --features game-u1
cargo check --manifest-path android/apk/Cargo.toml --features game-u2
cargo check --manifest-path android/apk/Cargo.toml --features game-u3
cargo check --manifest-path android/apk/Cargo.toml --target aarch64-linux-android
cargo build --manifest-path android/apk/Cargo.toml --lib --target aarch64-linux-android
```

To build the three per-game APKs with NDK/SDK tooling (`aapt2`, `javac`, `d8`, `apksigner`),
run `android/scripts/build_apks.sh`.
