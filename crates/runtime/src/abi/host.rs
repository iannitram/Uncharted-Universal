//! Teaching guide — What it does: What [`super::libc`] calls on the C side: C stdio (the loader's stdout is unbuffered C stdio, so messages go through)...
//! How it fits: Called by crates/runtime/src/abi.rs, crates/runtime/src/abi/libc.rs; coordinates with content::ffi::runtime_content_report, content::ffi::runtime_content_resolve.
//! What to read next: crates/runtime/src/lib.rs and crates/runtime/include/uncharted_runtime.h.
//!
//! What [`super::libc`] calls on the C side: C stdio (the loader's stdout is unbuffered C stdio,
//! so messages go through it in order, with the C runtime's line endings), the C memory
//! primitives the guest asked for, `exit`, and, in the loader build (`cfg(uncharted_loader)`),
//! the C modules' resolvers and reports and `runtime_quit`. The modules already in Rust
//! ([`crate::sync`], [`crate::content`], [`crate::time`], [`crate::rtc`], [`crate::audio`], [`crate::ajm`] and
//! [`crate::file`]) keep their place in the chain and the reports. Without the loader the chain
//! holds only those, and quitting flushes stdio and ends the process at once, as
//! `tests/test_runtime.c`'s `runtime_quit` did.

use std::ffi::{c_char, c_int, c_void, CStr, CString};

type File = c_void;

extern "C" {
    fn puts(text: *const c_char) -> c_int;
    fn fputs(text: *const c_char, stream: *mut File) -> c_int;
    pub(crate) fn exit(code: c_int) -> !;
    pub(super) fn calloc(count: usize, size: usize) -> *mut c_void;
    pub(super) fn memset(dst: *mut c_void, value: c_int, size: usize) -> *mut c_void;
    pub(super) fn memcpy(dst: *mut c_void, src: *const c_void, size: usize) -> *mut c_void;
    pub(super) fn memmove(dst: *mut c_void, src: *const c_void, size: usize) -> *mut c_void;
    pub(super) fn memcmp(a: *const c_void, b: *const c_void, size: usize) -> c_int;
    pub(super) fn strlen(text: *const c_char) -> usize;
}

#[cfg(windows)]
fn stderr() -> *mut File {
    extern "C" {
        fn __acrt_iob_func(index: u32) -> *mut File;
    }
    // SAFETY: the UCRT's accessor for its standard streams; index 2 is stderr.
    unsafe { __acrt_iob_func(2) }
}

#[cfg(all(unix, any(target_vendor = "apple", target_os = "freebsd")))]
fn stderr() -> *mut File {
    extern "C" {
        static __stderrp: *mut File;
    }
    // SAFETY: the C library initializes its stderr stream before any Rust code runs.
    unsafe { __stderrp }
}

#[cfg(all(unix, not(any(target_vendor = "apple", target_os = "freebsd"))))]
fn stderr() -> *mut File {
    extern "C" {
        static stderr: *mut File;
    }
    // SAFETY: the C library initializes its stderr stream before any Rust code runs.
    unsafe { stderr }
}

fn c_string(text: &str) -> CString {
    CString::new(text).unwrap_or_else(|_| CString::from(c"(message with a NUL byte)"))
}

/// `puts`: one line on the C stdout (the newline is added).
pub(crate) fn out_line(text: &str) {
    let line = c_string(text);
    // SAFETY: `line` is a NUL-terminated string.
    unsafe { puts(line.as_ptr()) };
}

/// `fputs(text, stderr)`; `text` carries its own newline.
pub(crate) fn err(text: &str) {
    let text = c_string(text);
    // SAFETY: `text` is a NUL-terminated string and `stderr()` the C library's stream.
    unsafe { fputs(text.as_ptr(), stderr()) };
}

#[cfg(uncharted_loader)]
mod loader {
    use std::ffi::{c_char, c_int};

    // Rust on Linux, Android (3.12) and Windows (3.17) (`crate::memory::abi`).
    #[cfg(any(target_os = "linux", target_os = "android", windows))]
    pub use crate::memory::abi::{runtime_memory_report, runtime_memory_resolve};

    // Rust on Linux and Windows x86-64 (`crate::thread`, `crate::fiber`).
    #[cfg(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    ))]
    pub use crate::fiber::{runtime_fiber_report, runtime_fiber_resolve};
    #[cfg(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    ))]
    pub use crate::thread::{runtime_thread_report, runtime_thread_resolve};

    extern "C" {
        #[cfg(not(all(
            any(target_os = "linux", target_os = "windows"),
            target_arch = "x86_64"
        )))]
        pub fn runtime_thread_resolve(name: *const c_char) -> usize;
        #[cfg(not(any(target_os = "linux", target_os = "android", windows)))]
        pub fn runtime_memory_resolve(name: *const c_char) -> usize;
        #[cfg(not(all(
            any(target_os = "linux", target_os = "windows"),
            target_arch = "x86_64"
        )))]
        pub fn runtime_fiber_resolve(name: *const c_char) -> usize;
        pub fn bbgpu_resolve(scoped_nid: *const c_char) -> usize;

        #[cfg(not(all(
            any(target_os = "linux", target_os = "windows"),
            target_arch = "x86_64"
        )))]
        pub fn runtime_thread_report();
        #[cfg(not(any(target_os = "linux", target_os = "android", windows)))]
        pub fn runtime_memory_report();
        #[cfg(not(all(
            any(target_os = "linux", target_os = "windows"),
            target_arch = "x86_64"
        )))]
        pub fn runtime_fiber_report();

        pub fn runtime_quit(code: c_int) -> !;
    }
}

use crate::sync::ffi as sync;

/// The modules' resolvers in `runtime.c`'s order (the C modules and those already in Rust:
/// `sync`, piece 3.03, `content`, piece 3.04, `time` and `rtc`, piece 3.02, `audio`, piece 3.07,
/// and `file`, piece 3.09), then the GPU library: the first that knows `name` answers.
#[cfg(uncharted_loader)]
pub(super) fn resolve_chain(name: &CStr) -> Option<usize> {
    use crate::content::ffi::runtime_content_resolve;
    use crate::file::ffi::runtime_file_resolve;
    use crate::kernel::ffi::runtime_kernel_resolve;
    use crate::rtc::ffi::runtime_rtc_resolve;
    use crate::services::ffi::runtime_services_resolve;
    use crate::time::ffi::runtime_time_resolve;
    use loader::*;
    let resolvers: [unsafe extern "C" fn(*const c_char) -> usize; 18] = [
        sync::runtime_mutex_resolve,
        runtime_thread_resolve,
        runtime_content_resolve,
        runtime_time_resolve,
        sync::runtime_sema_resolve,
        sync::runtime_rwlock_resolve,
        runtime_memory_resolve,
        runtime_kernel_resolve,
        // Rust since 3.05 (`crate::trophy`).
        crate::trophy::runtime_trophy_resolve,
        runtime_services_resolve,
        // Rust since 3.08 (`crate::ajm`).
        crate::ajm::runtime_ajm_resolve,
        crate::audio::runtime_audio_resolve,
        crate::pad::runtime_pad_resolve,
        runtime_rtc_resolve,
        crate::savedata::runtime_savedata_resolve,
        runtime_file_resolve,
        runtime_fiber_resolve,
        bbgpu_resolve,
    ];
    resolvers
        .iter()
        // SAFETY: each resolver takes a NUL-terminated name and only reads it.
        .map(|resolve| unsafe { resolve(name.as_ptr()) })
        .find(|&address| address != 0)
}

/// Without the loader only the Rust modules answer, in the same order.
#[cfg(not(uncharted_loader))]
pub(super) fn resolve_chain(name: &CStr) -> Option<usize> {
    let ask = |resolve: unsafe extern "C" fn(*const c_char) -> usize| {
        // SAFETY: the sync resolvers take a NUL-terminated name and only read it.
        Some(unsafe { resolve(name.as_ptr()) }).filter(|&address| address != 0)
    };
    #[cfg(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    ))]
    let thread_hit = || crate::thread::resolve(name);
    #[cfg(not(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    )))]
    let thread_hit = || None;
    #[cfg(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    ))]
    let fiber_hit = || crate::fiber::resolve(name);
    #[cfg(not(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    )))]
    let fiber_hit = || None;
    #[cfg(any(target_os = "linux", target_os = "android", windows))]
    let memory_hit = || ask(crate::memory::abi::runtime_memory_resolve);
    #[cfg(not(any(target_os = "linux", target_os = "android", windows)))]
    let memory_hit = || None;
    ask(sync::runtime_mutex_resolve)
        .or_else(thread_hit)
        .or_else(|| crate::content::resolve(name))
        .or_else(|| crate::time::resolve(name))
        .or_else(|| ask(sync::runtime_sema_resolve))
        .or_else(|| ask(sync::runtime_rwlock_resolve))
        .or_else(memory_hit)
        .or_else(|| crate::kernel::resolve(name))
        .or_else(|| ask(crate::trophy::runtime_trophy_resolve))
        .or_else(|| crate::services::resolve(name))
        .or_else(|| crate::ajm::resolve(name))
        .or_else(|| crate::audio::resolve(name))
        .or_else(|| ask(crate::pad::runtime_pad_resolve))
        .or_else(|| crate::rtc::resolve(name))
        .or_else(|| ask(crate::savedata::runtime_savedata_resolve))
        .or_else(|| crate::file::resolve(name))
        .or_else(fiber_hit)
}

/// The modules' report lines, in `runtime.c`'s order.
#[cfg(uncharted_loader)]
pub(super) fn report_modules() {
    use crate::content::ffi::runtime_content_report;
    use crate::file::ffi::runtime_file_report;
    use loader::*;
    let reports: [unsafe extern "C" fn(); 12] = [
        runtime_thread_report,
        sync::runtime_mutex_report,
        sync::runtime_rwlock_report,
        sync::runtime_sema_report,
        runtime_content_report,
        runtime_memory_report,
        crate::ajm::runtime_ajm_report,
        crate::audio::runtime_audio_report,
        crate::pad::runtime_pad_report,
        crate::savedata::runtime_savedata_report,
        runtime_file_report,
        runtime_fiber_report,
    ];
    for report in reports {
        // SAFETY: the reports take nothing and print their module's counters.
        unsafe { report() };
    }
}

/// Without the loader only the modules already in Rust report, in the same order.
#[cfg(not(uncharted_loader))]
pub(super) fn report_modules() {
    #[cfg(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    ))]
    crate::thread::runtime_thread_report();
    sync::runtime_mutex_report();
    sync::runtime_rwlock_report();
    sync::runtime_sema_report();
    crate::content::ffi::runtime_content_report();
    #[cfg(any(target_os = "linux", target_os = "android", windows))]
    crate::memory::abi::runtime_memory_report();
    crate::ajm::runtime_ajm_report();
    crate::audio::runtime_audio_report();
    crate::pad::runtime_pad_report();
    crate::savedata::runtime_savedata_report();
    crate::file::report();
    #[cfg(all(
        any(target_os = "linux", target_os = "windows"),
        target_arch = "x86_64"
    ))]
    crate::fiber::runtime_fiber_report();
}

/// Ends the process: the loader's `runtime_quit` (log flushed, shader cache saved, no
/// destructors), or without the loader stdio flushed and `_exit`.
#[cfg(uncharted_loader)]
pub(crate) fn quit(code: c_int) -> ! {
    // SAFETY: `runtime_quit` takes any exit code and does not return.
    unsafe { loader::runtime_quit(code) }
}

#[cfg(not(uncharted_loader))]
pub(crate) fn quit(code: c_int) -> ! {
    extern "C" {
        fn _exit(code: c_int) -> !;
    }
    flush();
    // SAFETY: ending the process takes no Rust state.
    unsafe { _exit(code) }
}

/// Flushes Rust stdout/stderr and every C output stream (`fflush(NULL)`).
pub(crate) fn flush() {
    use std::io::Write;
    extern "C" {
        fn fflush(stream: *mut File) -> c_int;
    }
    let _ = std::io::stdout().flush();
    let _ = std::io::stderr().flush();
    // SAFETY: a null stream flushes every C stream; no Rust state is involved.
    unsafe { fflush(std::ptr::null_mut()) };
}

#[cfg(all(
    test,
    not(uncharted_loader),
    any(target_os = "linux", target_os = "windows"),
    target_arch = "x86_64"
))]
mod tests {
    use super::*;

    #[test]
    fn resolve_chain_includes_thread_and_fiber_without_loader() {
        assert!(resolve_chain(c"aI+OeCz8xrQ#p#J").is_some());
        assert!(resolve_chain(c"hVYD7Ou2pCQ#libSceFiber").is_some());
    }
}
