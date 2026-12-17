//! Teaching guide — What it does: Verifies that cpu_patch_image runs before red_zone_patch during ELF loading (#1025).
//! How it fits: Run by cargo test -p uncharted_runtime; coordinates with runtime::loader::entry and runtime::cpu_patch.
//! What to read next: crates/runtime/src/loader/entry.rs and crates/runtime/src/cpu_patch.rs.
//!
//! Regression test for #1025: `cpu_patch_image` must run before `red_zone_patch` in the loader's
//! guest code patch sequence (`crates/runtime/src/loader/entry.rs`).
//!
//! `red_zone_patch` assumes it runs after every other code patch (`crates/runtime/src/red_zone.rs`):
//! when a short prologue `TZCNT`/`MOVBE` instruction precedes a short faulting memory access inside
//! a leaf function that touches the System V red zone (`[rsp - 8]`), running `red_zone_patch`
//! first displaces the neighbouring instruction into a red-zone `jmp rel32` thunk (`0xe9`), leaving
//! `cpu_patch_image` with fewer than 5 movable bytes so it cannot emit a `jmp rel32` thunk for the
//! prologue instruction (`cpu_patch` jump-thunk count `0` instead of `1`, falling back to `0xcc`).

#![cfg(all(
    target_arch = "x86_64",
    any(target_os = "linux", target_os = "windows")
))]

use uncharted_runtime::loader::{entry::apply_guest_code_patches, Segment};
use uncharted_runtime::red_zone::{red_zone_reserve, red_zone_site};

const IMAGE_LEN: usize = 0x10000;
const CODE: usize = 0x1000;
const HEADER: usize = 0x2000;
const CIE: usize = 0x2080;
const FDE: usize = 0x2100;

/// Synthetic SysV64 leaf: `fn(pair: *const [u32; 2], mask: u32) -> u64`.
///
/// - `+0`  (4B): `tzcnt eax, esi` (`f3 0f bc c6`) — 4-byte BMI1 prologue instruction (`< 5` bytes).
/// - `+4`  (2B): `mov ecx, [rdi]` (`8b 0f`) — short memory access neighbour.
/// - `+6`  (3B): `add eax, [rdi + 4]` (`03 47 04`) — short memory access lowered by `red_zone`.
/// - `+9`  (2B): `add eax, ecx` (`01 c8`) — movable neighbour.
/// - `+11` (5B): `mov [rsp - 8], rdi` (`48 89 7c 24 f8`) — stores into the System V red zone.
/// - `+16` (5B): `sub rdi, [rsp - 8]` (`48 2b 7c 24 f8`) — reads back `[rsp - 8]` (0 if intact).
/// - `+21` (3B): `add rax, rdi` (`48 01 f8`).
/// - `+24` (1B): `ret` (`c3`).
const LEAF: [u8; 25] = [
    0xf3, 0x0f, 0xbc, 0xc6, // tzcnt eax, esi
    0x8b, 0x0f, // mov ecx, [rdi]
    0x03, 0x47, 0x04, // add eax, [rdi + 4]
    0x01, 0xc8, // add eax, ecx
    0x48, 0x89, 0x7c, 0x24, 0xf8, // mov [rsp - 8], rdi
    0x48, 0x2b, 0x7c, 0x24, 0xf8, // sub rdi, [rsp - 8]
    0x48, 0x01, 0xf8, // add rax, rdi
    0xc3, // ret
];

#[cfg(target_os = "linux")]
fn map_rwx_low(len: usize) -> *mut u8 {
    let mut hint = 0x3000_0000usize;
    while hint < 0x7000_0000 {
        // SAFETY: anonymous private mapping probing unmapped low addresses for synthetic code.
        let p = unsafe {
            libc::mmap(
                hint as *mut libc::c_void,
                len,
                libc::PROT_READ | libc::PROT_WRITE | libc::PROT_EXEC,
                libc::MAP_PRIVATE | libc::MAP_ANONYMOUS,
                -1,
                0,
            )
        };
        if p != libc::MAP_FAILED {
            let addr = p as usize;
            if (0x10000..0x7000_0000).contains(&addr) {
                return p.cast::<u8>();
            }
            unsafe {
                libc::munmap(p, len);
            }
        }
        hint += 0x0100_0000;
    }
    panic!("failed to map RWX synthetic test buffer in low address space");
}

#[cfg(target_os = "windows")]
fn map_rwx_low(len: usize) -> *mut u8 {
    extern "system" {
        fn VirtualAlloc(
            lpAddress: *const core::ffi::c_void,
            dwSize: usize,
            flAllocationType: u32,
            flProtect: u32,
        ) -> *mut core::ffi::c_void;
    }
    const MEM_COMMIT_RESERVE: u32 = 0x1000 | 0x2000;
    const PAGE_EXECUTE_READWRITE: u32 = 0x40;

    let mut hint = 0x3000_0000usize;
    while hint < 0x7000_0000 {
        // SAFETY: reserve+commit a fresh 64 KiB region for synthetic test instructions.
        let p = unsafe {
            VirtualAlloc(
                hint as *const _,
                len,
                MEM_COMMIT_RESERVE,
                PAGE_EXECUTE_READWRITE,
            )
        };
        if !p.is_null() {
            return p.cast::<u8>();
        }
        hint += 0x0100_0000;
    }
    panic!("failed to VirtualAlloc RWX synthetic test buffer in low address space");
}

fn write_synthetic_module(base: *mut u8) -> [Segment; 2] {
    // SAFETY: `base` points to `IMAGE_LEN` writable zero-initialized bytes.
    let buf = unsafe { std::slice::from_raw_parts_mut(base, IMAGE_LEN) };
    buf[CODE..CODE + LEAF.len()].copy_from_slice(&LEAF);

    // Minimal `.eh_frame_hdr` (version 1, pcrel sdata4, udata4 count = 1, datarel sdata4 pair).
    let mut hdr = vec![0x01u8, 0x1b, 0x03, 0x3b];
    hdr.extend_from_slice(&0i32.to_le_bytes());
    hdr.extend_from_slice(&1u32.to_le_bytes());
    hdr.extend_from_slice(&((CODE as i64 - HEADER as i64) as i32).to_le_bytes());
    hdr.extend_from_slice(&((FDE as i64 - HEADER as i64) as i32).to_le_bytes());
    buf[HEADER..HEADER + hdr.len()].copy_from_slice(&hdr);

    // CIE (version 1, "zR", udata4 FDE pointers) and FDE covering `[CODE, CODE + LEAF.len())`.
    let mut cie = 16u32.to_le_bytes().to_vec();
    cie.extend_from_slice(&[0, 0, 0, 0, 1, b'z', b'R', 0, 1, 0x78, 16, 1, 0x03, 0, 0, 0]);
    buf[CIE..CIE + cie.len()].copy_from_slice(&cie);

    let mut fde = 16u32.to_le_bytes().to_vec();
    fde.extend_from_slice(&((FDE + 4 - CIE) as u32).to_le_bytes());
    fde.extend_from_slice(&(CODE as u32).to_le_bytes());
    fde.extend_from_slice(&(LEAF.len() as u32).to_le_bytes());
    fde.extend_from_slice(&[0, 0, 0, 0]);
    buf[FDE..FDE + fde.len()].copy_from_slice(&fde);

    [
        Segment {
            address: CODE as u64,
            size: 0x1000,
            flags: 5, // PF_R | PF_X
        },
        Segment {
            address: HEADER as u64,
            size: 0x1000,
            flags: 4, // PF_R
        },
    ]
}

fn jmp_rel32_target(base: u64, buf: &[u8], offset: usize) -> Option<u64> {
    if *buf.get(offset)? != 0xe9 {
        return None;
    }
    let rel = i32::from_le_bytes(buf.get(offset + 1..offset + 5)?.try_into().ok()?);
    Some((base as i64 + offset as i64 + 5 + i64::from(rel)) as u64)
}

#[test]
fn loader_patches_cpu_instructions_before_red_zone_rewrites_leaf_thunks() {
    std::env::set_var("BB_CPU_PATCH", "all");
    std::env::remove_var("BB_RED_ZONE");

    let image_ptr = map_rwx_low(IMAGE_LEN);
    let image_base = image_ptr as usize as u64;
    let segments = write_synthetic_module(image_ptr);

    // SAFETY: `image_ptr` is a mapped `IMAGE_LEN`-byte RWX buffer covering `segments`.
    unsafe {
        red_zone_reserve(image_ptr, IMAGE_LEN as u64);
        apply_guest_code_patches(image_base, IMAGE_LEN as u64, &segments, true);
    }

    // SAFETY: `image_ptr` remains mapped for `IMAGE_LEN` bytes.
    let buf = unsafe { std::slice::from_raw_parts(image_ptr, IMAGE_LEN) };

    // Count out-of-line `jmp rel32` thunks emitted by `cpu_patch` vs `red_zone` inside `LEAF`.
    let mut cpu_patch_jmp_count = 0usize;
    let mut red_zone_thunks: Vec<(usize, u64, u64)> = Vec::new();
    let mut pos = CODE;
    while pos < CODE + LEAF.len() {
        if let Some(target) = jmp_rel32_target(image_base, buf, pos) {
            let outside_image = target < image_base || target >= image_base + IMAGE_LEN as u64;
            if outside_image {
                let mut rz_site = 0u64;
                // SAFETY: `rz_site` is a valid stack u64.
                let is_rz = unsafe { red_zone_site(target, &mut rz_site) } == 1;
                if is_rz {
                    red_zone_thunks.push((pos - CODE, target, rz_site));
                } else {
                    cpu_patch_jmp_count += 1;
                }
                pos += 5;
                continue;
            }
        }
        pos += 1;
    }

    assert_eq!(
        cpu_patch_jmp_count,
        1,
        "expected cpu_patch_image to rewrite prologue TZCNT into 1 jmp rel32 thunk before red_zone_patch displaced its neighbour ( prologue byte = {:#04x} )",
        buf[CODE]
    );
    assert_eq!(
        red_zone_thunks.len(),
        1,
        "expected red_zone_patch to lower the remaining memory access into 1 lowered-rsp thunk"
    );
    let (rz_rel_off, rz_thunk_addr, rz_site) = red_zone_thunks[0];
    assert_eq!(rz_site, (CODE + rz_rel_off) as u64);
    // Verify the red-zone thunk lowers rsp by 128 bytes (`lea rsp, [rsp - 128]` = 48 8d 64 24 80).
    // SAFETY: `rz_thunk_addr` is an executable thunk committed by `red_zone_patch`.
    let rz_header = unsafe { std::slice::from_raw_parts(rz_thunk_addr as usize as *const u8, 5) };
    assert_eq!(rz_header, &[0x48, 0x8d, 0x64, 0x24, 0x80]);

    // Execute the patched synthetic SysV64 leaf end-to-end across both thunks.
    // SAFETY: `image_ptr.add(CODE)` is valid patched x86-64 SysV64 code in `PROT_EXEC` memory.
    let leaf_fn: extern "sysv64" fn(*const u32, u32) -> u64 =
        unsafe { std::mem::transmute(image_ptr.add(CODE)) };

    let pair1 = [10u32, 20u32];
    assert_eq!(leaf_fn(pair1.as_ptr(), 0b10_1000), 3 + 10 + 20);

    let pair2 = [5u32, 7u32];
    assert_eq!(leaf_fn(pair2.as_ptr(), 0), 32 + 5 + 7);

    let pair3 = [100u32, 200u32];
    assert_eq!(leaf_fn(pair3.as_ptr(), 1), 100 + 200);
}
