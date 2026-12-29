// SPDX-License-Identifier: GPL-2.0-only
//! Teaching guide — What it does: Verifies `extern "C-unwind"` ABI coercions and panic unwinding
//! across the runtime's unwinding-capable FFI boundaries (`runtime_start`, `runtime_report`,
//! `runtime_resolve`, and `runtime_finalize`; imported from `iannitram/universal-libs` `810923dd`).
//! How it fits: Complements `crates/runtime/tests/header.rs` and guards Rust 1.81+ unwind safety
//! where plain `extern "C"` would abort on panic.
//! What to read next: crates/runtime/src/abi.rs and crates/runtime/src/abi/libc.rs.

use std::ffi::{c_char, c_int, c_void};
use std::panic::{catch_unwind, AssertUnwindSafe};

#[test]
fn c_unwind_function_pointer_coercions_compile() {
    let _start: extern "C-unwind" fn(u64) = {
        extern "C-unwind" fn stub(_flags: u64) {}
        stub
    };
    let _report: extern "C-unwind" fn() = {
        extern "C-unwind" fn stub() {}
        stub
    };
    let _resolve: unsafe extern "C-unwind" fn(*const c_char, c_int) -> usize = {
        unsafe extern "C-unwind" fn stub(_name: *const c_char, _is_data: c_int) -> usize {
            0
        }
        stub
    };
    let _finalize: extern "C-unwind" fn(*mut c_void) = {
        extern "C-unwind" fn stub(_dso: *mut c_void) {}
        stub
    };
    let _ = (_start, _report, _resolve, _finalize);
}

#[test]
// `extern "C-unwind" fn()` does not implement `FnOnce()`, so the zero-arg closure wrapper is required.
#[allow(clippy::redundant_closure)]
fn panic_unwinds_across_c_unwind_boundaries() {
    extern "C-unwind" fn runtime_start_probe(flags: u64) {
        if flags == 0xbad {
            panic!("start unwind probe");
        }
    }
    extern "C-unwind" fn runtime_report_probe() {
        panic!("report unwind probe");
    }
    unsafe extern "C-unwind" fn runtime_resolve_probe(
        _name: *const c_char,
        is_data: c_int,
    ) -> usize {
        if is_data < 0 {
            panic!("resolve unwind probe");
        }
        0
    }
    extern "C-unwind" fn runtime_finalize_probe(dso: *mut c_void) {
        if dso.is_null() {
            panic!("finalize unwind probe");
        }
    }

    assert!(catch_unwind(AssertUnwindSafe(|| runtime_start_probe(0xbad))).is_err());
    assert!(catch_unwind(AssertUnwindSafe(|| runtime_report_probe())).is_err());
    // SAFETY: pointer is null and ignored before unwinding.
    assert!(catch_unwind(AssertUnwindSafe(|| unsafe {
        runtime_resolve_probe(std::ptr::null(), -1)
    }))
    .is_err());
    assert!(catch_unwind(AssertUnwindSafe(|| runtime_finalize_probe(
        std::ptr::null_mut()
    )))
    .is_err());
}

#[cfg(target_arch = "x86_64")]
#[test]
// `extern "sysv64-unwind" fn()` does not implement `FnOnce()`, so the zero-arg closure wrapper is required.
#[allow(clippy::redundant_closure)]
fn sysv64_unwind_guest_callback_coercion_and_unwind() {
    type GuestCb = extern "sysv64-unwind" fn();
    type GuestCbArg = extern "sysv64-unwind" fn(*mut c_void);

    extern "sysv64-unwind" fn cb() {
        panic!("guest cb unwind");
    }
    extern "sysv64-unwind" fn cb_arg(arg: *mut c_void) {
        if arg.is_null() {
            panic!("guest cb arg unwind");
        }
    }

    let f: GuestCb = cb;
    let g: GuestCbArg = cb_arg;
    assert!(catch_unwind(AssertUnwindSafe(|| f())).is_err());
    assert!(catch_unwind(AssertUnwindSafe(|| g(std::ptr::null_mut()))).is_err());
}
