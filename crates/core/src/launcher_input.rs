//! Teaching guide — What it does: Shared launcher navigation inputs, Slint callback codes, stick threshold, and controller prompt classification.
//! How it fits: Compiled into `uncharted_core` (used by `app/src/`) and directly via `#[path]` into `android/apk/src/gamepad.rs`.
//! What to read next: app/src/input.rs, app/src/screen.rs, and android/apk/src/gamepad.rs.
//!
//! Pure standard-library definitions with no `crate::` references so the standalone Android APK
//! crate shares the exact same codes, threshold, and vendor/name heuristics without pulling in
//! extra workspace dependencies.

/// Stick/hat deflection that counts as a push.
pub const STICK_THRESHOLD: f32 = 0.6;

/// A direction from the keyboard or a controller.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Nav {
    Up,
    Down,
    Left,
    Right,
}

/// What a key, a controller button or a click means to the launcher screen.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Input {
    Move(Nav),
    /// Tab (`back` false) or Shift+Tab.
    Tab {
        back: bool,
    },
    /// A (Cross), Enter, Space.
    Activate,
    /// B (Circle), Esc.
    Back,
    /// LB (L1), Page Up.
    PrevGame,
    /// RB (R1), Page Down.
    NextGame,
    /// Y (Triangle), O.
    OtherSaves,
}

impl Input {
    /// Returns the exact integer the `.slint` file passes through its `input(int)` callback.
    pub const fn slint_code(self) -> i32 {
        match self {
            Self::Move(Nav::Up) => 0,
            Self::Move(Nav::Down) => 1,
            Self::Move(Nav::Left) => 2,
            Self::Move(Nav::Right) => 3,
            Self::Tab { back: false } => 4,
            Self::Tab { back: true } => 5,
            Self::Activate => 6,
            Self::Back => 7,
            Self::PrevGame => 8,
            Self::NextGame => 9,
            Self::OtherSaves => 10,
        }
    }

    /// Decodes the integer the `.slint` file passes through its `input(int)` callback.
    pub const fn from_code(code: i32) -> Option<Input> {
        Some(match code {
            0 => Input::Move(Nav::Up),
            1 => Input::Move(Nav::Down),
            2 => Input::Move(Nav::Left),
            3 => Input::Move(Nav::Right),
            4 => Input::Tab { back: false },
            5 => Input::Tab { back: true },
            6 => Input::Activate,
            7 => Input::Back,
            8 => Input::PrevGame,
            9 => Input::NextGame,
            10 => Input::OtherSaves,
            _ => return None,
        })
    }
}

/// Button prompt glyph family shared across desktop and Android launchers.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PromptStyle {
    #[default]
    Xbox,
    PlayStation,
    Nintendo,
    Keyboard,
}

impl PromptStyle {
    /// Classifies a controller from optional USB vendor ID and mapped / OS device names.
    pub fn classify(vendor: Option<u16>, mapped_name: &str, os_name: &str) -> Self {
        match vendor {
            Some(0x054c) => return Self::PlayStation,
            Some(0x057e) => return Self::Nintendo,
            Some(0x045e) => return Self::Xbox,
            _ => {}
        }
        // Some backends omit hardware IDs. The mapping and operating system names may differ.
        for name in [mapped_name, os_name] {
            let name = name.to_ascii_lowercase();
            let trimmed = name.trim();
            if ["xbox", "x-box", "xinput"]
                .iter()
                .any(|part| trimmed.contains(part))
            {
                return Self::Xbox;
            }
            if [
                "playstation",
                "dualshock",
                "dualsense",
                "sixaxis",
                "ps3 controller",
                "ps4 controller",
                "ps5 controller",
                "sony",
            ]
            .iter()
            .any(|part| trimmed.contains(part))
            {
                return Self::PlayStation;
            }
            if ["nintendo", "joy-con", "joycon", "switch pro"]
                .iter()
                .any(|part| trimmed.contains(part))
                || trimmed == "pro controller"
                || trimmed.ends_with(" pro controller")
            {
                return Self::Nintendo;
            }
        }
        Self::Xbox
    }

    /// Infers button glyph style from an Android `InputDevice` vendor ID and name/descriptor.
    pub fn from_android_device(vendor_id: Option<u16>, device_name: &str) -> Self {
        Self::classify(vendor_id, device_name, "")
    }

    /// The button glyph shown for `input` under this prompt style.
    pub fn button(self, input: Input) -> &'static str {
        match input {
            Input::Activate => match self {
                Self::Xbox => "A",
                Self::PlayStation => "×",
                Self::Nintendo => "B",
                Self::Keyboard => "Enter",
            },
            Input::Back => match self {
                Self::Xbox => "B",
                Self::PlayStation => "○",
                Self::Nintendo => "A",
                Self::Keyboard => "Esc",
            },
            Input::PrevGame => match self {
                Self::Xbox => "LB",
                Self::PlayStation => "L1",
                Self::Nintendo => "L",
                Self::Keyboard => "PgUp",
            },
            Input::NextGame => match self {
                Self::Xbox => "RB",
                Self::PlayStation => "R1",
                Self::Nintendo => "R",
                Self::Keyboard => "PgDn",
            },
            Input::OtherSaves => match self {
                Self::Xbox => "Y",
                Self::PlayStation => "△",
                Self::Nintendo => "X",
                Self::Keyboard => "O",
            },
            Input::Move(Nav::Up) => "↑",
            Input::Move(Nav::Down) => "↓",
            Input::Move(Nav::Left) => "←",
            Input::Move(Nav::Right) => "→",
            Input::Tab { .. } => "",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slint_codes_round_trip_every_input() {
        let all = [
            (0, Input::Move(Nav::Up)),
            (1, Input::Move(Nav::Down)),
            (2, Input::Move(Nav::Left)),
            (3, Input::Move(Nav::Right)),
            (4, Input::Tab { back: false }),
            (5, Input::Tab { back: true }),
            (6, Input::Activate),
            (7, Input::Back),
            (8, Input::PrevGame),
            (9, Input::NextGame),
            (10, Input::OtherSaves),
        ];
        for (code, input) in all {
            assert_eq!(input.slint_code(), code);
            assert_eq!(Input::from_code(code), Some(input));
        }
        assert_eq!(Input::from_code(-1), None);
        assert_eq!(Input::from_code(11), None);
    }

    #[test]
    fn classify_matches_vendor_ids_and_all_name_heuristics() {
        assert_eq!(
            PromptStyle::classify(Some(0x054c), "Wireless Controller", ""),
            PromptStyle::PlayStation
        );
        assert_eq!(
            PromptStyle::classify(Some(0x057e), "Pro Controller", ""),
            PromptStyle::Nintendo
        );
        assert_eq!(
            PromptStyle::classify(Some(0x045e), "Xbox Controller", ""),
            PromptStyle::Xbox
        );
        assert_eq!(
            PromptStyle::from_android_device(None, "Sixaxis"),
            PromptStyle::PlayStation
        );
        assert_eq!(
            PromptStyle::from_android_device(None, "PS3 Controller"),
            PromptStyle::PlayStation
        );
        assert_eq!(
            PromptStyle::from_android_device(None, "Xbox 360 Controller"),
            PromptStyle::Xbox
        );
        assert_eq!(
            PromptStyle::classify(None, "Unknown", "Joy-Con (L/R)"),
            PromptStyle::Nintendo
        );
        assert_eq!(
            PromptStyle::classify(None, "Generic Pad", ""),
            PromptStyle::Xbox
        );
    }
}
