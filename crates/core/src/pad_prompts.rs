// SPDX-License-Identifier: GPL-2.0-only
// Adapted from iannitram/universal-libs (MIT) #84 — cross-platform pad prompts and keyboard mapper.
//! Teaching guide — What it does: Geographical controller button prompts and standard keyboard-to-pad mapping.
//! How it fits: Shared prompt glyph resolution and WASD+Arrow+Enter virtual pad mapping for launcher UI and runtime.
//! What to read next: crates/core/src/launcher_input.rs and crates/core/src/lib.rs.

/// Semantic UI / gameplay control whose glyph depends on the active controller family.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Control {
    /// Bottom face action (confirm on PlayStation/Xbox, back on Nintendo).
    Confirm,
    /// Right face action (back on PlayStation/Xbox, confirm on Nintendo).
    Back,
    /// Left face action.
    Secondary,
    /// Top face action.
    Tertiary,
    /// Left shoulder bumper.
    LeftBumper,
    /// Right shoulder bumper.
    RightBumper,
    /// Left trigger.
    LeftTrigger,
    /// Right trigger.
    RightTrigger,
    /// Left system / view / select button.
    Select,
    /// Right system / menu / start button.
    Start,
}

/// Physical source button position in the diamond / shoulder layout.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SourceButton {
    /// Bottom face button.
    South,
    /// Right face button.
    East,
    /// Left face button.
    West,
    /// Top face button.
    North,
    /// Left bumper.
    L1,
    /// Right bumper.
    R1,
    /// Left trigger.
    L2,
    /// Right trigger.
    R2,
    /// Select / Back / Create / Minus.
    Select,
    /// Start / Menu / Options / Plus.
    Start,
}

impl From<Control> for SourceButton {
    fn from(control: Control) -> Self {
        match control {
            Control::Confirm => SourceButton::South,
            Control::Back => SourceButton::East,
            Control::Secondary => SourceButton::West,
            Control::Tertiary => SourceButton::North,
            Control::LeftBumper => SourceButton::L1,
            Control::RightBumper => SourceButton::R1,
            Control::LeftTrigger => SourceButton::L2,
            Control::RightTrigger => SourceButton::R2,
            Control::Select => SourceButton::Select,
            Control::Start => SourceButton::Start,
        }
    }
}

/// Controller hardware family used for prompt glyph selection.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PadKind {
    /// PlayStation DualShock / DualSense family.
    PlayStation,
    /// Xbox / XInput family.
    Xbox,
    /// Nintendo Switch Pro / Joy-Con family.
    Nintendo,
    /// Steam Deck / Valve handheld family.
    SteamDeck,
    /// Keyboard and mouse fallback.
    Keyboard,
}

/// Resolved user-facing glyph label for a button prompt.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct PromptGlyph {
    /// Short button label (e.g. `"Cross"`, `"A"`, `"B"`, `"Enter"`).
    pub label: &'static str,
    /// Compact symbol (e.g. `"✕"`, `"A"`, `"B"`, `"↵"`).
    pub symbol: &'static str,
}

/// Classifies a controller device name string into a [`PadKind`].
#[must_use]
pub fn pad_kind(name: &str) -> PadKind {
    let lower = name.to_ascii_lowercase();
    if lower.contains("steam deck") || lower.contains("steamdeck") || lower.contains("neptune") {
        PadKind::SteamDeck
    } else if lower.contains("dualsense")
        || lower.contains("dualshock")
        || lower.contains("playstation")
        || lower.contains("ps4")
        || lower.contains("ps5")
        || lower.contains("sony")
    {
        PadKind::PlayStation
    } else if lower.contains("nintendo")
        || lower.contains("switch")
        || lower.contains("joy-con")
        || lower.contains("joycon")
        || lower.contains("pro controller")
    {
        PadKind::Nintendo
    } else if lower.contains("keyboard") {
        PadKind::Keyboard
    } else {
        PadKind::Xbox
    }
}

/// Returns the [`PromptGlyph`] for a physical [`SourceButton`] on the given [`PadKind`].
#[must_use]
pub fn pad_prompt(kind: PadKind, button: SourceButton) -> PromptGlyph {
    match (kind, button) {
        (PadKind::PlayStation, SourceButton::South) => PromptGlyph {
            label: "Cross",
            symbol: "✕",
        },
        (PadKind::PlayStation, SourceButton::East) => PromptGlyph {
            label: "Circle",
            symbol: "○",
        },
        (PadKind::PlayStation, SourceButton::West) => PromptGlyph {
            label: "Square",
            symbol: "□",
        },
        (PadKind::PlayStation, SourceButton::North) => PromptGlyph {
            label: "Triangle",
            symbol: "△",
        },
        (PadKind::PlayStation, SourceButton::L1) => PromptGlyph {
            label: "L1",
            symbol: "L1",
        },
        (PadKind::PlayStation, SourceButton::R1) => PromptGlyph {
            label: "R1",
            symbol: "R1",
        },
        (PadKind::PlayStation, SourceButton::L2) => PromptGlyph {
            label: "L2",
            symbol: "L2",
        },
        (PadKind::PlayStation, SourceButton::R2) => PromptGlyph {
            label: "R2",
            symbol: "R2",
        },
        (PadKind::PlayStation, SourceButton::Select) => PromptGlyph {
            label: "Create",
            symbol: "Share",
        },
        (PadKind::PlayStation, SourceButton::Start) => PromptGlyph {
            label: "Options",
            symbol: "Options",
        },

        (PadKind::Nintendo, SourceButton::South) => PromptGlyph {
            label: "B",
            symbol: "B",
        },
        (PadKind::Nintendo, SourceButton::East) => PromptGlyph {
            label: "A",
            symbol: "A",
        },
        (PadKind::Nintendo, SourceButton::West) => PromptGlyph {
            label: "Y",
            symbol: "Y",
        },
        (PadKind::Nintendo, SourceButton::North) => PromptGlyph {
            label: "X",
            symbol: "X",
        },
        (PadKind::Nintendo, SourceButton::L1) => PromptGlyph {
            label: "L",
            symbol: "L",
        },
        (PadKind::Nintendo, SourceButton::R1) => PromptGlyph {
            label: "R",
            symbol: "R",
        },
        (PadKind::Nintendo, SourceButton::L2) => PromptGlyph {
            label: "ZL",
            symbol: "ZL",
        },
        (PadKind::Nintendo, SourceButton::R2) => PromptGlyph {
            label: "ZR",
            symbol: "ZR",
        },
        (PadKind::Nintendo, SourceButton::Select) => PromptGlyph {
            label: "-",
            symbol: "-",
        },
        (PadKind::Nintendo, SourceButton::Start) => PromptGlyph {
            label: "+",
            symbol: "+",
        },

        (PadKind::Keyboard, SourceButton::South) => PromptGlyph {
            label: "Enter",
            symbol: "↵",
        },
        (PadKind::Keyboard, SourceButton::East) => PromptGlyph {
            label: "Esc",
            symbol: "Esc",
        },
        (PadKind::Keyboard, SourceButton::West) => PromptGlyph {
            label: "E",
            symbol: "E",
        },
        (PadKind::Keyboard, SourceButton::North) => PromptGlyph {
            label: "Q",
            symbol: "Q",
        },
        (PadKind::Keyboard, SourceButton::L1) => PromptGlyph {
            label: "Shift",
            symbol: "⇧",
        },
        (PadKind::Keyboard, SourceButton::R1) => PromptGlyph {
            label: "Ctrl",
            symbol: "Ctrl",
        },
        (PadKind::Keyboard, SourceButton::L2) => PromptGlyph {
            label: "RMB",
            symbol: "RMB",
        },
        (PadKind::Keyboard, SourceButton::R2) => PromptGlyph {
            label: "LMB",
            symbol: "LMB",
        },
        (PadKind::Keyboard, SourceButton::Select) => PromptGlyph {
            label: "Tab",
            symbol: "⇥",
        },
        (PadKind::Keyboard, SourceButton::Start) => PromptGlyph {
            label: "P",
            symbol: "P",
        },

        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::South) => PromptGlyph {
            label: "A",
            symbol: "A",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::East) => PromptGlyph {
            label: "B",
            symbol: "B",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::West) => PromptGlyph {
            label: "X",
            symbol: "X",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::North) => PromptGlyph {
            label: "Y",
            symbol: "Y",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::L1) => PromptGlyph {
            label: "LB",
            symbol: "LB",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::R1) => PromptGlyph {
            label: "RB",
            symbol: "RB",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::L2) => PromptGlyph {
            label: "LT",
            symbol: "LT",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::R2) => PromptGlyph {
            label: "RT",
            symbol: "RT",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::Select) => PromptGlyph {
            label: "View",
            symbol: "View",
        },
        (PadKind::Xbox | PadKind::SteamDeck, SourceButton::Start) => PromptGlyph {
            label: "Menu",
            symbol: "Menu",
        },
    }
}

/// Convenience helper returning the [`PromptGlyph`] for a semantic [`Control`].
#[must_use]
pub fn prompt_for(kind: PadKind, control: Control) -> PromptGlyph {
    pad_prompt(kind, SourceButton::from(control))
}

/// Standard hardware keyboard keys mapped to the virtual gamepad.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum KeyboardKey {
    W,
    A,
    S,
    D,
    Up,
    Down,
    Left,
    Right,
    Enter,
    Space,
    Escape,
    Tab,
    Shift,
}

/// Pressed-key snapshot for keyboard-to-virtual-pad mapping.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct KeyboardState {
    pub w: bool,
    pub a: bool,
    pub s: bool,
    pub d: bool,
    pub up: bool,
    pub down: bool,
    pub left: bool,
    pub right: bool,
    pub enter: bool,
    pub space: bool,
    pub escape: bool,
    pub tab: bool,
    pub shift: bool,
}

impl KeyboardState {
    /// Updates the pressed state of a single [`KeyboardKey`].
    pub fn set(&mut self, key: KeyboardKey, pressed: bool) {
        match key {
            KeyboardKey::W => self.w = pressed,
            KeyboardKey::A => self.a = pressed,
            KeyboardKey::S => self.s = pressed,
            KeyboardKey::D => self.d = pressed,
            KeyboardKey::Up => self.up = pressed,
            KeyboardKey::Down => self.down = pressed,
            KeyboardKey::Left => self.left = pressed,
            KeyboardKey::Right => self.right = pressed,
            KeyboardKey::Enter => self.enter = pressed,
            KeyboardKey::Space => self.space = pressed,
            KeyboardKey::Escape => self.escape = pressed,
            KeyboardKey::Tab => self.tab = pressed,
            KeyboardKey::Shift => self.shift = pressed,
        }
    }

    /// Maps the current keyboard state (WASD + Arrows + Enter/Space/Esc/Tab) to a [`VirtualPadState`].
    #[must_use]
    pub fn to_virtual_pad(self) -> VirtualPadState {
        let mut lx = 0i8;
        let mut ly = 0i8;
        if self.a || self.left {
            lx = lx.saturating_sub(1);
        }
        if self.d || self.right {
            lx = lx.saturating_add(1);
        }
        if self.w || self.up {
            ly = ly.saturating_add(1);
        }
        if self.s || self.down {
            ly = ly.saturating_sub(1);
        }
        VirtualPadState {
            move_x: lx,
            move_y: ly,
            confirm: self.enter || self.space,
            back: self.escape,
            select: self.tab,
            bumper_left: self.shift,
        }
    }
}

/// Digital virtual controller state produced by [`KeyboardState::to_virtual_pad`].
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct VirtualPadState {
    /// Horizontal movement (`-1`, `0`, `1`).
    pub move_x: i8,
    /// Vertical movement (`-1`, `0`, `1`).
    pub move_y: i8,
    /// Confirm / South face button.
    pub confirm: bool,
    /// Back / East face button.
    pub back: bool,
    /// Select / View button.
    pub select: bool,
    /// Left bumper / sprint modifier.
    pub bumper_left: bool,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pad_kind_identifies_families() {
        assert_eq!(
            pad_kind("Sony DualSense Wireless Controller"),
            PadKind::PlayStation
        );
        assert_eq!(
            pad_kind("Nintendo Switch Pro Controller"),
            PadKind::Nintendo
        );
        assert_eq!(pad_kind("Steam Deck Controller"), PadKind::SteamDeck);
        assert_eq!(pad_kind("Xbox Wireless Controller"), PadKind::Xbox);
        assert_eq!(pad_kind("USB Keyboard"), PadKind::Keyboard);
    }

    #[test]
    fn prompts_are_geographical_across_families() {
        assert_eq!(
            prompt_for(PadKind::PlayStation, Control::Confirm).label,
            "Cross"
        );
        assert_eq!(prompt_for(PadKind::Xbox, Control::Confirm).label, "A");
        assert_eq!(prompt_for(PadKind::Nintendo, Control::Confirm).label, "B");
        assert_eq!(prompt_for(PadKind::Nintendo, Control::Back).label, "A");
        assert_eq!(
            prompt_for(PadKind::Keyboard, Control::Confirm).label,
            "Enter"
        );
    }

    #[test]
    fn keyboard_wasd_arrow_enter_maps_to_virtual_pad() {
        let mut kb = KeyboardState::default();
        kb.set(KeyboardKey::W, true);
        kb.set(KeyboardKey::Right, true);
        kb.set(KeyboardKey::Enter, true);
        let pad = kb.to_virtual_pad();
        assert_eq!(pad.move_x, 1);
        assert_eq!(pad.move_y, 1);
        assert!(pad.confirm);
        assert!(!pad.back);

        // Opposing directions cancel out.
        kb.set(KeyboardKey::Left, true);
        assert_eq!(kb.to_virtual_pad().move_x, 0);
    }
}
