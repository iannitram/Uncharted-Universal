<!-- SPDX-License-Identifier: GPL-2.0-only -->
<!-- Teaching guide — What it does: Wave 81 plan covering Orbis/FreeBSD errno unification (#953), crate docstring cleanup (#823, #828, #830), and Waves 6-10 triage. -->
<!-- How it fits: Complements crates/runtime/src/errno.rs and tools/check_wave81_imported_orbis_errno_and_crate_docstrings.py. -->
<!-- What to read next: crates/runtime/src/errno.rs and crates/runtime/src/lib.rs. -->

# Wave 81: Imported Orbis/FreeBSD `errno` Unification, Docstring Cleanup & Waves 6–10 Plan

## Summary

Wave 81 delivers Wave Train 51 (Waves 7–8) for `crates/runtime`, `crates/core`, and `crates/cli`:

1. **Unified Guest `errno` Slot & SCE Wrappers (`#953`)**
   - Added internal module `crates/runtime/src/errno.rs` marked `/// cbindgen:ignore` in `crates/runtime/src/lib.rs` so the generated C header is unchanged.
   - Consolidated 28 FreeBSD errno constants (`EPERM`..`ECANCELED`), `ORBIS_KERNEL_ERROR_BASE = 0x8002_0000`, `orbis(u32) -> i32`, `orbis_i64(i32) -> i64`, `errno_slot()`, `set_guest_errno(i32)`, and `get_guest_errno()`.
   - Non-loader builds share a single `GUEST_ERRNO` thread-local cell; loader builds delegate to `runtime_errno()` implemented in `crates/runtime/src/thread.rs`.
   - Updated `crates/runtime/src/file/guest.rs` and `crates/runtime/src/sync.rs` to delegate directly to `crate::errno`, eliminating the duplicate `ERRNO` thread-local in `file/guest.rs`.

2. **Crate Docstring Cleanup (`#823`, `#828`, `#830`)**
   - `crates/runtime/src/lib.rs`: Updated stale stage-3 status lines so `savedata` (3.06), `fiber`/`thread` (3.13), and `loader` (3.16, `uncharted-run`) are documented as implemented.
   - `crates/runtime/src/file/guest.rs` & `crates/runtime/src/time.rs`: Replaced stale C shim references (`runtime_thread.c`, `src/compat_win.c`, `"guest errno path is not implemented yet"`) with `crates/runtime/src/thread.rs`, `crates/runtime/src/os.rs`, and `crate::errno::errno_slot()`.
   - `crates/core/src/launch.rs` & `crates/cli/src/main.rs`: Aligned docstring references with `Relay`/`Runner`, `crates/core::launch`, and `crates/runtime::services`, and added the `playtest` usage line.

3. **Standing Invariant Checks (`#824`, `#827`, `#959`)**
   - `#824`: `crates/core/src/patches.rs` and `crates/core/src/link.rs` continue to reference `crates/runtime`.
   - `#827`: `crates/runtime/src/os.rs` owns host OS shims; `sync.rs` and `time.rs` avoid direct `std::os::unix`/`windows` imports.
   - `#959`: `crates/runtime/src/services.rs` retains `playgo_chunk_count` and `savedata` wiring.

## Waves 6–10 Roadmap

| Wave | Scope | Status / Target |
| --- | --- | --- |
| Wave 6 | Prior runtime shim & services audit baseline | Complete; invariants guarded by `#959` |
| Wave 7 | Shared `crates/runtime/src/errno.rs` + `file/guest.rs` & `sync.rs` delegation | Implemented in Wave 81 (`#953`) |
| Wave 8 | Crate root, `time.rs`, `launch.rs`, and `cli/main.rs` docstring cleanup | Implemented in Wave 81 (`#823`, `#828`, `#830`) |
| Wave 9 | Triage `kernel.rs` POSIX/Orbis errno paths onto `crate::errno` without ABI drift | Planned next wave |
| Wave 10 | Full `bbrecomp` / guest-call regression sweep & cross-target `errno` parity checks | Planned follow-up |

## Verification

- `rustfmt --check --edition 2021` on all 7 Rust files.
- `rustc --test --edition 2021 -D warnings crates/runtime/src/errno.rs` verifies `orbis`, `orbis_i64`, single-slot round-trip, and thread locality.
- `tools/check_wave81_imported_orbis_errno_and_crate_docstrings.py` and `tests/test_wave81_imported_orbis_errno_and_crate_docstrings.py` enforce all Wave 81 invariants (`24/24` tests, `0` skips).
