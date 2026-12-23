# Wave 76 Plan: Android Doc Truth, Runtime Probe, Shim, and Errno

`Wave 76` (Wave Train 46, Waves 2–3, `14` issues) locks down documentation truth, loader/runtime boundaries, CMake wiring, settings safety, FFI linkage, and guest errno plumbing in `iannitram/Uncharted-Universal` (`GPL-2.0-only`).

## Wave 2 (`tools/check_wave76_android_readme_slint_truth_loader_and_vk_comments.py`)
Tests: `tests/test_wave76_android_readme_slint_truth_loader_and_vk_comments.py` (`24` tests).
- `819`: `android/README.md` tokens (`components.lock.json`, `patches/`, `LICENSES.md`, 4 scripts, `synthetic/`); `android/components.lock.json` valid JSON + `arm64-v8a`, `fex`, `mesa-turnip`, `libadrenotools`, `sdl3`; `android/apk/AndroidManifest.xml.in` tokens.
- `820`: `android/apk/README.md` tokens; `android/apk/Cargo.toml` forbids `slint` key in `*dependencies*` sections; `android/apk/src/entry.rs` symbols; `app/ui/app.slint` exports `AppWindow`.
- `824`: `crates/runtime/src/loader/{cli,entry,fault,hooks,image,patches}.rs` non-empty; `BBPATCH2` in loader and core `patches.rs`; `bbgpu_init` wiring; `crates/core/src/link.rs` non-empty.
- `830`: `crates/runtime/src/{lib,display,services,savedata,trophy}.rs` non-empty and free of `bbport.py`/`uncharted_run.py`.
- `839`: `gpu/CMakeLists.txt` has `add_library(bbnet STATIC` and `EXCLUDE REGEX`; `crates/runtime/src/trophy.rs` has `create_context`, `create_handle`, `register`.
- `840`: `gpu/shadps4/common/path_util.cpp` has `BuildUserPaths`, `BB_GPU_USER_DIR`, `UserPaths()`, `GetUserPath`.
- `844`: `run_env.rs`, `vk_shader_hle.cpp`, `vk_rasterizer.cpp`, `texture_cache.cpp` tunable tokens.

## Wave 3 (`tools/check_wave76_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py`)
Tests: `tests/test_wave76_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py` (`24` tests).
- `913`: `tools/ci_unittest.py` tokens; `tools/expected-test-skips.json` maps `linux`, `windows`, `macos` to lists; `tools/check_no_game_data.sh` tokens.
- `1014`: `loader.rs` `pub mod` exports; `uncharted_run_main.c` `UnchartedRunHooks`; `loader/entry.rs` forbids `#![allow(unused_variables)]`; `src/probe.c` non-empty.
- `1000`: `bbport_settings.h` types; `bbport_settings.cpp` uses `BB_CONFIG`, forbids `std::ios::trunc`; `bbnet_glue.cpp` symbols; `gpu/CMakeLists.txt` compiles both.
- `963`: `services.rs` has `online_symbol`, `BB_ONLINE`; `gpu/CMakeLists.txt` has single `add_library(atrac9 STATIC` and `LibAtrac9/C/src/*.c`.
- `959`: `services.rs`, `savedata.rs`, `file.rs` non-empty; `services.rs` wires `runtime_savedata_pick`, `crate::file::ffi`, and 3 `sceAppContent*` symbols.
- `953`: `kernel.rs` `GUEST_ERRNO`; `file/guest.rs` `runtime_errno()` & `ERRNO`; `services.rs` `NET_ERRNO` & `sceNetErrnoLoc`.
- `938`: `dump.rs` `PS4_SELF_MAGIC`; `prepare.rs` `BOOT_MAGIC`, `Image`, `load_image`; `link.rs` `crate::prepare`; `pipeline.rs` `uncharted_core::link::RecompInputs` and forbids legacy hashes.
