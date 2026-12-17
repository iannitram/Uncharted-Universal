// SPDX-License-Identifier: GPL-2.0-only
//! Teaching guide — What it does: Port of the six remaining inline guest stability patches from `src/probe.c` into `uncharted-run` (#911).
//! How it fits: Called by crates/runtime/src/loader/entry.rs before `protect_segments`; uses `hooks::near_image_memory` and `fiber::runtime_ndgi_is_open`.
//! What to read next: crates/runtime/src/loader/hooks.rs and crates/runtime/src/loader/entry.rs.
//!
//! Port of the six remaining inline guest patches from `src/probe.c` (`#911`, `Refs #619`):
//! - `patch_collection_skip` (`BB_SKIP_COLLECTION_MENU=1`)
//! - `patch_u1_sticky` (`BB_U1_STICKY`, `BB_U1_SETTLE`, `BB_U1_DAMPING`)
//! - `patch_job_lock_wait` / `patch_job_lock_wait_us` (`BB_JOB_LOCK_WAIT_MS`)
//! - `patch_null_binding_handler` (`BB_NULL_BINDING_GUARD`)
//! - `patch_job_sleep` (`BB_JOB_SLEEP`, `BB_JOB_SLEEP_MS`)
//! - `patch_job_descriptor_guard` (`BB_JOB_GUARD`)
//!
//! Attribution: originally from `src/probe.c` (`Supermedo/uncharted_pc`, GPL-2.0), including
//! community fixes by BilalReloaded (`JOB_SLEEP_PATCHES`, descriptor guard), Mevlock
//! (`job_lock_wait`, `BB_JOB_SLEEP_MS`, descriptor guard 1.00/1.02), soni424 (`77b59626`), and
//! `miroslavdanutalexandru-alt/uncharted_pc` (`65cadf6c`, `79a82575`).

use super::hooks::near_image_memory;
use std::sync::atomic::{AtomicU32, AtomicU64, AtomicUsize, Ordering};
use std::time::Duration;

fn env_enabled_default_on(name: &str) -> bool {
    !matches!(std::env::var(name).ok().as_deref(), Some(v) if v.starts_with('0'))
}

fn hardware_threads() -> usize {
    std::thread::available_parallelism()
        .map(usize::from)
        .unwrap_or(4)
}

/// Parses a hex pattern string (spaces ignored, `??` = wildcard byte) into `(bytes, mask)`.
fn parse_pattern(pattern: &str) -> Option<(Vec<u8>, Vec<bool>)> {
    let mut bytes = Vec::new();
    let mut mask = Vec::new();
    let raw = pattern.as_bytes();
    let mut i = 0;
    while i < raw.len() {
        if raw[i] == b' ' {
            i += 1;
            continue;
        }
        if i + 1 >= raw.len() {
            return None;
        }
        if raw[i] == b'?' && raw[i + 1] == b'?' {
            bytes.push(0);
            mask.push(false);
        } else {
            let pair = std::str::from_utf8(&raw[i..i + 2]).ok()?;
            let b = u8::from_str_radix(pair, 16).ok()?;
            bytes.push(b);
            mask.push(true);
        }
        i += 2;
    }
    if bytes.is_empty() {
        None
    } else {
        Some((bytes, mask))
    }
}

/// Returns the unique offset of `pattern` in `haystack`, or `None` if 0 or >= 2 matches.
fn find_unique_pattern(haystack: &[u8], pattern: &str) -> Option<usize> {
    let (bytes, mask) = parse_pattern(pattern)?;
    let n = bytes.len();
    if haystack.len() < n {
        return None;
    }
    let first = mask.iter().position(|&m| m)?;
    let first_byte = bytes[first];
    let mut found: Option<usize> = None;
    for at in 0..=haystack.len() - n {
        if haystack[at + first] != first_byte {
            continue;
        }
        let mut ok = true;
        for k in 0..n {
            if mask[k] && haystack[at + k] != bytes[k] {
                ok = false;
                break;
            }
        }
        if ok {
            if found.is_some() {
                return None;
            }
            found = Some(at);
        }
    }
    found
}

/// Writes `jmp [rip+0]; dq target` (14 bytes) into `dst` and returns 14.
fn write_jump_abs(dst: &mut [u8], target: u64) -> usize {
    dst[0] = 0xff;
    dst[1] = 0x25;
    dst[2..6].fill(0);
    dst[6..14].copy_from_slice(&target.to_le_bytes());
    14
}

fn rel32(from_next: u64, to: u64) -> Option<i32> {
    let diff = (to as i128) - (from_next as i128);
    i32::try_from(diff).ok()
}

/// Applies all six remaining `src/probe.c` inline patches to the writable guest image before
/// `protect_segments`.
///
/// # Safety
/// `[image_base, image_base + image_size)` must be mapped and writable.
pub unsafe fn apply_all(image_base: u64, image_size: u64) {
    // SAFETY: caller guarantees `[image_base, image_base + image_size)` is mapped and writable.
    unsafe {
        patch_collection_skip(image_base, image_size);
        patch_job_sleep(image_base, image_size);
        patch_null_binding_handler(image_base, image_size);
        patch_job_lock_wait(image_base, image_size);
        patch_u1_sticky(image_base, image_size);
        patch_job_descriptor_guard(image_base, image_size);
    }
}

// ---------------------------------------------------------------------------
// 1. patch_collection_skip (BB_SKIP_COLLECTION_MENU=1)
// ---------------------------------------------------------------------------

const COLLECTION_DECIDE_PATTERN: &str = "55 48 89 e5 48 8d 05 ?? ?? ?? ?? 80 b8 c0 39 00 00 00 \
    74 0a 48 8b 07 5d ff a0 90 00 00 00 e8 ?? ?? ?? ?? 48 89 c7 5d e9 ?? ?? ?? ??";

const OPEN_U1_PROLOGUE: [u8; 20] = [
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x83, 0xec,
    0x78, 0x49, 0x89, 0xfd,
];

fn patch_collection_skip_in(
    image: &mut [u8],
    image_base: u64,
    thunk: &mut [u8],
    thunk_addr: u64,
) -> bool {
    if thunk.len() < 64 {
        return false;
    }
    let Some(at) = find_unique_pattern(image, COLLECTION_DECIDE_PATTERN) else {
        return false;
    };
    let jump = at + 44 - 5;
    if jump + 5 > image.len() {
        return false;
    }
    let to = i32::from_le_bytes([
        image[jump + 1],
        image[jump + 2],
        image[jump + 3],
        image[jump + 4],
    ]);
    let Some(collection_i64) = (jump as i64)
        .checked_add(5)
        .and_then(|v| v.checked_add(i64::from(to)))
    else {
        return false;
    };
    if collection_i64 < 0x2b0 || (collection_i64 as usize) >= image.len() {
        return false;
    }
    let collection = collection_i64 as usize;
    let u1 = collection - 0x2b0;
    if u1 + OPEN_U1_PROLOGUE.len() > image.len()
        || image[u1..u1 + OPEN_U1_PROLOGUE.len()] != OPEN_U1_PROLOGUE
    {
        return false;
    }
    let flag_addr = thunk_addr + 32;
    let mut k = 0usize;
    // cmp byte [rip + rel], 0
    thunk[k] = 0x80;
    thunk[k + 1] = 0x3d;
    let Some(r_cmp) = rel32(thunk_addr + (k as u64) + 7, flag_addr) else {
        return false;
    };
    thunk[k + 2..k + 6].copy_from_slice(&r_cmp.to_le_bytes());
    thunk[k + 6] = 0x00;
    k += 7;
    // je collection (+12)
    thunk[k] = 0x74;
    thunk[k + 1] = 12;
    k += 2;
    // mov byte [rip + rel], 0
    thunk[k] = 0xc6;
    thunk[k + 1] = 0x05;
    let Some(r_mov) = rel32(thunk_addr + (k as u64) + 7, flag_addr) else {
        return false;
    };
    thunk[k + 2..k + 6].copy_from_slice(&r_mov.to_le_bytes());
    thunk[k + 6] = 0x00;
    k += 7;
    // jmp u1
    thunk[k] = 0xe9;
    let Some(r_u1) = rel32(thunk_addr + (k as u64) + 5, image_base + (u1 as u64)) else {
        return false;
    };
    thunk[k + 1..k + 5].copy_from_slice(&r_u1.to_le_bytes());
    k += 5;
    // jmp collection
    thunk[k] = 0xe9;
    let Some(r_col) = rel32(
        thunk_addr + (k as u64) + 5,
        image_base + (collection as u64),
    ) else {
        return false;
    };
    thunk[k + 1..k + 5].copy_from_slice(&r_col.to_le_bytes());
    thunk[32] = 1;
    let Some(r_jump) = rel32(image_base + (jump as u64) + 5, thunk_addr) else {
        return false;
    };
    image[jump + 1..jump + 5].copy_from_slice(&r_jump.to_le_bytes());
    true
}

unsafe fn patch_collection_skip(image_base: u64, image_size: u64) {
    if !matches!(std::env::var("BB_SKIP_COLLECTION_MENU").ok().as_deref(), Some(v) if v.starts_with('1'))
    {
        return;
    }
    let Some(thunk_addr) = near_image_memory(image_base, image_size, 64) else {
        println!("Collection menu: no thunk memory, the menu stays");
        return;
    };
    // SAFETY: image and thunk are mapped and writable.
    let image =
        unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, image_size as usize) };
    let thunk = unsafe { std::slice::from_raw_parts_mut(thunk_addr as *mut u8, 64) };
    if patch_collection_skip_in(image, image_base, thunk, thunk_addr) {
        println!("Collection menu: skipped once, U1's front end opens first");
    } else {
        println!("Collection menu: not found, the menu stays");
    }
}

// ---------------------------------------------------------------------------
// 2. patch_u1_sticky (BB_U1_STICKY, BB_U1_SETTLE, BB_U1_DAMPING)
// ---------------------------------------------------------------------------

static U1_STICKY_OMEGA_PTR: AtomicUsize = AtomicUsize::new(0);
static U1_STICKY_SPEED_PTR: AtomicUsize = AtomicUsize::new(0);
static U1_STICKY_OMEGA0: AtomicU32 = AtomicU32::new(0);
static U1_STICKY_SPEED0: AtomicU32 = AtomicU32::new(0);

static U1_SETTLE_STOP_PTR: AtomicUsize = AtomicUsize::new(0);
static U1_SETTLE_CRAWL_PTR: AtomicUsize = AtomicUsize::new(0);
static U1_SETTLE_STOP0: AtomicU32 = AtomicU32::new(0);
static U1_SETTLE_CRAWL0: AtomicU32 = AtomicU32::new(0);

static U1_DAMP_V_PTR: AtomicUsize = AtomicUsize::new(0);
static U1_DAMP_W_PTR: AtomicUsize = AtomicUsize::new(0);
static U1_DAMP_V0: AtomicU32 = AtomicU32::new(0);
static U1_DAMP_W0: AtomicU32 = AtomicU32::new(0);

extern "sysv64" fn u1_sticky_step(dt: f32) {
    if !dt.is_finite() || dt <= 0.0 {
        return;
    }
    let scale = (dt * 60.0).min(1.0);
    let omega_ptr = U1_STICKY_OMEGA_PTR.load(Ordering::Acquire) as *mut f32;
    if !omega_ptr.is_null() {
        let speed_ptr = U1_STICKY_SPEED_PTR.load(Ordering::Acquire) as *mut f32;
        let omega0 = f32::from_bits(U1_STICKY_OMEGA0.load(Ordering::Relaxed));
        let speed0 = f32::from_bits(U1_STICKY_SPEED0.load(Ordering::Relaxed));
        // SAFETY: points to guest image globals validated during `patch_u1_sticky`.
        unsafe {
            omega_ptr.write_unaligned(omega0 * scale);
            speed_ptr.write_unaligned(speed0 * scale);
        }
    }
    let stop_ptr = U1_SETTLE_STOP_PTR.load(Ordering::Acquire) as *mut u32;
    if !stop_ptr.is_null() {
        let crawl_ptr = U1_SETTLE_CRAWL_PTR.load(Ordering::Acquire) as *mut u32;
        let stop0 = U1_SETTLE_STOP0.load(Ordering::Relaxed);
        let crawl0 = U1_SETTLE_CRAWL0.load(Ordering::Relaxed);
        // SAFETY: points to guest image globals validated during `patch_u1_sticky`.
        unsafe {
            stop_ptr.write_unaligned(((stop0 as f32) / scale + 0.5) as u32);
            crawl_ptr.write_unaligned(((crawl0 as f32) / scale + 0.5) as u32);
        }
    }
    let damp_w_ptr = U1_DAMP_W_PTR.load(Ordering::Acquire) as *mut f32;
    if !damp_w_ptr.is_null() {
        let damp_v_ptr = U1_DAMP_V_PTR.load(Ordering::Acquire) as *mut f32;
        let v0 = f32::from_bits(U1_DAMP_V0.load(Ordering::Relaxed));
        let w0 = f32::from_bits(U1_DAMP_W0.load(Ordering::Relaxed));
        // SAFETY: points to guest image globals validated during `patch_u1_sticky`.
        unsafe {
            damp_v_ptr.write_unaligned(v0.powf(scale));
            damp_w_ptr.write_unaligned(w0.powf(scale));
        }
    }
}

fn read_rip_target(
    image: &[u8],
    disp_offset: usize,
    next_ip_offset: usize,
    size: usize,
) -> Option<usize> {
    if disp_offset + 4 > image.len() {
        return None;
    }
    let d = i32::from_le_bytes([
        image[disp_offset],
        image[disp_offset + 1],
        image[disp_offset + 2],
        image[disp_offset + 3],
    ]);
    let target = (next_ip_offset as i64).checked_add(i64::from(d))?;
    if target < 0 || (target as usize) + size > image.len() {
        return None;
    }
    Some(target as usize)
}

unsafe fn patch_u1_sticky(image_base: u64, image_size: u64) {
    let sticky = env_enabled_default_on("BB_U1_STICKY");
    let settle = env_enabled_default_on("BB_U1_SETTLE");
    let damping = env_enabled_default_on("BB_U1_DAMPING");
    if !sticky && !settle && !damping {
        return;
    }
    // SAFETY: caller guarantees `[image_base, image_base + image_size)` is mapped and writable.
    let image =
        unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, image_size as usize) };
    let Some(at) = find_unique_pattern(
        image,
        "554889e5 4156 53 4883ec10 4989f6 c5fa1145ec 4889fb c783b44e010000000000",
    ) else {
        return;
    };
    let o = find_unique_pattern(
        image,
        "c5f258c0 488d05???????? c5f82e00 73?? 49c70700000000",
    );
    let v = find_unique_pattern(image, "c5e259db c5ea59d3 488d05???????? c5fa1018 c5e259db");
    let c = find_unique_pattern(
        image,
        "0fb78136010000 488d15???????? 3b02 77?? 0fb78138010000 488d0d???????? 3b01 77",
    );
    let dw = find_unique_pattern(image, "c5fa1065d4 488d35???????? c5da5916");
    let dv = find_unique_pattern(image, "488d35???????? c5da5916 c5fa59c2");

    let mut have_damp = false;
    let mut damp_v0 = 0.0f32;
    let mut damp_w0 = 0.0f32;
    if damping {
        if let (Some(dw_at), Some(dv_at)) = (dw, dv) {
            if let (Some(w_off), Some(v_off)) = (
                read_rip_target(image, dw_at + 8, dw_at + 12, 4),
                read_rip_target(image, dv_at + 3, dv_at + 7, 4),
            ) {
                let w0 = f32::from_le_bytes(image[w_off..w_off + 4].try_into().unwrap_or([0; 4]));
                let v0 = f32::from_le_bytes(image[v_off..v_off + 4].try_into().unwrap_or([0; 4]));
                if w0 > 0.9 && w0 <= 1.0 && v0 > 0.9 && v0 <= 1.0 {
                    U1_DAMP_W0.store(w0.to_bits(), Ordering::Relaxed);
                    U1_DAMP_V0.store(v0.to_bits(), Ordering::Relaxed);
                    U1_DAMP_V_PTR.store((image_base + v_off as u64) as usize, Ordering::Release);
                    U1_DAMP_W_PTR.store((image_base + w_off as u64) as usize, Ordering::Release);
                    damp_v0 = v0;
                    damp_w0 = w0;
                    have_damp = true;
                }
            }
        }
        if !have_damp {
            println!("U1 physics: artificial damping not found, not scaled");
        }
    }

    let mut have_sticky = false;
    let mut sticky_omega0 = 0.0f32;
    let mut sticky_speed0 = 0.0f32;
    if sticky {
        if let (Some(o_at), Some(v_at)) = (o, v) {
            if let (Some(o_off), Some(v_off)) = (
                read_rip_target(image, o_at + 7, o_at + 11, 4),
                read_rip_target(image, v_at + 11, v_at + 15, 4),
            ) {
                let o0 = f32::from_le_bytes(image[o_off..o_off + 4].try_into().unwrap_or([0; 4]));
                let v0 = f32::from_le_bytes(image[v_off..v_off + 4].try_into().unwrap_or([0; 4]));
                U1_STICKY_OMEGA0.store(o0.to_bits(), Ordering::Relaxed);
                U1_STICKY_SPEED0.store(v0.to_bits(), Ordering::Relaxed);
                U1_STICKY_SPEED_PTR.store((image_base + v_off as u64) as usize, Ordering::Release);
                U1_STICKY_OMEGA_PTR.store((image_base + o_off as u64) as usize, Ordering::Release);
                sticky_omega0 = o0;
                sticky_speed0 = v0;
                have_sticky = true;
            }
        }
        if !have_sticky {
            println!("U1 physics: sticky thresholds not found, not scaled");
        }
    }

    let mut have_settle = false;
    let mut settle_stop0 = 0u32;
    let mut settle_crawl0 = 0u32;
    if settle {
        if let Some(c_at) = c {
            if let (Some(stop_off), Some(crawl_off)) = (
                read_rip_target(image, c_at + 10, c_at + 14, 4),
                read_rip_target(image, c_at + 28, c_at + 32, 4),
            ) {
                let s0 =
                    u32::from_le_bytes(image[stop_off..stop_off + 4].try_into().unwrap_or([0; 4]));
                let c0 = u32::from_le_bytes(
                    image[crawl_off..crawl_off + 4].try_into().unwrap_or([0; 4]),
                );
                if s0 > 0 && c0 > 0 && s0 <= 1000 && c0 <= 1000 {
                    U1_SETTLE_STOP0.store(s0, Ordering::Relaxed);
                    U1_SETTLE_CRAWL0.store(c0, Ordering::Relaxed);
                    U1_SETTLE_CRAWL_PTR
                        .store((image_base + crawl_off as u64) as usize, Ordering::Release);
                    U1_SETTLE_STOP_PTR
                        .store((image_base + stop_off as u64) as usize, Ordering::Release);
                    settle_stop0 = s0;
                    settle_crawl0 = c0;
                    have_settle = true;
                }
            }
        }
        if !have_settle {
            println!("U1 physics: settle frame counts not found, not scaled");
        }
    }

    if !have_sticky && !have_settle && !have_damp {
        return;
    }
    let Some(thunk_addr) = near_image_memory(image_base, image_size, 512) else {
        return;
    };
    let Some(to) = rel32(image_base + (at as u64) + 5, thunk_addr) else {
        return;
    };
    // SAFETY: `thunk_addr` is mapped RWX for 512 bytes.
    let t = unsafe { std::slice::from_raw_parts_mut(thunk_addr as *mut u8, 512) };
    let mut k = 0usize;
    const SAVE: [u8; 13] = [
        0x57, 0x56, 0x50, 0x51, 0x52, 0x41, 0x50, 0x41, 0x51, 0x41, 0x52, 0x41, 0x53,
    ];
    t[k..k + SAVE.len()].copy_from_slice(&SAVE);
    k += SAVE.len();
    const SUB_RSP: [u8; 7] = [0x48, 0x81, 0xec, 0x00, 0x01, 0x00, 0x00];
    const ADD_RSP: [u8; 7] = [0x48, 0x81, 0xc4, 0x00, 0x01, 0x00, 0x00];
    t[k..k + SUB_RSP.len()].copy_from_slice(&SUB_RSP);
    k += SUB_RSP.len();
    for n in 0u8..16 {
        let disp = (i32::from(n) * 16).to_le_bytes();
        t[k] = 0xf3;
        k += 1;
        if n >= 8 {
            t[k] = 0x44;
            k += 1;
        }
        t[k] = 0x0f;
        t[k + 1] = 0x7f;
        t[k + 2] = 0x84 | ((n & 7) << 3);
        t[k + 3] = 0x24;
        t[k + 4..k + 8].copy_from_slice(&disp);
        k += 8;
    }
    let host = u1_sticky_step as *const () as u64;
    t[k] = 0x48;
    t[k + 1] = 0xb8;
    t[k + 2..k + 10].copy_from_slice(&host.to_le_bytes());
    k += 10;
    t[k] = 0xff;
    t[k + 1] = 0xd0;
    k += 2;
    for n in 0u8..16 {
        let disp = (i32::from(n) * 16).to_le_bytes();
        t[k] = 0xf3;
        k += 1;
        if n >= 8 {
            t[k] = 0x44;
            k += 1;
        }
        t[k] = 0x0f;
        t[k + 1] = 0x6f;
        t[k + 2] = 0x84 | ((n & 7) << 3);
        t[k + 3] = 0x24;
        t[k + 4..k + 8].copy_from_slice(&disp);
        k += 8;
    }
    t[k..k + ADD_RSP.len()].copy_from_slice(&ADD_RSP);
    k += ADD_RSP.len();
    const RESTORE: [u8; 13] = [
        0x41, 0x5b, 0x41, 0x5a, 0x41, 0x59, 0x41, 0x58, 0x5a, 0x59, 0x58, 0x5e, 0x5f,
    ];
    t[k..k + RESTORE.len()].copy_from_slice(&RESTORE);
    k += RESTORE.len();
    t[k..k + 6].copy_from_slice(&image[at..at + 6]);
    k += 6;
    let back = image_base + (at as u64) + 6;
    write_jump_abs(&mut t[k..], back);
    image[at] = 0xe9;
    image[at + 1..at + 5].copy_from_slice(&to.to_le_bytes());
    image[at + 5] = 0x90;

    if have_sticky {
        println!(
            "U1 physics: sticky speed {sticky_speed0:.3} and omega {sticky_omega0:.3} scale with the step (world step {at:#x})"
        );
    }
    if have_settle {
        println!(
            "U1 physics: bodies settle after {settle_stop0} / {settle_crawl0} steps at 60 FPS, the same time at any rate (counts at {:#x})",
            c.unwrap_or(0)
        );
    }
    if have_damp {
        println!(
            "U1 physics: artificial damping {damp_v0:.4} / {damp_w0:.4} per 60 FPS step, the same loss per second at any rate"
        );
    }
}

// ---------------------------------------------------------------------------
// 3. patch_job_lock_wait / patch_job_lock_wait_us (BB_JOB_LOCK_WAIT_MS)
// ---------------------------------------------------------------------------

static JOB_LOCK_TRY: AtomicU64 = AtomicU64::new(0);
static JOB_LOCK_WAIT_MS: AtomicU32 = AtomicU32::new(250);
static JOB_LOCK_FALLBACKS: AtomicU64 = AtomicU64::new(0);

extern "sysv64" fn job_lock_wait(counter: u64, a: u64, b: u32) -> i32 {
    if crate::fiber::runtime_ndgi_is_open() == 0 {
        return 0;
    }
    let try_addr = JOB_LOCK_TRY.load(Ordering::Acquire);
    if try_addr == 0 {
        return 0;
    }
    // SAFETY: `try_addr` is the guest's counter-check function discovered by `patch_job_lock_wait`.
    let try_value: extern "sysv64" fn(u64, u64, u32) -> i32 =
        unsafe { std::mem::transmute(try_addr as usize) };
    let val_ptr = (counter.wrapping_add(0x20)) as *const u64;
    let check = || -> bool {
        // SAFETY: `counter + 0x20` is the live guest job counter field.
        let v = unsafe { std::ptr::read_volatile(val_ptr) };
        (try_value(v, a, b) & 0xff) != 0
    };
    let wait_ms = JOB_LOCK_WAIT_MS.load(Ordering::Relaxed);
    if cfg!(windows) {
        for _ in 0..16 {
            if check() {
                return 1;
            }
            std::thread::yield_now();
        }
        for _ in 0..wait_ms {
            if check() {
                return 1;
            }
            std::thread::sleep(Duration::from_millis(1));
        }
    } else {
        for _ in 0..u64::from(wait_ms) * 10 {
            if check() {
                return 1;
            }
            std::thread::sleep(Duration::from_micros(100));
        }
    }
    if check() {
        return 1;
    }
    let n = JOB_LOCK_FALLBACKS.fetch_add(1, Ordering::Relaxed) + 1;
    if n <= 20 {
        println!(
            "Job wait: a worker with a render context open waited {wait_ms} ms in vain, its job suspends ({n})"
        );
    }
    0
}

fn patch_job_lock_wait_us_in(
    image: &mut [u8],
    image_base: u64,
    thunk: &mut [u8],
    thunk_addr: u64,
) -> Option<(usize, u64)> {
    let at = find_unique_pattern(
        image,
        "498b4f20 83fb01 75?? 4c39f1 0f9ec1 eb?? 85db 75?? 4c39f1 0f94c1 84c9 75?? 84c0 74?? \
         662e0f1f840000000000 4c89ff 4c89f6 89da e8????????",
    )?;
    let try_at = find_unique_pattern(
        image,
        "83fa01 7507 4839f7 0f9ec0 c3 85d2 7507 4839f7 0f94c0 c3",
    )?;
    if at + 45 > image.len() || thunk.len() < 128 {
        return None;
    }
    let try_addr = image_base + (try_at as u64);
    let done = (image_base + (at as u64) + 31).wrapping_add(i64::from(image[at + 30] as i8) as u64);
    let not_worker =
        (image_base + (at as u64) + 35).wrapping_add(i64::from(image[at + 34] as i8) as u64);
    let suspend_loop = image_base + (at as u64) + 45;
    let to = rel32(image_base + (at as u64) + 31 + 5, thunk_addr)?;

    let mut k = 0usize;
    let host = job_lock_wait as *const () as u64;
    thunk[k..k + 4].copy_from_slice(&[0x84, 0xc0, 0x75, 0x0e]);
    k += 4;
    k += write_jump_abs(&mut thunk[k..], not_worker);
    const ARGS: [u8; 8] = [0x4c, 0x89, 0xff, 0x4c, 0x89, 0xf6, 0x89, 0xda];
    thunk[k..k + ARGS.len()].copy_from_slice(&ARGS);
    k += ARGS.len();
    thunk[k] = 0x48;
    thunk[k + 1] = 0xb8;
    thunk[k + 2..k + 10].copy_from_slice(&host.to_le_bytes());
    k += 10;
    thunk[k] = 0xff;
    thunk[k + 1] = 0xd0;
    k += 2;
    thunk[k..k + 4].copy_from_slice(&[0x84, 0xc0, 0x74, 0x0e]);
    k += 4;
    k += write_jump_abs(&mut thunk[k..], done);
    write_jump_abs(&mut thunk[k..], suspend_loop);

    image[at + 31] = 0xe9;
    image[at + 32..at + 36].copy_from_slice(&to.to_le_bytes());
    image[at + 36..at + 45].fill(0x90);
    Some((at, try_addr))
}

fn patch_job_lock_wait_eu_in(
    image: &mut [u8],
    image_base: u64,
    thunk: &mut [u8],
    thunk_addr: u64,
) -> Option<(usize, u64)> {
    let at = find_unique_pattern(
        image,
        "488b7b20 4c89fe 4489f2 e8???????? 84c0 75?? 4584e4 74?? 0f1f440000 \
         4889df 4c89fe 4489f2 e8????????",
    )?;
    if at + 29 > image.len() || thunk.len() < 128 {
        return None;
    }
    let rel = i32::from_le_bytes([
        image[at + 11],
        image[at + 12],
        image[at + 13],
        image[at + 14],
    ]);
    let try_addr = (image_base + (at as u64) + 15).wrapping_add(i64::from(rel) as u64);
    let done = (image_base + (at as u64) + 19).wrapping_add(i64::from(image[at + 18] as i8) as u64);
    let not_worker =
        (image_base + (at as u64) + 24).wrapping_add(i64::from(image[at + 23] as i8) as u64);
    let suspend_loop = image_base + (at as u64) + 29;
    let to = rel32(image_base + (at as u64) + 19 + 5, thunk_addr)?;

    let mut k = 0usize;
    let host = job_lock_wait as *const () as u64;
    const TEST_R12B: [u8; 5] = [0x45, 0x84, 0xe4, 0x75, 0x0e];
    thunk[k..k + TEST_R12B.len()].copy_from_slice(&TEST_R12B);
    k += TEST_R12B.len();
    k += write_jump_abs(&mut thunk[k..], not_worker);
    const ARGS: [u8; 10] = [0x48, 0x89, 0xdf, 0x90, 0x4c, 0x89, 0xfe, 0x44, 0x89, 0xf2];
    thunk[k..k + ARGS.len()].copy_from_slice(&ARGS);
    k += ARGS.len();
    thunk[k] = 0x48;
    thunk[k + 1] = 0xb8;
    thunk[k + 2..k + 10].copy_from_slice(&host.to_le_bytes());
    k += 10;
    thunk[k] = 0xff;
    thunk[k + 1] = 0xd0;
    k += 2;
    thunk[k..k + 4].copy_from_slice(&[0x84, 0xc0, 0x74, 0x0e]);
    k += 4;
    k += write_jump_abs(&mut thunk[k..], done);
    write_jump_abs(&mut thunk[k..], suspend_loop);

    image[at + 19] = 0xe9;
    image[at + 20..at + 24].copy_from_slice(&to.to_le_bytes());
    Some((at, try_addr))
}

unsafe fn patch_job_lock_wait(image_base: u64, image_size: u64) {
    let env = std::env::var("BB_JOB_LOCK_WAIT_MS").ok();
    let wait_ms = env
        .as_deref()
        .and_then(|s| s.parse::<u32>().ok())
        .unwrap_or(250);
    JOB_LOCK_WAIT_MS.store(wait_ms, Ordering::Relaxed);
    if wait_ms == 0 {
        println!("Job wait: BB_JOB_LOCK_WAIT_MS=0, workers suspend at once");
        return;
    }
    if cfg!(windows) && env.is_none() && hardware_threads() > 12 {
        println!(
            "Job wait: workers suspend at once ({} hardware threads; BB_JOB_LOCK_WAIT_MS=250 to wait)",
            hardware_threads()
        );
        return;
    }
    let Some(thunk_addr) = near_image_memory(image_base, image_size, 4096) else {
        println!("Job wait: no thunk memory, not patched");
        return;
    };
    // SAFETY: image and thunk are mapped and writable.
    let image =
        unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, image_size as usize) };
    let thunk = unsafe { std::slice::from_raw_parts_mut(thunk_addr as *mut u8, 4096) };
    if let Some((at, try_addr)) = patch_job_lock_wait_eu_in(image, image_base, thunk, thunk_addr) {
        JOB_LOCK_TRY.store(try_addr, Ordering::Release);
        println!(
            "Job wait: workers with a render context open wait for a job counter in place for up to {wait_ms} ms before suspending their job ({at:#x})"
        );
    } else if let Some((at, try_addr)) =
        patch_job_lock_wait_us_in(image, image_base, thunk, thunk_addr)
    {
        JOB_LOCK_TRY.store(try_addr, Ordering::Release);
        println!(
            "Job wait: workers with a render context open wait for a job counter in place for up to {wait_ms} ms before suspending their job ({at:#x}, US)"
        );
    } else {
        println!("Job wait: pattern not found, not patched");
    }
}

// ---------------------------------------------------------------------------
// 4. patch_null_binding_handler (BB_NULL_BINDING_GUARD)
// ---------------------------------------------------------------------------

const NULL_BINDING_HEAD: [u8; 17] = [
    0xf6, 0xc1, 0x01, 0x74, 0x08, 0x48, 0x8b, 0x17, 0x48, 0x8b, 0x4c, 0x11, 0xff, 0x0f, 0xb6, 0x70,
    0x02,
];

struct NullBindingVariant {
    tail: &'static [u8],
    guard: &'static [u8],
}

const NULL_BINDING_VARIANTS: [NullBindingVariant; 2] = [
    // 1.02: mov rdx, r15; call rcx
    NullBindingVariant {
        tail: &[0x4c, 0x89, 0xfa, 0xff, 0xd1],
        guard: &[
            0x4c, 0x89, 0xfa, 0x48, 0x85, 0xc9, 0x74, 0x02, 0xff, 0xe1, 0xc3,
        ],
    },
    // 1.00: lea rdx, [rbp-0x60]; call rcx
    NullBindingVariant {
        tail: &[0x48, 0x8d, 0x55, 0xa0, 0xff, 0xd1],
        guard: &[
            0x48, 0x8d, 0x55, 0xa0, 0x48, 0x85, 0xc9, 0x74, 0x02, 0xff, 0xe1, 0xc3,
        ],
    },
];

fn patch_null_binding_handler_in(
    image: &mut [u8],
    image_base: u64,
    thunk: &mut [u8],
    thunk_addr: u64,
) -> usize {
    let mut patched = 0usize;
    let head_len = NULL_BINDING_HEAD.len();
    if image.len() < head_len + 6 {
        return 0;
    }
    for at in 0..=image.len() - (head_len + 6) {
        if image[at] != 0xf6 || image[at..at + head_len] != NULL_BINDING_HEAD {
            continue;
        }
        for var in &NULL_BINDING_VARIANTS {
            let f_off = at + head_len;
            if image[f_off..f_off + var.tail.len()] != *var.tail {
                continue;
            }
            if 16 * (patched + 1) > thunk.len() {
                return patched;
            }
            let t_off = 16 * patched;
            let Some(to) = rel32(image_base + (f_off as u64) + 5, thunk_addr + (t_off as u64))
            else {
                continue;
            };
            thunk[t_off..t_off + var.guard.len()].copy_from_slice(var.guard);
            image[f_off] = 0xe8;
            image[f_off + 1..f_off + 5].copy_from_slice(&to.to_le_bytes());
            if var.tail.len() > 5 {
                image[f_off + 5] = 0x90;
            }
            println!("Shader bindings: null handler guard at {f_off:#x}");
            patched += 1;
            break;
        }
    }
    patched
}

unsafe fn patch_null_binding_handler(image_base: u64, image_size: u64) {
    if !env_enabled_default_on("BB_NULL_BINDING_GUARD") {
        println!("Shader bindings: null handler guard off (BB_NULL_BINDING_GUARD=0)");
        return;
    }
    let Some(thunk_addr) = near_image_memory(image_base, image_size, 4096) else {
        println!("Shader bindings: no thunk memory");
        return;
    };
    // SAFETY: image and thunk are mapped and writable.
    let image =
        unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, image_size as usize) };
    let thunk = unsafe { std::slice::from_raw_parts_mut(thunk_addr as *mut u8, 4096) };
    let patched = patch_null_binding_handler_in(image, image_base, thunk, thunk_addr);
    if patched == 0 {
        println!("Shader bindings: null handler call site not found");
    }
}

// ---------------------------------------------------------------------------
// 5. patch_job_sleep (BB_JOB_SLEEP, BB_JOB_SLEEP_MS)
// ---------------------------------------------------------------------------

struct JobSleepSite {
    name: &'static str,
    pattern: &'static str,
    offset: usize,
    original: &'static [u8],
    replacement: &'static [u8],
}

const JOB_SLEEP_BUILDS: [[JobSleepSite; 3]; 2] = [
    [
        JobSleepSite {
            name: "worker loop",
            pattern: "4d8d7001 807f5900 74?? 4981f8e8030000 7c??",
            offset: 8,
            original: &[0x74],
            replacement: &[0x90, 0x90],
        },
        JobSleepSite {
            name: "re-check before waiting",
            pattern: "498b07 80785900 74?? 4889c7 4883ef80",
            offset: 7,
            original: &[0x74],
            replacement: &[0x90, 0x90],
        },
        JobSleepSite {
            name: "job submission wakes them",
            pattern: "80785900 0f84????0000 4883c060",
            offset: 4,
            original: &[0x0f, 0x84],
            replacement: &[0x66, 0x0f, 0x1f, 0x44, 0x00, 0x00],
        },
    ],
    [
        JobSleepSite {
            name: "worker loop",
            pattern: "4d8d7001 807f5900 74?? 4981f8e8030000 7c??",
            offset: 8,
            original: &[0x74],
            replacement: &[0x90, 0x90],
        },
        JobSleepSite {
            name: "re-check before waiting",
            pattern: "498b4500 80785900 74?? 4889c7 4883ef80",
            offset: 8,
            original: &[0x74],
            replacement: &[0x90, 0x90],
        },
        JobSleepSite {
            name: "job submission wakes them",
            pattern: "807f5900 74?? 4883c760 beffffffff",
            offset: 4,
            original: &[0x74],
            replacement: &[0x90, 0x90],
        },
    ],
];

fn patch_job_sleep_in(image: &mut [u8], sleep_ms: i32) -> bool {
    for (b_idx, build) in JOB_SLEEP_BUILDS.iter().enumerate() {
        let mut sites = [0usize; 3];
        let mut matched_all = true;
        let mut missing_name = "";
        for (i, site) in build.iter().enumerate() {
            let found = find_unique_pattern(image, site.pattern).filter(|&at| {
                let off = at + site.offset;
                off + site.replacement.len() <= image.len()
                    && image[off..off + site.original.len()] == *site.original
            });
            match found {
                Some(at) => sites[i] = at,
                None => {
                    matched_all = false;
                    missing_name = site.name;
                    break;
                }
            }
        }
        if !matched_all {
            if b_idx + 1 < JOB_SLEEP_BUILDS.len() {
                continue;
            }
            println!("Job workers: {missing_name} not found, idle workers keep spinning");
            return false;
        }
        for (i, site) in build.iter().enumerate() {
            let off = sites[i] + site.offset;
            image[off..off + site.replacement.len()].copy_from_slice(site.replacement);
            println!(
                "Job workers: {} at {off:#x} (idle workers sleep)",
                site.name
            );
        }
        let wait_off = sites[1] + build[1].offset + 13;
        if wait_off + 5 <= image.len() && image[wait_off] == 0xba {
            let wait_value = i32::from_le_bytes([
                image[wait_off + 1],
                image[wait_off + 2],
                image[wait_off + 3],
                image[wait_off + 4],
            ]);
            if (1..128).contains(&sleep_ms) && wait_value == 10 {
                image[wait_off + 1..wait_off + 5].copy_from_slice(&sleep_ms.to_le_bytes());
            } else if (1..128).contains(&sleep_ms) && wait_value == 10_000 {
                image[wait_off + 1..wait_off + 5].copy_from_slice(&(sleep_ms * 1000).to_le_bytes());
            }
            if wait_value == 10 || wait_value == 10_000 {
                let effective = if (1..128).contains(&sleep_ms) {
                    sleep_ms
                } else {
                    10
                };
                println!(
                    "Job workers: idle wait {effective} ms (the game's: 10 ms; BB_JOB_SLEEP_MS)"
                );
            } else {
                println!("Job workers: idle wait not found at {wait_off:#x}, left at the game's");
            }
        }
        return true;
    }
    false
}

unsafe fn patch_job_sleep(image_base: u64, image_size: u64) {
    let env = std::env::var("BB_JOB_SLEEP").ok();
    if matches!(env.as_deref(), Some(v) if v.starts_with('0')) {
        println!("Job workers: spin while idle (BB_JOB_SLEEP=0)");
        return;
    }
    if cfg!(windows) && env.is_none() && hardware_threads() > 12 {
        println!(
            "Job workers: spin while idle ({} hardware threads)",
            hardware_threads()
        );
        return;
    }
    let sleep_ms = std::env::var("BB_JOB_SLEEP_MS")
        .ok()
        .and_then(|s| s.parse::<i32>().ok())
        .unwrap_or(1);
    // SAFETY: caller guarantees `[image_base, image_base + image_size)` is mapped and writable.
    let image =
        unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, image_size as usize) };
    let _ = patch_job_sleep_in(image, sleep_ms);
}

// ---------------------------------------------------------------------------
// 6. patch_job_descriptor_guard (BB_JOB_GUARD)
// ---------------------------------------------------------------------------

struct JobDescriptorBuild {
    game: &'static str,
    version: &'static str,
    loads: &'static str,
    cave: &'static str,
    jump: &'static [u8],
    stub: &'static [u8],
    distance: isize,
}

const JOB_DESCRIPTOR_BUILDS: [JobDescriptorBuild; 6] = [
    JobDescriptorBuild {
        game: "U1",
        version: "1.02",
        loads: "49c7424800000000488b05a4b6b80049894210498b4208488b4820",
        cave: "488b05efe6a9004885c07427488d3d2ce91e00488d35c4e7",
        jump: &[
            0x49, 0xc7, 0x42, 0x48, 0x00, 0x00, 0x00, 0x00, 0x48, 0x8b, 0x05, 0xa4, 0xb6, 0xb8,
            0x00, 0x49, 0x89, 0x42, 0x10, 0xe9, 0xff, 0x0a, 0x00, 0x00, 0x90, 0x90, 0x90,
        ],
        stub: &[
            0xcd, 0x41, 0x49, 0x8b, 0x42, 0x08, 0x48, 0x85, 0xc0, 0x0f, 0x84, 0x9a, 0xff, 0xff,
            0xff, 0x48, 0x8b, 0x48, 0x20, 0xe9, 0xee, 0xf4, 0xff, 0xff,
        ],
        distance: 0xb15,
    },
    JobDescriptorBuild {
        game: "U2",
        version: "1.02",
        loads: "49c7424800000000488b0514e4940049894210498b4208488b4820",
        cave: "488b05618484004885c07427488d3dfa731800488d35ef71",
        jump: &[
            0x49, 0xc7, 0x42, 0x48, 0x00, 0x00, 0x00, 0x00, 0x48, 0x8b, 0x05, 0x14, 0xe4, 0x94,
            0x00, 0x49, 0x89, 0x42, 0x10, 0xe9, 0xfd, 0x0a, 0x00, 0x00, 0x90, 0x90, 0x90,
        ],
        stub: &[
            0xcd, 0x41, 0x49, 0x8b, 0x42, 0x08, 0x48, 0x85, 0xc0, 0x0f, 0x84, 0x9a, 0xff, 0xff,
            0xff, 0x48, 0x8b, 0x48, 0x20, 0xe9, 0xf0, 0xf4, 0xff, 0xff,
        ],
        distance: 0xb13,
    },
    JobDescriptorBuild {
        game: "U3",
        version: "1.02",
        loads: "49c7424800000000488b05c4c3d60049894210498b4208488b4820",
        cave: "488b05418dc6004885c07427488d3d08414f00488d35fd3e",
        jump: &[
            0x49, 0xc7, 0x42, 0x48, 0x00, 0x00, 0x00, 0x00, 0x48, 0x8b, 0x05, 0xc4, 0xc3, 0xd6,
            0x00, 0x49, 0x89, 0x42, 0x10, 0xe9, 0xfd, 0x0a, 0x00, 0x00, 0x90, 0x90, 0x90,
        ],
        stub: &[
            0xcd, 0x41, 0x49, 0x8b, 0x42, 0x08, 0x48, 0x85, 0xc0, 0x0f, 0x84, 0x9a, 0xff, 0xff,
            0xff, 0x48, 0x8b, 0x48, 0x20, 0xe9, 0xf0, 0xf4, 0xff, 0xff,
        ],
        distance: 0xb13,
    },
    JobDescriptorBuild {
        game: "U1",
        version: "1.00",
        loads: "48895348e870dcf0ff48894310488b4308488b4820",
        cave: "e85866e7ff4885c07427488d3dd8d03200488d35fad03200",
        jump: &[
            0x48, 0x89, 0x53, 0x48, 0xe8, 0x70, 0xdc, 0xf0, 0xff, 0x48, 0x89, 0x43, 0x10, 0xe9,
            0x8c, 0x05, 0x00, 0x00, 0x90, 0x90, 0x90,
        ],
        stub: &[
            0xcd, 0x41, 0x48, 0x8b, 0x43, 0x08, 0x48, 0x85, 0xc0, 0x0f, 0x84, 0xc8, 0xfb, 0xff,
            0xff, 0x48, 0x8b, 0x48, 0x20, 0xe9, 0x61, 0xfa, 0xff, 0xff,
        ],
        distance: 0x59c,
    },
    JobDescriptorBuild {
        game: "U2",
        version: "1.00",
        loads: "48895348e8109ef0ff48894310488b4308488b4820",
        cave: "e858d6e6ff4885c07427488d3df8fd5600488d351afe5600",
        jump: &[
            0x48, 0x89, 0x53, 0x48, 0xe8, 0x10, 0x9e, 0xf0, 0xff, 0x48, 0x89, 0x43, 0x10, 0xe9,
            0x9c, 0x05, 0x00, 0x00, 0x90, 0x90, 0x90,
        ],
        stub: &[
            0xcd, 0x41, 0x48, 0x8b, 0x43, 0x08, 0x48, 0x85, 0xc0, 0x0f, 0x84, 0xb8, 0xfb, 0xff,
            0xff, 0x48, 0x8b, 0x48, 0x20, 0xe9, 0x51, 0xfa, 0xff, 0xff,
        ],
        distance: 0x5ac,
    },
    JobDescriptorBuild {
        game: "U3",
        version: "1.00",
        loads: "48895348e8306cf0ff48894310488b4308488b4820",
        cave: "e8c824e7ff4885c07427488d3dd8df9c00488d35fadf9c00",
        jump: &[
            0x48, 0x89, 0x53, 0x48, 0xe8, 0x30, 0x6c, 0xf0, 0xff, 0x48, 0x89, 0x43, 0x10, 0xe9,
            0x8c, 0x05, 0x00, 0x00, 0x90, 0x90, 0x90,
        ],
        stub: &[
            0xcd, 0x41, 0x48, 0x8b, 0x43, 0x08, 0x48, 0x85, 0xc0, 0x0f, 0x84, 0xc8, 0xfb, 0xff,
            0xff, 0x48, 0x8b, 0x48, 0x20, 0xe9, 0x61, 0xfa, 0xff, 0xff,
        ],
        distance: 0x59c,
    },
];

fn patch_job_descriptor_guard_in(image: &mut [u8]) -> bool {
    for b in &JOB_DESCRIPTOR_BUILDS {
        let Some(loads) = find_unique_pattern(image, b.loads) else {
            continue;
        };
        let Some(cave) = find_unique_pattern(image, b.cave) else {
            println!(
                "Job descriptor guard: {} {} loads found, its stub site not where expected; not patched",
                b.game, b.version
            );
            return false;
        };
        if (cave as isize) - (loads as isize) != b.distance {
            println!(
                "Job descriptor guard: {} {} loads found, its stub site not where expected; not patched",
                b.game, b.version
            );
            return false;
        }
        image[cave..cave + b.stub.len()].copy_from_slice(b.stub);
        image[loads..loads + b.jump.len()].copy_from_slice(b.jump);
        println!(
            "Job descriptor guard: {} {} job runner skips a job without its descriptor ({loads:#x}, stub {cave:#x})",
            b.game, b.version
        );
        return true;
    }
    false
}

unsafe fn patch_job_descriptor_guard(image_base: u64, image_size: u64) {
    if !env_enabled_default_on("BB_JOB_GUARD") {
        return;
    }
    // SAFETY: caller guarantees `[image_base, image_base + image_size)` is mapped and writable.
    let image =
        unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, image_size as usize) };
    let _ = patch_job_descriptor_guard_in(image);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hex_bytes(s: &str) -> Vec<u8> {
        let (b, _) = parse_pattern(s).expect("valid hex");
        b
    }

    #[test]
    fn collection_skip_patches_jump_and_emits_once_thunk() {
        let mut image = vec![0xccu8; 0x2000];
        let u1_off = 0x400usize;
        let col_off = u1_off + 0x2b0;
        image[u1_off..u1_off + OPEN_U1_PROLOGUE.len()].copy_from_slice(&OPEN_U1_PROLOGUE);

        let decide_off = 0x1000usize;
        let mut decide = hex_bytes(COLLECTION_DECIDE_PATTERN);
        // Set jmp rel32 at decide[39..44] to point to `col_off`.
        let rel = (col_off as i32) - ((decide_off + 44) as i32);
        decide[40..44].copy_from_slice(&rel.to_le_bytes());
        image[decide_off..decide_off + decide.len()].copy_from_slice(&decide);

        let mut thunk = [0u8; 64];
        let base = 0x1000_0000u64;
        let thunk_addr = base + 0x4000;
        assert!(patch_collection_skip_in(
            &mut image, base, &mut thunk, thunk_addr
        ));
        assert_eq!(thunk[32], 1, "one-shot flag initialized to 1");
        let patched_rel =
            i32::from_le_bytes(image[decide_off + 40..decide_off + 44].try_into().unwrap());
        assert_eq!(
            (base + (decide_off as u64) + 44).wrapping_add(i64::from(patched_rel) as u64),
            thunk_addr
        );
    }

    #[test]
    fn u1_sticky_step_scales_sticky_settle_and_damping_at_120fps() {
        let mut omega = 0.1f32;
        let mut speed = 0.1f32;
        let mut stop = 10u32;
        let mut crawl = 30u32;
        let mut damp_v = 0.9998f32;
        let mut damp_w = 0.9998f32;

        U1_STICKY_OMEGA0.store(omega.to_bits(), Ordering::Relaxed);
        U1_STICKY_SPEED0.store(speed.to_bits(), Ordering::Relaxed);
        U1_STICKY_OMEGA_PTR.store((&raw mut omega) as usize, Ordering::Release);
        U1_STICKY_SPEED_PTR.store((&raw mut speed) as usize, Ordering::Release);
        U1_SETTLE_STOP0.store(stop, Ordering::Relaxed);
        U1_SETTLE_CRAWL0.store(crawl, Ordering::Relaxed);
        U1_SETTLE_STOP_PTR.store((&raw mut stop) as usize, Ordering::Release);
        U1_SETTLE_CRAWL_PTR.store((&raw mut crawl) as usize, Ordering::Release);
        U1_DAMP_V0.store(damp_v.to_bits(), Ordering::Relaxed);
        U1_DAMP_W0.store(damp_w.to_bits(), Ordering::Relaxed);
        U1_DAMP_V_PTR.store((&raw mut damp_v) as usize, Ordering::Release);
        U1_DAMP_W_PTR.store((&raw mut damp_w) as usize, Ordering::Release);

        // 120 FPS (dt = 1/120 s -> scale = 0.5).
        u1_sticky_step(1.0 / 120.0);
        assert!((omega - 0.05).abs() < 1e-6);
        assert!((speed - 0.05).abs() < 1e-6);
        assert_eq!(stop, 20);
        assert_eq!(crawl, 60);
        assert!((damp_v - 0.9998f32.sqrt()).abs() < 1e-6);
        assert!((damp_w - 0.9998f32.sqrt()).abs() < 1e-6);

        // Clear pointers so other tests do not touch stack locals.
        U1_STICKY_OMEGA_PTR.store(0, Ordering::Release);
        U1_SETTLE_STOP_PTR.store(0, Ordering::Release);
        U1_DAMP_W_PTR.store(0, Ordering::Release);
    }

    #[test]
    fn job_lock_wait_patches_eu_and_us_variants() {
        let mut eu_img = vec![0x90u8; 0x200];
        let eu_pat = hex_bytes(
            "488b7b20 4c89fe 4489f2 e800000000 84c0 7510 4584e4 7420 0f1f440000 4889df 4c89fe 4489f2 e800000000",
        );
        eu_img[0x40..0x40 + eu_pat.len()].copy_from_slice(&eu_pat);
        let mut thunk = [0u8; 256];
        let res = patch_job_lock_wait_eu_in(&mut eu_img, 0x2000_0000, &mut thunk, 0x2000_1000);
        assert!(res.is_some());
        assert_eq!(eu_img[0x40 + 19], 0xe9);

        let mut us_img = vec![0x90u8; 0x300];
        let us_pat = hex_bytes(
            "498b4f20 83fb01 7505 4c39f1 0f9ec1 eb07 85db 7505 4c39f1 0f94c1 84c9 7510 84c0 7420 \
             662e0f1f840000000000 4c89ff 4c89f6 89da e800000000",
        );
        let try_pat = hex_bytes("83fa01 7507 4839f7 0f9ec0 c3 85d2 7507 4839f7 0f94c0 c3");
        us_img[0x40..0x40 + us_pat.len()].copy_from_slice(&us_pat);
        us_img[0x180..0x180 + try_pat.len()].copy_from_slice(&try_pat);
        let res_us = patch_job_lock_wait_us_in(&mut us_img, 0x2000_0000, &mut thunk, 0x2000_1000);
        assert_eq!(res_us, Some((0x40, 0x2000_0180)));
        assert_eq!(us_img[0x40 + 31], 0xe9);
        assert!(us_img[0x40 + 36..0x40 + 45].iter().all(|&b| b == 0x90));
    }

    #[test]
    fn null_binding_handler_patches_both_102_and_100_sites() {
        let mut image = vec![0xccu8; 0x200];
        let s1 = 0x20usize;
        image[s1..s1 + 17].copy_from_slice(&NULL_BINDING_HEAD);
        image[s1 + 17..s1 + 22].copy_from_slice(NULL_BINDING_VARIANTS[0].tail);

        let s2 = 0x80usize;
        image[s2..s2 + 17].copy_from_slice(&NULL_BINDING_HEAD);
        image[s2 + 17..s2 + 23].copy_from_slice(NULL_BINDING_VARIANTS[1].tail);

        let mut thunk = [0u8; 128];
        let n = patch_null_binding_handler_in(&mut image, 0x3000_0000, &mut thunk, 0x3000_1000);
        assert_eq!(n, 2);
        assert_eq!(image[s1 + 17], 0xe8);
        assert_eq!(image[s2 + 17], 0xe8);
        assert_eq!(image[s2 + 22], 0x90);
        assert_eq!(&thunk[..11], NULL_BINDING_VARIANTS[0].guard);
        assert_eq!(&thunk[16..28], NULL_BINDING_VARIANTS[1].guard);
    }

    #[test]
    fn job_sleep_patches_all_three_sites_and_timeout_ms_or_us() {
        let mut image = vec![0x90u8; 0x400];
        let p0 = hex_bytes("4d8d7001 807f5900 7410 4981f8e8030000 7c08");
        let p1 = hex_bytes("498b07 80785900 7412 4889c7 4883ef80");
        let p2 = hex_bytes("80785900 0f8412340000 4883c060");
        image[0x20..0x20 + p0.len()].copy_from_slice(&p0);
        image[0x100..0x100 + p1.len()].copy_from_slice(&p1);
        // mov edx, 10000 at 0x100 + 7 + 13
        let wait_off = 0x100 + 7 + 13;
        image[wait_off] = 0xba;
        image[wait_off + 1..wait_off + 5].copy_from_slice(&10_000i32.to_le_bytes());
        image[0x200..0x200 + p2.len()].copy_from_slice(&p2);

        assert!(patch_job_sleep_in(&mut image, 2));
        assert_eq!(&image[0x20 + 8..0x20 + 10], &[0x90, 0x90]);
        assert_eq!(&image[0x100 + 7..0x100 + 9], &[0x90, 0x90]);
        assert_eq!(
            &image[0x200 + 4..0x200 + 10],
            &[0x66, 0x0f, 0x1f, 0x44, 0x00, 0x00]
        );
        assert_eq!(
            i32::from_le_bytes(image[wait_off + 1..wait_off + 5].try_into().unwrap()),
            2000
        );
    }

    #[test]
    fn job_descriptor_guard_patches_matching_distance_and_rejects_mismatch() {
        let b = &JOB_DESCRIPTOR_BUILDS[0];
        let loads = hex_bytes(b.loads);
        let cave = hex_bytes(b.cave);

        let mut bad = vec![0xccu8; 0x1000];
        bad[0x100..0x100 + loads.len()].copy_from_slice(&loads);
        bad[0x200..0x200 + cave.len()].copy_from_slice(&cave);
        assert!(!patch_job_descriptor_guard_in(&mut bad));

        let mut good = vec![0xccu8; 0x1000];
        let loads_at = 0x100usize;
        let cave_at = (loads_at as isize + b.distance) as usize;
        good[loads_at..loads_at + loads.len()].copy_from_slice(&loads);
        good[cave_at..cave_at + cave.len()].copy_from_slice(&cave);
        assert!(patch_job_descriptor_guard_in(&mut good));
        assert_eq!(&good[loads_at..loads_at + b.jump.len()], b.jump);
        assert_eq!(&good[cave_at..cave_at + b.stub.len()], b.stub);
    }
}
