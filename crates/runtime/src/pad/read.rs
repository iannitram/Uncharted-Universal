//! Teaching guide — What it does: One pad read of `src/runtime_pad.c`: the gamepad in use, the keyboard and mouse, the mirrored-key filter, the...
//! How it fits: Called by crates/runtime/src/pad.rs, crates/runtime/src/pad/device_tests.rs; coordinates with super, super::ControllerInfo.
//! What to read next: crates/runtime/src/benchmark_run.rs and gpu/bbgpu.h.
//!
//! One pad read of `src/runtime_pad.c`: the gamepad in use, the keyboard and mouse, the
//! mirrored-key filter, the scripted input (`BB_PAD_FILE`, record and replay) and the
//! `BB_BENCHMARK` path that replaces all of it.

use super::camera::{mouse_axis, Camera, MOUSE_DEGREES_PER_PIXEL};
use super::host::{
    axis, Host, MouseSample, PadId, BUTTON_COUNT, BUTTON_SOUTH, BUTTON_TOUCHPAD, SCANCODE_COUNT,
    SCANCODE_F9,
};
use super::input::*;
use super::{note, now_us, PadData, PadTouch};
use std::io::Write as _;
use std::sync::{Arc, Mutex};
use std::time::SystemTime;

const MAX_GAMEPADS: usize = 8;

fn axis_byte(v: i16) -> u8 {
    ((i32::from(v) + 32768) >> 8).clamp(0, 255) as u8
}

fn trigger_byte(v: i16) -> u8 {
    (i32::from(v) >> 7).clamp(0, 255) as u8
}

fn touch_axis(v: f32, max: i32) -> u16 {
    (if v <= 0.0 {
        0
    } else if v >= 1.0 {
        max
    } else {
        (v * max as f32 + 0.5) as i32
    }) as u16
}

fn touch_click(d: &mut PadData, right: bool) {
    d.buttons |= button::TOUCHPAD;
    d.touch_count = 1;
    d.touches[0] = PadTouch {
        x: if right { 1440 } else { 480 },
        y: 471,
        id: 0,
        reserve: [0; 3],
    };
}

/// Keys, clicks and wheel steps that a desktop layout makes from the controller, and the
/// gamepad changes that tell them apart. See [`Pad::filter_mirrored_input`].
struct Mirror {
    pad_prev: u64,
    pad_changes: [u64; 8],
    pad_change_next: usize,
    held: Vec<bool>,
    muted: Vec<bool>,
    out: Vec<bool>,
    down_at: Vec<u64>,
    wheel_at: [u64; 2],
}

const MIRROR_SOURCES: usize = SCANCODE_COUNT + 8;

impl Mirror {
    fn new() -> Mirror {
        Mirror {
            pad_prev: 0,
            pad_changes: [0; 8],
            pad_change_next: 0,
            held: vec![false; MIRROR_SOURCES],
            muted: vec![false; MIRROR_SOURCES],
            out: vec![false; SCANCODE_COUNT],
            down_at: vec![0; MIRROR_SOURCES],
            wheel_at: [0; 2],
        }
    }

    fn near_change(&self, at: u64, window: u64) -> bool {
        self.pad_changes
            .iter()
            .any(|&t| t != 0 && t + window >= at && t <= at + window)
    }
}

/// The scripted input of `BB_PAD_FILE`.
struct Injected {
    buttons: u32,
    stick: [i32; 4],
    touch_side: i32,
    mouse: [f32; 2],
}

#[derive(Clone, Copy, PartialEq)]
struct PadSample {
    ms: u32,
    buttons: u32,
    axes: [u8; 4],
    l2: u8,
    r2: u8,
}

/// One open controller's sample for [`PadChoice`]: host id (non-zero), non-trigger button mask
/// (bits 62 and 63 are reserved for triggers and ignored), and analog triggers in `0..=32767`.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ChoicePad {
    pub id: u32,
    pub buttons: u64,
    pub left_trigger: i32,
    pub right_trigger: i32,
}

const CHOICE_TOGETHER_MS: u64 = 50;
const CHOICE_BUSY_MS: u64 = 2000;
const CHOICE_TRIGGER_DOWN: i32 = 12000;
const CHOICE_TRIGGER_UP: i32 = 6000;
const CHOICE_LEFT_TRIGGER: u64 = 1 << 62;
const CHOICE_RIGHT_TRIGGER: u64 = 1 << 63;
const CHOICE_TRIGGERS: u64 = CHOICE_LEFT_TRIGGER | CHOICE_RIGHT_TRIGGER;

#[derive(Clone, Copy, Default)]
struct KnownPad {
    id: u32,
    down: u64,
    pressed: u64,
    changed: u64,
    any: bool,
    waits: bool,
    since: u64,
    together: i32,
}

/// Active-pad selector and duplicate-controller deduplicator (adapted from
/// `universal-libs` v0.5.0 `pad::choice::PadChoice`, MIT).
///
/// Keeps the first controller in host order while it stays connected and responsive, switching
/// away only when another pad reports a fresh non-trigger press while the current pad does not
/// react. Two pads that react to the same press within 50 ms (e.g. a real controller plus a
/// DS4Windows or Steam Input virtual copy) are deduplicated in favor of the earlier pad in host
/// order. Buttons already held when connecting and half-pressed/stuck triggers never steal focus,
/// and a pad actively played in the last 2 s is not interrupted.
#[derive(Default)]
pub struct PadChoice {
    known: Vec<KnownPad>,
    used: u32,
}

impl PadChoice {
    /// Creates an empty selector with no controllers tracked yet.
    pub const fn new() -> Self {
        Self {
            known: Vec::new(),
            used: 0,
        }
    }

    /// Evaluates one frame's open controllers in host order at `now_ms`, returning the chosen pad
    /// id (`0` when no controller is connected).
    pub fn choose(&mut self, pads: &[ChoicePad], now_ms: u64) -> u32 {
        let mut known: Vec<KnownPad> = Vec::with_capacity(pads.len());
        for p in pads {
            if p.id == 0 {
                continue;
            }
            let old = self.known.iter().find(|k| k.id == p.id).copied();
            let mut k = old.unwrap_or_default();
            let mut down = p.buttons & !CHOICE_TRIGGERS;
            let left = if k.down & CHOICE_LEFT_TRIGGER != 0 {
                CHOICE_TRIGGER_UP
            } else {
                CHOICE_TRIGGER_DOWN
            };
            let right = if k.down & CHOICE_RIGHT_TRIGGER != 0 {
                CHOICE_TRIGGER_UP
            } else {
                CHOICE_TRIGGER_DOWN
            };
            if p.left_trigger > left {
                down |= CHOICE_LEFT_TRIGGER;
            }
            if p.right_trigger > right {
                down |= CHOICE_RIGHT_TRIGGER;
            }
            if old.is_none() {
                k.id = p.id;
            } else if down != k.down {
                k.changed = now_ms;
                let pressed = down & !k.down;
                if pressed != 0 {
                    k.pressed = now_ms;
                    k.any = true;
                }
                if pressed & !CHOICE_TRIGGERS != 0 && !k.waits {
                    k.waits = true;
                    k.since = now_ms;
                }
            }
            k.down = down;
            known.push(k);
        }
        self.known = known;

        let Some(used_index) = self.known.iter().position(|k| k.id == self.used) else {
            self.used = self.known.first().map_or(0, |k| k.id);
            for k in &mut self.known {
                k.waits = false;
                k.together = 0;
            }
            return self.used;
        };
        self.known[used_index].waits = false;
        for i in 0..self.known.len() {
            if !self.known[i].waits {
                continue;
            }
            let used = self.known[used_index];
            let since = self.known[i].since;
            if used.any
                && used.pressed.wrapping_add(CHOICE_TOGETHER_MS) >= since
                && used.pressed <= since.wrapping_add(CHOICE_TOGETHER_MS)
            {
                self.known[i].waits = false;
                self.known[i].together = (self.known[i].together + 1).min(5);
                if i < used_index {
                    return self.use_next(used_index, i);
                }
            } else if now_ms.wrapping_sub(since) > CHOICE_TOGETHER_MS {
                self.known[i].waits = false;
                let busy = (used.down & !CHOICE_TRIGGERS) != 0
                    && now_ms.wrapping_sub(used.changed) < CHOICE_BUSY_MS;
                if busy {
                    continue;
                }
                if self.known[i].together > 0 {
                    self.known[i].together -= 1;
                } else {
                    return self.use_next(used_index, i);
                }
            }
        }
        self.used
    }

    /// Returns the first non-copy pad with a pending fresh button press while the active pad is
    /// idle (not busy), allowing immediate single-poll handoff while [`PadChoice::choose`] keeps
    /// exact 50 ms deduplication state and snaps back if the earlier pad also reacts.
    pub(crate) fn provisional_switch(&self, now_ms: u64) -> Option<u32> {
        let used_index = self.known.iter().position(|k| k.id == self.used)?;
        let used = self.known[used_index];
        let busy = (used.down & !CHOICE_TRIGGERS) != 0
            && now_ms.wrapping_sub(used.changed) < CHOICE_BUSY_MS;
        if busy {
            return None;
        }
        self.known
            .iter()
            .find(|k| k.id != self.used && k.waits && k.together == 0)
            .map(|k| k.id)
    }

    fn use_next(&mut self, used_index: usize, next_index: usize) -> u32 {
        self.known[used_index].together = self.known[next_index].together;
        self.known[next_index].together = 0;
        for k in &mut self.known {
            k.waits = false;
        }
        self.used = self.known[next_index].id;
        self.used
    }
}

/// The state of the module under the pad lock.
pub struct Pad {
    pub host: Box<dyn Host>,
    pub settings: Settings,
    pub camera: Arc<Mutex<Camera>>,
    pub input: Input,
    loaded: bool,
    /// 0 not tried, 1 up, -1 failed.
    ready: i8,
    pub pads: Vec<PadId>,
    pub current: Option<PadId>,
    choice: PadChoice,
    pub listed_us: u64,
    pub connected_count: u8,
    pub reads: usize,
    mouse_vx: f32,
    mouse_vy: f32,
    mouse_last_us: u64,
    wheel_until_us: [u64; 2],
    mirror: Mirror,
    layout_logged: bool,
    prompts_device: i32,
    deck_touched: bool,
    motion: bool,
    sensors_on: Option<PadId>,
    injected: Injected,
    inject_last_check: u64,
    inject_mtime: Option<(SystemTime, u64)>,
    replay_armed: u8,
    replay_start: u64,
    replay: Vec<PadSample>,
    replay_next: usize,
    replay_loaded: bool,
    record_file: Option<std::fs::File>,
    record_start: u64,
    record_last: Option<PadSample>,
    f9_was_down: bool,
    mouse_inject_us: u64,
    hold_after_capture: bool,
    pub opened: bool,
    pub initialized: bool,
}

impl Pad {
    pub fn new(host: Box<dyn Host>, settings: Settings, camera: Arc<Mutex<Camera>>) -> Pad {
        Pad {
            host,
            settings,
            camera,
            input: Input::unloaded(),
            loaded: false,
            ready: 0,
            pads: Vec::new(),
            current: None,
            choice: PadChoice::new(),
            listed_us: 0,
            connected_count: 0,
            reads: 0,
            mouse_vx: 0.0,
            mouse_vy: 0.0,
            mouse_last_us: 0,
            wheel_until_us: [0; 2],
            mirror: Mirror::new(),
            layout_logged: false,
            prompts_device: -1,
            deck_touched: false,
            motion: false,
            sensors_on: None,
            injected: Injected {
                buttons: 0,
                stick: [-1; 4],
                touch_side: -1,
                mouse: [0.0; 2],
            },
            inject_last_check: 0,
            inject_mtime: None,
            replay_armed: 0,
            replay_start: 0,
            replay: Vec::new(),
            replay_next: 0,
            replay_loaded: false,
            record_file: None,
            record_start: 0,
            record_last: None,
            f9_was_down: false,
            mouse_inject_us: 0,
            hold_after_capture: false,
            opened: false,
            initialized: false,
        }
    }

    fn camera(&self) -> std::sync::MutexGuard<'_, Camera> {
        self.camera
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// The gamepad subsystem was started by the caller (`--controller-watch`).
    pub fn mark_ready(&mut self) {
        self.ready = 1;
    }

    /// Reads `input.ini` on the first read and gives the camera its part.
    pub fn load_input(&mut self) {
        if self.loaded {
            return;
        }
        self.loaded = true;
        self.input = Input::load(self.host.as_mut(), &self.settings);
        self.camera().input = self.input.camera;
        self.host.mouse_configure(self.input.mouse_look);
    }

    /// Every connected gamepad stays open and [`PadChoice`] selects and deduplicates the active
    /// one in host order, preferring the pad that actually reports fresh button input over silent
    /// virtual receivers or duplicate DS4Windows/Steam Input copies (issues #60, #61).
    fn list_gamepads(&mut self) {
        let mut i = 0;
        while i < self.pads.len() {
            let id = self.pads[i];
            if self.host.connected(id) {
                i += 1;
                continue;
            }
            if self.current == Some(id) {
                self.current = None;
            }
            self.host.close(id);
            self.pads.remove(i);
        }
        for id in self.host.pads() {
            if self.pads.len() >= MAX_GAMEPADS {
                break;
            }
            if self.pads.contains(&id) || !self.host.open(id) {
                continue;
            }
            self.pads.push(id);
            self.connected_count = self.connected_count.wrapping_add(1);
            note(&format!(
                "Runtime: gamepad connected: {}",
                self.host.name(id)
            ));
        }
    }

    fn pad_choice_sample(&self, id: PadId) -> ChoicePad {
        let mut buttons = 0u64;
        for b in 0..BUTTON_COUNT.min(62) {
            if self.host.button(id, b) {
                buttons |= 1u64 << b;
            }
        }
        ChoicePad {
            id,
            buttons,
            left_trigger: i32::from(self.host.axis(id, axis::LEFT_TRIGGER)),
            right_trigger: i32::from(self.host.axis(id, axis::RIGHT_TRIGGER)),
        }
    }

    /// The pad the game reads (`current_gamepad`). Starts the gamepad subsystem on first use.
    pub fn current_gamepad(&mut self) -> Option<PadId> {
        if self.ready == 0 {
            self.host.hints();
            self.ready = if self.host.pads_ready() || self.host.init_pads().is_ok() {
                1
            } else {
                -1
            };
        }
        if self.ready < 0 {
            return None;
        }
        self.pick_gamepad(now_us())
    }

    pub fn pick_gamepad(&mut self, now: u64) -> Option<PadId> {
        // Refresh SDL3's gamepad state before listing or polling: when no window event loop is
        // pumping on this thread (or before the window thread's next poll), SDL_GetGamepads() and
        // SDL_GetGamepadButton/Axis() otherwise keep stale/zero state even after SDL_OpenGamepad().
        self.host.update_pads();
        if self.current.is_none_or(|id| !self.host.connected(id))
            || now.wrapping_sub(self.listed_us) > 500_000
        {
            self.listed_us = now;
            self.list_gamepads();
        }
        let samples: Vec<ChoicePad> = self
            .pads
            .iter()
            .map(|&id| self.pad_choice_sample(id))
            .collect();
        let now_ms = now / 1000;
        let picked = self.choice.choose(&samples, now_ms);
        let effective = if picked != 0 {
            self.choice.provisional_switch(now_ms).unwrap_or(picked)
        } else {
            0
        };
        let chosen = (effective != 0).then_some(effective);
        if chosen != self.current {
            if let (Some(_), Some(id)) = (self.current, chosen) {
                note(&format!("Runtime: gamepad in use: {}", self.host.name(id)));
            }
            self.current = chosen;
        }
        self.current
    }

    /// Where the layout put each character key the player chose, once the keyboard is up.
    fn log_layout_keys(&self) {
        for (a, action) in ACTION_TABLE.iter().enumerate() {
            for bind in &self.input.keys[a] {
                if let Bind::Layout(key) = *bind {
                    let code = self.host.scancode_from_keycode(key);
                    note(&format!(
                        "Runtime: key.{} {}: the key labelled so in this keyboard layout (US position {})",
                        action.name,
                        self.host.key_name(key),
                        code.map_or_else(|| "none".to_string(), |c| self.host.scancode_name(c))
                    ));
                }
            }
        }
    }

    fn bind_down(&self, bind: &Bind, keys: Option<&[bool]>, mouse: u32, now: u64) -> bool {
        match *bind {
            Bind::None => false,
            Bind::Key(code) => keys.is_some_and(|k| k.get(code as usize).copied().unwrap_or(false)),
            Bind::Layout(key) => keys.is_some_and(|k| {
                self.host
                    .scancode_from_keycode(key)
                    .is_some_and(|code| k.get(code as usize).copied().unwrap_or(false))
            }),
            Bind::Mouse(mask) => mouse & mask != 0,
            Bind::Wheel(step) => now < self.wheel_until_us[usize::from(step <= 0)],
        }
    }

    fn action_down(&self, a: usize, keys: Option<&[bool]>, mouse: u32, now: u64) -> bool {
        self.input.keys[a]
            .iter()
            .any(|bind| self.bind_down(bind, keys, mouse, now))
    }

    /// A desktop that turns controller buttons into keys and clicks while the game reads the
    /// controller itself (Steam's desktop layout on a Steam Deck in Desktop Mode: B is Escape,
    /// Y is Enter, the triggers are mouse clicks) gave every press twice: B for cover also
    /// opened the game's menu (issue #66). Such a copy goes down within a few milliseconds of
    /// the real button, so while a gamepad is open a key or mouse button counts only once it
    /// has been held for `BB_KEY_MIRROR_MS` (default 60) with no gamepad button changing around
    /// its press; a mirrored one stays ignored until released. The sticks count as gamepad
    /// changes too (each axis in steps of a quarter past a dead zone), and a wheel step is held
    /// back as long and dropped the same way: a layout that turns the stick into arrow keys or
    /// the trackpad into the wheel gave the d-pad (the weapon selection) while Drake left cover
    /// (issue #75). `BB_KEY_MIRROR_MS=0`: off.
    ///
    /// `keys` is replaced by the filtered keys when there is a keyboard.
    pub fn filter_mirrored_input(
        &mut self,
        pad: Option<PadId>,
        now: u64,
        keys: &mut Option<Vec<bool>>,
        mouse: &mut u32,
        wheel: &mut i32,
    ) {
        let window = u64::from(self.settings.mirror_ms.max(0) as u32) * 1000;
        let Some(pad) = pad.filter(|_| window != 0) else {
            return;
        };
        // When the gamepad's buttons, triggers or sticks last changed (a few times, for presses
        // that arrive just after).
        let mut state = 0u64;
        for b in 0..BUTTON_COUNT.min(32) {
            if self.host.button(pad, b) {
                state |= 1 << b;
            }
        }
        if self.host.axis(pad, axis::LEFT_TRIGGER) > 8000 {
            state |= 1 << 62;
        }
        if self.host.axis(pad, axis::RIGHT_TRIGGER) > 8000 {
            state |= 1 << 63;
        }
        for (a, stick) in [axis::LEFT_X, axis::LEFT_Y, axis::RIGHT_X, axis::RIGHT_Y]
            .into_iter()
            .enumerate()
        {
            let v = i32::from(self.host.axis(pad, stick));
            let size = v.unsigned_abs() as u64;
            let step = if size < 10000 {
                0
            } else {
                1 + (size - 10000) / 6000
            }; // 0..4
            state |= (step | if v < 0 { 8 } else { 0 }) << (32 + 4 * a);
        }
        let m = &mut self.mirror;
        if state != m.pad_prev {
            m.pad_prev = state;
            m.pad_changes[m.pad_change_next % 8] = now;
            m.pad_change_next += 1;
        }
        let mouse_in = *mouse;
        let mut mouse_out = 0u32;
        for i in 0..MIRROR_SOURCES {
            let down = if i < SCANCODE_COUNT {
                keys.as_ref()
                    .is_some_and(|k| k.get(i).copied().unwrap_or(false))
            } else {
                (mouse_in >> (i - SCANCODE_COUNT)) & 1 != 0
            };
            let mut pass = false;
            if !down {
                m.held[i] = false;
                m.muted[i] = false;
            } else {
                if !m.held[i] {
                    m.held[i] = true;
                    m.muted[i] = false;
                    m.down_at[i] = now;
                }
                if !m.muted[i] && m.near_change(m.down_at[i], window) {
                    m.muted[i] = true;
                }
                pass = !m.muted[i] && now.wrapping_sub(m.down_at[i]) >= window;
            }
            if i < SCANCODE_COUNT {
                m.out[i] = pass;
            } else if pass {
                mouse_out |= 1 << (i - SCANCODE_COUNT);
            }
        }
        if keys.is_some() {
            *keys = Some(m.out.clone());
        }
        *mouse = mouse_out;
        // Wheel steps: up, down. One waits BB_KEY_MIRROR_MS; a gamepad change around it drops it.
        let w = *wheel;
        *wheel = 0;
        for d in 0..2 {
            if (if d == 1 { w < 0 } else { w > 0 }) && m.wheel_at[d] == 0 {
                m.wheel_at[d] = now;
            }
            if m.wheel_at[d] == 0 {
                continue;
            }
            if m.near_change(m.wheel_at[d], window) {
                m.wheel_at[d] = 0;
            } else if now.wrapping_sub(m.wheel_at[d]) >= window {
                m.wheel_at[d] = 0;
                *wheel = if d == 1 { -1 } else { 1 };
            }
        }
    }

    /// The host's side of one read: controller, keyboard and mouse together.
    fn sample_host(&mut self, d: &mut PadData) {
        *d = PadData::neutral();
        d.connected = 1;
        d.connected_count = self.connected_count.max(1);
        d.timestamp = now_us();
        self.load_input();
        let g = self.current_gamepad();
        let MouseSample {
            captured,
            dx: mdx,
            dy: mdy,
            buttons: mut mouse,
            mut wheel,
        } = self.host.mouse_sample();
        if self.host.overlay_captures_input() {
            return; // settings menu open: neutral input
        }
        // Scripted runs (BB_PAD_FILE) ignore the player's controller and keyboard: a pad in
        // use on the same PC reached the test window (BB_PAD_HOST=1 keeps them).
        let scripted = self
            .settings
            .pad_file
            .as_deref()
            .is_some_and(|f| !f.is_empty())
            && !self.settings.pad_host;
        if scripted {
            return;
        }
        let now = d.timestamp;
        let mut keys = self.host.keyboard();
        // Steam's desktop layout (issues #66, #75).
        self.filter_mirrored_input(g, now, &mut keys, &mut mouse, &mut wheel);
        if wheel > 0 {
            self.wheel_until_us[0] = now + 80_000;
        }
        if wheel < 0 {
            self.wheel_until_us[1] = now + 80_000;
        }
        if keys.is_some() && !self.layout_logged {
            self.layout_logged = true;
            self.log_layout_keys();
        }
        let k = keys.as_deref();
        if let Some(g) = g {
            for (b, action) in self.input.pad.iter().copied().zip(ACTION_TABLE.iter()) {
                let ps = action.ps;
                if b >= 0 && self.host.button(g, b) {
                    d.buttons |= ps;
                } else if b == PAD_TRIGGER_LEFT || b == PAD_TRIGGER_RIGHT {
                    let v = trigger_byte(self.host.axis(
                        g,
                        if b == PAD_TRIGGER_LEFT {
                            axis::LEFT_TRIGGER
                        } else {
                            axis::RIGHT_TRIGGER
                        },
                    ));
                    if v > 30 {
                        d.buttons |= ps;
                    }
                    if ps == button::L2 && v > d.l2 {
                        d.l2 = v;
                    }
                    if ps == button::R2 && v > d.r2 {
                        d.r2 = v;
                    }
                }
            }
            if self.host.button(g, BUTTON_TOUCHPAD) {
                d.buttons |= button::TOUCHPAD; // DualSense/DS4 click
            }
            if d.buttons & button::L2 != 0 && d.l2 == 0 {
                d.l2 = 255;
            }
            if d.buttons & button::R2 != 0 && d.r2 == 0 {
                d.r2 = 255;
            }
            d.left_x = axis_byte(self.host.axis(g, axis::LEFT_X));
            d.left_y = axis_byte(self.host.axis(g, axis::LEFT_Y));
            d.right_x = axis_byte(self.host.axis(g, axis::RIGHT_X));
            d.right_y = axis_byte(self.host.axis(g, axis::RIGHT_Y));
            if self.input.pad_invert_y {
                d.right_y = 255 - d.right_y;
            }
            for (finger, f) in self.host.fingers(g).into_iter().enumerate() {
                if d.touch_count >= 2 {
                    break;
                }
                if f.down {
                    d.touches[usize::from(d.touch_count)] = PadTouch {
                        x: touch_axis(f.x, 1919),
                        y: touch_axis(f.y, 942),
                        id: finger as u8,
                        reserve: [0; 3],
                    };
                    d.touch_count += 1;
                }
            }
            if self.motion {
                self.read_motion(g, d);
            }
        }
        // The device used last picks the button prompts: the game's PlayStation buttons or
        // pictures of the bound keys. A stick counts past half way, the mouse when it moves
        // more than a few pixels.
        let far = |v: u8| (i32::from(v) - 128).abs() > 64;
        let pad_used = g.is_some()
            && (d.buttons != 0
                || d.l2 > 60
                || d.r2 > 60
                || far(d.left_x)
                || far(d.left_y)
                || far(d.right_x)
                || far(d.right_y));
        let mut keys_used = mouse != 0 || wheel != 0 || (captured && mdx.abs() + mdy.abs() > 3.0);
        for a in 0..ACTIONS {
            if keys_used {
                break;
            }
            keys_used = self.action_down(a, k, mouse, now);
        }
        // Steam Deck mode (BB_DECK_PROMPTS=1) starts with the active controller's pictures (the
        // Deck's own, or a PlayStation or other pad connected over USB or Bluetooth) instead of
        // the keys, until the player uses a controller or the keyboard and mouse.
        if self.settings.deck_prompts && !self.deck_touched {
            if pad_used || keys_used {
                self.deck_touched = true;
            } else {
                let device = g.map_or(2, |g| self.host.prompts_device(g));
                if device != self.prompts_device {
                    self.prompts_device = device;
                    self.host.prompts_controller(device);
                }
            }
        }
        if pad_used != keys_used {
            let device = match g {
                Some(g) if pad_used => self.host.prompts_device(g),
                _ => 0,
            };
            if device != self.prompts_device {
                self.prompts_device = device;
                self.host.prompts_controller(device);
            }
        }
        // Keyboard and mouse, together with the controller.
        for (a, action) in ACTION_TABLE.iter().enumerate().take(16) {
            if self.action_down(a, k, mouse, now) {
                d.buttons |= action.ps;
            }
        }
        if d.buttons & button::L2 != 0 {
            d.l2 = 255;
        }
        if d.buttons & button::R2 != 0 {
            d.r2 = 255;
        }
        // The touchpad button without a finger on a touch surface is a left-side click.
        if d.buttons & button::TOUCHPAD != 0 && d.touch_count == 0 {
            touch_click(d, false);
        }
        let dir = |this: &Pad, plus: usize, minus: usize| {
            i32::from(this.action_down(plus, k, mouse, now))
                - i32::from(this.action_down(minus, k, mouse, now))
        };
        let lx = dir(self, A_LS_RIGHT, A_LS_LEFT);
        let ly = dir(self, A_LS_DOWN, A_LS_UP);
        if lx != 0 {
            d.left_x = if lx < 0 { 0 } else { 255 };
        }
        if ly != 0 {
            d.left_y = if ly < 0 { 0 } else { 255 };
        }
        let rx = dir(self, A_RS_RIGHT, A_RS_LEFT);
        let ry = dir(self, A_RS_DOWN, A_RS_UP);
        if rx != 0 {
            d.right_x = if rx < 0 { 0 } else { 255 };
        }
        if ry != 0 {
            d.right_y = if ry < 0 { 0 } else { 255 };
        }
        self.route_mouse(d, now, captured, mdx, mdy, rx != 0, ry != 0);
    }

    /// Gyro and accelerometer, once the game turned the motion sensor on. The game's
    /// acceleration is in g, SDL's in m/s^2; both report angular velocity in rad/s.
    fn read_motion(&mut self, g: PadId, d: &mut PadData) {
        if self.sensors_on != Some(g) {
            if let Some(old) = self.sensors_on {
                self.host.sensors(old, false);
            }
            self.host.sensors(g, true);
            self.sensors_on = Some(g);
        }
        if let Some(gyro) = self.host.gyro(g) {
            d.angular_velocity = gyro;
        }
        if let Some(accel) = self.host.accel(g) {
            d.acceleration = accel.map(|v| v / 9.80665);
        }
    }

    /// `scePadSetMotionSensorState`.
    pub fn set_motion(&mut self, on: bool) {
        self.motion = on;
        if !on {
            if let Some(old) = self.sensors_on.take() {
                self.host.sensors(old, false);
            }
        }
    }

    /// Where the game's camera or joypad state takes the mouse directly (their callbacks ran in
    /// the last 100 ms), the motion goes there: the follow camera turns with the mouse
    /// (vertically too where its arc is known), with the right stick held a little the same way
    /// (`follow_push`); aiming, other cameras and a follow camera that keeps no turns get the
    /// mouse as a right stick value in the joypad state (all three games). Where a build's
    /// hooks were not found, the mouse is a right stick byte here.
    #[allow(clippy::too_many_arguments)]
    fn route_mouse(
        &mut self,
        d: &mut PadData,
        now: u64,
        captured: bool,
        mdx: f32,
        mdy: f32,
        rx: bool,
        ry: bool,
    ) {
        let (direct_x, direct_y) = {
            let mut c = self.camera();
            let recent = |at: u64| at != 0 && now.wrapping_sub(at) < 100_000;
            let following = recent(c.camera_hook_us);
            let joypad = recent(c.sticks_hook_us);
            let cover = recent(c.cover_hook_us); // raw mouse only
            let raw_aiming = c.raw_aim_armed(now); // raw mouse only
            c.sample += 1;
            for q in 0..2 {
                if captured && (following || joypad || cover) {
                    c.dx[q] += mdx;
                    c.dy[q] += mdy;
                } else {
                    c.dx[q] = 0.0;
                    c.dy[q] = 0.0;
                }
            }
            // Kept while aiming: at low frame rates the aim controller runs only every 100-200 ms.
            if captured && raw_aiming {
                c.aim_dx += mdx;
                c.aim_dy += mdy;
            } else {
                c.aim_dx = 0.0;
                c.aim_dy = 0.0;
            }
            let held = c.aim_held;
            (
                joypad || raw_aiming || (cover && !held) || (following && !held && c.follow_direct),
                joypad
                    || raw_aiming
                    || (cover && !held)
                    || (following && !held && c.follow_direct && c.follow_has_arc),
            )
        };
        if captured && direct_x && direct_y {
            self.mouse_vx = 0.0;
            self.mouse_vy = 0.0;
            self.mouse_last_us = 0;
        } else if captured {
            let mut dt = if self.mouse_last_us != 0 {
                now.wrapping_sub(self.mouse_last_us) as f32 * 1e-6
            } else {
                0.0
            };
            self.mouse_last_us = now;
            let (sensitivity, invert) = {
                let c = self.camera();
                (c.input.mouse_sensitivity, c.input.mouse_invert_y)
            };
            if dt > 0.0 {
                dt = dt.min(0.1);
                // Turn rate in degrees/s, smoothed over 12 ms (mouse reports arrive in bursts).
                let alpha = 1.0 - (-dt / 0.012).exp();
                let scale = MOUSE_DEGREES_PER_PIXEL * sensitivity;
                self.mouse_vx += alpha * (mdx / dt * scale - self.mouse_vx);
                self.mouse_vy +=
                    alpha * ((if invert { -mdy } else { mdy }) / dt * scale - self.mouse_vy);
                if mdx == 0.0 && self.mouse_vx > -1.0 && self.mouse_vx < 1.0 {
                    self.mouse_vx = 0.0;
                }
                if mdy == 0.0 && self.mouse_vy > -1.0 && self.mouse_vy < 1.0 {
                    self.mouse_vy = 0.0;
                }
            }
            if self.mouse_vx != 0.0 && !rx && !direct_x {
                d.right_x = mouse_axis(self.mouse_vx);
            }
            if self.mouse_vy != 0.0 && !ry && !direct_y {
                d.right_y = mouse_axis(self.mouse_vy);
            }
        } else {
            self.mouse_vx = 0.0;
            self.mouse_vy = 0.0;
            self.mouse_last_us = 0;
        }
    }

    /// `BB_PAD_FILE=<file>`: scripted input for automated runs. The file holds
    /// whitespace-separated tokens, re-read when it changes: button names (cross circle square
    /// triangle l1 r1 l2 r2 l3 r3 options touchpad touchpad_left touchpad_right up down left
    /// right) are held while listed; touchpad defaults to a left-side click; lx= ly= rx= ry=
    /// (0..255) override the sticks; mx= my= move the mouse (pixels/s). An empty file releases
    /// everything.
    fn read_inject(&mut self) {
        let Some(path) = self.settings.pad_file.clone().filter(|p| !p.is_empty()) else {
            return;
        };
        let now = now_us();
        if now.wrapping_sub(self.inject_last_check) < 20_000 {
            return;
        }
        self.inject_last_check = now;
        let Ok(meta) = std::fs::metadata(&path) else {
            return;
        };
        // Whole-second mtimes on some systems: the size tells two edits within a second apart.
        let stamp = (
            meta.modified().unwrap_or(SystemTime::UNIX_EPOCH),
            meta.len(),
        );
        if self.inject_mtime == Some(stamp) {
            return;
        }
        self.inject_mtime = Some(stamp);
        let Ok(text) = std::fs::read_to_string(&path) else {
            return;
        };
        let inj = &mut self.injected;
        *inj = Injected {
            buttons: 0,
            stick: [-1; 4],
            touch_side: -1,
            mouse: [0.0; 2],
        };
        for token in text.split_whitespace() {
            if token == "replay" && self.replay_armed != 1 {
                self.replay_armed = 1; // BB_PAD_REPLAY
                self.replay_start = 0;
            }
            if token == "touchpad_left" || token == "touchpad_right" {
                inj.buttons |= button::TOUCHPAD;
                inj.touch_side = i32::from(token == "touchpad_right");
            }
            for (name, ps) in PAD_FILE_BUTTON_NAMES {
                if token == name {
                    inj.buttons |= ps;
                }
            }
            if let Some((prefix, value)) = uncharted_core::playtest::parse_pad_axis_token(token) {
                if let Some(i) = uncharted_core::playtest::PAD_AXIS_PREFIXES
                    .iter()
                    .position(|p| *p == prefix)
                {
                    inj.stick[i] = i32::from(value);
                }
            }
            if let Some((prefix, value)) = uncharted_core::playtest::parse_pad_mouse_token(token) {
                if prefix == "mx=" {
                    inj.mouse[0] = value;
                } else if prefix == "my=" {
                    inj.mouse[1] = value;
                }
            }
        }
        note(&format!(
            "Runtime: pad file: buttons {:#x} sticks {} {} {} {} mouse {} {} (t={:.4})",
            inj.buttons,
            inj.stick[0],
            inj.stick[1],
            inj.stick[2],
            inj.stick[3],
            inj.mouse[0],
            inj.mouse[1],
            now as f64 * 1e-6
        ));
    }

    /// `BB_PAD_RECORD=<file>`: F9 starts and stops recording the pad state (gamepad or
    /// keyboard) with the time since F9. Lines: ms buttons lx ly rx ry l2 r2, written when the
    /// state changes.
    fn record_sample(&mut self, d: &PadData) {
        let Some(path) = self.settings.record.clone().filter(|p| !p.is_empty()) else {
            return;
        };
        if self.ready <= 0 {
            return;
        }
        let keys = self.host.keyboard();
        let f9 = keys.as_ref().is_some_and(|k| k[SCANCODE_F9]);
        if f9 && !self.f9_was_down {
            if self.record_file.take().is_some() {
                note(&format!("Runtime: pad recording stopped ({path})"));
            } else if let Ok(file) = std::fs::File::create(&path) {
                self.record_file = Some(file);
                self.record_start = now_us();
                self.record_last = None;
                note(&format!(
                    "Runtime: pad recording started ({path}, F9 stops)"
                ));
            }
        }
        self.f9_was_down = f9;
        let Some(file) = self.record_file.as_mut() else {
            return;
        };
        let s = PadSample {
            ms: (now_us().wrapping_sub(self.record_start) / 1000) as u32,
            buttons: d.buttons,
            axes: [d.left_x, d.left_y, d.right_x, d.right_y],
            l2: d.l2,
            r2: d.r2,
        };
        if let Some(last) = self.record_last {
            if (s.buttons, s.axes, s.l2, s.r2) == (last.buttons, last.axes, last.l2, last.r2) {
                return;
            }
        }
        self.record_last = Some(s);
        let _ = writeln!(
            file,
            "{} {} {} {} {} {} {} {}",
            s.ms, s.buttons, s.axes[0], s.axes[1], s.axes[2], s.axes[3], s.l2, s.r2
        );
        let _ = file.flush();
    }

    /// `BB_PAD_REPLAY=<file>` plays such a recording back, started by the token "replay" in
    /// `BB_PAD_FILE` (scripted tests repeat a route the player ran once).
    fn replay_sample(&mut self, d: &mut PadData) {
        if self.replay_armed == 0 {
            return;
        }
        if self.replay_start == 0 {
            if !self.replay_loaded {
                self.replay_loaded = true;
                let path = self.settings.replay.clone();
                let text = path
                    .as_deref()
                    .and_then(|p| std::fs::read_to_string(p).ok());
                for line in text.iter().flat_map(|t| t.lines()) {
                    let v: Vec<u32> = line
                        .split_whitespace()
                        .map_while(|t| t.parse().ok())
                        .collect();
                    if v.len() < 8 {
                        break;
                    }
                    self.replay.push(PadSample {
                        ms: v[0],
                        buttons: v[1],
                        axes: [v[2] as u8, v[3] as u8, v[4] as u8, v[5] as u8],
                        l2: v[6] as u8,
                        r2: v[7] as u8,
                    });
                }
                note(&format!(
                    "Runtime: pad replay of {} samples from {}",
                    self.replay.len(),
                    path.as_deref().unwrap_or("(unset)")
                ));
            }
            self.replay_start = now_us();
            self.replay_next = 0;
        }
        let ms = (now_us().wrapping_sub(self.replay_start) / 1000) as u32;
        while self.replay_next < self.replay.len() && self.replay[self.replay_next].ms <= ms {
            self.replay_next += 1;
        }
        if self.replay_next == 0 {
            return;
        }
        if self.replay_next == self.replay.len()
            && ms > self.replay[self.replay.len() - 1].ms.saturating_add(500)
        {
            if self.replay_armed == 1 {
                note("Runtime: pad replay finished");
                self.replay_armed = 2;
            }
            return;
        }
        let s = self.replay[self.replay_next - 1];
        d.buttons = s.buttons;
        d.left_x = s.axes[0];
        d.left_y = s.axes[1];
        d.right_x = s.axes[2];
        d.right_y = s.axes[3];
        d.l2 = s.l2;
        d.r2 = s.r2;
    }

    /// `BB_BENCHMARK`: the scripted menu and camera path are the only input
    /// (`benchmark_run.rs`). It replaces the whole read: no host pad, keyboard or mouse sample,
    /// so touches, motion and the mouse camera queues get nothing from the player.
    fn benchmark_sample(&mut self, d: &mut PadData, benchmark: crate::benchmark_run::BenchmarkPad) {
        *d = PadData::neutral();
        d.connected = 1;
        d.connected_count = self.connected_count.max(1);
        d.timestamp = now_us();
        d.buttons = benchmark.buttons;
        d.left_x = benchmark.left_x;
        d.left_y = benchmark.left_y;
        d.right_x = benchmark.right_x;
        d.right_y = benchmark.right_y;
        d.l2 = 0;
        d.r2 = 0;
        self.camera().aim_held = false;
    }

    /// One whole read (`sample`).
    pub fn sample(&mut self, d: &mut PadData) {
        if let Some(benchmark) = self.host.benchmark_pad() {
            // The bindings and camera settings still load; no host pad, keyboard or mouse is read.
            self.load_input();
            self.benchmark_sample(d, benchmark);
            return;
        }
        self.sample_host(d);
        if self.host.overlay_captures_input() {
            // After the menu or the text dialog closes, buttons still held (the Cross that
            // accepted a name) stay hidden until released: the game would take them as a new press.
            self.hold_after_capture = true;
            return;
        }
        self.record_sample(d);
        self.read_inject();
        // Scripted mouse motion (mx= my=) goes where the player's mouse would.
        let inject_now = now_us();
        if (self.injected.mouse[0] != 0.0 || self.injected.mouse[1] != 0.0)
            && self.mouse_inject_us != 0
        {
            let dt = (inject_now.wrapping_sub(self.mouse_inject_us) as f32 * 1e-6).min(0.1);
            let [mx, my] = self.injected.mouse;
            let mut c = self.camera();
            for q in 0..2 {
                c.dx[q] += mx * dt;
                c.dy[q] += my * dt;
            }
            if c.raw_aim_armed(inject_now) {
                c.aim_dx += mx * dt;
                c.aim_dy += my * dt;
            }
        }
        self.mouse_inject_us = inject_now;
        self.replay_sample(d);
        d.buttons |= self.injected.buttons;
        {
            let held = d.buttons & button::L2 != 0;
            let mut c = self.camera();
            if held && !c.aim_held {
                c.aim_press_us = now_us();
            }
            c.aim_held = held;
        }
        if self.injected.touch_side >= 0 {
            touch_click(d, self.injected.touch_side != 0);
        } else if d.buttons & button::TOUCHPAD != 0 && d.touch_count == 0 {
            touch_click(d, false);
        }
        if self.injected.buttons & button::L2 != 0 {
            d.l2 = 255;
        }
        if self.injected.buttons & button::R2 != 0 {
            d.r2 = 255;
        }
        let injected = self.injected.stick;
        for (value, slot) in
            injected
                .iter()
                .zip([&mut d.left_x, &mut d.left_y, &mut d.right_x, &mut d.right_y])
        {
            if *value >= 0 {
                *slot = *value as u8;
            }
        }
        // Builds without a joypad callback: the right stick held a little while the mouse turns
        // the follow camera's direction (follow_push), unless the stick is in use.
        let now = now_us();
        {
            let c = self.camera();
            let recent = |at: u64| at != 0 && now.wrapping_sub(at) < 100_000;
            if c.follow_push != 0.0
                && recent(c.camera_hook_us)
                && !recent(c.sticks_hook_us)
                && !c.aim_held
                && (118..=138).contains(&d.right_x)
            {
                d.right_x = (128.0 + c.follow_push * 127.5) as u8;
            }
        }
        if self.hold_after_capture {
            if d.buttons != 0 {
                d.buttons = 0;
            } else {
                self.hold_after_capture = false;
            }
        }
    }

    /// `scePadSetVibration`: the two motor strengths, scaled by `pad_vibration_strength`.
    pub fn vibrate(&mut self, small: u8, large: u8) {
        let pad = if self.input.pad_vibration {
            self.current_gamepad()
        } else {
            None
        };
        if let Some(pad) = pad {
            let strength = self.input.pad_vibration_strength as u32;
            let scale = |v: u8| ((u32::from(v) * 257 * strength + 50) / 100) as u16;
            self.host.rumble(pad, scale(small), scale(large), 1000);
        }
    }

    pub fn set_led(&mut self, r: u8, g: u8, b: u8) {
        if let Some(pad) = self.current_gamepad() {
            self.host.set_led(pad, r, g, b);
        }
    }

    /// The first gamepad is the one `--controller-info` reports.
    pub fn button_south(&self, pad: PadId) -> bool {
        self.host.button(pad, BUTTON_SOUTH)
    }
}

pub const ERR_INVALID_ARG: i32 = 0x8092_0001u32 as i32;
pub const ERR_INVALID_HANDLE: i32 = 0x8092_0003u32 as i32;
pub const ERR_ALREADY_OPENED: i32 = 0x8092_0004u32 as i32;
pub const ERR_NOT_INITIALIZED: i32 = 0x8092_0005u32 as i32;
pub const PAD_HANDLE: i32 = 1;

impl Pad {
    pub fn init(&mut self) -> i32 {
        self.initialized = true;
        0
    }

    /// `scePadOpen`: user 1, the standard or special port, index 0, once.
    pub fn open(&mut self, user: i32, kind: i32, index: i32) -> i32 {
        if !self.initialized {
            return ERR_NOT_INITIALIZED;
        }
        if user != 1 || (kind != 0 && kind != 2) || index != 0 {
            return ERR_INVALID_ARG;
        }
        if std::mem::replace(&mut self.opened, true) {
            return ERR_ALREADY_OPENED;
        }
        note("Runtime: pad opened for user 1 (SDL gamepad or keyboard)");
        PAD_HANDLE
    }

    pub fn close(&mut self, handle: i32) -> i32 {
        if self.handle_ok(handle) != 0 {
            return ERR_INVALID_HANDLE;
        }
        self.opened = false;
        0
    }

    /// 0 for the open handle, else the error.
    pub fn handle_ok(&self, handle: i32) -> i32 {
        if handle == PAD_HANDLE && self.opened {
            0
        } else {
            ERR_INVALID_HANDLE
        }
    }

    /// `scePadReadState`: one sample.
    // Why: Guest games poll pad state from worker threads that do not pump the SDL window loop;
    // refreshing SDL gamepad state and suppressing Steam desktop mirrored keyboard events here prevents
    // dropped sticks and double button presses in Game Mode (#119).
    pub fn read_state(&mut self, handle: i32) -> Result<PadData, i32> {
        match self.handle_ok(handle) {
            0 => {
                let mut data = PadData::neutral();
                self.sample(&mut data);
                self.reads += 1;
                Ok(data)
            }
            error => Err(error),
        }
    }

    pub fn info(&mut self, handle: i32) -> Result<ControllerInfo, i32> {
        match self.handle_ok(handle) {
            0 => {
                self.current_gamepad();
                Ok(ControllerInfo {
                    pixel_density: 44.86,
                    resolution_x: 1920,
                    resolution_y: 943,
                    dead_zone_left: 2,
                    dead_zone_right: 2,
                    connection_type: 0,
                    connected_count: self.connected_count.max(1),
                    connected: 1,
                    pad: [0; 3],
                    device_class: 0,
                    reserve: [0; 8],
                })
            }
            error => Err(error),
        }
    }

    pub fn report_line(&self) -> String {
        let name = self
            .current
            .map_or_else(|| "none".to_string(), |id| self.host.name(id));
        format!("Runtime: pad reads={}, gamepad={}", self.reads, name)
    }
}

use super::ControllerInfo;

const NAMES: [(&str, u32); 16] = [
    ("cross", button::CROSS),
    ("circle", button::CIRCLE),
    ("square", button::SQUARE),
    ("triangle", button::TRIANGLE),
    ("l1", button::L1),
    ("r1", button::R1),
    ("l2", button::L2),
    ("r2", button::R2),
    ("l3", button::L3),
    ("r3", button::R3),
    ("options", button::OPTIONS),
    ("touchpad", button::TOUCHPAD),
    ("up", button::UP),
    ("down", button::DOWN),
    ("left", button::LEFT),
    ("right", button::RIGHT),
];

const PAD_FILE_BUTTON_NAMES: [(&str, u32); 16] = NAMES;

#[cfg(test)]
mod pad_token_parity_tests {
    use super::PAD_FILE_BUTTON_NAMES;
    use std::collections::BTreeSet;

    #[test]
    fn pad_file_button_names_match_core_playtest_tokens() {
        let mut runtime_tokens: BTreeSet<&str> = PAD_FILE_BUTTON_NAMES
            .iter()
            .map(|(name, _)| *name)
            .collect();
        runtime_tokens.extend(["touchpad_left", "touchpad_right", "replay"]);
        let core_tokens: BTreeSet<&str> = uncharted_core::playtest::PAD_BUTTON_TOKENS
            .iter()
            .copied()
            .collect();
        assert_eq!(runtime_tokens, core_tokens);
    }
}

#[cfg(test)]
mod pad_choice_tests {
    use super::{ChoicePad, PadChoice, CHOICE_TRIGGERS};

    const A: u64 = 1;
    const B: u64 = 2;

    fn pad(id: u32) -> ChoicePad {
        ChoicePad {
            id,
            ..ChoicePad::default()
        }
    }

    struct Sim {
        choice: PadChoice,
        pads: Vec<ChoicePad>,
        ms: u64,
        used: u32,
        changes: i32,
    }

    impl Sim {
        fn new() -> Self {
            Self {
                choice: PadChoice::new(),
                pads: Vec::new(),
                ms: 1000,
                used: 0,
                changes: 0,
            }
        }

        fn pad(&mut self, id: u32) -> &mut ChoicePad {
            self.pads
                .iter_mut()
                .find(|p| p.id == id)
                .expect("a pad with that id")
        }

        fn run(&mut self, time: u64) {
            let end = self.ms + time;
            while self.ms < end {
                let now = self.choice.choose(&self.pads, self.ms);
                if self.used != 0 && now != self.used {
                    self.changes += 1;
                }
                self.used = now;
                self.ms += 2;
            }
        }

        fn tap(&mut self, id: u32) {
            self.tap_with(id, A, 80);
        }

        fn tap_with(&mut self, id: u32, button: u64, time: u64) {
            self.pad(id).buttons |= button;
            self.run(time);
            self.pad(id).buttons &= !button;
            self.run(200);
        }

        fn tap_both(&mut self, first: u32, second: u32, late: u64) {
            self.pad(first).buttons |= A;
            self.run(late);
            self.pad(second).buttons |= A;
            self.run(80);
            self.pad(first).buttons &= !A;
            self.run(late);
            self.pad(second).buttons &= !A;
            self.run(100);
        }
    }

    #[test]
    fn single_pad_is_chosen_immediately() {
        let mut h = Sim::new();
        h.run(10);
        assert_eq!(h.used, 0);
        h.pads = vec![pad(1)];
        h.run(2);
        assert_eq!(h.used, 1);
        h.tap(1);
        assert_eq!(h.used, 1);
    }

    #[test]
    fn silent_first_hands_off_after_window() {
        let mut h = Sim::new();
        h.pads = vec![pad(1), pad(2), pad(3)];
        h.run(100);
        assert_eq!(h.used, 1);
        h.pad(2).buttons = A;
        h.run(40);
        assert_eq!(h.used, 1);
        h.run(20);
        assert_eq!(h.used, 2);
        h.pad(2).buttons = 0;
        h.run(100);
        h.tap_with(2, B, 80);
        assert!(h.used == 2 && h.changes == 1);
        h.tap_with(3, B, 10);
        assert_eq!(h.used, 3);
        h.tap(1);
        assert_eq!(h.used, 1);
    }

    #[test]
    fn held_button_on_connect_does_not_steal_until_repressed() {
        let mut h = Sim::new();
        h.pads = vec![pad(1)];
        h.tap(1);
        h.pads.push(ChoicePad {
            id: 2,
            buttons: A | B,
            ..ChoicePad::default()
        });
        h.run(5000);
        h.tap(1);
        assert!(h.used == 1 && h.changes == 0);
        h.pad(2).buttons = B;
        h.run(100);
        assert_eq!(h.used, 1);
        h.pad(2).buttons |= A;
        h.run(60);
        assert_eq!(h.used, 2);
        // Stuck button on the active pad eventually yields after BUSY timeout.
        h.pad(2).buttons = B;
        h.run(500);
        h.tap(1);
        assert_eq!(h.used, 2);
        h.run(2000);
        h.tap(1);
        assert_eq!(h.used, 1);
        h.tap(1);
        assert!(h.used == 1 && h.changes == 2);
    }

    #[test]
    fn stuck_triggers_never_steal_but_confirm_activity() {
        let mut h = Sim::new();
        h.pads = vec![pad(1)];
        h.tap(1);
        h.pads.push(ChoicePad {
            id: 2,
            left_trigger: 16384,
            ..ChoicePad::default()
        });
        h.run(100);
        h.pads.push(pad(3));
        h.run(10);
        h.pad(3).right_trigger = 16384;
        h.run(100);
        for k in 0..200 {
            h.pad(2).left_trigger = if k % 2 != 0 { 11900 } else { 12100 };
            h.pad(3).right_trigger = if k % 2 != 0 { 12100 } else { 5000 };
            h.run(20);
        }
        assert!(h.used == 1 && h.changes == 0);

        let mut r = Sim::new();
        r.pads = vec![pad(1), pad(2)];
        r.run(100);
        for _ in 0..10 {
            r.pad(2).buttons = A;
            r.run(6);
            r.pad(1).left_trigger = 32767;
            r.run(100);
            r.pad(2).buttons = 0;
            r.pad(1).left_trigger = 0;
            r.run(100);
        }
        assert!(r.used == 1 && r.changes == 0);
    }

    #[test]
    fn duplicate_copies_deduplicate_to_first_in_host_order() {
        for late in [0u64, 2, 10, 30, 48] {
            for first in [1u32, 2, 0] {
                let mut h = Sim::new();
                h.pads = vec![pad(1), pad(2)];
                h.run(100);
                for k in 0..20 {
                    let a = if first != 0 {
                        first
                    } else {
                        1 + (k % 2) as u32
                    };
                    h.tap_both(a, 3 - a, late);
                }
                assert!(h.used == 1 && h.changes == 0);
                for _ in 0..20 {
                    h.tap_with(2, B, 80);
                    h.tap_both(2, 1, late);
                }
                assert!(h.used == 1 && h.changes == 0);
                for _ in 0..6 {
                    h.tap_with(2, B, 80);
                }
                assert!(h.used == 2 && h.changes == 1);
                h.tap_both(2, 1, late);
                assert!(h.used == 1 && h.changes == 2);
                h.tap_with(2, B, 80);
                assert_eq!(h.used, 1);
            }
        }
    }

    #[test]
    fn removed_busy_and_reserved_trigger_bits() {
        let mut h = Sim::new();
        h.pads = vec![pad(1), pad(2)];
        h.run(100);
        h.tap(2);
        assert_eq!(h.used, 2);
        h.pads = vec![pad(1)];
        h.run(2);
        assert_eq!(h.used, 1);
        h.pads = vec![];
        h.run(10);
        assert_eq!(h.used, 0);

        // Busy pad holds focus against another pad's tap.
        let mut busy = Sim::new();
        busy.pads = vec![pad(1), pad(2)];
        busy.run(100);
        busy.pad(1).buttons = B;
        busy.run(1000);
        busy.tap(2);
        assert_eq!(busy.used, 1);

        // Reserved trigger bits in `buttons` never fake activity or presses.
        let mut bits = Sim::new();
        bits.pads = vec![pad(1), pad(2)];
        bits.run(100);
        bits.pad(2).buttons = A;
        bits.run(6);
        bits.pad(1).buttons = CHOICE_TRIGGERS;
        bits.run(100);
        assert_eq!(bits.used, 2);
    }

    #[test]
    fn provisional_switch_handles_single_poll_and_copy_revert() {
        let mut choice = PadChoice::new();
        let idle = [pad(1), pad(2)];
        assert_eq!(choice.choose(&idle, 1000), 1);
        assert_eq!(choice.provisional_switch(1000), None);

        // Fresh press on pad 2 yields an immediate provisional switch when pad 1 is idle.
        let p2_down = [
            pad(1),
            ChoicePad {
                id: 2,
                buttons: A,
                ..ChoicePad::default()
            },
        ];
        assert_eq!(choice.choose(&p2_down, 1002), 1);
        assert_eq!(choice.provisional_switch(1002), Some(2));

        // If pad 1 reacts within 50 ms (duplicate copy), provisional clears and pad 1 stays.
        let both_down = [
            ChoicePad {
                id: 1,
                buttons: A,
                ..ChoicePad::default()
            },
            ChoicePad {
                id: 2,
                buttons: A,
                ..ChoicePad::default()
            },
        ];
        assert_eq!(choice.choose(&both_down, 1010), 1);
        assert_eq!(choice.provisional_switch(1010), None);

        // Subsequent lone press on copy pad 2 no longer provisionally steals focus.
        let both_up = [pad(1), pad(2)];
        assert_eq!(choice.choose(&both_up, 1100), 1);
        assert_eq!(choice.choose(&p2_down, 1200), 1);
        assert_eq!(choice.provisional_switch(1200), None);
    }
}
