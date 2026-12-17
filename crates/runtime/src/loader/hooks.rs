//! Teaching guide — What it does: Guest hook/patch thunks, TCB load rewriting, and rel32-reachable thunk allocation for [`super`] (moving)...
//! How it fits: Called by crates/runtime/src/loader.rs; coordinates with patch_util, super.
//! What to read next: crates/runtime/src/bin/uncharted-run.rs and gpu/bbgpu.h.
//!
//! Guest hook/patch thunks, TCB load rewriting, and rel32-reachable thunk allocation for
//! [`super`] (moving `src/probe.c`'s patching helpers into Rust for 3.17).

use super::{convoy_sink_enabled, find_pattern, Segment, CONVOY_SINK_PATCH, CONVOY_SINK_PATTERN};
use crate::patch_util::{host, write_code};
use iced_x86::{Code, Decoder, DecoderOptions, MemorySize, Mnemonic, OpKind, Register};
use std::ffi::CStr;
use std::sync::atomic::Ordering;

/// Allocates `size` bytes of RWX thunk memory within `+-2 GiB` of `[image_base, image_base + image_size)`.
pub fn near_image_memory(image_base: u64, image_size: u64, size: usize) -> Option<u64> {
    let page_mask = 0xfffu64;
    let end_of_image = (image_size.max(1) + page_mask) & !page_mask;
    let base = (image_base + end_of_image + (32u64 << 20) + 0xffff) & !0xffffu64;
    let max_step = 1900u64 << 20;
    let mut step = 0u64;
    while step < max_step {
        if let Some(addr) = host::map(base + step, size, true) {
            return Some(addr);
        }
        if image_base > step + (2u64 << 20) {
            let below = (image_base - step - (2u64 << 20)) & !0xffffu64;
            if below != 0 {
                if let Some(addr) = host::map(below, size, true) {
                    return Some(addr);
                }
            }
        }
        step += 1u64 << 16;
    }
    None
}

/// Rewrites `mov rax, gs:[0]` (`65 48 8b 04 25 00 00 00 00`) in executable segments to read
/// `gs:[displacement]` (used on Windows where `displacement` is the TEB `TlsSlots` offset).
///
/// # Safety
/// Every executable segment `[image_base + seg.address, +seg.size)` must be mapped and writable.
pub unsafe fn patch_tcb_loads(image_base: u64, segments: &[Segment], displacement: u32) -> u64 {
    const LOAD: [u8; 9] = [0x65, 0x48, 0x8b, 0x04, 0x25, 0, 0, 0, 0];
    let disp_bytes = displacement.to_le_bytes();
    let mut patched = 0u64;
    for seg in segments {
        if (seg.flags & 1) == 0 || (seg.size as usize) < LOAD.len() {
            continue;
        }
        // SAFETY: caller guarantees the segment is mapped and writable.
        let bytes = unsafe {
            std::slice::from_raw_parts_mut((image_base + seg.address) as *mut u8, seg.size as usize)
        };
        let mut i = 0;
        while i + LOAD.len() <= bytes.len() {
            if bytes[i..i + LOAD.len()] == LOAD {
                bytes[i + 5..i + 9].copy_from_slice(&disp_bytes);
                patched += 1;
                i += LOAD.len();
            } else {
                i += 1;
            }
        }
    }
    patched
}

/// Returns the byte length of whole instructions (>= 5, <= 16) at the start of `code` when it
/// begins with a standard frame-pointer prologue (`push rbp; mov rbp, rsp`), or `0` otherwise.
pub fn prologue_bytes(code: &[u8]) -> usize {
    if code.len() < 5 || code[..4] != [0x55, 0x48, 0x89, 0xe5] {
        return 0;
    }
    let mut decoder = Decoder::with_ip(64, code, 0, DecoderOptions::NONE);
    let mut total = 0usize;
    while decoder.can_decode() && total < 5 {
        let instr = decoder.decode();
        if instr.is_invalid() {
            return 0;
        }
        total += instr.len();
        if total > 16 {
            return 0;
        }
    }
    if total >= 5 {
        total
    } else {
        0
    }
}

/// Emits a `RuntimeGuestCallback` thunk at `thunk` for `site` (`f = image_base + offset`) and
/// patches `site` with a `jmp rel32` + `nop`s. Returns the aligned byte size consumed in `thunk`.
///
/// # Safety
/// `thunk` must have at least 320 writable+executable bytes within `+-2 GiB` of `site`, and
/// `site` must have `moved >= 5` writable+executable bytes.
pub unsafe fn emit_callback_thunk(
    thunk: u64,
    site: u64,
    image_base: u64,
    moved: usize,
    callback: usize,
) -> usize {
    debug_assert!(moved >= 5);
    let mut k = 0usize;
    let mut buf = [0u8; 320];

    // Skip the System V 128-byte red zone (`lea rsp, [rsp - 128]`), then save flags +
    // volatile/callee-saved GPRs in `RuntimeGuestRegs` order.
    const SAVE: [u8; 41] = [
        0x48, 0x8d, 0xa4, 0x24, 0x80, 0xff, 0xff, 0xff, 0x9c, 0x50, 0x51, 0x52, 0x41, 0x50, 0x41,
        0x51, 0x41, 0x52, 0x41, 0x53, 0x53, 0x41, 0x54, 0x41, 0x55, 0x41, 0x57, 0x48, 0x89, 0xe3,
        0x48, 0x83, 0xe4, 0xf0, 0x48, 0x81, 0xec, 0xb0, 0x00, 0x00, 0x00,
    ];
    buf[k..k + SAVE.len()].copy_from_slice(&SAVE);
    k += SAVE.len();

    for x in 0..8u32 {
        let disp = (0x30u32 + 16 * x).to_le_bytes();
        buf[k] = 0xf3;
        buf[k + 1] = 0x0f;
        buf[k + 2] = 0x7f;
        buf[k + 3] = 0x84 | ((x as u8) << 3);
        buf[k + 4] = 0x24;
        buf[k + 5..k + 9].copy_from_slice(&disp);
        k += 9;
    }

    // Win64 ABI args: rcx=rdi, rdx=rsi, r8=image_base, r9=r14, [rsp+0x20]=rbx (regs).
    buf[k..k + 6].copy_from_slice(&[0x48, 0x89, 0xf9, 0x48, 0x89, 0xf2]);
    k += 6;
    buf[k..k + 2].copy_from_slice(&[0x49, 0xb8]);
    buf[k + 2..k + 10].copy_from_slice(&image_base.to_le_bytes());
    k += 10;
    buf[k..k + 8].copy_from_slice(&[0x4d, 0x89, 0xf1, 0x48, 0x89, 0x5c, 0x24, 0x20]);
    k += 8;
    buf[k..k + 2].copy_from_slice(&[0x48, 0xb8]);
    buf[k + 2..k + 10].copy_from_slice(&(callback as u64).to_le_bytes());
    k += 10;
    buf[k..k + 2].copy_from_slice(&[0xff, 0xd0]);
    k += 2;

    for x in 0..8u32 {
        let disp = (0x30u32 + 16 * x).to_le_bytes();
        buf[k] = 0xf3;
        buf[k + 1] = 0x0f;
        buf[k + 2] = 0x6f;
        buf[k + 3] = 0x84 | ((x as u8) << 3);
        buf[k + 4] = 0x24;
        buf[k + 5..k + 9].copy_from_slice(&disp);
        k += 9;
    }

    const RESTORE: [u8; 30] = [
        0x48, 0x89, 0xdc, 0x41, 0x5f, 0x41, 0x5d, 0x41, 0x5c, 0x5b, 0x41, 0x5b, 0x41, 0x5a, 0x41,
        0x59, 0x41, 0x58, 0x5a, 0x59, 0x58, 0x9d, 0x48, 0x8d, 0xa4, 0x24, 0x80, 0x00, 0x00, 0x00,
    ];
    buf[k..k + RESTORE.len()].copy_from_slice(&RESTORE);
    k += RESTORE.len();

    // SAFETY: `site` is readable for `moved` bytes.
    let moved_bytes = unsafe { std::slice::from_raw_parts(site as *const u8, moved) };
    buf[k..k + moved].copy_from_slice(moved_bytes);
    k += moved;

    let Ok(back) = i32::try_from((site + moved as u64) as i64 - (thunk + k as u64 + 5) as i64)
    else {
        return 0;
    };
    let Ok(to) = i32::try_from(thunk as i64 - (site + 5) as i64) else {
        return 0;
    };
    buf[k] = 0xe9;
    buf[k + 1..k + 5].copy_from_slice(&back.to_le_bytes());
    k += 5;

    write_code(thunk, &buf[..k]);
    // SAFETY: `site` is writable for `moved >= 5` bytes.
    unsafe {
        let dst = std::slice::from_raw_parts_mut(site as *mut u8, moved);
        dst[0] = 0xe9;
        dst[1..5].copy_from_slice(&to.to_le_bytes());
        dst[5..].fill(0x90);
    }

    (k + 15) & !15
}

/// Installs `runtime_guest_callbacks` into executable segments of the guest image.
///
/// # Safety
/// All executable segments in `segments` at `image_base` must be mapped and writable.
pub unsafe fn install_game_callbacks(image_base: u64, image_size: u64, segments: &[Segment]) {
    if std::env::var("BB_CALLBACKS").is_ok_and(|v| v.starts_with('0')) {
        println!("Callbacks: disabled (BB_CALLBACKS=0)");
        return;
    }
    let skip = std::env::var("BB_CALLBACKS_SKIP").ok();

    let mut count = 0usize;
    let ptr = crate::pad::hooks::runtime_guest_callbacks(&mut count);
    if count == 0 || ptr.is_null() {
        return;
    }
    // SAFETY: `runtime_guest_callbacks` returns a valid static slice of `count` entries.
    let callbacks = unsafe { std::slice::from_raw_parts(ptr, count) };

    let thunk_bytes = count * 320;
    let mut thunks: Option<u64> = None;
    let mut thunk_failed = false;
    let mut used = 0usize;
    let mut installed = vec![false; count];
    let mut hook_offsets = Vec::with_capacity(count);

    for (i, c) in callbacks.iter().enumerate() {
        // SAFETY: `name` and `pattern` are static NUL-terminated C strings.
        let name = unsafe { CStr::from_ptr(c.name) }.to_string_lossy();
        if skip
            .as_deref()
            .filter(|s| !s.is_empty())
            .is_some_and(|s| name.contains(s))
        {
            continue;
        }
        let pattern = unsafe { CStr::from_ptr(c.pattern) }.to_string_lossy();
        let mut found: Option<u64> = None;
        let mut matches = 0usize;
        for seg in segments {
            if (seg.flags & 1) == 0 {
                continue;
            }
            // SAFETY: caller guarantees executable segments are mapped.
            let hay = unsafe {
                std::slice::from_raw_parts(
                    (image_base + seg.address) as *const u8,
                    seg.size as usize,
                )
            };
            if let Ok(hits) = find_pattern(hay, &pattern) {
                for hit in hits {
                    if matches == 0 {
                        found = Some(seg.address + hit as u64);
                    }
                    matches += 1;
                }
            }
        }
        if matches > 1 {
            println!("Callbacks: {name}: {matches} matches, not installed");
            continue;
        }
        let Some(base_offset) = found else {
            continue;
        };
        let offset = base_offset + c.skip as u64;
        if hook_offsets.contains(&offset) {
            continue;
        }
        hook_offsets.push(offset);

        if c.callback.is_none() {
            if !c.patch.is_null() && c.moved > 0 {
                // SAFETY: `patch` has `c.moved` bytes and `image_base + offset` is writable.
                unsafe {
                    std::ptr::copy_nonoverlapping(
                        c.patch,
                        (image_base + offset) as *mut u8,
                        c.moved,
                    );
                }
                installed[i] = true;
                println!("Callbacks: {name} at {offset:#x} (patch)");
            }
            continue;
        }

        if thunks.is_none() && !thunk_failed {
            thunks = near_image_memory(image_base, image_size, thunk_bytes);
            if thunks.is_none() {
                println!(
                    "Callbacks: no thunk memory near the image: {name} and the ones after it not installed"
                );
                thunk_failed = true;
            }
        }
        let Some(thunk_base) = thunks else {
            continue;
        };
        if used + 320 > thunk_bytes {
            println!("Callbacks: thunk memory full at {name}, the rest not installed");
            break;
        }
        let cb = c.callback.unwrap() as usize;
        // SAFETY: `thunk_base + used` has 320 bytes and `image_base + offset` has `c.moved` bytes.
        let step = unsafe {
            emit_callback_thunk(
                thunk_base + used as u64,
                image_base + offset,
                image_base,
                c.moved,
                cb,
            )
        };
        if step == 0 {
            println!("Callbacks: {name}: thunk out of rel32 range, not installed");
            continue;
        }
        used += step;
        installed[i] = true;
        if name.contains("(raw mouse)") {
            crate::pad::hooks::runtime_raw_mouse_hooks.store(1, Ordering::Relaxed);
        }
        if name.contains("follow camera") {
            crate::benchmark_run::uncharted_benchmark_require_gameplay();
        }
        println!("Callbacks: {name} at {offset:#x}");
    }
}

/// Applies the U2 chapter 21 convoy sink patch across executable segments of a loaded guest image
/// (`BB_CONVOY_SINK=0` disables).
///
/// # Safety
/// Every executable segment `[image_base + seg.address, +seg.size)` must be mapped and writable.
pub unsafe fn patch_u2_convoy_sink_segments(image_base: u64, segments: &[Segment]) -> Option<u64> {
    if !convoy_sink_enabled() {
        return None;
    }
    let mut match_seg: Option<(usize, usize)> = None;
    let mut total_hits = 0usize;
    for (idx, seg) in segments.iter().enumerate() {
        if (seg.flags & 1) == 0 {
            continue;
        }
        // SAFETY: caller guarantees executable segments are mapped.
        let hay = unsafe {
            std::slice::from_raw_parts((image_base + seg.address) as *const u8, seg.size as usize)
        };
        if let Ok(hits) = find_pattern(hay, CONVOY_SINK_PATTERN) {
            total_hits += hits.len();
            if total_hits > 1 {
                return None;
            }
            if let Some(&hit) = hits.first() {
                match_seg = Some((idx, hit));
            }
        }
    }
    let (seg_idx, hit) = match_seg?;
    let seg = &segments[seg_idx];
    let patch_offset = seg.address + hit as u64 + 1;
    // SAFETY: caller guarantees executable segments are mapped and writable.
    let dst = unsafe {
        std::slice::from_raw_parts_mut(
            (image_base + patch_offset) as *mut u8,
            CONVOY_SINK_PATCH.len(),
        )
    };
    dst.copy_from_slice(&CONVOY_SINK_PATCH);
    println!("Convoy sink: animation node flag uses only bit 0 of its bool ({patch_offset:#x})");
    Some(patch_offset)
}

const EOP_MESSAGE: &[u8] = b"GetRenderFrameParams(frameToFreeInstancesFor)->m_gfxEopTick\0";

/// Finds Naughty Dog's `FrameBegin` EOP tick assertion via its message and rewrites the
/// assertion branch to spin (`pause; jmp back`) while waiting for the GPU EOP tick.
/// Returns the number of patched sites.
pub fn patch_eop_tick_wait_in_slice(image: &mut [u8]) -> usize {
    let Some(text_offset) = image
        .windows(EOP_MESSAGE.len())
        .position(|w| w == EOP_MESSAGE)
    else {
        return 0;
    };

    const BASE: u64 = 0x1_0000_0000;
    let text_ip = BASE + text_offset as u64;
    let mut patched = 0usize;
    let mut at = 0usize;

    while at + 7 <= image.len() {
        // Quick byte filter for `lea reg, [rip+rel32]` (REX.W / REX.WR + 0x8d + mod=00 rm=101).
        if (image[at] & 0xfb) != 0x48 || image[at + 1] != 0x8d || (image[at + 2] & 0xc7) != 0x05 {
            at += 1;
            continue;
        }
        let lea_ip = BASE + at as u64;
        let mut lea_dec = Decoder::with_ip(64, &image[at..at + 7], lea_ip, DecoderOptions::NONE);
        let lea = lea_dec.decode();
        if lea.is_invalid()
            || lea.len() != 7
            || lea.mnemonic() != Mnemonic::Lea
            || lea.op_count() != 2
            || lea.op0_kind() != OpKind::Register
            || !lea.op0_register().is_gpr64()
            || !lea.is_ip_rel_memory_operand()
            || lea.ip_rel_memory_address() != text_ip
        {
            at += 1;
            continue;
        }

        // The assertion path ends in `int 0x41` (`cd 41`) shortly after the message load.
        let trap_limit = (at + 0x80).min(image.len().saturating_sub(1));
        let mut trap = None;
        let mut q = at + 7;
        while q < trap_limit {
            if image[q] == 0xcd && image[q + 1] == 0x41 {
                let mut trap_dec =
                    Decoder::with_ip(64, &image[q..q + 2], BASE + q as u64, DecoderOptions::NONE);
                let instr = trap_dec.decode();
                if !instr.is_invalid()
                    && instr.mnemonic() == Mnemonic::Int
                    && instr.len() == 2
                    && instr.immediate8() == 0x41
                {
                    trap = Some(q);
                    break;
                }
            }
            q += 1;
        }
        let Some(trap_off) = trap else {
            at += 1;
            continue;
        };

        // Up to 0x100 bytes before the trap: `cmp qword [base(+index*scale)+disp8/32], 0`
        // followed by a short or near `jne` past the trap or `je` to the assertion.
        let min_c = trap_off.saturating_sub(0x100).max(1);
        let mut c = trap_off.saturating_sub(2);
        while c >= min_c {
            if (image[c] & 0xf8) != 0x48 || image[c + 1] != 0x83 {
                c -= 1;
                continue;
            }
            let c_ip = BASE + c as u64;
            let mut dec = Decoder::with_ip(64, &image[c..], c_ip, DecoderOptions::NONE);
            let cmp = dec.decode();
            if cmp.is_invalid()
                || cmp.code() != Code::Cmp_rm64_imm8
                || cmp.op0_kind() != OpKind::Memory
                || cmp.memory_size() != MemorySize::UInt64
                || cmp.memory_base() == Register::None
                || cmp.is_ip_rel_memory_operand()
                || !matches!(cmp.memory_displ_size(), 1 | 4 | 8)
                || cmp.op1_kind() != OpKind::Immediate8to64
                || cmp.immediate8to64() != 0
            {
                c -= 1;
                continue;
            }

            if !dec.can_decode() {
                c -= 1;
                continue;
            }
            let j = dec.decode();
            if j.is_invalid()
                || !matches!(
                    j.code(),
                    Code::Jne_rel8_64 | Code::Je_rel8_64 | Code::Jne_rel32_64 | Code::Je_rel32_64
                )
                || !matches!(j.len(), 2 | 6)
                || j.op0_kind() != OpKind::NearBranch64
            {
                c -= 1;
                continue;
            }

            let is_jne = j.mnemonic() == Mnemonic::Jne;
            let target = j.near_branch64();
            let after = j.next_ip();
            let path = if is_jne { after } else { target };
            let trap_ip = BASE + trap_off as u64;
            if is_jne {
                if target <= trap_ip {
                    c -= 1;
                    continue;
                }
            } else if target <= c_ip {
                c -= 1;
                continue;
            }
            if path < c_ip || path + 7 > trap_ip + 2 {
                c -= 1;
                continue;
            }

            let path_off = (path - BASE) as usize;
            let back = (c as i64 - (path_off as i64 + 7)) as i32;
            image[path_off..path_off + 3].copy_from_slice(&[0xf3, 0x90, 0xe9]);
            image[path_off + 3..path_off + 7].copy_from_slice(&back.to_le_bytes());
            println!("Frame pacing: the EOP tick check at {c:#x} waits for the GPU");
            patched += 1;
            break;
        }
        at += 1;
    }

    if patched == 0 {
        println!("Frame pacing: EOP tick check not found");
    }
    patched
}

/// Applies [`patch_eop_tick_wait_in_slice`] to a mapped guest image `[image_base, image_base + image_size)`.
///
/// # Safety
/// `image_base` must be valid and writable for `image_size` bytes (or `image_size == 0`).
pub unsafe fn patch_eop_tick_wait(image_base: u64, image_size: u64) -> usize {
    if image_base == 0 || image_size == 0 {
        return 0;
    }
    let Ok(len) = usize::try_from(image_size) else {
        return 0;
    };
    // SAFETY: caller guarantees `[image_base, image_base + len)` is mapped and writable.
    let bytes = unsafe { std::slice::from_raw_parts_mut(image_base as *mut u8, len) };
    patch_eop_tick_wait_in_slice(bytes)
}

/// C-ABI entry point for tests: applies [`patch_eop_tick_wait_in_slice`] to `[image, image + image_size)`.
///
/// # Safety
/// `image` must be null or point to `image_size` mapped, writable bytes.
#[no_mangle]
pub unsafe extern "C" fn runtime_patch_eop_tick_wait(image: *mut u8, image_size: u64) {
    // SAFETY: caller guarantees `[image, image + image_size)` is mapped and writable.
    let _ = unsafe { patch_eop_tick_wait(image as u64, image_size) };
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    #[test]
    fn patch_tcb_loads_rewrites_executable_segments_only() {
        let mut exec = [0x90, 0x65, 0x48, 0x8b, 0x04, 0x25, 0, 0, 0, 0, 0xc3];
        let mut data = [0x65, 0x48, 0x8b, 0x04, 0x25, 0, 0, 0, 0];
        let base = exec.as_mut_ptr() as u64;
        let data_off = (data.as_mut_ptr() as u64).wrapping_sub(base);
        let segs = [
            Segment {
                address: 0,
                size: exec.len() as u64,
                flags: 1,
            },
            Segment {
                address: data_off,
                size: data.len() as u64,
                flags: 0,
            },
        ];
        // SAFETY: both buffers are valid for their segment lengths.
        let count = unsafe { patch_tcb_loads(base, &segs, 0x1488) };
        assert_eq!(count, 1);
        assert_eq!(&exec[6..10], &0x1488u32.to_le_bytes());
        assert_eq!(&data[5..9], &[0, 0, 0, 0]);
    }

    #[test]
    fn prologue_bytes_handles_common_frame_prologues() {
        // push rbp; mov rbp, rsp; push rbx (5 bytes)
        assert_eq!(prologue_bytes(&[0x55, 0x48, 0x89, 0xe5, 0x53, 0x90]), 5);
        // push rbp; mov rbp, rsp; push r12 (6 bytes)
        assert_eq!(
            prologue_bytes(&[0x55, 0x48, 0x89, 0xe5, 0x41, 0x54, 0x90]),
            6
        );
        // push rbp; mov rbp, rsp; sub rsp, 0x20 (8 bytes)
        assert_eq!(
            prologue_bytes(&[0x55, 0x48, 0x89, 0xe5, 0x48, 0x83, 0xec, 0x20]),
            8
        );
        assert_eq!(prologue_bytes(&[0x90, 0x90, 0x90, 0x90, 0x90]), 0);
    }

    static SEEN_ARG0: AtomicU64 = AtomicU64::new(0);
    static SEEN_BASE: AtomicU64 = AtomicU64::new(0);

    unsafe extern "win64" fn test_cb(rdi: u64, _rsi: u64, image: u64, _r14: u64, _regs: *const u8) {
        SEEN_ARG0.store(rdi, Ordering::Relaxed);
        SEEN_BASE.store(image, Ordering::Relaxed);
    }

    #[test]
    fn callback_thunk_calls_host_and_returns() {
        let code_mem = host::map(0x2_0000_0000, 4096, true).expect("map test code");
        // Function at code_mem: `mov rax, rdi; add rax, 1; ret` (8 bytes: 48 89 f8 48 83 c0 01 c3)
        let func = [0x48u8, 0x89, 0xf8, 0x48, 0x83, 0xc0, 0x01, 0xc3];
        write_code(code_mem, &func);
        let thunk = near_image_memory(code_mem, 4096, 4096).expect("near_image_memory");
        assert!(thunk.abs_diff(code_mem) < (2u64 << 30));

        // SAFETY: `thunk` and `code_mem` are RWX and within rel32 reach.
        let used = unsafe {
            emit_callback_thunk(
                thunk,
                code_mem,
                0x1234_5678,
                7,
                test_cb as *const () as usize,
            )
        };
        assert!(used > 0);

        // SAFETY: `code_mem` is a valid SysV function `fn(u64) -> u64`.
        let f: unsafe extern "sysv64" fn(u64) -> u64 =
            unsafe { std::mem::transmute(code_mem as usize) };
        let res = unsafe { f(41) };
        assert_eq!(res, 42);
        assert_eq!(SEEN_ARG0.load(Ordering::Relaxed), 41);
        assert_eq!(SEEN_BASE.load(Ordering::Relaxed), 0x1234_5678);
    }

    #[test]
    fn callback_thunk_preserves_red_zone_and_rejects_out_of_range_rel32() {
        let code_mem = host::map(0x2_0100_0000, 4096, true).expect("map test code");
        // Write 0xdeadbeef_cafebabe into `[rsp - 8]` (SysV red zone), then add/ret:
        //   48 b8 be ba fe ca ef be ad de  movabs rax, 0xdeadbeefcafebabe
        //   48 89 44 24 f8                 mov [rsp - 8], rax  (5 bytes -> hooked here)
        //   48 8b 44 24 f8                 mov rax, [rsp - 8]
        //   c3                             ret
        let func = [
            0x48u8, 0xb8, 0xbe, 0xba, 0xfe, 0xca, 0xef, 0xbe, 0xad, 0xde, 0x48, 0x89, 0x44, 0x24,
            0xf8, 0x48, 0x8b, 0x44, 0x24, 0xf8, 0xc3,
        ];
        write_code(code_mem, &func);
        let hook_site = code_mem + 10;
        let thunk = near_image_memory(code_mem, 4096, 4096).expect("near_image_memory");

        // Out-of-range rel32 (> 2 GiB) must return 0 without patching `hook_site`.
        let rejected = unsafe {
            emit_callback_thunk(
                code_mem + 0x9000_0000,
                hook_site,
                code_mem,
                5,
                test_cb as *const () as usize,
            )
        };
        assert_eq!(rejected, 0);

        let used = unsafe {
            emit_callback_thunk(thunk, hook_site, code_mem, 5, test_cb as *const () as usize)
        };
        assert!(used > 0);
        let f: unsafe extern "sysv64" fn() -> u64 =
            unsafe { std::mem::transmute(code_mem as usize) };
        assert_eq!(unsafe { f() }, 0xdead_beef_cafe_babe);
    }

    #[test]
    fn u2_convoy_sink_patches_unique_match_and_decodes_cleanly() {
        let original = [
            0x41u8, 0x8a, 0x4c, 0x24, // mov cl, [r12+0x11] (prefix up to +0x11)
            0x11, 0x8a, 0x90, 0x80, 0x00, 0x00, 0x00, 0xc0, 0xe1, 0x02, 0x80, 0xe2, 0xfb, 0x08,
            0xca, 0x88, 0x90, 0x80, 0x00, 0x00, 0x00, 0xc3,
        ];

        let mut disabled = original;
        assert_eq!(
            super::super::patch_u2_convoy_sink_in_slice(&mut disabled, false),
            None
        );
        assert_eq!(disabled, original);

        let mut buf = original;
        let patch_at =
            super::super::patch_u2_convoy_sink_in_slice(&mut buf, true).expect("unique match");
        assert_eq!(patch_at, 5);
        assert_eq!(buf[..5], original[..5]);
        assert_eq!(
            &buf[patch_at..patch_at + CONVOY_SINK_PATCH.len()],
            &CONVOY_SINK_PATCH
        );
        assert_eq!(buf[25], 0xc3);

        // Verify the 20-byte replacement decodes into 5 valid x86-64 instructions.
        let mut decoder = Decoder::with_ip(64, &CONVOY_SINK_PATCH, 0, DecoderOptions::NONE);
        let mut count = 0usize;
        let mut decoded_len = 0usize;
        while decoder.can_decode() {
            let instr = decoder.decode();
            assert!(!instr.is_invalid());
            decoded_len += instr.len();
            count += 1;
        }
        assert_eq!(count, 5);
        assert_eq!(decoded_len, CONVOY_SINK_PATCH.len());

        // Duplicate matches and missing patterns must leave the buffer untouched.
        let mut dup = Vec::new();
        dup.extend_from_slice(&original);
        dup.extend_from_slice(&original);
        let dup_orig = dup.clone();
        assert_eq!(
            super::super::patch_u2_convoy_sink_in_slice(&mut dup, true),
            None
        );
        assert_eq!(dup, dup_orig);

        let mut none = [0x90u8; 32];
        assert_eq!(
            super::super::patch_u2_convoy_sink_in_slice(&mut none, true),
            None
        );
        assert_eq!(none, [0x90u8; 32]);
    }

    #[test]
    fn u2_convoy_sink_segments_scans_executable_segments_only() {
        let mut exec = [
            0x11u8, 0x8a, 0x90, 0x80, 0x00, 0x00, 0x00, 0xc0, 0xe1, 0x02, 0x80, 0xe2, 0xfb, 0x08,
            0xca, 0x88, 0x90, 0x80, 0x00, 0x00, 0x00,
        ];
        let mut data = exec;
        let base = exec.as_mut_ptr() as u64;
        let data_off = (data.as_mut_ptr() as u64).wrapping_sub(base);
        let segs = [
            Segment {
                address: 0,
                size: exec.len() as u64,
                flags: 1,
            },
            Segment {
                address: data_off,
                size: data.len() as u64,
                flags: 0,
            },
        ];
        // SAFETY: both buffers are valid for their segment lengths.
        let patched = unsafe { patch_u2_convoy_sink_segments(base, &segs) };
        assert_eq!(patched, Some(1));
        assert_eq!(&exec[1..], &CONVOY_SINK_PATCH);
        assert_eq!(data[1..], data[1..]);
        assert_ne!(&data[1..], &CONVOY_SINK_PATCH);
    }

    const EOP_BUF_SIZE: usize = 0x800;
    const EOP_MESSAGE_AT: usize = 0x600;

    fn eop_reset() -> Vec<u8> {
        let mut buf = vec![0x90u8; EOP_BUF_SIZE];
        buf[EOP_MESSAGE_AT..EOP_MESSAGE_AT + EOP_MESSAGE.len()].copy_from_slice(EOP_MESSAGE);
        buf
    }

    fn eop_site(buf: &mut [u8], at: usize, cmp: &[u8], lea_reg: u8, trap: bool) -> usize {
        buf[at..at + cmp.len()].copy_from_slice(cmp);
        let jne = at + cmp.len();
        buf[jne + 2..jne + 2 + 8 + 7 + 2].fill(0xcc);
        let lea = jne + 2 + 8;
        buf[lea] = 0x48;
        buf[lea + 1] = 0x8d;
        buf[lea + 2] = 0x05 | (lea_reg << 3);
        let rel = (EOP_MESSAGE_AT as i64 - (lea as i64 + 7)) as i32;
        buf[lea + 3..lea + 7].copy_from_slice(&rel.to_le_bytes());
        if trap {
            buf[lea + 7] = 0xcd;
            buf[lea + 8] = 0x41;
        }
        buf[jne] = 0x75;
        buf[jne + 1] = (8 + 7 + 2) as u8;
        jne
    }

    fn assert_eop_patched(buf: &[u8], orig: &[u8], cmp_at: usize, jne: usize) {
        let path = jne + 2;
        assert_eq!(&buf[path..path + 3], &[0xf3, 0x90, 0xe9]);
        let rel = i32::from_le_bytes(buf[path + 3..path + 7].try_into().unwrap());
        assert_eq!(rel, (cmp_at as i64 - (path as i64 + 7)) as i32);
        assert_eq!(&buf[..path], &orig[..path]);
        assert_eq!(&buf[path + 7..], &orig[path + 7..]);
    }

    #[test]
    fn eop_tick_wait_patches_accepted_shapes_and_registers() {
        let disp32 = [0x48u8, 0x83, 0xb8, 0x08, 0x0a, 0, 0, 0x00];
        let disp32_sib = [0x48u8, 0x83, 0xbc, 0x08, 0x08, 0x0a, 0, 0, 0x00];
        let disp8 = [0x48u8, 0x83, 0x78, 0x10, 0x00];
        let disp8_sib = [0x48u8, 0x83, 0x7c, 0x08, 0x10, 0x00];
        let rex_b = [0x49u8, 0x83, 0xbf, 0x08, 0x0a, 0, 0, 0x00];
        let shapes: [&[u8]; 5] = [&disp32, &disp32_sib, &disp8, &disp8_sib, &rex_b];

        // Every accepted cmp shape with lea rdi.
        for cmp in shapes {
            let mut buf = eop_reset();
            let jne = eop_site(&mut buf, 0x100, cmp, 7, true);
            let orig = buf.clone();
            assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 1);
            assert_eop_patched(&buf, &orig, 0x100, jne);
        }

        // Any register in lea (REX.W 48 8d /r and REX.WR 4c 8d /r).
        for rex in [0x48u8, 0x4c] {
            for r in 0..8u8 {
                let mut buf = eop_reset();
                let jne = eop_site(&mut buf, 0x100, &disp32, r, true);
                buf[jne + 2 + 8] = rex;
                let orig = buf.clone();
                assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 1);
                assert_eop_patched(&buf, &orig, 0x100, jne);
            }
        }

        // Multiple sites in one image are all patched.
        let mut buf = eop_reset();
        let mut jnes = [0usize; 5];
        for (s, cmp) in shapes.iter().enumerate() {
            jnes[s] = eop_site(&mut buf, 0x80 * (s + 1), cmp, 7, true);
        }
        assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 5);
        for (s, jne) in jnes.iter().enumerate() {
            let path = jne + 2;
            assert_eq!(&buf[path..path + 3], &[0xf3, 0x90, 0xe9]);
            let rel = i32::from_le_bytes(buf[path + 3..path + 7].try_into().unwrap());
            assert_eq!(rel, ((0x80 * (s + 1)) as i64 - (path as i64 + 7)) as i32);
        }
    }

    #[test]
    fn eop_tick_wait_patches_near_jne_and_je_forms() {
        let disp32 = [0x48u8, 0x83, 0xb8, 0x08, 0x0a, 0, 0, 0x00];

        // Near jne (0f 85 rel32).
        let mut buf = eop_reset();
        let at = 0x100usize;
        let jne = at + disp32.len();
        let path = jne + 6;
        buf[at..at + disp32.len()].copy_from_slice(&disp32);
        buf[jne..jne + 2].copy_from_slice(&[0x0f, 0x85]);
        buf[jne + 2..jne + 6].copy_from_slice(&(8i32 + 7 + 2).to_le_bytes());
        buf[path..path + 8 + 7 + 2].fill(0xcc);
        let lea = path + 8;
        buf[lea..lea + 3].copy_from_slice(&[0x48, 0x8d, 0x3d]);
        let rel = (EOP_MESSAGE_AT as i64 - (lea as i64 + 7)) as i32;
        buf[lea + 3..lea + 7].copy_from_slice(&rel.to_le_bytes());
        buf[lea + 7..lea + 9].copy_from_slice(&[0xcd, 0x41]);
        let orig = buf.clone();
        assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 1);
        assert_eq!(&buf[path..path + 3], &[0xf3, 0x90, 0xe9]);
        let back = i32::from_le_bytes(buf[path + 3..path + 7].try_into().unwrap());
        assert_eq!(back, (at as i64 - (path as i64 + 7)) as i32);
        assert_eq!(&buf[..path], &orig[..path]);
        assert_eq!(&buf[path + 7..], &orig[path + 7..]);

        // je to assertion path (short 74 rel8 and near 0f 84 rel32).
        for near_j in [false, true] {
            let mut buf = eop_reset();
            let at = 0x100usize;
            let j = at + disp32.len();
            let after = j + if near_j { 6 } else { 2 };
            let path = after + 4;
            let lea = path + 8;
            buf[at..at + disp32.len()].copy_from_slice(&disp32);
            if near_j {
                buf[j..j + 2].copy_from_slice(&[0x0f, 0x84]);
                buf[j + 2..j + 6].copy_from_slice(&4i32.to_le_bytes());
            } else {
                buf[j] = 0x74;
                buf[j + 1] = 4;
            }
            buf[path..path + 8].fill(0xcc);
            buf[lea..lea + 3].copy_from_slice(&[0x48, 0x8d, 0x3d]);
            let rr = (EOP_MESSAGE_AT as i64 - (lea as i64 + 7)) as i32;
            buf[lea + 3..lea + 7].copy_from_slice(&rr.to_le_bytes());
            buf[lea + 7..lea + 9].copy_from_slice(&[0xcd, 0x41]);
            let orig = buf.clone();
            assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 1);
            assert_eq!(&buf[path..path + 3], &[0xf3, 0x90, 0xe9]);
            let back = i32::from_le_bytes(buf[path + 3..path + 7].try_into().unwrap());
            assert_eq!(back, (at as i64 - (path as i64 + 7)) as i32);
            assert_eq!(&buf[..path], &orig[..path]);
            assert_eq!(&buf[path + 7..], &orig[path + 7..]);
        }
    }

    #[test]
    fn eop_tick_wait_rejects_negatives_and_enforces_boundaries() {
        let disp32 = [0x48u8, 0x83, 0xb8, 0x08, 0x0a, 0, 0, 0x00];

        // No int 0x41 trap.
        let mut buf = eop_reset();
        eop_site(&mut buf, 0x100, &disp32, 7, false);
        let orig = buf.clone();
        assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 0);
        assert_eq!(buf, orig);

        // Trap too far (lea + 0x80).
        let mut buf = eop_reset();
        eop_site(&mut buf, 0x100, &disp32, 7, false);
        let far = 0x100 + disp32.len() + 2 + 8 + 0x80;
        buf[far..far + 2].copy_from_slice(&[0xcd, 0x41]);
        let orig = buf.clone();
        assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 0);
        assert_eq!(buf, orig);

        // Trap search boundary: d=0x7f patched, d=0x80 not patched.
        for (k, d) in [(false, 0x7fusize), (true, 0x80usize)] {
            let mut buf = eop_reset();
            let at = 0x100usize;
            let j = at + disp32.len();
            let path = j + 6;
            let lea = path + 8;
            let trap = lea + d;
            buf[at..at + disp32.len()].copy_from_slice(&disp32);
            buf[j..j + 2].copy_from_slice(&[0x0f, 0x85]);
            let dd = ((trap + 2) as i64 - (j + 6) as i64) as i32;
            buf[j + 2..j + 6].copy_from_slice(&dd.to_le_bytes());
            buf[lea..lea + 3].copy_from_slice(&[0x48, 0x8d, 0x3d]);
            let rr = (EOP_MESSAGE_AT as i64 - (lea + 7) as i64) as i32;
            buf[lea + 3..lea + 7].copy_from_slice(&rr.to_le_bytes());
            buf[trap..trap + 2].copy_from_slice(&[0xcd, 0x41]);
            let orig = buf.clone();
            let patched = patch_eop_tick_wait_in_slice(&mut buf);
            if k {
                assert_eq!(patched, 0);
                assert_eq!(buf, orig);
            } else {
                assert_eq!(patched, 1);
                assert_eq!(&buf[path..path + 3], &[0xf3, 0x90, 0xe9]);
            }
        }

        // No message in image.
        let mut buf = eop_reset();
        eop_site(&mut buf, 0x100, &disp32, 7, true);
        buf[EOP_MESSAGE_AT..EOP_MESSAGE_AT + EOP_MESSAGE.len()].fill(b'x');
        let orig = buf.clone();
        assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 0);
        assert_eq!(buf, orig);

        // jne target before trap (loop).
        let mut buf = eop_reset();
        let jne = eop_site(&mut buf, 0x100, &disp32, 7, true);
        buf[jne + 1] = 0xf0;
        let orig = buf.clone();
        assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 0);
        assert_eq!(buf, orig);

        // Non-zero imm8 and add (/0 instead of /7).
        for bad_cmp in [
            [0x48u8, 0x83, 0x78, 0x10, 0x01].as_slice(),
            [0x48u8, 0x83, 0x80, 0x08, 0x0a, 0, 0, 0x00].as_slice(),
        ] {
            let mut buf = eop_reset();
            eop_site(&mut buf, 0x100, bad_cmp, 7, true);
            let orig = buf.clone();
            assert_eq!(patch_eop_tick_wait_in_slice(&mut buf), 0);
            assert_eq!(buf, orig);
        }

        // Room boundary: 7 patched bytes may end at trap+2, not trap+3.
        for too_tight in [false, true] {
            let mut buf = eop_reset();
            let lea = 0x100usize;
            let c = lea + 7;
            let j = c + disp32.len();
            let path = j + 2;
            let trap = path + if too_tight { 4 } else { 5 };
            buf[lea..lea + 3].copy_from_slice(&[0x48, 0x8d, 0x3d]);
            let rr = (EOP_MESSAGE_AT as i64 - (lea + 7) as i64) as i32;
            buf[lea + 3..lea + 7].copy_from_slice(&rr.to_le_bytes());
            buf[c..c + disp32.len()].copy_from_slice(&disp32);
            buf[j] = 0x75;
            buf[j + 1] = (trap + 2 - path) as u8;
            buf[path..trap].fill(0xcc);
            buf[trap..trap + 2].copy_from_slice(&[0xcd, 0x41]);
            let orig = buf.clone();
            let patched = patch_eop_tick_wait_in_slice(&mut buf);
            if too_tight {
                assert_eq!(patched, 0);
                assert_eq!(buf, orig);
            } else {
                assert_eq!(patched, 1);
                assert_eop_patched(&buf, &orig, c, j);
            }
        }
    }
}
