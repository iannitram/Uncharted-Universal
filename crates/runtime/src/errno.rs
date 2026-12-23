// SPDX-License-Identifier: GPL-2.0-only
//! Teaching guide — What it does: Shared FreeBSD/Orbis guest errno constants, 0x8002_0000 SCE wrappers, and unified guest ERRNO thread-local slot (#953).
//! How it fits: Used by crates/runtime/src/{kernel,file/guest,sync}.rs so guest POSIX and Orbis calls share one errno slot.
//! What to read next: crates/runtime/src/kernel.rs and crates/runtime/src/file/guest.rs.

#![allow(dead_code)]

pub(crate) const EPERM: u32 = 1;
pub(crate) const ENOENT: u32 = 2;
pub(crate) const ESRCH: u32 = 3;
pub(crate) const EINTR: u32 = 4;
pub(crate) const EIO: u32 = 5;
pub(crate) const EBADF: u32 = 9;
pub(crate) const EDEADLK: u32 = 11;
pub(crate) const ENOMEM: u32 = 12;
pub(crate) const EACCES: u32 = 13;
pub(crate) const EFAULT: u32 = 14;
pub(crate) const EBUSY: u32 = 16;
pub(crate) const EEXIST: u32 = 17;
pub(crate) const EXDEV: u32 = 18;
pub(crate) const ENODEV: u32 = 19;
pub(crate) const ENOTDIR: u32 = 20;
pub(crate) const EISDIR: u32 = 21;
pub(crate) const EINVAL: u32 = 22;
pub(crate) const ENFILE: u32 = 23;
pub(crate) const EMFILE: u32 = 24;
pub(crate) const ENOSPC: u32 = 28;
pub(crate) const ESPIPE: u32 = 29;
pub(crate) const EROFS: u32 = 30;
pub(crate) const EAGAIN: u32 = 35;
pub(crate) const ETIMEDOUT: u32 = 60;
pub(crate) const ENAMETOOLONG: u32 = 63;
pub(crate) const ENOTEMPTY: u32 = 66;
pub(crate) const ENOSYS: u32 = 78;
pub(crate) const ECANCELED: u32 = 85;

pub(crate) const ORBIS_KERNEL_ERROR_BASE: u32 = 0x8002_0000;

/// Encode a FreeBSD errno as a 32-bit Orbis kernel error code (`0x8002_0000 | errno`).
pub(crate) const fn orbis(errno: u32) -> i32 {
    (ORBIS_KERNEL_ERROR_BASE | errno) as i32
}

/// Encode a signed FreeBSD errno as a sign-extended 64-bit Orbis kernel error code.
pub(crate) const fn orbis_i64(errno: i32) -> i64 {
    ((ORBIS_KERNEL_ERROR_BASE | (errno as u32)) as i32) as i64
}

#[cfg(not(uncharted_loader))]
thread_local! {
    static GUEST_ERRNO: std::cell::Cell<i32> = const { std::cell::Cell::new(0) };
}

/// Return the calling guest thread's unified errno slot.
#[cfg(uncharted_loader)]
pub(crate) fn errno_slot() -> *mut i32 {
    extern "C" {
        fn runtime_errno() -> *mut i32;
    }
    // SAFETY: `runtime_errno` is implemented by `crates/runtime/src/thread.rs` and returns the
    // calling guest thread's errno slot, valid for the lifetime of the thread.
    unsafe { runtime_errno() }
}

/// Return the calling thread's unified guest errno slot (non-loader builds and unit tests).
#[cfg(not(uncharted_loader))]
pub(crate) fn errno_slot() -> *mut i32 {
    GUEST_ERRNO.with(std::cell::Cell::as_ptr)
}

/// Store `value` into the calling guest thread's unified errno slot.
pub(crate) fn set_guest_errno(value: i32) {
    // SAFETY: `errno_slot()` returns a valid, thread-local `*mut i32` for the calling thread.
    unsafe { *errno_slot() = value };
}

/// Read the calling guest thread's unified errno slot.
#[cfg(any(test, not(uncharted_loader)))]
pub(crate) fn get_guest_errno() -> i32 {
    // SAFETY: `errno_slot()` returns a valid, thread-local `*mut i32` for the calling thread.
    unsafe { *errno_slot() }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn orbis_wrappers_match_freebsd_base() {
        assert_eq!(orbis(EPERM) as u32, 0x8002_0001);
        assert_eq!(orbis(EINVAL) as u32, 0x8002_0016);
        assert_eq!(orbis(ETIMEDOUT) as u32, 0x8002_003c);
        assert_eq!(orbis(ECANCELED) as u32, 0x8002_0055);
        assert_eq!(orbis_i64(ENOENT as i32), 0xffff_ffff_8002_0002u64 as i64);
        assert_eq!(orbis_i64(EROFS as i32) as i32 as u32, 0x8002_001e);
        assert_eq!(orbis_i64(ENOSYS as i32), i64::from(orbis(ENOSYS)));
    }

    #[test]
    fn guest_errno_round_trips_in_single_slot() {
        let initial = get_guest_errno();
        set_guest_errno(EACCES as i32);
        assert_eq!(get_guest_errno(), EACCES as i32);
        set_guest_errno(EAGAIN as i32);
        assert_eq!(get_guest_errno(), EAGAIN as i32);
        set_guest_errno(initial);
        assert_eq!(get_guest_errno(), initial);
    }

    #[test]
    fn guest_errno_is_thread_local() {
        set_guest_errno(EBADF as i32);
        let worker_val = std::thread::spawn(|| {
            let before = get_guest_errno();
            set_guest_errno(ENOMEM as i32);
            (before, get_guest_errno())
        })
        .join()
        .unwrap();
        assert_eq!(worker_val, (0, ENOMEM as i32));
        assert_eq!(get_guest_errno(), EBADF as i32);
    }

    #[cfg(target_arch = "x86_64")]
    #[test]
    fn kernel_and_errno_share_single_slot_pointer() {
        assert_eq!(errno_slot(), crate::kernel::errno_slot());
    }
}
