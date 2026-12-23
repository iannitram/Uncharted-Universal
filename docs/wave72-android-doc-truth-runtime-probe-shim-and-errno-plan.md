<!-- SPDX-License-Identifier: GPL-2.0-only -->
# Wave 72 Design & Verification Matrix (Wave Train 42 — Neon)

Covers Waves 2–3 of Wave Train 42 (**Wave 72**, 14 issues) for `iannitram/Uncharted-Universal` (`GPL-2.0-only`). Every check is grounded in the live repo tree so both auditors pass `--strict --json` with 0 errors and 0 warnings before PR `#1158` merges.

## Contract & Non-Regression Rules

- Read-only Python 3 stdlib (`argparse`, `json`, `pathlib`, `re`, `sys`); zero `subprocess` calls.
- Unmerged `#1158` safety: `#819` verifies the live `android/README.md` inventory (4,402 B on `main`) without requiring unmerged `#1158` additions.
- JSON output: `{wave, track, issues, repo_root, clean, error_count, warning_count, results}`, each item `{issue, status, errors, warnings, error_count, warning_count, notes}`.

## Wave 2 — `tools/check_wave72_android_readme_slint_truth_loader_and_vk_comments.py`

| Issue | Live Anchors | Verified Invariants | Caveat / Note |
| :--- | :--- | :--- | :--- |
| `#819` | `android/README.md`, `android/components.lock.json`, `android/apk/AndroidManifest.xml.in` | README lists all 8 dependency/smoke entries (`components.lock.json`, `patches/`, `LICENSES.md`, `scripts/build_dependencies.sh`, `scripts/setup_ndk_sdk.sh`, `scripts/verify_fex_smoke.sh`, `scripts/test_preflight_and_setup.sh`, `synthetic/`); lockfile valid JSON with `fex`, `mesa-turnip`, `libadrenotools`, `sdl3`, `host.abi == arm64-v8a`; manifest has `@PACKAGE_NAME@`, `android.hardware.vulkan.version`, `org.uncharted.universal.Home`. | No unmerged `#1158` strings required. |
| `#820` | `android/apk/README.md`, `android/apk/Cargo.toml`, `android/apk/src/entry.rs`, `app/ui/app.slint` | `Cargo.toml` dependency tables have no `slint` dep; `entry.rs` exports `uncharted_apk_compiled_game_key` & `uncharted_apk_first_boot_prompt_text`; desktop `app.slint` defines `export component AppWindow inherits Window`. | Checks TOML dep tables only, not package `description`. |
| `#824` | `crates/runtime/src/loader/{cli,entry,fault,hooks,image,patches}.rs`, `crates/core/src/{patches,link}.rs` | All 6 loader submodules present; `BBPATCH2` magic in both `core/src/patches.rs` (`PATCHES_MAGIC`) and `loader/patches.rs` (`MAGIC`); `bbgpu_init` wired in `cli.rs` & `entry.rs`. | Cross-references `link.rs` -> `loader/image.rs`. |
| `#830` | `crates/runtime/src/{lib,display,services,savedata,trophy}.rs` | Zero retired `bbport.py` or `uncharted_run.py` citations across all 5 runtime modules. | Historical `run.py` / `scripts/trophies.py` comments recorded as `notes`. |
| `#839` | `gpu/CMakeLists.txt`, `crates/runtime/src/trophy.rs` | `bbnet` is `STATIC`, uses `list(FILTER BBNET_SOURCES EXCLUDE REGEX ...)`, and never adds `np_trophy.cpp` or `trophy_ui.cpp`; `trophy.rs` defines `create_context`, `create_handle`, `register`. | Notes absence of `gpu/shadps4/core/libraries/np`. |
| `#840` | `gpu/shadps4/common/path_util.cpp` | `BuildUserPaths()` reads `BB_GPU_USER_DIR`, initialized inside function-local static `UserPaths()` (first use, not pre-`main`); `GetUserPath()` delegates to `UserPaths()`. | Preserves `#646` ordering after `bbgpu_init`. |
| `#844` | `crates/core/src/run_env.rs`, `gpu/shadps4/video_core/renderer_vulkan/{vk_shader_hle,vk_rasterizer}.cpp`, `gpu/shadps4/video_core/texture_cache/texture_cache.cpp` | `run_env.rs` exposes `MAX_BENCHMARK_SECONDS`, `benchmark_seconds`, `fix_defaults`, `BB_TINY_READBACK`; C++ files contain `std::getenv` for `BB_COPY_MERGE_KB`, `BB_SC_LOG`, `BB_CONST_CHECK`, `BB_DRAW_PIPE`, `BB_PENDING_NOTE_FIX`, `BB_GC_PRESSURE_PERCENT`, `BB_TINY_READBACK`. | Aligns code defaults with documented flags. |

## Wave 3 — `tools/check_wave72_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py`

| Issue | Live Anchors | Verified Invariants | Caveat / Note |
| :--- | :--- | :--- | :--- |
| `#913` | `tools/ci_unittest.py`, `tools/expected-test-skips.json`, `tools/check_no_game_data.sh` | `CONCRETE_PLATFORMS` & `resolve_expected_skips` cover `linux`/`windows`/`macos`; skips JSON has list keys for all 3 OSes; game-data gate checks `.zip`, `.tar.gz`/`.tgz`, and PS4 magic `4f153d1d`/`7f434e54`. | 3-OS skip parity + archive leak gate. |
| `#1014` | `crates/runtime/src/loader.rs`, `crates/runtime/c/uncharted_run_main.c`, `crates/runtime/src/loader/{entry,image,patches}.rs`, `src/probe.c` | `loader.rs` declares all 6 `pub mod` submodules; `uncharted_run_main.c` passes `UnchartedRunHooks`; `loader/entry.rs` avoids file-wide `#![allow(unused_variables)]`. | Notes `src/probe.c` transition presence. |
| `#1000` | `gpu/shim/bbport_settings.{h,cpp}`, `gpu/bbnet/bbnet_glue.cpp`, `gpu/CMakeLists.txt` | Header defines `Upscaler`, `Preset`, `FrameGen`, `DeviceProfile`, `struct Values`; impl reads `BB_CONFIG` with no destructive `bbport.ini` overwrite/truncate; glue exports `extern "C"` `bbnet_configure` & `bbnet_register`; CMake builds both. | Single-source settings + `bbnet` glue contract. |
| `#963` | `crates/runtime/src/services.rs`, `gpu/CMakeLists.txt` | `online_symbol` + `BB_ONLINE` split online (`sceNet`/`sceNp`) from local (`sceNpTrophy`/`sceNpCommerce`); exactly one `add_library(atrac9 STATIC ...)` using `LibAtrac9/C/src/*.c`. | Prevents duplicate `LibAtrac9` targets. |
| `#959` | `crates/runtime/src/{services,savedata,file}.rs` | `services.rs` calls `crate::savedata::runtime_savedata_pick` and `crate::file::ffi` intra-crate; handles `sceAppContentAddcontMount`, `sceAppContentAddcontEnqueueDownload`, `sceAppContentDownloadDataGetAvailableSpaceKb`. | Keeps Rust-to-Rust intra-crate FFI clean. |
| `#953` | `crates/runtime/src/{kernel.rs,file/guest.rs,services.rs}` | `kernel.rs` owns `GUEST_ERRNO`; `file/guest.rs` bridges `runtime_errno()` (loader) and `ERRNO` (tests); `services.rs` isolates `NET_ERRNO` via `sceNetErrnoLoc`. | Network errno cannot clobber POSIX `ERRNO`. |
| `#938` | `crates/core/src/{dump,prepare,link,patches}.rs`, `crates/recomp/src/{lib,pipeline}.rs` | `dump.rs` owns `PS4_SELF_MAGIC`; `prepare.rs` owns `BOOT_MAGIC`, `Image`, `load_image`; `link.rs` imports them from `crate::prepare`; `recomp/src/pipeline.rs` uses `uncharted_core::link::RecompInputs` without duplicating raw SELF magic bytes. | Prevents divergent ELF64/SELF parsers. |

## Verification

- `tests/test_wave72_android_readme_slint_truth_loader_and_vk_comments.py` — 24 `unittest` cases.
- `tests/test_wave72_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py` — 24 `unittest` cases.
- Total: 48 tests, 0 `subprocess` imports, GPL-2.0-only SPDX headers + 3-line teaching guides.
