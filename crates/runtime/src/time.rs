//! Teaching guide — What it does: The host clock for the guest (piece 3.02; the deleted `src/runtime_time.c`): the guest's `gettimeofday`...
//! How it fits: Called by crates/runtime/src/abi/host.rs, crates/runtime/src/abi/libc.rs; coordinates with standard library / OS primitives.
//! What to read next: crates/runtime/src/abi.rs and crates/runtime/src/lib.rs.
//!
//! The host clock for the guest (piece 3.02; the deleted `src/runtime_time.c`): the guest's
//! `gettimeofday` (`n88vx3C5nW8#I#J`) and the host time zone that [`crate::rtc`] uses for
//! local time.
//!
//! The guest's `timeval` and `timezone` have an explicit layout (two `int64_t`, two `int32_t`);
//! host structures never reach the guest. On Windows the zone is the C runtime's offset of
//! local time from UTC (as `crates/runtime/src/os.rs` computes UTC offsets on Windows) and `dsttime`
//! is 0; elsewhere it is what the host `gettimeofday` reports.

use std::ffi::c_int;
use std::io;

/// The host's time of day: what `gettimeofday` fills in.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TimeOfDay {
    /// Seconds since 1970-01-01 00:00 UTC.
    pub seconds: i64,
    /// Microseconds within the second, 0..=999999.
    pub microseconds: i64,
    /// Minutes west of Greenwich.
    pub minutes_west: i32,
    /// The host's daylight-saving correction type (0 on Windows).
    pub dst_time: i32,
}

/// The time of day and zone from the host clock.
#[cfg(unix)]
pub fn time_of_day() -> io::Result<TimeOfDay> {
    // `suseconds_t` is 32-bit on Apple hosts and 64-bit elsewhere; `time_t` is 64-bit on every
    // host this crate builds for (all LP64).
    #[cfg(target_vendor = "apple")]
    type Microseconds = i32;
    #[cfg(not(target_vendor = "apple"))]
    type Microseconds = i64;
    #[repr(C)]
    struct Timeval {
        seconds: i64,
        microseconds: Microseconds,
    }
    #[repr(C)]
    struct Timezone {
        minutes_west: c_int,
        dst_time: c_int,
    }
    extern "C" {
        fn gettimeofday(value: *mut Timeval, zone: *mut Timezone) -> c_int;
    }
    let mut value = Timeval {
        seconds: 0,
        microseconds: 0,
    };
    let mut zone = Timezone {
        minutes_west: 0,
        dst_time: 0,
    };
    // SAFETY: both pointers are to live structures of the host's layout.
    if unsafe { gettimeofday(&mut value, &mut zone) } != 0 {
        return Err(io::Error::last_os_error());
    }
    #[allow(clippy::useless_conversion)] // `i32` on Apple hosts
    let microseconds = i64::from(value.microseconds);
    Ok(TimeOfDay {
        seconds: value.seconds,
        microseconds,
        minutes_west: zone.minutes_west,
        dst_time: zone.dst_time,
    })
}

/// The time of day from the system clock and the zone from the C runtime's local time.
#[cfg(windows)]
pub fn time_of_day() -> io::Result<TimeOfDay> {
    use std::time::{SystemTime, UNIX_EPOCH};
    let since = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(io::Error::other)?;
    let seconds = i64::try_from(since.as_secs()).map_err(io::Error::other)?;
    Ok(TimeOfDay {
        seconds,
        microseconds: i64::from(since.subsec_micros()),
        minutes_west: (-utc_offset(seconds) / 60) as i32,
        dst_time: 0,
    })
}

/// The offset of local time from UTC at `seconds` since the Unix epoch, in seconds east of
/// UTC (daylight saving included): `localtime_r`'s `tm_gmtoff`, 0 when the host cannot convert.
#[cfg(unix)]
pub fn utc_offset(seconds: i64) -> i64 {
    use std::ffi::c_char;
    // `time_t` and `long` are 64-bit on every host this crate builds for (all LP64).
    #[repr(C)]
    struct Tm {
        _fields: [c_int; 9],
        gmtoff: i64,
        _zone: *const c_char,
    }
    extern "C" {
        fn localtime_r(time: *const i64, out: *mut Tm) -> *mut Tm;
    }
    let mut local = Tm {
        _fields: [0; 9],
        gmtoff: 0,
        _zone: std::ptr::null(),
    };
    // SAFETY: `seconds` and `local` are live; `localtime_r` writes only `local`.
    if unsafe { localtime_r(&seconds, &mut local) }.is_null() {
        return 0;
    }
    local.gmtoff
}

const EPOCH_DIFF_SECS: i64 = 11_644_473_600;
const TICKS_PER_SEC: u64 = 10_000_000;

#[cfg_attr(not(any(windows, test)), allow(dead_code))]
fn unix_to_filetime_100ns(seconds: i64) -> Option<u64> {
    let secs = u64::try_from(seconds.checked_add(EPOCH_DIFF_SECS)?).ok()?;
    secs.checked_mul(TICKS_PER_SEC)
        .filter(|&t| t <= i64::MAX as u64)
}

#[cfg_attr(not(any(windows, test)), allow(dead_code))]
fn filetime_offset_seconds(utc_100ns: u64, local_100ns: u64) -> i64 {
    ((i128::from(local_100ns) - i128::from(utc_100ns)) / i128::from(TICKS_PER_SEC)) as i64
}

/// The offset of local time from UTC at `seconds` since the Unix epoch, in seconds east of
/// UTC (daylight saving included), 0 when Win32 cannot convert.
#[cfg(windows)]
pub fn utc_offset(seconds: i64) -> i64 {
    #[repr(C)]
    #[derive(Default)]
    struct St([u16; 8]);
    #[link(name = "kernel32")]
    extern "system" {
        fn FileTimeToSystemTime(ft: *const u64, st: *mut St) -> c_int;
        fn SystemTimeToTzSpecificLocalTime(tz: *const (), utc: *const St, local: *mut St) -> c_int;
        fn SystemTimeToFileTime(st: *const St, ft: *mut u64) -> c_int;
    }
    let Some(utc) = unix_to_filetime_100ns(seconds) else {
        return 0;
    };
    let (mut utc_st, mut local_st, mut local) = (St::default(), St::default(), 0u64);
    // SAFETY: `u64` and `St` match `FILETIME` and `SYSTEMTIME`; null selects the active zone.
    if unsafe {
        FileTimeToSystemTime(&utc, &mut utc_st) == 0
            || SystemTimeToTzSpecificLocalTime(std::ptr::null(), &utc_st, &mut local_st) == 0
            || SystemTimeToFileTime(&local_st, &mut local) == 0
    } {
        return 0;
    }
    filetime_offset_seconds(utc, local)
}

/// A PS4/FreeBSD `struct timespec` (x86-64: two 64-bit fields).
#[repr(C)]
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct GuestTimespec {
    pub seconds: i64,
    pub nanoseconds: i64,
}

/// A PS4/FreeBSD `struct timeval` (x86-64: two 64-bit fields).
#[repr(C)]
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct GuestTimeval {
    pub seconds: i64,
    pub microseconds: i64,
}

/// A PS4/FreeBSD `struct timezone`.
#[repr(C)]
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct GuestTimezone {
    pub minutes_west: i32,
    pub dst_time: i32,
}

#[cfg(target_arch = "x86_64")]
mod guest {
    pub(super) use super::{GuestTimeval, GuestTimezone};
    use std::ffi::{c_int, CStr};

    /// `gettimeofday(value, zone)`: either pointer may be null. A host failure is a `STOP`
    /// (exit code 21): host clock failures abort rather than writing `crate::errno::errno_slot()`.
    pub(super) extern "sysv64" fn gettimeofday(
        value: *mut GuestTimeval,
        zone: *mut GuestTimezone,
    ) -> c_int {
        let now = match super::time_of_day() {
            Ok(now) => now,
            Err(error) => {
                crate::abi::libc::stop(&format!("STOP: host gettimeofday failed: {error}\n"))
            }
        };
        // SAFETY: the guest passes null or a pointer to its `timezone`.
        if let Some(zone) = unsafe { zone.as_mut() } {
            zone.minutes_west = now.minutes_west;
            zone.dst_time = now.dst_time;
        }
        // SAFETY: the guest passes null or a pointer to its `timeval`.
        if let Some(value) = unsafe { value.as_mut() } {
            value.seconds = now.seconds;
            value.microseconds = now.microseconds;
        }
        0
    }

    /// The function behind the scoped import `name`, or `None`.
    pub(super) fn resolve(name: &CStr) -> Option<usize> {
        (name.to_bytes() == b"n88vx3C5nW8#I#J").then_some(gettimeofday as *const () as usize)
    }
}

/// The function behind the scoped import `name` (the guest's `gettimeofday`), or `None`. Only
/// x86-64 hosts run guest code.
#[cfg(target_arch = "x86_64")]
pub fn resolve(name: &std::ffi::CStr) -> Option<usize> {
    guest::resolve(name)
}

/// The exported C function of this module, declared in `include/uncharted_runtime.h`.
#[cfg(target_arch = "x86_64")]
pub mod ffi {
    use std::ffi::{c_char, CStr};

    /// The address of the guest `gettimeofday` when `name` is its scoped import, or 0 (the C
    /// `runtime_time_resolve`, now in `crates/runtime/src/time.rs`).
    ///
    /// # Safety
    /// `name` is null or a NUL-terminated string.
    #[no_mangle]
    pub unsafe extern "C" fn runtime_time_resolve(name: *const c_char) -> usize {
        if name.is_null() {
            return 0;
        }
        // SAFETY: the caller passes a NUL-terminated string.
        super::resolve(unsafe { CStr::from_ptr(name) }).unwrap_or(0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn time_of_day_is_now() {
        let now = time_of_day().unwrap();
        let system = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_secs() as i64;
        assert!((now.seconds - system).abs() <= 2, "{now:?} vs {system}");
        assert!((0..1_000_000).contains(&now.microseconds));
        assert!((-24 * 60..=24 * 60).contains(&now.minutes_west));
    }

    #[test]
    fn utc_offset_is_a_whole_zone_offset() {
        // Every zone in use is a multiple of 15 minutes, within a day of UTC.
        for seconds in [0, 1_000_000_000, 1_789_000_000, 4_102_444_800] {
            let offset = utc_offset(seconds);
            assert!(offset.abs() < 24 * 3600, "{offset}");
            assert_eq!(offset % 900, 0, "{offset}");
        }
    }

    #[cfg(windows)]
    #[test]
    fn windows_zone_is_the_c_runtime_offset() {
        let now = time_of_day().unwrap();
        assert_eq!(now.dst_time, 0);
        assert_eq!(i64::from(now.minutes_west), -utc_offset(now.seconds) / 60);
    }

    #[cfg(windows)]
    #[test]
    fn windows_utc_offset_handles_epoch_and_pre_epoch_timestamps() {
        let expected = utc_offset(86_400);
        for seconds in [-86_400, 0, 1_800] {
            assert_eq!(utc_offset(seconds), expected, "seconds={seconds}");
        }
    }

    #[test]
    fn filetime_offset_helpers_cover_epoch_east_of_utc_and_pre_epoch() {
        for s in [0, 1_800, -86_400] {
            let u = unix_to_filetime_100ns(s).unwrap();
            assert_eq!(filetime_offset_seconds(u, u + 3_600 * TICKS_PER_SEC), 3_600);
            assert_eq!(
                filetime_offset_seconds(u, u - 7 * 3_600 * TICKS_PER_SEC),
                -25_200
            );
        }
        assert_eq!(unix_to_filetime_100ns(-EPOCH_DIFF_SECS - 1), None);
    }

    #[cfg(target_arch = "x86_64")]
    #[test]
    fn guest_gettimeofday_fills_the_guest_layout() {
        use guest::{GuestTimeval, GuestTimezone};
        type Gettimeofday = extern "sysv64" fn(*mut GuestTimeval, *mut GuestTimezone) -> c_int;
        assert_eq!(std::mem::size_of::<GuestTimeval>(), 16);
        assert_eq!(std::mem::size_of::<GuestTimezone>(), 8);
        let address = resolve(c"n88vx3C5nW8#I#J").unwrap();
        // SAFETY: a NUL-terminated literal; the C wrapper and the Rust function agree.
        assert_eq!(
            unsafe { ffi::runtime_time_resolve(c"n88vx3C5nW8#I#J".as_ptr()) },
            address
        );
        // SAFETY: the address of `guest::gettimeofday`.
        let call: Gettimeofday = unsafe { std::mem::transmute(address) };
        let mut value = GuestTimeval {
            seconds: -1,
            microseconds: -1,
        };
        let mut zone = GuestTimezone {
            minutes_west: i32::MIN,
            dst_time: i32::MIN,
        };
        assert_eq!(call(&mut value, &mut zone), 0);
        let host = time_of_day().unwrap();
        assert!((value.seconds - host.seconds).abs() <= 2);
        assert!((0..1_000_000).contains(&value.microseconds));
        assert_eq!(
            (zone.minutes_west, zone.dst_time),
            (host.minutes_west, host.dst_time)
        );
        // Either pointer may be null.
        assert_eq!(call(std::ptr::null_mut(), &mut zone), 0);
        assert_eq!(call(&mut value, std::ptr::null_mut()), 0);
        assert_eq!(call(std::ptr::null_mut(), std::ptr::null_mut()), 0);
    }

    #[cfg(target_arch = "x86_64")]
    #[test]
    fn only_the_posix_import_resolves() {
        // Only the libScePosix import is this module's, as in C.
        assert_eq!(resolve(c"n88vx3C5nW8#p#J"), None);
        assert_eq!(resolve(c"unknown"), None);
        // SAFETY: a null name is accepted and resolves to nothing.
        assert_eq!(unsafe { ffi::runtime_time_resolve(std::ptr::null()) }, 0);
    }

    #[test]
    fn mailbox_and_fifo_frame_pacing_clamp_stays_within_budget() {
        assert_eq!(
            clamp_fps_delta_budget(PresentPacingMode::Mailbox, 60, 58),
            2
        );
        assert_eq!(
            clamp_fps_delta_budget(PresentPacingMode::Mailbox, 60, 40),
            MAX_FPS_DELTA_BUDGET
        );
        assert_eq!(clamp_fps_delta_budget(PresentPacingMode::Fifo, 30, 27), 3);
        assert_eq!(
            clamp_fps_delta_budget(PresentPacingMode::Fifo, 30, 12),
            MAX_FPS_DELTA_BUDGET
        );
        assert_eq!(clamp_fps_delta_budget(PresentPacingMode::Fifo, 30, 35), 0);
    }

    #[test]
    fn steam_deck_30hz_timestep_smoothing_sweep_stays_bounded() {
        // 20-attempt sweep verification across jittery Steam Deck 30 Hz frames (#117).
        let base = 1.0_f32 / 30.0_f32;
        let mut prev = base;
        for attempt in 0..20 {
            let jitter = if attempt % 2 == 0 { 0.012 } else { -0.008 };
            let next = smooth_30hz_dt(prev, base + jitter);
            assert!((1.0 / 60.0..=1.0 / 20.0).contains(&next));
            assert!((next - prev).abs() <= 0.012);
            prev = next;
        }
    }
}

/// Swapchain presentation pacing modes for frame-rate delta clamping (#111).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PresentPacingMode {
    Mailbox,
    Fifo,
}

/// Maximum tolerated FPS delta budget (in frames per second) before clamping pacing adjustments.
pub const MAX_FPS_DELTA_BUDGET: u32 = 5;

/// Clamps the observed shortfall between `target_fps` (e.g. 30 or 60 Hz) and `measured_fps`
/// to `0..=MAX_FPS_DELTA_BUDGET` (`<= 5`) for `Mailbox` and `FIFO` pacing (#111).
pub const fn clamp_fps_delta_budget(
    _mode: PresentPacingMode,
    target_fps: u32,
    measured_fps: u32,
) -> u32 {
    if measured_fps >= target_fps {
        0
    } else {
        let delta = target_fps - measured_fps;
        if delta > MAX_FPS_DELTA_BUDGET {
            MAX_FPS_DELTA_BUDGET
        } else {
            delta
        }
    }
}

/// Smooths Steam Deck 30 Hz jump/climb timestep spikes when `BB_U1_DT_SMOOTH` is active (#117).
pub fn smooth_30hz_dt(prev_dt: f32, raw_dt: f32) -> f32 {
    let clamped = raw_dt.clamp(1.0 / 60.0, 1.0 / 20.0);
    let blended = prev_dt * 0.5 + clamped * 0.5;
    blended.clamp(1.0 / 60.0, 1.0 / 20.0)
}
