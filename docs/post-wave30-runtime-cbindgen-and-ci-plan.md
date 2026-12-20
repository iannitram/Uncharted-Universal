# Post-Wave-30 Runtime, `cbindgen`, and CI Verification Plan

> **Wave:** 50 (Train 20, Wave 2)
> **Refs:** `#952`, `#880`, `#878`, `#913`, `#859`
> **Related PRs / Commits:** `#1143` (`536f89209f3dd290731624f6aad85d547f5d7d32`), `#1146`, `#1147` (`b9e9184eb715d248a88e1e919e702bc77c050ff4`), `#1163`–`#1167`

## 1. Completed CI Run Observations (`#1163`–`#1166`)

Across the four completed GitHub Actions runs on the stacked PR train:

| PR | Branch | Actions Run | Check Runs | Passed | Skipped | Failed |
| --- | --- | --- | --- | --- | --- | --- |
| `#1163` | `swarm/wave45-roadmap-build-train` | `50601626102` | `12` | `apple-nojit-synthetic` | `Linux GPU and C tests / release` | `10` |
| `#1164` | `swarm/wave46-roadmap-build-train` | `50603206705` | `12` | `apple-nojit-synthetic` | `Linux GPU and C tests / release` | `10` |
| `#1165` | `swarm/wave47-roadmap-build-train` | `50604602689` | `12` | `apple-nojit-synthetic` | `Linux GPU and C tests / release` | `10` |
| `#1166` | `swarm/wave48-roadmap-build-train` | `50606198295` | `12` | `apple-nojit-synthetic` | `Linux GPU and C tests / release` | `10` |

Train 19 (`#1167`, commit `688f03d533fb9476dc64418f0133bda9e99f86bc`) is stacked on `#1166` (`e1370cd84f5fac413fb6d2e1d81a81cb8e893ee8`).

Failure breakdown across Runs `50601626102`–`50606198295`:

1. **`rust (linux)`, `rust (macos)`, `rust (windows)` (5–15s):** Fail in `.github/workflows/check.yml`'s roadmap 2.11 Python runtime-file check over build-time `apple/check_games_json.py` and 4 `android/test_wave*.py` files.
2. **`native-windows` and `build.yml / windows` (34–45s):** Fail on `pacman -S` without `-Sy` against stale `windows-latest` MSYS2 sync databases.
3. **`android`, `ios` (17–43s) and `build.yml / build, macos, android`:** Expose post-Wave-30 cross-arch compilation and `cbindgen` header parity issues introduced by Wave 28 Helium (`#1143`, `536f89209f3dd290731624f6aad85d547f5d7d32`) and Wave 30 Neon (`#1147`, `b9e9184eb715d248a88e1e919e702bc77c050ff4`).

## 2. Finding A — `cbindgen` Header Drift (`crates/runtime/tests/header.rs`)

Wave 30 Neon `#1147` (`b9e9184eb715d248a88e1e919e702bc77c050ff4`) promoted the following Rust items to public visibility without adding `/// cbindgen:ignore`, updating `crates/runtime/cbindgen.toml` `exclude`, or regenerating `crates/runtime/include/uncharted_runtime.h`:

- `crates/runtime/src/rtc.rs`: `pub const UNIX_EPOCH_TICKS`
- `crates/runtime/src/time.rs`: `pub struct GuestTimespec`, `pub struct GuestTimeval`, `pub struct GuestTimezone`
- `crates/runtime/src/file.rs` and `crates/runtime/src/sync.rs`: `pub use crate::time::GuestTimespec;`

When `crates/runtime/tests/header.rs` compares the generated C header against the checked-in `crates/runtime/include/uncharted_runtime.h`, unignored public items drift out of sync.

### Remediation Options

1. **Restrict visibility** back to `pub(crate)` where external crate callers do not require public exports.
2. **Exclude from C ABI generation** via `/// cbindgen:ignore` doc comments on `UNIX_EPOCH_TICKS`, `GuestTimespec`, `GuestTimeval`, and `GuestTimezone`, or add them to `[export] exclude` in `crates/runtime/cbindgen.toml`.
3. **Regenerate the checked-in header** explicitly using `UNCHARTED_WRITE_HEADER=1` when those types are intentionally part of the public C header.

## 3. Finding B — Cross-Arch Module & Allocator Invariants (`crates/runtime`)

`crates/runtime/src/file.rs`, `sync.rs`, `savedata.rs`, and `trophy.rs` are compiled unconditionally across all target platforms (`linux`, `windows`, `macos`, `ios`, `android`). Post-Wave-30 (`#1143`, `#1146`, `#1147`), they rely on:

- `crate::time::GuestTimespec` using field names `seconds` and `nanoseconds` (replacing legacy `.sec` / `.nsec`).
- `crate::rtc::{civil_from_days, UNIX_EPOCH_DAYS, UNIX_EPOCH_TICKS}`.

### Required `cfg` & Allocator Guards

1. **`crates/runtime/src/lib.rs`:** `pub mod rtc;` and `pub mod time;` must remain un-gated across architectures. Only `mod guest` and `pub mod ffi` remain `#[cfg(target_arch = "x86_64")]`.
2. **`crates/runtime/src/file.rs`:** Do not construct `GuestTimespec { sec, ... }` or read `.mtime.sec` / `.ctime.sec`.
3. **`crates/runtime/src/loader/image.rs::allocate_rw`:** Currently binds `let low` only under `#[cfg(target_os = "linux")]` and `#[cfg(windows)]` before checking `if !low.is_null()`. Widening `loader::image` beyond `x86_64` Linux/Windows requires a fallback binding:

   ```rust
   #[cfg(not(any(target_os = "linux", windows)))]
   let low: *mut core::ffi::c_void = std::ptr::null_mut();
   ```

   Pair with a Unix fallback in `patch_util::host` before enabling non-Linux/non-Windows targets.

## 4. Finding C — Deterministic `build.sh --test` & No-Game-Data CI Gates (`#913`, `#859`)

CI and local developer verification rely on two deterministic guardrails:

1. **`build.sh --test` (`#913`):** Preserves a single-entrypoint test mode so CI unittest discovery and build checks run consistently across environments.
2. **No-game-data enforcement (`#859`):** At least one of `tools/check_no_game_data.sh` or `tools/check_apk_no_game_data.py` must be present to prevent game assets from entering commits or packaged artifacts.

## 5. Automated Verification

Run the Wave 50 Wave 2 auditor and unit tests:

```text
python3 tools/check_post_wave30_runtime_and_cbindgen.py --root . --json
python3 tools/check_post_wave30_runtime_and_cbindgen.py --root . --strict
python3 -m unittest tests/test_wave50_post_wave30_runtime_and_cbindgen.py
```

### Check IDs & Finding Codes

| Check ID | Finding Codes |
| --- | --- |
| `cbindgen_header_export_parity` | `missing_runtime_cbindgen_inputs`, `unignored_pub_unix_epoch_ticks_in_rtc`, `unignored_pub_guest_time_structs_in_time` |
| `cross_arch_runtime_cfg_and_allocator_safety` | `missing_runtime_cross_arch_inputs`, `gated_rtc_or_time_mod_in_lib_rs`, `stale_guest_timespec_sec_nsec_in_file_rs`, `unguarded_low_binding_in_loader_image_allocate_rw` |
| `ci_unittest_and_build_test_gates_913_859` | `missing_build_sh_test_gate`, `missing_no_game_data_gate_859` |
