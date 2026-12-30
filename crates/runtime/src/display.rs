//! Teaching guide — What it does: The games' display configuration (piece 3.04, the deleted `src/runtime_display.c`): one init function per executable...
//! How it fits: Called by crates/runtime/src/lib.rs, crates/runtime/src/loader/entry.rs; coordinates with abi::host, super::RuntimeDisplaySize.
//! What to read next: crates/runtime/src/abi.rs and crates/runtime/src/lib.rs.
//!
//! The games' display configuration (piece 3.04, the deleted `src/runtime_display.c`): one init
//! function per executable stores the screen size (1920x1080), the aspect ratio (16:9 as a
//! float) and the sizes derived from it into a global settings block that the whole renderer
//! reads. Rewriting the immediates of that function makes the game allocate and render
//! everything at another size. `tests/test_display.c`'s cases are this module's tests now.
//!
//! `BB_GAME_RES=WxH` overrides the Windows loader's startup selection from the game window.
//!
//! The init function is found by its code, not by an offset, so every version of the three
//! executables is covered: `mov [r+8],1920  mov [r+0xc],1080` ... stores of 1920/1080 at
//! +0x18/+0x1c, +0x24/+0x28, +0x38/+0x3c, the aspect `0x3fe38e39` at +0x20/+0x2c, and the two
//! values derived from the size (1920/8 and 1080/4) at +0x40/+0x44.
//!
//! Larger targets need a larger GPU memory budget ([`grow_budget`]): the launcher computes the amounts
//! (`BB_GAME_RT_MB`, `BB_GAME_RT2_MB`, `BB_GAME_FREE_MB`, `BB_GAME_TEX_MB`) and the system direct
//! memory. `BB_GAME_MOVIE_MB` sizes the movie player's frame buffers ([`patch_movie_slots`]) and
//! `BB_GAME_SKIP=0x38,0x18` leaves block fields (displacements) at 1920x1080 (diagnostics).
//!
//! The patch itself, [`patch`], is plain byte work on any host; the loader calls it through
//! [`ffi::runtime_display_patch`] (x86-64 only) with the process environment.

#[cfg(any(target_arch = "x86_64", test))]
use std::collections::BTreeMap;
#[cfg(any(target_arch = "x86_64", test))]
use uncharted_core::games::Game;
use uncharted_core::render_size;

/// The 16:9 aspect the games store, `1.7777778f32`.
const ASPECT_16_9: u32 = 0x3fe3_8e39;
/// How far past the first store a configuration block's stores reach.
const BLOCK_WINDOW: usize = 0x1e0;
/// The movie player's frame buffer size (4 MiB, enough for 1920x1088 NV12).
const MOVIE_FRAME: u32 = 0x40_0000;
/// `movabs rdx, 0x120000000` (4608 MiB): the memory validation function's system total.
const MEMORY_TOTAL: [u8; 10] = [0x48, 0xba, 0, 0, 0, 0x20, 1, 0, 0, 0];

/// The little-endian `u32` at `at`, or `None` past the end of `code`.
fn get32(code: &[u8], at: usize) -> Option<u32> {
    let bytes = code.get(at..at.checked_add(4)?)?;
    Some(u32::from_le_bytes(bytes.try_into().ok()?))
}

fn get64(code: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(code[at..at + 8].try_into().unwrap())
}

fn put32(code: &mut [u8], at: usize, value: u32) {
    code[at..at + 4].copy_from_slice(&value.to_le_bytes());
}

fn put64(code: &mut [u8], at: usize, value: u64) {
    code[at..at + 8].copy_from_slice(&value.to_le_bytes());
}

/// `printf("%#llx")`: `0` for zero, `0x...` otherwise.
fn offset(value: usize) -> String {
    if value == 0 {
        "0".to_owned()
    } else {
        format!("{value:#x}")
    }
}

/// `strtoul`: too large is `u64::MAX`, a minus sign negates modulo 2^64. Returns the value and
/// the bytes read, or `None` without a digit.
fn c_unsigned(text: &[u8], radix: u32) -> Option<(u64, usize)> {
    crate::c_int_parse::parse_c_u64_prefix(text, radix)
}

/// `strtoll(text, NULL, 10)`: 0 without digits, clamped to the `i64` range.
fn c_signed(text: &[u8]) -> i64 {
    crate::c_int_parse::parse_c_i64_saturating(text, 10)
}

/// A memory amount in MiB (`BB_GAME_*_MB`), 0 when unset or empty.
fn env_mb(var: &dyn Fn(&str) -> Option<String>, name: &str) -> i64 {
    var(name).map_or(0, |value| c_signed(value.as_bytes()))
}

/// `BB_GAME_SKIP`: hex displacements separated by one character each; bit `disp / 4` per field.
fn skip_fields(list: Option<String>) -> u64 {
    let mut skip = 0u64;
    let Some(list) = list else {
        return skip;
    };
    let mut text = list.as_bytes();
    while !text.is_empty() {
        let Some((disp, end)) = c_unsigned(text, 16) else {
            break;
        };
        if disp < 256 {
            skip |= 1 << (disp / 4);
        }
        text = text.get(end + 1..).unwrap_or(&[]);
    }
    skip
}

/// One size block: `start` is the first store (`mov [r+8],1920`). Patches the stores in the next
/// `window` bytes that match the known (displacement, immediate) pairs, except the fields in
/// `skip`, and the `movabs rax, (1080<<32)|1920` that fills +0x38; returns how many it changed.
pub fn patch_block(
    code: &mut [u8],
    start: usize,
    window: usize,
    size: (u32, u32),
    skip: u64,
) -> usize {
    let (w, h) = size;
    let reg = code[start + 1];
    let aspect = (w as f32 / h as f32).to_bits();
    let mut changed = 0;
    let mut i = start;
    while i + 7 <= start + window && i + 7 <= code.len() {
        if code[i] == 0xc7 && code[i + 1] == reg {
            // mov dword [r+disp8], imm32
            let disp = code[i + 2];
            let imm = get32(code, i + 3).unwrap_or_default();
            let value = match (imm, disp) {
                (1920, 0x08 | 0x18 | 0x24 | 0x38) => w,
                (1080, 0x0c | 0x1c | 0x28 | 0x3c) => h,
                (ASPECT_16_9, 0x20 | 0x2c) => aspect,
                (0xf0, 0x40) => w.div_ceil(8),
                (0x10e, 0x44) => h.div_ceil(4),
                _ => imm,
            };
            if value != imm && (skip >> (disp / 4)) & 1 == 0 {
                put32(code, i + 3, value);
                changed += 1;
                i += 6;
            }
        } else if i + 10 <= code.len()
            && code[i] == 0x48
            && code[i + 1] == 0xb8
            && get32(code, i + 2) == Some(1920)
            && get32(code, i + 6) == Some(1080)
        {
            put32(code, i + 2, w);
            put32(code, i + 6, h);
            changed += 1;
            i += 9;
        }
        i += 1;
    }
    changed
}

/// One entry change in the memory budget table of each executable (module data): entries
/// `{u32 id, u32 type, u64 size, u64 alignment, char *name}` of 32 bytes that end at id 0. The
/// game checks that every type's entries add up to a constant (type 2: the system direct
/// memory, 4608 MiB, whose entry 3 is the GPU pool; type 6: the GPU pool's heaps). The heaps
/// that hold the render targets are entry 133 (497 MiB; 561 in Uncharted 3) and entry 132
/// (140 MiB) of type 6; entry 14 is the pool's unreserved remainder. Their allocation failures
/// name them ("Render Target Heap"). The pool is one arena whose size the game keeps in 32
/// bits: it must stay below 4 GiB.
///
/// Every entry `id` of `kind` with a power-of-two alignment and a size of `min_mb..=max_mb` MiB
/// (that a negative `delta_mb` does not take below zero) changes by `delta_mb` MiB; returns how
/// many did.
#[allow(clippy::too_many_arguments)]
pub fn change_entry(
    image: &mut [u8],
    id: u32,
    kind: u32,
    min_mb: u64,
    max_mb: u64,
    delta_mb: i64,
    what: &str,
    log: &mut dyn FnMut(&str),
) -> usize {
    let mut changed = 0;
    let mut i = 0usize;
    while i + 32 <= image.len() {
        if let Some(size) = budget_entry(&image[i..i + 32], id, kind, min_mb, max_mb) {
            if !(delta_mb < 0 && size < (delta_mb.wrapping_neg() as u64) << 20) {
                let size = (size as i64).wrapping_add(delta_mb << 20) as u64;
                put64(image, i + 8, size);
                log(&format!(
                    "Display: {what} (image offset {}) {delta_mb:+} MiB, now {} MiB",
                    offset(i),
                    size >> 20
                ));
                changed += 1;
            }
        }
        i += 8;
    }
    changed
}

fn budget_entry(entry: &[u8], id: u32, kind: u32, min_mb: u64, max_mb: u64) -> Option<u64> {
    if get32(entry, 0) != Some(id) || get32(entry, 4) != Some(kind) {
        return None;
    }
    let size = get64(entry, 8);
    ((min_mb << 20..=max_mb << 20).contains(&size) && get64(entry, 16).is_power_of_two())
        .then_some(size)
}

/// How much room the original guest GPU arena has for both render heaps. An ambiguous or
/// incomplete table can still render at the stock pixel budget without changing that table.
#[cfg(any(target_arch = "x86_64", test))]
fn gpu_headroom_mib(image: &[u8]) -> u32 {
    let unique_entry = |id, kind, min, max| {
        let mut entries = image
            .windows(32)
            .step_by(8)
            .filter_map(|entry| budget_entry(entry, id, kind, min, max));
        entries.next().filter(|_| entries.next().is_none())
    };
    if unique_entry(133, 6, 300, 1500).is_none()
        || unique_entry(132, 6, 100, 1000).is_none()
        || !image
            .windows(MEMORY_TOTAL.len())
            .any(|word| word == MEMORY_TOTAL)
    {
        return 0;
    }
    unique_entry(3, 2, 2000, 4000)
        .map(|size| (((1_u64 << 32) - 1 - size) >> 20) as u32)
        .unwrap_or(0)
}

/// The GPU memory budget for a larger size: the render target heaps grow by `BB_GAME_RT_MB` and
/// `BB_GAME_RT2_MB`, the unreserved remainder and the texture heap give `BB_GAME_FREE_MB` and
/// `BB_GAME_TEX_MB`, the pool (and the memory validation's system total) grows by the sum.
pub fn grow_budget(
    image: &mut [u8],
    var: &dyn Fn(&str) -> Option<String>,
    log: &mut dyn FnMut(&str),
) {
    let rt = env_mb(var, "BB_GAME_RT_MB");
    let rt2 = env_mb(var, "BB_GAME_RT2_MB");
    let freed = env_mb(var, "BB_GAME_FREE_MB");
    let tex = env_mb(var, "BB_GAME_TEX_MB");
    let pool = rt.wrapping_add(rt2).wrapping_sub(freed).wrapping_sub(tex);
    if rt == 0 && rt2 == 0 && freed == 0 && tex == 0 {
        return;
    }
    if rt != 0 {
        change_entry(image, 133, 6, 300, 1500, rt, "render target heap", log);
    }
    if rt2 != 0 {
        change_entry(
            image,
            132,
            6,
            100,
            1000,
            rt2,
            "second render target heap",
            log,
        );
    }
    if freed != 0 {
        let min = (freed as u64).wrapping_add(4);
        change_entry(
            image,
            14,
            6,
            min,
            1000,
            freed.wrapping_neg(),
            "unreserved GPU memory",
            log,
        );
    }
    if tex != 0 {
        let min = (tex as u64).wrapping_add(256);
        change_entry(
            image,
            134,
            6,
            min,
            2000,
            tex.wrapping_neg(),
            "texture heap",
            log,
        );
    }
    if pool != 0 {
        change_entry(image, 3, 2, 2000, 4000, pool, "GPU memory pool", log);
    }
    // The memory validation function compares the system total with a constant
    // (movabs rdx, 0x120000000 = 4608 MiB): the constant moves with the pool.
    let mut i = 0usize;
    while i + MEMORY_TOTAL.len() <= image.len() {
        if image[i..i + MEMORY_TOTAL.len()] == MEMORY_TOTAL {
            let value = 0x1_2000_0000_i64.wrapping_add(pool << 20) as u64;
            put64(image, i + 2, value);
            log(&format!(
                "Display: memory total check (image offset {}) now {} MiB",
                offset(i),
                value >> 20
            ));
        }
        i += 1;
    }
}

/// The movie player gives the video decoder 4 frame buffers of 4 MiB (enough for 1920x1088
/// NV12) and the games read the decoded frame at their display size, so at larger sizes a frame
/// needs more (`BB_GAME_MOVIE_MB`; the HLE decoder fits the movie into the display size).
/// Registers differ per executable; the code is:
///
/// - `add r64, 0x400000 / mov qword [slot+0x225c0], 0x400000 / ... mov qword [..], 0x30 ...`
///   (per slot);
/// - `add r64, 0x400000 / sub r64, r64 / mov eax, 0xffffffff / and r64, rax` (the offset before
///   them);
/// - `cmp qword [r+0x10], 0x400000` (the decode path's check of the frame buffer size).
///
/// Each becomes `bytes`; returns how many immediates changed.
#[derive(Default)]
struct MovieSites {
    offsets: Vec<usize>,
    allocation: bool,
    initial_offset: bool,
    decode_check: bool,
}

impl MovieSites {
    #[cfg(any(target_arch = "x86_64", test))]
    fn complete(&self) -> bool {
        self.allocation && self.initial_offset && self.decode_check
    }
}

fn movie_slots(image: &[u8]) -> MovieSites {
    let mut slots = MovieSites::default();
    let mut i = 0usize;
    while i + 64 < image.len() {
        let p = &image[i..];
        let at = |k: usize| get32(p, k);
        // the decode path's check of the frame buffer size: cmp qword [r+0x10], 0x400000
        if matches!(p[0], 0x48 | 0x49)
            && p[1] == 0x81
            && (0x78..=0x7f).contains(&p[2])
            && p[3] == 0x10
            && at(4) == Some(MOVIE_FRAME)
        {
            slots.offsets.push(i + 4);
            slots.decode_check = true;
            i += 1;
            continue;
        }
        let add = matches!(p[0], 0x48 | 0x49 | 0x4c | 0x4d)
            && p[1] == 0x81
            && p[2] & 0xf8 == 0xc0
            && at(3) == Some(MOVIE_FRAME);
        if !add {
            i += 1;
            continue;
        }
        // per-slot: followed by mov qword [mem], 0x400000 and a store of 0x30
        let slot = p[7] & 0xf8 == 0x48
            && p[8] == 0xc7
            && p[9] == 0x84
            && at(15) == Some(MOVIE_FRAME)
            && (18..56).any(|k| p[k] == 0xc7 && p[k + 1] == 0x84 && at(k + 7) == Some(0x30));
        // offset before the slots: add r, 0x400000 ; sub r, r ; mov eax, 0xffffffff ; and r, rax
        let offset_before =
            p[7] & 0xf8 == 0x48 && p[8] == 0x29 && p[10] == 0xb8 && at(11) == Some(0xffff_ffff);
        if slot {
            slots.offsets.extend([i + 3, i + 15]);
            slots.allocation = true;
        } else if offset_before {
            slots.offsets.push(i + 3);
            slots.initial_offset = true;
        }
        i += 1;
    }
    slots
}

pub fn patch_movie_slots(image: &mut [u8], bytes: u32) -> usize {
    let slots = movie_slots(image);
    for &at in &slots.offsets {
        put32(image, at, bytes);
    }
    slots.offsets.len()
}

fn is_display_block(block: &[u8]) -> bool {
    block[0] == 0xc7
        && block[1] & 0xf8 == 0x40
        && block[2] == 0x08
        && get32(block, 3) == Some(1920)
        && block[7] == 0xc7
        && block[8] == block[1]
        && block[9] == 0x0c
        && get32(block, 10) == Some(1080)
}

/// A size already applied to the guest image, to share with the presenter and direct memory.
/// Zero dimensions mean the loader should use its existing explicit-resolution path.
#[repr(C)]
#[derive(Debug, Default, PartialEq, Eq)]
pub struct RuntimeDisplaySize {
    pub width: u32,
    pub height: u32,
    /// New direct memory capacity in MiB, or zero if the existing capacity is sufficient.
    pub direct_memory_mib: u32,
}

/// Camera FOV mode and half-tangent scale factors from `uncharted_core::aspect::fov` (M21c, #434).
/// `mode`: 0 Native, 1 HorPlus, 2 VertPlus.
#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RuntimeDisplayFov {
    pub mode: u32,
    pub horizontal: f32,
    pub vertical: f32,
}

impl Default for RuntimeDisplayFov {
    fn default() -> Self {
        Self {
            mode: 0,
            horizontal: 1.0,
            vertical: 1.0,
        }
    }
}

/// Centered pixel rectangle for pre-rendered video letterbox/pillarbox (M21d, #435).
#[repr(C)]
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct RuntimeRect {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

/// Computes the camera FOV mode and factors for `width x height` via `aspect::fov` (M21c, #434).
#[no_mangle]
pub extern "C" fn uncharted_runtime_display_fov(width: u32, height: u32) -> RuntimeDisplayFov {
    match uncharted_core::aspect::fov((width, height)) {
        Ok(f) => RuntimeDisplayFov {
            mode: match f.mode {
                uncharted_core::aspect::FovMode::Native => 0,
                uncharted_core::aspect::FovMode::HorPlus => 1,
                uncharted_core::aspect::FovMode::VertPlus => 2,
            },
            horizontal: f.horizontal as f32,
            vertical: f.vertical as f32,
        },
        Err(_) => RuntimeDisplayFov::default(),
    }
}

/// Computes the centered letterbox/pillarbox rectangle for a `movie_w x movie_h` video inside a
/// `screen_w x screen_h` container via `aspect::fit_rect` (M21d, #435).
#[no_mangle]
pub extern "C" fn uncharted_runtime_movie_fit_rect(
    screen_w: u32,
    screen_h: u32,
    movie_w: u32,
    movie_h: u32,
) -> RuntimeRect {
    match uncharted_core::aspect::fit_rect((screen_w, screen_h), (movie_w, movie_h)) {
        Ok(r) => RuntimeRect {
            x: r.x,
            y: r.y,
            width: r.width,
            height: r.height,
        },
        Err(_) => RuntimeRect::default(),
    }
}

/// Default debounce window (milliseconds) before a live resize or fold/unfold settles into a
/// restart-needed state (M21e, #436).
pub const RESIZE_DEBOUNCE_MS: u64 = 250;

/// Returns true when a live window resize or fold/unfold diverges enough from `startup` (>16 px
/// in either dimension) that a restart prompt should be offered for a full re-render (M21e, #436).
pub fn resize_needs_restart(startup: (u32, u32), current: (u32, u32)) -> bool {
    uncharted_core::aspect::resize_needs_restart(startup, current)
}

/// Snapshot of the debounced live-resize / fold-unfold state (M21e, #436).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct ResizeState {
    pub needs_restart: bool,
    pub settled_width: u32,
    pub settled_height: u32,
    pub just_settled: bool,
}

/// Coalesces rapid live window resizes (desktop drag, fold/unfold animation) before surfacing
/// `needs_restart`, while ignoring minimized `0x0` frames (M21e, #436).
#[derive(Debug, Clone)]
pub struct ResizeMonitor {
    startup: (u32, u32),
    debounce_ms: u64,
    pending: Option<((u32, u32), u64)>,
    settled: Option<(u32, u32)>,
    needs_restart: bool,
}

impl ResizeMonitor {
    pub fn new(startup: (u32, u32), debounce_ms: u64) -> Self {
        Self {
            startup,
            debounce_ms,
            pending: None,
            settled: None,
            needs_restart: false,
        }
    }

    pub fn from_first_extent(debounce_ms: u64) -> Self {
        Self::new((0, 0), debounce_ms)
    }

    pub fn with_default_debounce(startup: (u32, u32)) -> Self {
        Self::new(startup, RESIZE_DEBOUNCE_MS)
    }

    pub fn startup_size(&self) -> (u32, u32) {
        self.startup
    }

    pub fn state(&self) -> ResizeState {
        let (settled_width, settled_height) = self.settled.unwrap_or((0, 0));
        ResizeState {
            needs_restart: self.needs_restart,
            settled_width,
            settled_height,
            just_settled: false,
        }
    }

    pub fn observe_extent(&mut self, current: (u32, u32), now_ms: u64) -> ResizeState {
        if current.0 == 0 || current.1 == 0 {
            return self.state();
        }
        if self.startup.0 == 0 || self.startup.1 == 0 {
            self.startup = current;
        }
        self.observe(current, now_ms)
    }

    pub fn observe(&mut self, current: (u32, u32), now_ms: u64) -> ResizeState {
        if self.startup.0 == 0 || self.startup.1 == 0 || current.0 == 0 || current.1 == 0 {
            return self.state();
        }
        match self.pending {
            Some((size, _)) if size == current => {}
            _ => {
                self.pending = Some((current, now_ms));
                if self.debounce_ms > 0 {
                    return self.state();
                }
            }
        }
        let Some((pending_size, since_ms)) = self.pending else {
            return self.state();
        };
        if now_ms < since_ms || now_ms - since_ms < self.debounce_ms {
            return self.state();
        }

        let next_restart = resize_needs_restart(self.startup, pending_size);
        let changed = self.settled != Some(pending_size) || self.needs_restart != next_restart;
        self.settled = Some(pending_size);
        self.needs_restart = next_restart;
        ResizeState {
            needs_restart: self.needs_restart,
            settled_width: pending_size.0,
            settled_height: pending_size.1,
            just_settled: changed && next_restart,
        }
    }
}

#[no_mangle]
pub extern "C" fn uncharted_runtime_resize_needs_restart(
    start_w: u32,
    start_h: u32,
    cur_w: u32,
    cur_h: u32,
) -> bool {
    resize_needs_restart((start_w, start_h), (cur_w, cur_h))
}

/// Computes the centered 16:9 HUD/menu safe-area rectangle inside `screen_w x screen_h`
/// via `aspect::safe_area` (M21b, #433).
#[no_mangle]
pub extern "C" fn uncharted_runtime_safe_area(screen_w: u32, screen_h: u32) -> RuntimeRect {
    match uncharted_core::aspect::safe_area((screen_w, screen_h)) {
        Ok(r) => RuntimeRect {
            x: r.x,
            y: r.y,
            width: r.width,
            height: r.height,
        },
        Err(_) => RuntimeRect::default(),
    }
}

/// In Full Side-by-Side stereo (two full-aspect eyes packed horizontally), size automatic
/// startup resolution against the per-eye viewport rather than the double-width swapchain so
/// HiDPI / 32:9 surfaces (e.g. 2560x1600 or 3840x1080) do not supersample past the eye size.
#[cfg(any(target_arch = "x86_64", test))]
fn stereo_per_eye_screen(screen: (u32, u32), var: &dyn Fn(&str) -> Option<String>) -> (u32, u32) {
    let mode = var("BB_STEREO_MODE")
        .unwrap_or_default()
        .trim()
        .to_ascii_lowercase();
    let full_sbs = matches!(
        mode.as_str(),
        "5" | "full-sbs" | "full_sbs" | "fullsbs" | "full-side-by-side"
    ) || (matches!(mode.as_str(), "6" | "xreal-auto" | "xreal_auto" | "xreal")
        && (var("BB_XREAL_SIMULATE").is_some_and(|v| {
            let s = v.trim();
            s.eq_ignore_ascii_case("3d")
                || s.eq_ignore_ascii_case("3d-full-sbs")
                || s.eq_ignore_ascii_case("full-sbs")
        }) || (screen.1 > 0 && u64::from(screen.0) * 10 >= u64::from(screen.1) * 28)));
    if !full_sbs || screen.0 < 2 {
        return screen;
    }
    let eye_w = screen.0 / 2;
    let eye_h = ((u64::from(eye_w) * 9) / 16).min(u64::from(screen.1)) as u32;
    if eye_w <= render_size::OUTPUT_SIZE.0 && eye_h <= render_size::OUTPUT_SIZE.1 {
        render_size::OUTPUT_SIZE
    } else {
        (eye_w, eye_h.max(1))
    }
}

#[cfg(any(target_arch = "x86_64", test))]
fn automatic_patch(
    image: &mut [u8],
    screen: (u32, u32),
    var: &dyn Fn(&str) -> Option<String>,
    log: &mut dyn FnMut(&str),
) -> Option<RuntimeDisplaySize> {
    const DIRECT_BASE: u32 = 5056;
    const DIRECT_LIMIT: u32 = 16384;
    let game = var("BB_EXE")
        .as_deref()
        .and_then(|name| Game::from_key(name).or_else(|| Game::from_executable(name)));
    // BB_RESOLUTION is the launcher's preferred size. An explicit BB_GAME_RES opts out before
    // this path; a preference uses the same memory checks as a size from the window.
    let requested = var("BB_RESOLUTION")
        .and_then(|size| render_size::parse_resolution(&size, render_size::ParseMode::Extent))
        .unwrap_or_else(|| stereo_per_eye_screen(screen, var));
    if requested == render_size::OUTPUT_SIZE || !image.windows(14).any(is_display_block) {
        return None;
    }

    let explicit_dmem = var("BB_DMEM_MB").filter(|size| !size.is_empty());
    let direct_limit = explicit_dmem.as_deref().map_or(DIRECT_LIMIT, |size| {
        u32::try_from(c_signed(size.as_bytes()))
            .ok()
            .filter(|mb| (DIRECT_BASE..=DIRECT_LIMIT).contains(mb))
            .unwrap_or(DIRECT_BASE)
    });
    let headroom = gpu_headroom_mib(image).min(direct_limit - DIRECT_BASE);
    let (width, height) = render_size::automatic_size(requested, game, headroom)?;
    if (width, height) == render_size::OUTPUT_SIZE {
        return None;
    }

    let variables = render_size::game_res_env(&BTreeMap::from([(
        "BB_GAME_RES".to_owned(),
        format!("{width}x{height}"),
    )]));
    if render_size::movie_slot_mib((width, height)) > 4 && !movie_slots(image).complete() {
        log("Display: automatic size skipped because movie frame buffers were not found");
        return None;
    }
    patch(image, &|name| variables.get(name).cloned(), log);
    Some(RuntimeDisplaySize {
        width,
        height,
        direct_memory_mib: if explicit_dmem.is_some() {
            0
        } else {
            variables
                .get("BB_DMEM_MB")
                .and_then(|size| size.parse().ok())
                .unwrap_or(0)
        },
    })
}

/// `BB_GAME_RES` (and the budget, skip and movie variables, read through `var`) applied to the
/// loaded executable `image`; each `Display:` line goes to `log`. Nothing changes without a
/// size of 640x360 to 7680x4320 other than 1920x1080; odd sizes are made even.
pub fn patch(image: &mut [u8], var: &dyn Fn(&str) -> Option<String>, log: &mut dyn FnMut(&str)) {
    let Some((w, h)) = var("BB_GAME_RES")
        .and_then(|res| render_size::parse_resolution(&res, render_size::ParseMode::RenderBounds))
    else {
        return;
    };
    if (w, h) == render_size::OUTPUT_SIZE {
        return;
    }
    let (w, h) = (w & !1, h & !1);
    grow_budget(image, var, log);
    let skip = skip_fields(var("BB_GAME_SKIP"));
    let (mut blocks, mut stores) = (0usize, 0usize);
    // mov dword [r+8],1920 ; mov dword [r+0xc],1080  (same base register)
    let mut i = 0usize;
    while i + 14 <= image.len() {
        if is_display_block(&image[i..i + 14]) {
            stores += patch_block(image, i, BLOCK_WINDOW, (w, h), skip);
            blocks += 1;
        }
        i += 1;
    }
    let movie = env_mb(var, "BB_GAME_MOVIE_MB");
    // Movie sites take a sign-extended 32-bit immediate, so keep sizes in 5..=2047 MiB.
    if (5..2048).contains(&movie) {
        let places = patch_movie_slots(image, (movie as u32) << 20);
        log(&format!(
            "Display: movie frame buffers {movie} MiB: {places} places"
        ));
    }
    log(&format!(
        "Display: BB_GAME_RES {w}x{h}: {blocks} configuration block(s), {stores} stores changed"
    ));
}

/// The exported C function of this module, declared in `include/uncharted_runtime.h`.
#[cfg(target_arch = "x86_64")]
pub mod ffi {
    use super::RuntimeDisplaySize;
    use crate::abi::host;

    fn var(name: &str) -> Option<String> {
        std::env::var_os(name).map(|value| value.to_string_lossy().into_owned())
    }

    /// `BB_GAME_RES`: rewrites the display configuration the game initializes, the memory
    /// budget and the movie frame buffers in the loaded executable (`image_size` bytes at
    /// `image`), from the process environment; prints a `Display:` line per change.
    ///
    /// # Safety
    /// `image` is null or points to `image_size` writable bytes.
    #[no_mangle]
    pub unsafe extern "C" fn runtime_display_patch(image: *mut u8, image_size: u64) {
        if image.is_null() {
            return;
        }
        // SAFETY: the loader passes its loaded image, `image_size` writable bytes.
        let image = unsafe { std::slice::from_raw_parts_mut(image, image_size as usize) };
        super::patch(image, &var, &mut |line| host::out_line(line));
    }

    /// Apply the automatic render-size patch before the GPU presenter is constructed.
    ///
    /// # Safety
    /// `image` is null or points to `image_size` writable bytes and is used only here.
    #[no_mangle]
    pub unsafe extern "C" fn runtime_display_auto(
        image: *mut u8,
        image_size: u64,
        width: u32,
        height: u32,
    ) -> RuntimeDisplaySize {
        if image.is_null() {
            return RuntimeDisplaySize::default();
        }
        // SAFETY: the loader passes its loaded image, `image_size` writable bytes.
        let image = unsafe { std::slice::from_raw_parts_mut(image, image_size as usize) };
        super::automatic_patch(image, (width, height), &var, &mut |line| {
            host::out_line(line)
        })
        .unwrap_or_default()
    }
}

#[cfg(test)]
mod tests {
    //! `tests/test_display.c` and the byte patterns of each patch on synthetic images.

    use super::*;
    use std::collections::HashMap;

    fn vars(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Option<String> {
        let map: HashMap<String, String> = pairs
            .iter()
            .map(|(name, value)| ((*name).to_owned(), (*value).to_owned()))
            .collect();
        move |name| map.get(name).cloned()
    }

    fn run(image: &mut [u8], pairs: &[(&str, &str)]) -> Vec<String> {
        let mut lines = Vec::new();
        patch(image, &vars(pairs), &mut |line| lines.push(line.to_owned()));
        lines
    }

    fn get(image: &[u8], at: usize) -> u32 {
        get32(image, at).unwrap()
    }

    fn put_entry(image: &mut [u8], at: usize, id: u32, kind: u32, mb: u64) {
        put32(image, at, id);
        put32(image, at + 4, kind);
        put64(image, at + 8, mb << 20);
        put64(image, at + 16, 0x10_0000);
    }

    const SIZE: usize = 0x4000;
    const CODE: usize = 0x100;
    const TABLE: usize = 0x1000;
    const TOTAL: usize = 0x800;

    /// `test_display.c`'s image: the configuration init function (as in the games), the memory
    /// budget table and the validation constant.
    fn synthetic_image() -> Vec<u8> {
        let mut image = vec![0u8; SIZE];
        // mov dword [rax+disp8], imm32
        let stores: [(u8, u32); 16] = [
            (0x08, 1920),
            (0x0c, 1080),
            (0x14, 0),
            (0x18, 1920),
            (0x1c, 1080),
            (0x20, ASPECT_16_9),
            (0x24, 1920),
            (0x28, 1080),
            (0x2c, ASPECT_16_9),
            (0x10, 0x3f80_0000),
            (0x40, 0xf0),
            (0x44, 0x10e),
            (0x30, 0xa00),
            (0x34, 0x4c0),
            (0x38, 1920),
            (0x3c, 1080),
        ];
        for (n, (disp, imm)) in stores.into_iter().enumerate() {
            let at = CODE + n * 7;
            image[at..at + 3].copy_from_slice(&[0xc7, 0x40, disp]);
            put32(&mut image, at + 3, imm);
        }
        image[TOTAL..TOTAL + 10].copy_from_slice(&MEMORY_TOTAL);
        put_entry(&mut image, TABLE, 3, 2, 2988);
        put_entry(&mut image, TABLE + 32, 132, 6, 140);
        put_entry(&mut image, TABLE + 64, 133, 6, 497);
        put_entry(&mut image, TABLE + 96, 14, 6, 177);
        image
    }

    fn store(image: &[u8], n: usize) -> u32 {
        get(image, CODE + n * 7 + 3)
    }

    #[test]
    fn automatic_size_reaches_the_guest_aspect_heaps_and_movie_slots() {
        const MOVIE: usize = 0x2000;
        for (window, expected) in [
            ((2208, 1840), Some((2208, 1840))),
            ((2266, 1488), Some((2272, 1488))),
            ((1920, 1080), None),
            ((2560, 1600), Some((2560, 1600))),
            ((2092, 1080), Some((2096, 1080))),
        ] {
            let mut image = synthetic_image();
            let movie = movie_image();
            image[MOVIE..MOVIE + movie.len()].copy_from_slice(&movie);
            let original = image.clone();
            let chosen = automatic_patch(&mut image, window, &vars(&[]), &mut |_| {});
            assert_eq!(chosen.as_ref().map(|s| (s.width, s.height)), expected);
            if let Some(chosen) = chosen {
                assert_eq!(
                    (store(&image, 0), store(&image, 1)),
                    (chosen.width, chosen.height)
                );
                assert_eq!(
                    store(&image, 5),
                    (chosen.width as f32 / chosen.height as f32).to_bits()
                );
                let growth = u64::from(chosen.direct_memory_mib) - 5056;
                assert_eq!(get64(&image, TABLE + 8) >> 20, 2988 + growth);
                assert_eq!(get64(&image, TOTAL + 2) >> 20, 4608 + growth);
                assert_eq!(
                    get(&image, MOVIE + 0x14) >> 20,
                    render_size::movie_slot_mib((chosen.width, chosen.height))
                );
            } else {
                assert_eq!(image, original);
            }
        }
    }

    #[test]
    fn automatic_size_obeys_the_image_arena_and_host_direct_memory() {
        let mut image = synthetic_image();
        let movie = movie_image();
        image[0x2000..0x2000 + movie.len()].copy_from_slice(&movie);
        put_entry(&mut image, TABLE, 3, 2, 3967);
        let mut smaller = image.clone();
        let chosen = automatic_patch(&mut image, (3840, 2400), &vars(&[]), &mut |_| {}).unwrap();
        assert_eq!(chosen.direct_memory_mib, 5056 + 128);
        assert_eq!(get64(&image, TABLE + 8) >> 20, 4095);
        assert!(chosen.width < 3840 && chosen.height < 2400);

        let chosen = automatic_patch(
            &mut smaller,
            (3840, 2400),
            &vars(&[("BB_DMEM_MB", "5183")]),
            &mut |_| {},
        )
        .unwrap();
        assert_eq!(chosen.direct_memory_mib, 0);
        assert_eq!(get64(&smaller, TABLE + 8) >> 20, 3967 + 64);
        assert!(chosen.width * chosen.height < store(&image, 0) * store(&image, 1));
    }

    #[test]
    fn automatic_size_covers_all_target_aspects_and_game_ceilings() {
        const MOVIE: usize = 0x2000;
        // All target aspect ratios: Fold 6:5, iPad mini 3:2, 16:9, 16:10, ultrawide, Fold cover.
        for (window, game_exe, expected) in [
            ((2208, 1840), "u3", Some((2208, 1840))), // Fold 6:5
            ((2266, 1488), "u3", Some((2272, 1488))), // iPad mini 3:2
            ((2160, 1440), "u3", Some((2160, 1440))), // exact 3:2
            ((1920, 1080), "u2", None),               // 16:9 1080p (unpatched)
            ((2560, 1440), "u2", Some((2560, 1440))), // 16:9 1440p
            ((3840, 2160), "u1", Some((2880, 1620))), // 16:9 4K capped for U1
            ((3840, 2160), "u2", Some((3200, 1800))), // 16:9 4K capped for U2/U3
            ((1280, 800), "u3", Some((1280, 800))),   // 16:10 Steam Deck
            ((2560, 1600), "u3", Some((2560, 1600))), // 16:10 Strix Halo Z13
            ((2560, 1080), "u2", Some((2560, 1080))), // 21:9 ultrawide 1080p
            ((3440, 1440), "u2", Some((3440, 1440))), // 21:9 ultrawide 1440p
            ((5120, 2160), "u1", Some((3312, 1400))), // 21:9 5K2K capped for U1
            ((5120, 2160), "u3", Some((3696, 1556))), // 21:9 5K2K capped for U3
            ((2092, 1080), "u3", Some((2096, 1080))), // Fold cover
        ] {
            let mut image = synthetic_image();
            let movie = movie_image();
            image[MOVIE..MOVIE + movie.len()].copy_from_slice(&movie);
            let chosen = automatic_patch(
                &mut image,
                window,
                &vars(&[("BB_EXE", game_exe)]),
                &mut |_| {},
            );
            assert_eq!(
                chosen.as_ref().map(|s| (s.width, s.height)),
                expected,
                "window={window:?} game={game_exe}"
            );
            if let Some(chosen) = chosen {
                let (rt, rt2) = render_size::render_target_growth((chosen.width, chosen.height));
                assert!(
                    rt + rt2 <= gpu_headroom_mib(&synthetic_image()),
                    "exceeded arena headroom for {window:?}"
                );
                assert_eq!(chosen.width % 2, 0);
                assert_eq!(chosen.height % 2, 0);
            }
        }
    }

    #[test]
    fn automatic_size_respects_bb_resolution_and_movie_fallback() {
        const MOVIE: usize = 0x2000;
        let mut image = synthetic_image();
        let movie = movie_image();
        image[MOVIE..MOVIE + movie.len()].copy_from_slice(&movie);

        // Valid BB_RESOLUTION overrides the measured window size.
        let chosen = automatic_patch(
            &mut image,
            (1920, 1080),
            &vars(&[("BB_EXE", "u2"), ("BB_RESOLUTION", "3440x1440")]),
            &mut |_| {},
        )
        .unwrap();
        assert_eq!((chosen.width, chosen.height), (3440, 1440));

        // Malformed BB_RESOLUTION falls back to the measured window size.
        let mut fallback_img = synthetic_image();
        fallback_img[MOVIE..MOVIE + movie.len()].copy_from_slice(&movie);
        let chosen = automatic_patch(
            &mut fallback_img,
            (2560, 1600),
            &vars(&[("BB_RESOLUTION", "bad")]),
            &mut |_| {},
        )
        .unwrap();
        assert_eq!((chosen.width, chosen.height), (2560, 1600));

        // Incomplete movie slots abort automatic growth >4 MiB without mutating the image.
        let mut incomplete = synthetic_image();
        let original = incomplete.clone();
        let mut logs = Vec::new();
        assert_eq!(
            automatic_patch(&mut incomplete, (2560, 1440), &vars(&[]), &mut |line| {
                logs.push(line.to_owned())
            }),
            None
        );
        assert_eq!(incomplete, original);
        assert!(logs
            .iter()
            .any(|l| l.contains("movie frame buffers were not found")));
    }

    #[test]
    fn fov_follows_aspect_on_all_four_target_screens() {
        // 16:9 -> Native (0)
        let fhd = uncharted_runtime_display_fov(1920, 1080);
        assert_eq!((fhd.mode, fhd.horizontal, fhd.vertical), (0, 1.0, 1.0));
        // 16:10 (Deck / Strix Halo) -> VertPlus (2)
        let deck = uncharted_runtime_display_fov(1280, 800);
        assert_eq!(deck.mode, 2);
        assert_eq!(deck.horizontal, 1.0);
        assert!(deck.vertical > 1.10 && deck.vertical < 1.12);
        // 3:2 (iPad mini) -> VertPlus (2)
        let ipad = uncharted_runtime_display_fov(2266, 1488);
        assert_eq!(ipad.mode, 2);
        assert_eq!(ipad.horizontal, 1.0);
        assert!(ipad.vertical > 1.15);
        // 6:5 (Pixel Fold unfolded) -> VertPlus (2)
        let fold = uncharted_runtime_display_fov(2208, 1840);
        assert_eq!(fold.mode, 2);
        assert!(fold.vertical > 1.45);
        // Wider than 16:9 (Fold cover 2092x1080, Ultrawide 3440x1440) -> HorPlus (1)
        let cover = uncharted_runtime_display_fov(2092, 1080);
        assert_eq!(cover.mode, 1);
        assert!(cover.horizontal > 1.08);
        assert_eq!(cover.vertical, 1.0);
    }

    #[test]
    fn fov_scale_matches_patched_display_aspect_on_target_screens() {
        let native_aspect = 16.0_f32 / 9.0;
        for (w, h, expected_mode) in [
            (1920, 1080, 0_u32),
            (1280, 800, 2),
            (2266, 1488, 2),
            (2208, 1840, 2),
            (2092, 1080, 1),
        ] {
            let mut image = synthetic_image();
            let _ = run(&mut image, &[("BB_GAME_RES", &format!("{w}x{h}"))]);
            let patched_aspect = f32::from_bits(store(&image, 5));
            let fov = uncharted_runtime_display_fov(w, h);
            assert_eq!(fov.mode, expected_mode);
            match fov.mode {
                0 => assert!((patched_aspect - native_aspect).abs() < 1e-5),
                1 => assert!((patched_aspect / native_aspect - fov.horizontal).abs() < 1e-4),
                2 => assert!((native_aspect / patched_aspect - fov.vertical).abs() < 1e-4),
                _ => unreachable!(),
            }
        }
    }

    #[test]
    fn movie_fit_rect_keeps_aspect_on_all_four_target_screens() {
        // 16:9 movie on 16:9 -> full frame
        assert_eq!(
            uncharted_runtime_movie_fit_rect(1920, 1080, 1920, 1080),
            RuntimeRect {
                x: 0,
                y: 0,
                width: 1920,
                height: 1080
            }
        );
        // 16:9 movie on 16:10 -> letterboxed vertically
        assert_eq!(
            uncharted_runtime_movie_fit_rect(2560, 1600, 1920, 1080),
            RuntimeRect {
                x: 0,
                y: 80,
                width: 2560,
                height: 1440
            }
        );
        // 16:9 movie on 3:2 (iPad mini) -> letterboxed vertically
        let ipad = uncharted_runtime_movie_fit_rect(2266, 1488, 1920, 1080);
        assert_eq!(ipad.x, 0);
        assert!(ipad.y > 0 && ipad.width == 2266 && ipad.height < 1488);
        // 16:9 movie on 6:5 (Pixel Fold unfolded) -> letterboxed vertically
        assert_eq!(
            uncharted_runtime_movie_fit_rect(2208, 1840, 1920, 1080),
            RuntimeRect {
                x: 0,
                y: 299,
                width: 2208,
                height: 1242
            }
        );
        // 16:9 movie on Fold cover (2092x1080) -> pillarboxed horizontally
        assert_eq!(
            uncharted_runtime_movie_fit_rect(2092, 1080, 1920, 1080),
            RuntimeRect {
                x: 86,
                y: 0,
                width: 1920,
                height: 1080
            }
        );
    }

    #[test]
    fn resize_and_fold_unfold_prompt_restart_when_size_changes() {
        assert!(!uncharted_runtime_resize_needs_restart(0, 0, 2208, 1840));
        assert!(!uncharted_runtime_resize_needs_restart(
            1920, 1080, 1920, 1080
        ));
        assert!(!uncharted_runtime_resize_needs_restart(
            1920, 1080, 1924, 1082
        ));
        // Fold cover -> unfolded
        assert!(uncharted_runtime_resize_needs_restart(
            2092, 1080, 2208, 1840
        ));
        // Fold unfolded -> cover
        assert!(uncharted_runtime_resize_needs_restart(
            2208, 1840, 2092, 1080
        ));
        // Live desktop window resize
        assert!(uncharted_runtime_resize_needs_restart(
            1280, 720, 1920, 1080
        ));
    }

    #[test]
    fn resize_monitor_debounces_drag_and_fold_transitions() {
        // Pixel Fold cover (2092x1080) -> unfolded (2208x1840)
        let mut monitor = ResizeMonitor::with_default_debounce((2092, 1080));
        assert!(!monitor.observe((2092, 1080), 0).needs_restart);
        assert!(!monitor.observe((2092, 1080), 300).needs_restart);

        // Rapid intermediate sizes during fold/drag do not trigger restart early.
        assert!(!monitor.observe((2140, 1300), 1000).needs_restart);
        assert!(!monitor.observe((2180, 1600), 1100).needs_restart);
        let first_unfold = monitor.observe((2208, 1840), 1200);
        assert!(!first_unfold.needs_restart);
        assert!(!first_unfold.just_settled);

        // Still within debounce window at +200 ms.
        assert!(!monitor.observe((2208, 1840), 1400).needs_restart);

        // Settles once stable for >= 250 ms.
        let settled = monitor.observe((2208, 1840), 1450);
        assert!(settled.needs_restart);
        assert!(settled.just_settled);
        assert_eq!(
            (settled.settled_width, settled.settled_height),
            (2208, 1840)
        );

        // Subsequent frames at the same size keep needs_restart=true without re-triggering just_settled.
        let steady = monitor.observe((2208, 1840), 1600);
        assert!(steady.needs_restart);
        assert!(!steady.just_settled);

        // Minimizing (0x0) is ignored and preserves the settled restart state.
        let minimized = monitor.observe((0, 0), 1700);
        assert!(minimized.needs_restart);
        assert_eq!(
            (minimized.settled_width, minimized.settled_height),
            (2208, 1840)
        );

        // Folding back to cover (within 16 px of startup) clears needs_restart once debounced.
        assert!(monitor.observe((2092, 1080), 2000).needs_restart);
        let refolded = monitor.observe((2092, 1080), 2250);
        assert!(!refolded.needs_restart);
        assert!(!refolded.just_settled);
        assert_eq!(
            (refolded.settled_width, refolded.settled_height),
            (2092, 1080)
        );
    }

    #[test]
    fn resize_monitor_from_first_extent_latches_and_debounces() {
        let mut monitor = ResizeMonitor::from_first_extent(RESIZE_DEBOUNCE_MS);
        assert_eq!(monitor.startup_size(), (0, 0));

        // Minimized 0x0 frames before first non-zero frame leave startup_size unlatched.
        let pre = monitor.observe_extent((0, 0), 10);
        assert_eq!(monitor.startup_size(), (0, 0));
        assert!(!pre.needs_restart);
        assert!(!pre.just_settled);

        // First non-zero extent latches baseline without a false restart prompt.
        let first = monitor.observe_extent((1600, 900), 100);
        assert_eq!(monitor.startup_size(), (1600, 900));
        assert!(!first.needs_restart);
        assert!(!first.just_settled);

        // Resize to 2560x1440 starts debounce; backwards timestamp does not settle early.
        assert!(!monitor.observe_extent((2560, 1440), 500).needs_restart);
        assert!(!monitor.observe_extent((2560, 1440), 400).needs_restart);

        // Debounced resize fires needs_restart && just_settled once >= 250 ms elapsed.
        let settled = monitor.observe_extent((2560, 1440), 750);
        assert!(settled.needs_restart);
        assert!(settled.just_settled);
        assert_eq!(
            (settled.settled_width, settled.settled_height),
            (2560, 1440)
        );

        // Resizing back to 1600x900 clears needs_restart once debounced.
        assert!(monitor.observe_extent((1600, 900), 1000).needs_restart);
        let back = monitor.observe_extent((1600, 900), 1250);
        assert!(!back.needs_restart);
        assert!(!back.just_settled);
        assert_eq!((back.settled_width, back.settled_height), (1600, 900));
    }

    #[test]
    fn safe_area_fits_inside_every_target_screen() {
        // 16:9 -> full frame
        assert_eq!(
            uncharted_runtime_safe_area(1920, 1080),
            RuntimeRect {
                x: 0,
                y: 0,
                width: 1920,
                height: 1080
            }
        );
        // 16:10 -> centered 16:9 band
        assert_eq!(
            uncharted_runtime_safe_area(2560, 1600),
            RuntimeRect {
                x: 0,
                y: 80,
                width: 2560,
                height: 1440
            }
        );
        // 3:2 (iPad mini and exact 3:2) -> letterboxed 16:9 safe area
        assert_eq!(
            uncharted_runtime_safe_area(2266, 1488),
            RuntimeRect {
                x: 0,
                y: 107,
                width: 2266,
                height: 1274
            }
        );
        assert_eq!(
            uncharted_runtime_safe_area(2160, 1440),
            RuntimeRect {
                x: 0,
                y: 112,
                width: 2160,
                height: 1215
            }
        );
        // 6:5 (Pixel Fold unfolded) -> letterboxed 16:9 safe area
        assert_eq!(
            uncharted_runtime_safe_area(2208, 1840),
            RuntimeRect {
                x: 0,
                y: 299,
                width: 2208,
                height: 1242
            }
        );
        // 17.4:9 (Fold cover 2092x1080) -> pillarboxed 16:9 safe area
        assert_eq!(
            uncharted_runtime_safe_area(2092, 1080),
            RuntimeRect {
                x: 86,
                y: 0,
                width: 1920,
                height: 1080
            }
        );
        // Zero dimensions -> zero rect without panicking
        assert_eq!(uncharted_runtime_safe_area(0, 1080), RuntimeRect::default());
        assert_eq!(uncharted_runtime_safe_area(1920, 0), RuntimeRect::default());
        // Invariant: every safe area stays within screen bounds and keeps 16:9 within 1 px.
        for (w, h) in [
            (2208, 1840),
            (2266, 1488),
            (2160, 1440),
            (1920, 1080),
            (2560, 1440),
            (2560, 1600),
            (2092, 1080),
        ] {
            let r = uncharted_runtime_safe_area(w, h);
            assert!(r.x + r.width <= w);
            assert!(r.y + r.height <= h);
            let aspect_diff = (u64::from(r.width) * 9).abs_diff(u64::from(r.height) * 16);
            assert!(aspect_diff <= 16, "{w}x{h} -> {r:?}");
        }
    }

    #[test]
    fn automatic_preferences_and_missing_patches() {
        let mut image = synthetic_image();
        let original = image.clone();
        // Extra movie memory is required; leave the original image intact without the sites.
        assert_eq!(
            automatic_patch(&mut image, (2560, 1600), &vars(&[]), &mut |_| {}),
            None
        );
        assert_eq!(image, original);
        let chosen = automatic_patch(
            &mut image,
            (2560, 1600),
            &vars(&[("BB_RESOLUTION", "1280x800")]),
            &mut |_| {},
        )
        .unwrap();
        assert_eq!(
            (chosen.width, chosen.height, chosen.direct_memory_mib),
            (1280, 800, 0)
        );
    }

    #[test]
    fn automatic_movie_preflight_requires_each_operation_before_any_write() {
        for missing in [0x10, 0x40, 0xa0] {
            let mut image = synthetic_image();
            let mut movie = movie_image();
            // Duplicate an allocation sequence: raw offset counts cannot prove completeness.
            let allocation = movie[0x40..0xa0].to_vec();
            movie[0x140..0x1a0].copy_from_slice(&allocation);
            movie[missing] = 0x90;
            if missing == 0x40 {
                movie[0x140] = 0x90;
            }
            image[0x2000..0x2200].copy_from_slice(&movie);
            let original = image.clone();
            assert_eq!(
                automatic_patch(&mut image, (2560, 1600), &vars(&[]), &mut |_| {}),
                None
            );
            assert_eq!(
                image, original,
                "incomplete movie operation at {missing:#x}"
            );
        }
    }

    #[test]
    fn malformed_preferences_use_the_measured_window() {
        for preference in [
            "1280x800junk",
            "4294968576x720",
            "1280x800x600",
            "-1280x800",
        ] {
            let mut image = synthetic_image();
            let movie = movie_image();
            image[0x2000..0x2000 + movie.len()].copy_from_slice(&movie);
            let chosen = automatic_patch(
                &mut image,
                (2560, 1600),
                &vars(&[("BB_RESOLUTION", preference)]),
                &mut |_| {},
            )
            .unwrap();
            assert_eq!((chosen.width, chosen.height), (2560, 1600), "{preference}");
        }
    }

    #[test]
    fn display_patch_on_a_synthetic_image() {
        let mut image = synthetic_image();
        let lines = run(
            &mut image,
            &[
                ("BB_GAME_RES", "2561x1441"), // odd numbers are made even
                ("BB_GAME_RT_MB", "256"),
                ("BB_GAME_RT2_MB", "64"),
                ("BB_GAME_FREE_MB", "100"),
            ],
        );
        assert_eq!((store(&image, 0), store(&image, 1)), (2560, 1440));
        assert_eq!((store(&image, 3), store(&image, 4)), (2560, 1440));
        assert_eq!((store(&image, 6), store(&image, 7)), (2560, 1440));
        assert_eq!((store(&image, 14), store(&image, 15)), (2560, 1440));
        let aspect = f32::from_bits(store(&image, 5));
        assert!(aspect > 1.77 && aspect < 1.78);
        // Still 16:9: the two aspect stores keep their value and are not counted as changed.
        assert_eq!(store(&image, 5), ASPECT_16_9);
        assert_eq!(store(&image, 8), store(&image, 5));
        assert_eq!((store(&image, 10), store(&image, 11)), (320, 360)); // 2560/8, 1440/4
        assert_eq!(store(&image, 12), 0xa00); // untouched
        assert_eq!(store(&image, 9), 0x3f80_0000);
        assert_eq!(get64(&image, TABLE + 8) >> 20, 2988 + 220); // pool: 256 + 64 - 100
        assert_eq!(get64(&image, TABLE + 32 + 8) >> 20, 140 + 64);
        assert_eq!(get64(&image, TABLE + 64 + 8) >> 20, 497 + 256);
        assert_eq!(get64(&image, TABLE + 96 + 8) >> 20, 77);
        assert_eq!(get64(&image, TOTAL + 2) >> 20, 4608 + 220);
        assert_eq!(
            lines,
            [
                "Display: render target heap (image offset 0x1040) +256 MiB, now 753 MiB",
                "Display: second render target heap (image offset 0x1020) +64 MiB, now 204 MiB",
                "Display: unreserved GPU memory (image offset 0x1060) -100 MiB, now 77 MiB",
                "Display: GPU memory pool (image offset 0x1000) +220 MiB, now 3208 MiB",
                "Display: memory total check (image offset 0x800) now 4828 MiB",
                "Display: BB_GAME_RES 2560x1440: 1 configuration block(s), 10 stores changed",
            ]
        );

        // The default size changes nothing, and prints nothing.
        let mut same = image.clone();
        let lines = run(
            &mut same,
            &[("BB_GAME_RES", "1920x1080"), ("BB_GAME_RT_MB", "256")],
        );
        assert_eq!(same, image);
        assert!(lines.is_empty());
    }

    #[test]
    fn sizes_outside_the_range_or_unreadable_change_nothing() {
        let original = synthetic_image();
        for res in [
            "",
            "garbage",
            "639x360",
            "640x359",
            "7681x4320",
            "7680x4321",
            "1920x1080",
            "1280 720",
            "+1280x720",
            "1280x720p",
            "-1280x720",
            "x720",
            "1280x",
        ] {
            let mut image = original.clone();
            let lines = run(&mut image, &[("BB_GAME_RES", res), ("BB_GAME_RT_MB", "64")]);
            assert_eq!(image, original, "{res:?}");
            assert!(lines.is_empty(), "{res:?}");
        }
        let mut image = original.clone();
        assert!(run(&mut image, &[]).is_empty());
        assert_eq!(image, original);
        // Shared `parse_resolution` (#952): ASCII whitespace, case-insensitive x/X/×, and odd-to-even rounding.
        for res in [
            "1280x720",
            " 1280x 720",
            "1280X720",
            "1280\u{00d7}720",
            "1281x721",
        ] {
            let mut image = original.clone();
            let lines = run(&mut image, &[("BB_GAME_RES", res)]);
            assert_eq!((store(&image, 0), store(&image, 1)), (1280, 720), "{res:?}");
            assert_eq!(
                lines.last().unwrap(),
                "Display: BB_GAME_RES 1280x720: 1 configuration block(s), 10 stores changed"
            );
        }
        // The edges of the range.
        let mut image = original.clone();
        run(&mut image, &[("BB_GAME_RES", "640x360")]);
        assert_eq!((store(&image, 0), store(&image, 1)), (640, 360));
        assert_eq!((store(&image, 10), store(&image, 11)), (80, 90));
        let mut image = original.clone();
        run(&mut image, &[("BB_GAME_RES", "7680x4320")]);
        assert_eq!((store(&image, 0), store(&image, 1)), (7680, 4320));
    }

    #[test]
    fn derived_values_round_up() {
        let mut image = synthetic_image();
        let lines = run(&mut image, &[("BB_GAME_RES", "1366x770")]);
        assert_eq!((store(&image, 0), store(&image, 1)), (1366, 770));
        assert_eq!((store(&image, 10), store(&image, 11)), (171, 193)); // (1366+7)/8, (770+3)/4
                                                                        // Not 16:9: both aspect stores change too.
        assert_eq!(store(&image, 5), (1366f32 / 770f32).to_bits());
        assert_eq!(store(&image, 8), store(&image, 5));
        assert_eq!(
            lines,
            ["Display: BB_GAME_RES 1366x770: 1 configuration block(s), 12 stores changed"]
        );
    }

    #[test]
    fn skipped_fields_stay_at_1920x1080() {
        let mut image = synthetic_image();
        let lines = run(
            &mut image,
            &[("BB_GAME_RES", "2560x1440"), ("BB_GAME_SKIP", "0x38,0x18")],
        );
        // +0x18 and +0x38 keep 1920; their heights (+0x1c, +0x3c) are other fields.
        assert_eq!((store(&image, 3), store(&image, 4)), (1920, 1440));
        assert_eq!((store(&image, 14), store(&image, 15)), (1920, 1440));
        assert_eq!((store(&image, 0), store(&image, 6)), (2560, 2560));
        assert_eq!(
            lines,
            ["Display: BB_GAME_RES 2560x1440: 1 configuration block(s), 8 stores changed"]
        );
        // Bit `disp / 4`: 0x1c shares nothing with 0x18; junk ends the list; >= 256 is ignored.
        assert_eq!(skip_fields(Some("1c".into())), 1 << 7);
        assert_eq!(
            skip_fields(Some("0x8;100;0X44".into())),
            (1 << 2) | (1 << 17)
        );
        assert_eq!(skip_fields(Some("8,zz,c".into())), 1 << 2);
        assert_eq!(skip_fields(Some(",8".into())), 0);
        assert_eq!(skip_fields(None), 0);
    }

    #[test]
    fn the_wide_store_and_the_window_end() {
        let mut image = vec![0u8; 0x400];
        // the first two stores of a block on rbx (0x43), then movabs rax, (1080<<32)|1920
        image[0x10..0x13].copy_from_slice(&[0xc7, 0x43, 0x08]);
        put32(&mut image, 0x13, 1920);
        image[0x17..0x1a].copy_from_slice(&[0xc7, 0x43, 0x0c]);
        put32(&mut image, 0x1a, 1080);
        image[0x40..0x42].copy_from_slice(&[0x48, 0xb8]);
        put32(&mut image, 0x42, 1920);
        put32(&mut image, 0x46, 1080);
        // a store on another base register is not part of the block
        image[0x60..0x63].copy_from_slice(&[0xc7, 0x40, 0x18]);
        put32(&mut image, 0x63, 1920);
        // past the window: untouched
        let late = 0x10 + BLOCK_WINDOW;
        image[late..late + 3].copy_from_slice(&[0xc7, 0x43, 0x18]);
        put32(&mut image, late + 3, 1920);
        let lines = run(&mut image, &[("BB_GAME_RES", "3840x2160")]);
        assert_eq!((get(&image, 0x13), get(&image, 0x1a)), (3840, 2160));
        assert_eq!((get(&image, 0x42), get(&image, 0x46)), (3840, 2160));
        assert_eq!(get(&image, 0x63), 1920);
        assert_eq!(get(&image, late + 3), 1920);
        assert_eq!(
            lines,
            ["Display: BB_GAME_RES 3840x2160: 1 configuration block(s), 3 stores changed"]
        );
    }

    #[test]
    fn budget_entries_are_checked_before_they_change() {
        let mut image = vec![0u8; 0x200];
        put_entry(&mut image, 0x00, 133, 6, 497); // changes
        put_entry(&mut image, 0x20, 133, 6, 200); // below 300 MiB
        put_entry(&mut image, 0x40, 133, 6, 1600); // above 1500 MiB
        put_entry(&mut image, 0x60, 133, 6, 561); // alignment not a power of two
        put64(&mut image, 0x70, 0x30_0000);
        put_entry(&mut image, 0x80, 133, 6, 561); // alignment 0
        put64(&mut image, 0x90, 0);
        put_entry(&mut image, 0xa0, 133, 2, 561); // another type
        put_entry(&mut image, 0xc8, 14, 6, 10); // 8-byte aligned, too small to give 100
        put_entry(&mut image, 0xe8, 14, 6, 177); // gives 100
        put_entry(&mut image, 0x108, 134, 6, 1024); // texture heap gives 64
        put_entry(&mut image, 0x128, 3, 2, 2988); // pool: 256 - 100 - 64
        let mut lines = Vec::new();
        let var = vars(&[
            ("BB_GAME_RT_MB", "256"),
            ("BB_GAME_FREE_MB", "100"),
            ("BB_GAME_TEX_MB", "64"),
        ]);
        grow_budget(&mut image, &var, &mut |line| lines.push(line.to_owned()));
        let mb = |at: usize| get64(&image, at + 8) >> 20;
        assert_eq!(
            [mb(0), mb(0x20), mb(0x40), mb(0x60), mb(0x80), mb(0xa0)],
            [753, 200, 1600, 561, 561, 561]
        );
        assert_eq!(
            [mb(0xc8), mb(0xe8), mb(0x108), mb(0x128)],
            [10, 77, 960, 3080]
        );
        assert_eq!(
            lines,
            [
                "Display: render target heap (image offset 0) +256 MiB, now 753 MiB",
                "Display: unreserved GPU memory (image offset 0xe8) -100 MiB, now 77 MiB",
                "Display: texture heap (image offset 0x108) -64 MiB, now 960 MiB",
                "Display: GPU memory pool (image offset 0x128) +92 MiB, now 3080 MiB",
            ]
        );
        // Nothing set: nothing at all, not even the total check.
        let mut image = vec![0u8; 0x40];
        image[0x10..0x1a].copy_from_slice(&MEMORY_TOTAL);
        let before = image.clone();
        grow_budget(&mut image, &vars(&[("BB_GAME_RT_MB", "junk")]), &mut |_| {});
        assert_eq!(image, before);
        // A budget whose pool does not move still rewrites the total to the same value.
        let mut lines = Vec::new();
        let var = vars(&[("BB_GAME_RT_MB", "64"), ("BB_GAME_FREE_MB", "64")]);
        grow_budget(&mut image, &var, &mut |line| lines.push(line.to_owned()));
        assert_eq!(image, before);
        assert_eq!(
            lines,
            ["Display: memory total check (image offset 0x10) now 4608 MiB"]
        );
    }

    /// The three movie sites, as the games have them.
    fn movie_image() -> Vec<u8> {
        let mut image = vec![0x90u8; 0x200];
        // cmp qword [rbx+0x10], 0x400000
        image[0x10..0x14].copy_from_slice(&[0x48, 0x81, 0x7b, 0x10]);
        put32(&mut image, 0x14, MOVIE_FRAME);
        // add rcx, 0x400000 ; mov qword [rax+disp32], 0x400000 ; ... mov qword [..], 0x30
        image[0x40..0x43].copy_from_slice(&[0x48, 0x81, 0xc1]);
        put32(&mut image, 0x43, MOVIE_FRAME);
        image[0x47..0x4a].copy_from_slice(&[0x48, 0xc7, 0x84]);
        put32(&mut image, 0x4f, MOVIE_FRAME);
        image[0x60..0x62].copy_from_slice(&[0xc7, 0x84]);
        put32(&mut image, 0x67, 0x30);
        // add r8, 0x400000 ; sub r8, rcx ; mov eax, 0xffffffff ; and r8, rax
        image[0xa0..0xa3].copy_from_slice(&[0x49, 0x81, 0xc0]);
        put32(&mut image, 0xa3, MOVIE_FRAME);
        image[0xa7..0xa9].copy_from_slice(&[0x49, 0x29]);
        image[0xaa] = 0xb8;
        put32(&mut image, 0xab, 0xffff_ffff);
        // add rdx, 0x400000 with neither tail: untouched
        image[0x100..0x103].copy_from_slice(&[0x48, 0x81, 0xc2]);
        put32(&mut image, 0x103, MOVIE_FRAME);
        image
    }

    #[test]
    fn movie_frame_buffers_grow_at_each_site() {
        let mut image = movie_image();
        assert_eq!(patch_movie_slots(&mut image, 8 << 20), 4);
        assert_eq!(
            [
                get(&image, 0x14),
                get(&image, 0x43),
                get(&image, 0x4f),
                get(&image, 0xa3)
            ],
            [8 << 20; 4]
        );
        assert_eq!(get(&image, 0x103), MOVIE_FRAME);
        // Through `patch`: only above 4 MiB, with its line before the summary.
        let mut image = movie_image();
        let lines = run(
            &mut image,
            &[("BB_GAME_RES", "2560x1440"), ("BB_GAME_MOVIE_MB", "12")],
        );
        assert_eq!(get(&image, 0x43), 12 << 20);
        assert_eq!(
            lines,
            [
                "Display: movie frame buffers 12 MiB: 4 places",
                "Display: BB_GAME_RES 2560x1440: 0 configuration block(s), 0 stores changed",
            ]
        );
        let original = movie_image();
        let mut image = original.clone();
        run(
            &mut image,
            &[("BB_GAME_RES", "2560x1440"), ("BB_GAME_MOVIE_MB", "4")],
        );
        assert_eq!(image, original);
    }

    #[test]
    fn movie_frame_buffers_never_wrap_to_zero_on_large_mb() {
        for raw in ["4096", "8192", "2048", "999999999999"] {
            let mut image = movie_image();
            let _ = run(
                &mut image,
                &[("BB_GAME_RES", "2560x1440"), ("BB_GAME_MOVIE_MB", raw)],
            );
            for at in [0x14, 0x43, 0x4f, 0xa3] {
                let value = get(&image, at);
                assert!(
                    (MOVIE_FRAME..0x8000_0000).contains(&value),
                    "BB_GAME_MOVIE_MB={raw} wrote {value:#x} at {at:#x}"
                );
            }
        }
    }

    #[test]
    fn a_site_at_the_very_end_is_not_read_past_the_image() {
        // The slot search looks 66 bytes ahead; the last position checked is 65 bytes from the
        // end, so its final store would be one byte past the image: it never matches.
        let mut image = movie_image();
        let end = 0x200 - 65;
        image[end..end + 3].copy_from_slice(&[0x48, 0x81, 0xc1]);
        put32(&mut image, end + 3, MOVIE_FRAME);
        image[end + 7..end + 10].copy_from_slice(&[0x48, 0xc7, 0x84]);
        put32(&mut image, end + 15, MOVIE_FRAME);
        image[end + 55] = 0xc7;
        image[end + 56] = 0x84;
        assert_eq!(patch_movie_slots(&mut image, 8 << 20), 4);
        assert_eq!(get(&image, end + 3), MOVIE_FRAME);
    }

    #[test]
    fn numbers_read_as_c_reads_them() {
        assert_eq!(c_signed(b"256"), 256);
        assert_eq!(c_signed(b"  -100MiB"), -100);
        assert_eq!(c_signed(b"+7"), 7);
        assert_eq!(c_signed(b"-1"), -1);
        assert_eq!(c_signed(b"junk"), 0);
        assert_eq!(c_signed(b""), 0);
        assert_eq!(c_signed(b"99999999999999999999"), i64::MAX);
        assert_eq!(c_signed(b"-99999999999999999999"), i64::MIN);
        assert_eq!(c_signed(b"-9223372036854775808"), i64::MIN);
        assert_eq!(
            render_size::parse_resolution("2560x1440", render_size::ParseMode::RenderBounds),
            Some((2560, 1440))
        );
        assert_eq!(
            render_size::parse_resolution("4294968576x720", render_size::ParseMode::RenderBounds),
            None
        );
        assert_eq!(
            render_size::parse_resolution("1280*720", render_size::ParseMode::RenderBounds),
            None
        );
        assert_eq!(offset(0), "0");
        assert_eq!(offset(0x1040), "0x1040");
    }

    #[test]
    fn full_sbs_auto_sizing_uses_per_eye_viewport() {
        let off = |_: &str| None;
        assert_eq!(stereo_per_eye_screen((2560, 1600), &off), (2560, 1600));

        let full_sbs = |k: &str| (k == "BB_STEREO_MODE").then(|| "full-sbs".to_owned());
        assert_eq!(
            stereo_per_eye_screen((2560, 1600), &full_sbs),
            render_size::OUTPUT_SIZE
        );
        assert_eq!(
            stereo_per_eye_screen((3840, 1080), &full_sbs),
            render_size::OUTPUT_SIZE
        );
        assert_eq!(stereo_per_eye_screen((5120, 1440), &full_sbs), (2560, 1440));

        let xreal_3d = |k: &str| match k {
            "BB_STEREO_MODE" => Some("xreal-auto".to_owned()),
            "BB_XREAL_SIMULATE" => Some("3d".to_owned()),
            _ => None,
        };
        assert_eq!(
            stereo_per_eye_screen((2560, 1600), &xreal_3d),
            render_size::OUTPUT_SIZE
        );
    }
}
