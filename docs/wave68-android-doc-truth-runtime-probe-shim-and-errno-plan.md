# Wave 68 — Android Doc Truth, Runtime Probe, Shim Settings, and Errno Plan (Neon)

**Wave Train:** 38 (`Wave 68`, branch `swarm/wave68-roadmap-build-train`, stacked on `swarm/wave67-roadmap-build-train` @ `b51e798b55af47517f6c292de19804b4ab42c444`, PR `#1186`)

**Issues Covered (`14` total):**
Refs #819, #820, #824, #830, #839, #840, #844, #913, #1014, #1000, #963, #959, #953, #938

---

## Wave 2 — Android Doc Truth, Loader Attribution, and Vulkan Comments (`7` issues)

Auditor: `tools/check_wave68_android_readme_slint_truth_loader_and_vk_comments.py`
Test suite: `tests/test_wave68_android_readme_slint_truth_loader_and_vk_comments.py` (`24` unit tests)

| Issue | Target Files | Invariants Audited | Failure Modes Caught |
|-------|-------------|--------------------|----------------------|
| `#819` | `android/README.md`, `android/components.lock.json`, `android/apk/AndroidManifest.xml.in` | Inventory parity for `save-relay`, `components.lock.json`, `AndroidManifest.xml.in` (`@PACKAGE_NAME@`, `android:minSdkVersion`), `u1`/`u2`/`u3` variants, `build_apks.sh`, `driver_loader`, `fex_bridge`, `save_relay_jni`. | Missing script/bridge references, broken manifest placeholder, dropped `save-relay` lock entry. |
| `#820` | `android/apk/README.md`, `android/apk/Cargo.toml`, `android/apk/src/entry.rs`, `android/apk/java/org/uncharted/universal/{Relay,GameActivity}.java`, `app/ui/app.slint` | Native Java/JNI UI truth on Android vs desktop Slint launcher (`app/ui/app.slint`). Rejects stale `slint::android::init` claims and Slint deps in `android/apk/Cargo.toml`. | Stale Slint-on-Android claims, missing shipped Java/JNI surface references, dropped `SaveRelay` hook. |
| `#824` | `crates/runtime/src/loader/{cli,entry,fault,hooks,image,patches}.rs` | Teaching-guide headers on loader modules, `BBPATCH2` attribution in `patches.rs`, `bbgpu_init` invariant in `entry.rs`. | Missing loader module, stripped teaching-guide headers, missing `BBPATCH2` or `bbgpu_init` contract. |
| `#830` | `crates/runtime/src/{lib,display,services,savedata,trophy}.rs` | Teaching-guide headers and zero stale references to retired C/Python files (`run.py`, `scripts/trophies.py`, `scripts/mods.py`, `runtime_thread.c`, `compat_win.c`) or stale "not yet in Rust" claims. | Regression to deleted C/Python source citations or misleading migration diagnostics. |
| `#839` | `gpu/CMakeLists.txt`, `crates/runtime/src/trophy.rs` | `bbnet` target exists and does not compile `np_trophy.cpp` or `trophy_ui.cpp`; Rust owns trophy handling in `crates/runtime/src/trophy.rs`; rejects stale "trophies stay in C runtime" claims. (Follow-up note: explicit `crates/runtime/src/trophy.rs` comment in `gpu/CMakeLists.txt`.) | Accidental re-inclusion of trophy C++ sources in `bbnet` or stale C-runtime ownership comment. |
| `#840` | `gpu/shadps4/common/path_util.cpp` | `#646` first-use `BuildUserPaths()` initialization via `bbgpu_init` / `BB_GPU_USER_DIR`, with no stale `run.py` references. | Reintroducing pre-main path initialization or dropping `#646` lazy-init contract. |
| `#844` | `crates/core/src/run_env.rs` | Accurate defaults/comments for `BB_JITTER_PS`, `BB_COPY64_EOP_READBACK`, and `BB_TINY_READBACK`, with no stale `run.py` references. | Missing or undocumented Vulkan readback/jitter env defaults, stale script citation. |

---

## Wave 3 — CI Gates, Probe Boundary, Shim Settings, `bbnet`, FFI, and Errno (`7` issues)

Auditor: `tools/check_wave68_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py`
Test suite: `tests/test_wave68_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py` (`24` unit tests)

| Issue | Target Files | Invariants Audited | Failure Modes Caught |
|-------|-------------|--------------------|----------------------|
| `#913` | `tools/ci_unittest.py`, `tools/expected-test-skips.json`, `tools/check_no_game_data.sh` | 3-OS test runner (`--platform`, `linux`/`windows`/`macos`), valid JSON skip manifest with all three OS keys, archive gate covering `.zip` and `.tar.gz`/`.tgz`. | Broken multi-OS CI flag, malformed skip manifest, incomplete release archive check. |
| `#1014` | `crates/runtime/src/loader.rs`, `crates/runtime/c/uncharted_run_main.c`, `crates/runtime/src/loader/{entry,image,patches}.rs`, `crates/runtime/src/lib.rs`, `src/probe.c` | Rust loader module & C entry boundary intact; rejects crate/file-wide `#![allow(unused_variables)]` in `entry.rs` / `lib.rs`. Notes transitional presence of `src/probe.c`. | Missing Rust loader core, missing C entry shim, suppressed unused-variable lints. |
| `#1000` | `gpu/shim/bbport_settings.{h,cpp}`, `gpu/bbnet/bbnet_glue.cpp`, `gpu/CMakeLists.txt` | Settings header/impl present with no destructive `bbport.ini` overwrite/truncate pattern; `bbnet/bbnet_glue.cpp` wired in `gpu/CMakeLists.txt`. Follow-up notes track `5120` width parity, `DetectDeviceProfile`, and `StereoAnaglyph`. | Missing shim settings files, destructive INI truncation, unlinked `bbnet_glue.cpp`. |
| `#963` | `crates/runtime/src/services.rs`, `gpu/CMakeLists.txt` | `pub fn online_symbol(` and `BB_ONLINE` boundary with offline `sceNet`/`sceHttp` handling; rejects duplicate `bb-probe` executable target; enforces exactly one `LibAtrac9` target. Follow-up note tracks `option(BB_ONLINE ... OFF)` in `gpu/CMakeLists.txt`. | Missing offline boundary helper, duplicate `bb-probe` or `LibAtrac9` CMake definitions. |
| `#959` | `crates/runtime/src/**/*.rs`, `services.rs`, `savedata.rs`, `file.rs` | Forbids intra-crate `extern "C"` roundtrip declarations for `runtime_savedata_pick`, `runtime_trophy_bind`, `runtime_ndgi_set`, `uncharted_benchmark_pad`, `playgo_chunk_count`; verifies `sceAppContentAddcontMount` and `sceAppContentDownloadDataGetAvailableSpaceKb` in `services.rs`. | Redundant intra-crate C ABI roundtrips or dropped `AppContent` symbols. |
| `#953` | `crates/runtime/src/kernel.rs`, `crates/runtime/src/file/guest.rs`, `crates/runtime/src/services.rs` | Exactly one `thread_local!` `ERRNO` slot across `kernel.rs` and `file/guest.rs`; isolated `static NET_ERRNO:` and `sceNetErrnoLoc` in `services.rs`. | Split `ERRNO` TLS slots causing lost error codes, or missing isolated `NET_ERRNO`. |
| `#938` | `crates/core/src/{dump,prepare,link,patches}.rs`, `crates/recomp/src/{lib,pipeline}.rs` | ELF64 and PS4 SELF reader coverage across `dump.rs`, `prepare.rs`, and `pipeline.rs`; rejects duplicated `parse_self`/`parse_elf64`/`eboot_segments`/`self_is_plain` definitions across core modules. | Missing ELF/SELF reader references or duplicated parser implementations across `crates/core`. |

---

## Verification Commands

```bash
python3 tools/check_wave68_android_readme_slint_truth_loader_and_vk_comments.py --root . --json
python3 tools/check_wave68_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py --root . --json
python3 -m unittest tests/test_wave68_android_readme_slint_truth_loader_and_vk_comments.py tests/test_wave68_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py -v
```
