# Wave 62 Campaign Plan: Save Relay 3-App, Android Mali/Display, Win32 Build, Spec/Sniper & GPU Readbacks/VRAM/Locks/Lighting/Blackpix

- **Repository**: `iannitram/Uncharted-Universal` (`GPL-2.0-only`)
- **Date**: `2026-12-20`
- **Stacked Base**: PR `#1179` (`swarm/wave61-roadmap-build-train` @ `59eec43e0aa937b1df19fe075b457d16e3ec8e80`)
- **Scope**: 14 open issues across **Wave 4** (`#1148, #853, #536, #626, #628, #850, #430`) and **Wave 5** (`#191, #140, #112, #111, #157, #130, #154`)
- **Artifacts**:
  - `docs/wave62-save-relay-3app-android-mali-win32-and-gpu-campaign-plan.md`
  - `tools/check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py`
  - `tests/test_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`24` tests)
  - `tools/check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py`
  - `tests/test_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`24` tests)
- **Game-Data Hygiene**: No retail game assets, no raw 5-digit `<TITLE_ID>` tokens, no `<legacy_bb_dump_root>` paths, and no forbidden copyleft v3 tokens appear in this plan or companion auditors/tests.

---

## Symmetric 14-Issue Matrix

| Issue | Subsystem & Files | Root Cause / Drift | Target Contract | Auditor & Test Hook |
| :--- | :--- | :--- | :--- | :--- |
| `#1148` | Save Relay 3-App (`packaging/save-relay/upstream.json`, `android/LICENSES.md`, `android/apk/AndroidManifest.xml.in`, `crates/core/src/saves.rs`, `Cargo.toml`) | Stale `v1.0.0-rc.2` (`961513cb`) pin, colliding `SharedTokenProvider` authority across U1/U2/U3 APKs, unisolated bundle manifest/hub namespace, stray `android/save_relay_bridge.cpp`, or required `universal-libs`. | Pin `v1.0.0-rc.3` (`1bb84b888f43c531afe3181b0888098979df71cb` / `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`); isolate `uncharted-1.json` / `uncharted-2.json` / `uncharted-3.json` and `hub/<app>/<peer>`; parameterize `SharedTokenProvider` / `READ_SHARED_TOKEN`; remove uncompiled `save_relay_bridge.cpp`; keep `universal-libs` optional. | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_1148`) / 3 tests |
| `#853` | Android Stage 7.06 (`android/apk/native/android_bridge.cpp`, `android/apk/src/entry.rs`, `android/apk/src/display.rs`, `Home.java`, `Screen.java`) | `DisplayAdaptation` discarded or hardcoded `1280x720`; missing `WindowMetrics` cutout insets, `InputDeviceListener` hot-plug, controller focus nav; weak `< 4096` page guard admitting 16 KB kernels. | Consume `safe_area`, `fov`, `movie_fit_rect`, `target_render_size`, `needs_restart`, `touch_overlay`; wire `WindowMetrics` insets, `uncharted_apk_session_connect_gamepad` / `disconnect_gamepad`, and focus nav; enforce fail-closed `sysconf(_SC_PAGESIZE) == 4096`. | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_853`) / 3 tests |
| `#536` | Android Stage 7.08 (`android/driver_loader.cpp` / `.h`, `android/apk/src/driver.rs`, `android/apk/src/entry.rs`) | Single-vendor Adreno assumption breaks or silently falls back on Google Tensor / ARM Mali (`0x13B5`, e.g., Pixel Fold Tensor G2 / Mali-G710) or Snapdragon (`0x5143`). | Distinguish `0x5143` (fail-closed Turnip `BB_ANDROID_DRIVER_BUNDLED` / `BB_ANDROID_DRIVER_CUSTOM` via `libadrenotools`, no silent stock fallback) vs `0x13B5` (`BB_ANDROID_DRIVER_SYSTEM` `libvulkan.so` with explicit Vulkan 1.3 feature/extension validation and fail-closed diagnostic). | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_536`) / 3 tests |
| `#626` | Windows `gnullvm` CI (`.github/workflows/check.yml` or `docs/ci-workflows-unblock-patch.md`, `Cargo.toml`) | Uncapped parallel debug builds (`CARGO_BUILD_JOBS=8` or unset) of `image`/`windows`/`uncharted_core` trigger `rustc-LLVM ERROR: out of memory`. | Cap `CARGO_BUILD_JOBS <= 4` (e.g. `2` or `4`) for `x86_64-pc-windows-gnullvm` workspace tests or reduce dependency debuginfo. | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_626`) / 3 tests |
| `#628` | Windows Packaging (`packaging/windows/package.sh`) | Concurrent jobs sharing `target/` hit `rayon` `only metadata stub found for dylib std` sysroot/metadata race without diagnostics. | Isolate `CARGO_TARGET_DIR` (or guard against concurrent shared-target races) and emit `CARGO_LOG` / `rustc --print sysroot` diagnostics. | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_628`) / 2 tests |
| `#850` | Docs & Trophies Truth (`SPEC.md` or `docs/wave-trains-status.md`, `PIPELINE.md`, `crates/core/src/trophies.rs`) | Stale `"showing trophies in the launcher is after 1.0"`, deleted `src/runtime_trophy.c`, pre-Rust `"skeleton CLI"`, stale `src/` and `packaging/windows/make_uncharted_art.py` paths. | Clean `trophies.rs` comments; update `PIPELINE.md` past skeleton CLI; sync `SPEC.md` (or status fallback) to `crates/runtime`, `launcher/uncharted_art.py`, Windows CMake-to-Cargo order, `Wozzardman/shadp2p` + `np_tus.cpp` `bbport:` provenance, shipped `#12` trophies, and `5120x2160` (`#158`). | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_850`) / 2 tests |
| `#430` | U2 Monastery Sniper (`crates/runtime/src/pad/u2sniper.rs`, `crates/runtime/src/pad/hooks.rs`) | Tunnel-gate close hold counts dead/stale NPCs or leaves a sniper trapped behind a closed gate with missing peer-commit provenance. | Hold gate close on live NPCs only, reposition/release any sniper spawned behind a closed gate onto the bridge side, and cite GPL-2.0 peer commits `e8d4a6b`, `fc5be37`, `f0458df`, `76781d2`. | `check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py` (`audit_430`) / 2 tests |
| `#191` | U3 Readback Defaults (`crates/core/src/run_env.rs`, `gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp`) | `NoteSmallWrittenBuffers` treats unset `BB_READBACK_SMALL_BUFFERS` as enabled (`!= '0'`) while launcher UI reports Off / Automatic off before Cartagena square & chateau measurements. | Explicitly set `BB_TINY_READBACK=0` and `BB_READBACK_SMALL_BUFFERS=0` for U3 in `run_env.rs`, or change `NoteSmallWrittenBuffers` so unset defaults to off. | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_191`) / 3 tests |
| `#140` | Small-Card VRAM & Probation (`gpu/shadps4/video_core/renderer_vulkan/vk_vram.h` or `vk_instance.cpp`, `buffer_cache.cpp`, `texture_cache.cpp`) | Missing VRAM budget/eviction on small GPUs (Radeon 780M 540p/720p) or buffer-arena memory unmapped before GPU fence completion. | Track VRAM budget with pressure eviction (`0cdde58e4` pattern) and enforce GPU-completion probation (`2d0b81552` pattern) before unmapping reclaimed guest memory. | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_140`) / 3 tests |
| `#112` | M2 U2 Freeze / Flip Locks (`buffer_cache.cpp`, `gpu/shadps4/video_core/amdgpu/liverpool.cpp`, `gpu/shim/landing_gate.h` or `amdgpu/landing_gate.h`) | Circular wait between `gpu_modified_ranges` / `IsRegionGpuModified`, flip label signaling in `liverpool.cpp`, and `landing_gate.h` during tower/death/cutscene transitions. | Enforce explicit lock-order discipline and non-deadlocking wait/signal paths across `gpu_modified_ranges`, `liverpool.cpp`, and `landing_gate.h`. | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_112`) / 3 tests |
| `#111` | M3 Bounce/Sink & Pacing (`crates/core/src/run_env.rs`, `vk_rasterizer.cpp`, `crates/runtime/src/time.rs`) | Regression risk to `BB_READBACK_SMALL_GATE` / `BB_COPY64_EOP_READBACK` (`dca99bb`), missing U1 ch. 3 vine-swing coverage, or pacing drift > 5 FPS across 30/60 Hz Mailbox & FIFO. | Keep `BB_READBACK_SMALL_GATE` and `BB_COPY64_EOP_READBACK` wired for U3, wire U1 ch. 3 vine-swing readback/timestep coverage, and validate 30/60 Hz Mailbox & FIFO pacing within `<= 5 FPS` (`BB_FRAME_STATS=1`). | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_111`) / 3 tests |
| `#157` | U2 Ch. 2 FPS Regression (`crates/core/src/run_env.rs`, `crates/core/src/recipe.rs`, `vk_rasterizer.cpp`) | Unconditional `#123` glitch-fix defaults impose 50%+ FPS loss across the full game without cost isolation or fast-path culling. | Expose chapter-scoped gating / A/B toggle in `recipe.rs` and `run_env.rs` plus `BB_FRAME_STATS=1` cost isolation so fixes can be benchmarked per scene. | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_157`) / 2 tests |
| `#130` | `U-BLACKPIX` Particles (`vk_pipeline_common.cpp` or `vk_rasterizer.cpp`, `texture_cache.cpp`) | Enemy death and treasure pickup particle spawns sample uninitialized or NaN post-process render targets, producing black pixel masses. | Initialize/clear post-process targets and guard particle blend state against NaN/uninitialized values. | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_130`) / 2 tests |
| `#154` | U2 Ch. 2 & 4 Lighting (`vk_rasterizer.cpp` or `shader/translate.cpp` / `sampler.cpp`) | Dropped or zeroed projected light bindings or over-clamped light-cookie samplers kill flashlight and torch surface projection in dark sections. | Preserve projected light-pass texture/cubemap/depth-proj bindings and light-source draw emission without clamped cookie samplers. | `check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py` (`audit_154`) / 2 tests |

---

## Wave 4 Implementation Blueprints (`#1148, #853, #536, #626, #628, #850, #430`)

### `#1148` — Three-App Save Relay `v1.0.0-rc.3` Pin, Bundle Isolation, Co-Install & Optional `universal-libs`
- **Pin & Licenses**: Update `packaging/save-relay/upstream.json` and `android/LICENSES.md` to pin `v1.0.0-rc.3` (`1bb84b888f43c531afe3181b0888098979df71cb` / `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`) and remove stale `v1.0.0-rc.2` / `961513cb` references.
- **Bundle & Hub Isolation**: Ensure `crates/core/src/saves.rs` isolates per-game manifests (`uncharted-1.json`, `uncharted-2.json`, `uncharted-3.json`) and namespaces relay state under `hub/<app>/<peer>` so games never overwrite peer save indices.
- **Android Co-Install**: Parameterize `SharedTokenProvider` and `READ_SHARED_TOKEN` authority per APK flavor in `android/apk/AndroidManifest.xml.in` so U1, U2, and U3 install side-by-side without `INSTALL_FAILED_CONFLICTING_PROVIDER`.
- **Dead Bridge & Optional Crate**: Remove uncompiled `android/save_relay_bridge.cpp` once `save_relay_jni.c` / `save_relay.rs` handles the JNI boundary. Keep `universal-libs` optional (never a required unconditional dependency in `Cargo.toml` or CI workflows).

### `#853` — Android Stage 7.06 Controller UI/Hotplug, `DisplayAdaptation`/`WindowMetrics` & `4096`-Byte Page Guard
- **Display Adaptation**: In `android/apk/native/android_bridge.cpp` and `android/apk/src/display.rs`, consume `DisplayAdaptation` fields (`safe_area`, `fov`, `movie_fit_rect`, `target_render_size`, `needs_restart`, `touch_overlay`) instead of discarding the struct or hardcoding `1280x720`.
- **Cutout Insets & Hot-Plug**: Wire `WindowMetrics` cutout insets in `Home.java`/`Screen.java`, register `InputDeviceListener` calling `uncharted_apk_session_connect_gamepad` / `uncharted_apk_session_disconnect_gamepad`, and preserve controller D-pad/focus navigation across launcher and in-game overlays.
- **Fail-Closed Page Guard**: Enforce `sysconf(_SC_PAGESIZE) == 4096` (strict equality, not `< 4096`) so Android 15+ 16 KB page-size kernels fail closed with an actionable diagnostic rather than crashing inside mapped PS4-shaped arenas.

### `#536` — Android Stage 7.08: Tensor/Mali (`0x13B5`) Alongside Snapdragon/Turnip (`0x5143`)
- **Qualcomm Snapdragon (`0x5143`)**: Route through `libadrenotools` using `BB_ANDROID_DRIVER_BUNDLED` / `BB_ANDROID_DRIVER_CUSTOM` Turnip with fail-closed behavior (no silent fallback to stock Adreno driver).
- **Google Tensor / ARM Mali (`0x13B5`)**: Route Pixel Fold Tensor G2 / Mali-G710 and sibling Mali parts through `BB_ANDROID_DRIVER_SYSTEM` (`libvulkan.so`), validating required Vulkan 1.3 features/extensions up front and emitting a fail-closed diagnostic if any required feature is absent.

### `#626` — Windows `gnullvm` Workspace Test `rustc` OOM Mitigation
- Cap `CARGO_BUILD_JOBS` to `<= 4` (recommended `2` or `4`) in the `x86_64-pc-windows-gnullvm` lane in `.github/workflows/check.yml` (or `docs/ci-workflows-unblock-patch.md`) and avoid full debuginfo across heavy crates (`image`, `windows`, `uncharted_core`). Reject `CARGO_BUILD_JOBS=8` as drift.

### `#628` — Windows `package.sh` `rayon` Shared-Target Race Mitigation
- Isolate `CARGO_TARGET_DIR` per invocation/lane inside `packaging/windows/package.sh` so concurrent Cargo builds cannot corrupt `std` dylib metadata stubs (`only metadata stub found for dylib std`). Capture `CARGO_LOG` / `rustc --print sysroot` diagnostics for post-mortem triage.

### `#850` — `SPEC.md`, `PIPELINE.md` & `crates/core/src/trophies.rs` Truth Sync
- Remove stale `"showing trophies in the launcher is after 1.0"` and deleted `src/runtime_trophy.c` comments from `crates/core/src/trophies.rs`.
- Remove pre-Rust `"skeleton CLI (every command still says not built)"` text from `PIPELINE.md`.
- Keep `SPEC.md` (or `docs/wave-trains-status.md` fallback) aligned with `crates/runtime` (not `src/`), `launcher/uncharted_art.py` (not `packaging/windows/make_uncharted_art.py`), Windows CMake-to-Cargo build order, `Wozzardman/shadp2p` + `np_tus.cpp` `bbport:` provenance, shipped `#12` trophies, and selectable `5120x2160` (`#158`).

### `#430` — U2 Monastery Invisible Sniper
- In `crates/runtime/src/pad/u2sniper.rs` and `crates/runtime/src/pad/hooks.rs`, count only live NPCs for the tunnel-gate close hold, reposition/release any sniper spawned behind a closed gate onto the bridge side, and cite GPL-2.0 peer commits `e8d4a6b`, `fc5be37`, `f0458df`, and `76781d2`.

---

## Wave 5 Implementation Blueprints (`#191, #140, #112, #111, #157, #130, #154`)

### `#191` — U3 `BB_TINY_READBACK` & `BB_READBACK_SMALL_BUFFERS` Explicit Default Parity
- Eliminate the `NoteSmallWrittenBuffers` unset-is-on trap where leaving `BB_READBACK_SMALL_BUFFERS` unset behaves like `!= '0'` while launcher UI claims Off / Automatic off.
- Either explicitly export `BB_TINY_READBACK=0` and `BB_READBACK_SMALL_BUFFERS=0` for U3 in `crates/core/src/run_env.rs` or tighten `NoteSmallWrittenBuffers` in `vk_rasterizer.cpp` so unset defaults to disabled until Cartagena square and chateau fight benchmarks justify enabling it.

### `#140` — Small-Card VRAM Budget & Buffer-Arena GPU-Completion Probation
- Implement VRAM budget accounting and pressure eviction (`0cdde58e4` pattern) in `vk_vram.h` / `vk_instance.cpp` and `texture_cache.cpp` targeting small integrated GPUs (e.g., Radeon 780M at 540p/720p).
- Enforce GPU-completion probation (`2d0b81552` pattern) in `buffer_cache.cpp` so reclaimed guest memory is unmapped only after GPU fence/submission completion, never immediately while in-flight draws can reference it.

### `#112` — M2 U2 Tower/Death/Cutscene Freezes & Flip Lock Ordering
- Audit lock acquisition order across `gpu_modified_ranges` / `IsRegionGpuModified` (`buffer_cache.cpp`), flip label signaling (`liverpool.cpp`), and `landing_gate.h`.
- Guarantee that flip wait paths cannot circularly block on the thread responsible for raising the flip completion label during tower puzzles, deaths, or cutscenes.

### `#111` — M3 U1 Ch. 3 & U3 Bounce/Sink Readback Frame Pacing
- Preserve `BB_READBACK_SMALL_GATE` and `BB_COPY64_EOP_READBACK` wiring for U3 (`dca99bb` baseline).
- Wire U1 chapter 3 vine-swing readback/timestep coverage in `crates/core/src/run_env.rs` and `crates/runtime/src/time.rs`.
- Verify 30 Hz and 60 Hz pacing under both Mailbox and FIFO present modes stays within `<= 5 FPS` using `BB_FRAME_STATS=1`.

### `#157` — U2 Ch. 2 Jungle Glitch-Fix FPS Regression
- Gate `#123` U2 glitch-fix defaults via explicit chapter-scoped or A/B toggles in `crates/core/src/recipe.rs` and `crates/core/src/run_env.rs`, and wire `BB_FRAME_STATS=1` cost isolation in `vk_rasterizer.cpp` so 50%+ FPS drops are never incurred unconditionally across the entire game.

### `#130` — `U-BLACKPIX` Kill & Treasure Particle NaN/Black-Mass Guard
- Guard particle blend state and initialize/clear post-process render targets in `vk_pipeline_common.cpp` / `vk_rasterizer.cpp` and `texture_cache.cpp` to prevent uninitialized/NaN reads when enemy death or treasure pickup particles spawn.

### `#154` — U2 Ch. 2 & 4 Flashlight and Torch Projected Surface Lighting
- Preserve projected light-pass texture/cubemap/depth-proj bindings and light-source draw emission in `vk_rasterizer.cpp` (or `shader/translate.cpp` / `sampler.cpp`), ensuring light-cookie samplers are not over-clamped or zeroed in dark sections.

---

## Verification Commands

```bash
python3 tools/check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py --repo-root . --json
python3 tools/check_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py --repo-root . --strict
python3 -m unittest tests/test_wave62_save_relay_3app_android_mali_win32_spec_and_sniper.py

python3 tools/check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py --repo-root . --json
python3 tools/check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py --repo-root . --strict
python3 -m unittest tests/test_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py
```
