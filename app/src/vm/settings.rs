//! Teaching guide — What it does: The Settings page (roadmap 2.06, issue #177): the three display cards of auto-tune (`core::tune::pick_for`: Handheld)...
//! How it fits: Called by app/src/lang.rs, app/src/pages_io.rs; coordinates with crate, focus.
//! What to read next: app/src/screen.rs and app/src/main.rs.
//!
//! The Settings page (roadmap 2.06, issue #177): the three display cards of auto-tune
//! (`core::tune::pick_for`: Handheld 30, Balanced 60, Max quality), "Tune this device", and the
//! display choices one by one: device profile, frame rate, resolution, upscaler, quality and
//! frame generation. A card sets all five values at once; a choice row changes one. Every change
//! is saved straight away ([`SettingsCommand::Save`]), and [`run_settings`] turns the saved
//! values into what `core::run_env::build_env` starts the game with.
//! The raw mouse checkbox and aim sensitivity instead use `input_settings` and `<data>/input.ini`.
//!
//! What a choice row offers comes from the hardware report (`tune::upscalers`, `tune::choices`)
//! and the device profile ([`profile_allows`]: the AMD handheld keeps Steam Deck mode's rules,
//! 30 or 60 FPS and no upscaler or frame generation its GPU cannot run). A value left out says
//! why in the notes under the rows. Nothing here reads a file or runs the probe: `main.rs` does,
//! and hands the result to [`SettingsVm::tuned`].

use crate::focus::{Grid, Nav};
use crate::screen::Input;
use crate::{input_settings, prompts};
use serde_json::Value;
use uncharted_core::language::{self, Language};
use uncharted_core::profile::{self, DeviceProfile};
use uncharted_core::run_env;
use uncharted_core::tune::{self, Bench, Card, Cards, Device, Generation, HardwareReport, Vendor};

/// The render resolutions offered: automatic window render size (`"auto"`, M21a) plus 16:9,
/// 16:10, and 21:9 ultrawide presets (`#642`).
pub const RESOLUTIONS: [&str; 13] = [
    "auto",
    "1280x720",
    "1600x900",
    "1920x1080",
    "1920x1200",
    "2560x1080",
    "2560x1440",
    "2560x1600",
    "2880x1620",
    "3200x1800",
    "3440x1440",
    "3840x2160",
    "5120x2160",
];

/// The upscaling presets (`UPSCALE_PRESETS`): the resolution is the output, the game draws
/// smaller by the factor and the upscaler makes it up.
pub const PRESETS: [(&str, &str); 5] = [
    ("off", "Native"),
    ("quality", "Quality (1.5x)"),
    ("balanced", "Balanced (1.7x)"),
    ("performance", "Performance (2x)"),
    ("ultra", "Ultra performance (3x)"),
];

/// Stereoscopic 3D presentation modes for Uncharted 3 (`BB_STEREO_MODE`).
pub const STEREO_MODES: [(&str, &str); 4] = [
    ("off", "Off"),
    ("passthrough", "Frame-sequential (Passthrough)"),
    ("side-by-side", "Side-by-side (Left / Right)"),
    ("top-bottom", "Top-bottom"),
];

/// The settings the page keeps (display values in `<config>/settings.json`, `settings_store.rs`;
/// mouse values in `<data>/input.ini`, `input_settings.rs`). An empty display value is not set
/// yet: [`SettingsVm::new`] fills it with the device's default.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Stored {
    /// "auto" (detected) or a built-in profile id (`core::profile`).
    pub device_profile: String,
    /// "30", "60", ...: `BB_VBLANK_HZ`.
    pub frame_rate: String,
    /// "WxH": `BB_RESOLUTION`.
    pub render_resolution: String,
    /// The upscaler: off, taa, fsr1, fsr3, fsr4, dlss (`BB_UPSCALER`, `BB_FSR1`).
    pub anti_aliasing: String,
    /// A [`PRESETS`] value: `BB_UPSCALE_QUALITY`.
    pub upscale_preset: String,
    /// off, fsr3, dlss: `BB_FRAME_GEN`.
    pub frame_generation: String,
    /// 2..=4 for DLSS Frame Generation: `BB_FRAME_GEN_MULTIPLIER`.
    pub frame_gen_multiplier: Option<u32>,
    /// off, passthrough, side-by-side, top-bottom: `BB_STEREO_MODE` (Uncharted 3 only).
    pub stereo_mode: String,
    pub button_prompts: prompts::Choice,
    /// Interface language setting (`""` for Automatic, or a language code).
    pub ui_language: String,
    /// The two raw mouse values live in `<data>/input.ini`, alongside Python's bindings.
    pub mouse: input_settings::Settings,
}

impl Stored {
    /// The five display values of a card.
    pub fn with_card(&self, card: &Card) -> Stored {
        Stored {
            device_profile: self.device_profile.clone(),
            frame_rate: card.frame_rate.clone(),
            render_resolution: card.render_resolution.clone(),
            anti_aliasing: card.anti_aliasing.clone(),
            upscale_preset: card.upscale_preset.clone(),
            frame_generation: card.frame_generation.clone(),
            frame_gen_multiplier: self.frame_gen_multiplier,
            stereo_mode: self.stereo_mode.clone(),
            button_prompts: self.button_prompts,
            ui_language: self.ui_language.clone(),
            mouse: self.mouse,
        }
    }

    fn matches(&self, card: &Card) -> bool {
        let mut expected = self.with_card(card);
        if self.render_resolution == "auto" && card.render_resolution == "1920x1080" {
            "auto".clone_into(&mut expected.render_resolution);
        }
        expected == *self
    }

    fn get(&self, choice: Choice) -> String {
        match choice {
            Choice::Profile => &self.device_profile,
            Choice::FrameRate => &self.frame_rate,
            Choice::Resolution => &self.render_resolution,
            Choice::Upscaler => &self.anti_aliasing,
            Choice::Quality => &self.upscale_preset,
            Choice::FrameGeneration => &self.frame_generation,
            Choice::FrameGenMultiplier => {
                return self
                    .frame_gen_multiplier
                    .map(|m| m.to_string())
                    .unwrap_or_default()
            }
            Choice::StereoMode => &self.stereo_mode,
            Choice::ButtonPrompts => return self.button_prompts.id().to_owned(),
            Choice::Language => &self.ui_language,
            Choice::RawMouse => return u8::from(self.mouse.raw).to_string(),
            Choice::AimSensitivity => return self.mouse.sensitivity(),
        }
        .clone()
    }

    fn set(&mut self, choice: Choice, value: String) {
        match choice {
            Choice::ButtonPrompts => {
                self.button_prompts = prompts::Choice::from_id(&value);
                return;
            }
            Choice::RawMouse => {
                self.mouse.raw = value == "1";
                return;
            }
            Choice::AimSensitivity => {
                self.mouse =
                    input_settings::Settings::new(self.mouse.raw, value.parse().unwrap_or(1.0));
                return;
            }
            Choice::FrameGenMultiplier => {
                self.frame_gen_multiplier =
                    value.parse::<u32>().ok().filter(|m| (2..=4).contains(m));
                return;
            }
            _ => {}
        }
        *match choice {
            Choice::Profile => &mut self.device_profile,
            Choice::FrameRate => &mut self.frame_rate,
            Choice::Resolution => &mut self.render_resolution,
            Choice::Upscaler => &mut self.anti_aliasing,
            Choice::Quality => &mut self.upscale_preset,
            Choice::FrameGeneration => &mut self.frame_generation,
            Choice::StereoMode => &mut self.stereo_mode,
            Choice::Language => &mut self.ui_language,
            Choice::RawMouse
            | Choice::AimSensitivity
            | Choice::ButtonPrompts
            | Choice::FrameGenMultiplier => unreachable!(),
        } = value;
    }
}

pub use uncharted_core::launch_settings::{
    detect_packaged_upscalers, profile_allows, profile_rate, PackagedUpscalers,
};

/// Convert the app's display values through the shared launch policy.
#[cfg_attr(not(test), allow(dead_code))]
pub fn run_settings(stored: &Stored, profile: &DeviceProfile) -> run_env::Settings {
    uncharted_core::launch_settings::run_settings(
        &uncharted_core::launch_settings::Display {
            device_profile: stored.device_profile.clone(),
            frame_rate: stored.frame_rate.clone(),
            render_resolution: if stored.render_resolution == "auto" {
                String::new()
            } else {
                stored.render_resolution.clone()
            },
            anti_aliasing: stored.anti_aliasing.clone(),
            upscale_preset: stored.upscale_preset.clone(),
            frame_generation: stored.frame_generation.clone(),
            frame_gen_multiplier: stored.frame_gen_multiplier,
            stereo_mode: stored.stereo_mode.clone(),
        },
        profile,
    )
}

/// The report for a device not tuned yet: an unknown GPU with no video memory known, so the
/// cards stay at 1080p without frame generation until the probe says more.
pub fn unknown_gpu() -> HardwareReport {
    HardwareReport {
        device: Device {
            vendor: Vendor::Other,
            rtx: false,
            vram_mib: 0,
            shared_memory: false,
            refresh_hz: None,
        },
        name: String::new(),
        generation: Generation::Unknown,
        integrated_gpu: false,
        hybrid_graphics: false,
        cpu_cores: 1,
        cpu_supported: true,
    }
}

/// The `BB_UPSCALE_QUALITY` a card runs with.
fn card_quality(card: &Card) -> &str {
    if card.anti_aliasing == "off" {
        "off"
    } else {
        &card.upscale_preset
    }
}

/// The benchmark results of the cards, from the runtime's `benchmark.json` reports (#173): a
/// report counts for a card when the run ended well and ran the card's frame rate, resolution
/// and quality (the cards `pick_for` gives before any step-down). The lowest average of the
/// matching reports counts, so one good run does not hide a bad one.
pub fn bench_from_reports(report: &HardwareReport, reports: &[Value]) -> Bench {
    let cards = tune::pick_for(report, &Bench::default());
    let fps = |card: &Card| {
        reports
            .iter()
            .filter(|r| r["ended"] == "ok")
            .filter(|r| {
                let set = &r["settings"];
                set["BB_VBLANK_HZ"] == card.frame_rate.as_str()
                    && set["BB_RESOLUTION"] == card.render_resolution.as_str()
                    && set["BB_UPSCALE_QUALITY"] == card_quality(card)
            })
            .filter_map(|r| r["avg_fps"].as_f64())
            .fold(None, |low: Option<f64>, fps| {
                Some(low.map_or(fps, |low| low.min(fps)))
            })
    };
    Bench {
        handheld30: fps(&cards.handheld30),
        balanced60: fps(&cards.balanced60),
        max: fps(&cards.max),
    }
}

/// A choice row.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Choice {
    Profile,
    FrameRate,
    Resolution,
    Upscaler,
    Quality,
    FrameGeneration,
    FrameGenMultiplier,
    StereoMode,
    RawMouse,
    AimSensitivity,
    ButtonPrompts,
    Language,
}

impl Choice {
    pub const ALL: [Choice; 12] = [
        Choice::Profile,
        Choice::FrameRate,
        Choice::Resolution,
        Choice::Upscaler,
        Choice::Quality,
        Choice::FrameGeneration,
        Choice::FrameGenMultiplier,
        Choice::StereoMode,
        Choice::RawMouse,
        Choice::AimSensitivity,
        Choice::ButtonPrompts,
        Choice::Language,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Choice::Profile => "Device profile",
            Choice::FrameRate => "Frame rate",
            Choice::Resolution => "Resolution",
            Choice::Upscaler => "Upscaler",
            Choice::Quality => "Quality",
            Choice::FrameGeneration => "Frame generation",
            Choice::FrameGenMultiplier => "Frame generation multiplier",
            Choice::StereoMode => "3D stereo (Uncharted 3)",
            Choice::RawMouse => "Raw mouse aiming and cover camera (Uncharted 1 and 2)",
            Choice::AimSensitivity => "Aim sensitivity (raw mouse)",
            Choice::ButtonPrompts => "Button prompts",
            Choice::Language => "Language",
        }
    }

    /// The settings key, as `profile_allows` and `tune::Hidden::setting` name it.
    fn key(self) -> &'static str {
        match self {
            Choice::Profile => "device_profile",
            Choice::FrameRate => "frame_rate",
            Choice::Resolution => "render_resolution",
            Choice::Upscaler => "anti_aliasing",
            Choice::Quality => "upscale_preset",
            Choice::FrameGeneration => "frame_generation",
            Choice::FrameGenMultiplier => "frame_gen_multiplier",
            Choice::StereoMode => "stereo_mode",
            Choice::RawMouse => "mouse_raw",
            Choice::AimSensitivity => "mouse_aim_sensitivity",
            Choice::ButtonPrompts => "button_prompts",
            Choice::Language => language::SETTING_KEY,
        }
    }
}

fn upscaler_label(value: &str) -> String {
    match value {
        "off" => "Off".into(),
        "taa" => "TAA (anti-aliasing only)".into(),
        "fsr1" => "FSR 1".into(),
        "fsr3" => "FSR 3.1".into(),
        "fsr4" => "FSR 4".into(),
        "fsr411" => "FSR 4.1.1".into(),
        "xess" => "XeSS".into(),
        "dlss" => "DLSS".into(),
        other => other.into(),
    }
}

fn frame_generation_label(value: &str) -> String {
    match value {
        "off" => "Off".into(),
        "fsr3" => "FSR 3 Frame Generation".into(),
        "dlss" => "DLSS Frame Generation".into(),
        other => other.into(),
    }
}

fn preset_label(value: &str) -> String {
    PRESETS
        .iter()
        .find(|(v, _)| *v == value)
        .map_or_else(|| value.to_owned(), |(_, label)| (*label).to_owned())
}

fn stereo_mode_label(value: &str) -> String {
    STEREO_MODES
        .iter()
        .find(|(v, _)| *v == value)
        .map_or_else(|| value.to_owned(), |(_, label)| (*label).to_owned())
}

/// The cards' names, in their order on the page.
pub const CARD_NAMES: [&str; 3] = ["Handheld 30", "Balanced 60", "Max quality"];

/// The first row of choices; rows 0 and 1 are the cards and "Tune this device".
const FIRST_CHOICE: usize = 2;

/// What the app must do after an input.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SettingsCommand {
    None,
    /// Back to the Continue screen.
    Back,
    /// Write these settings (`settings_store::save`).
    Save(Stored),
    /// Write the prompt choice without changing the display or mouse settings.
    SaveButtonPrompts(prompts::Choice),
    SaveLanguage(String),
    /// Run the hardware probe and read the benchmark reports, then call [`SettingsVm::tuned`].
    Tune,
}

/// The Settings page.
#[derive(Debug)]
pub struct SettingsVm {
    stored: Stored,
    /// The profile `core::profile::detect` picked for this device ("auto").
    detected: &'static DeviceProfile,
    /// The probe's report; `None` until the device is tuned.
    report: Option<HardwareReport>,
    bench: Bench,
    packaged: PackagedUpscalers,
    focus: Grid,
    tuning: bool,
    status: String,
    /// The card last picked on this page, so it alone shows "In use" when two cards are the
    /// same (Balanced 60 and Max quality before a tune).
    picked: Option<usize>,
}

impl SettingsVm {
    /// The page with the saved values (empty ones become the device's defaults) and the last
    /// tune, if any; focus on the card in use, else the first card.
    pub fn new(
        stored: Stored,
        detected: &'static DeviceProfile,
        tune: Option<(HardwareReport, Bench)>,
    ) -> SettingsVm {
        Self::new_with_packaged(stored, detected, tune, detect_packaged_upscalers())
    }

    /// Construct the page with explicit packaged upscaler availability (for tests or callers
    /// that already probed `fsr4_411/` and `libxess.dll`).
    pub fn new_with_packaged(
        stored: Stored,
        detected: &'static DeviceProfile,
        tune: Option<(HardwareReport, Bench)>,
        packaged: PackagedUpscalers,
    ) -> SettingsVm {
        let (report, bench) = match tune {
            Some((report, bench)) => (Some(report), bench),
            None => (None, Bench::default()),
        };
        let mut vm = SettingsVm {
            stored,
            detected,
            report,
            bench,
            packaged,
            focus: Grid::default(),
            tuning: false,
            status: String::new(),
            picked: None,
        };
        vm.fit();
        let col = vm.in_use(&vm.cards()).unwrap_or(0);
        vm.focus = Grid::at(0, col);
        vm
    }

    #[cfg(test)]
    pub fn stored(&self) -> &Stored {
        &self.stored
    }

    #[cfg(test)]
    pub fn focus(&self) -> Grid {
        self.focus
    }

    pub fn set_status(&mut self, status: &str) {
        status.clone_into(&mut self.status);
    }

    /// The profile in use: the stored one, or the detected one for "auto".
    pub fn profile(&self) -> &'static DeviceProfile {
        profile::by_id(&self.stored.device_profile).unwrap_or(self.detected)
    }

    fn report(&self) -> HardwareReport {
        self.report.clone().unwrap_or_else(unknown_gpu)
    }

    /// The three cards for this GPU and its benchmarks, kept to what the profile allows.
    pub fn cards(&self) -> Cards {
        let mut cards = tune::pick_for(&self.report(), &self.bench);
        let profile = self.profile();
        for card in [&mut cards.handheld30, &mut cards.balanced60, &mut cards.max] {
            if !profile_allows(profile, "frame_rate", &card.frame_rate) {
                profile_rate(profile).clone_into(&mut card.frame_rate);
            }
            if !profile_allows(profile, "anti_aliasing", &card.anti_aliasing) {
                card.anti_aliasing = "off".into();
            }
            if !profile_allows(profile, "frame_generation", &card.frame_generation) {
                card.frame_generation = "off".into();
            }
        }
        cards
    }

    /// The one card in use: the card picked on this page while the stored values still match
    /// it, else the first card that matches them.
    fn in_use(&self, cards: &Cards) -> Option<usize> {
        let all = [&cards.handheld30, &cards.balanced60, &cards.max];
        match self.picked {
            Some(i) if all.get(i).is_some_and(|card| self.stored.matches(card)) => Some(i),
            _ => all.iter().position(|card| self.stored.matches(card)),
        }
    }

    /// The values a choice row offers, with their labels, in order.
    pub fn options(&self, choice: Choice) -> Vec<(String, String)> {
        let profile = self.profile();
        let rules = tune::upscalers(&self.report());
        let allowed = |value: &&str| profile_allows(profile, choice.key(), value);
        let pairs = |values: Vec<&str>, label: fn(&str) -> String| {
            values
                .into_iter()
                .map(|v| (v.to_owned(), label(v)))
                .collect::<Vec<_>>()
        };
        match choice {
            Choice::Profile => {
                std::iter::once(("auto".to_owned(), format!("Auto ({})", self.detected.name)))
                    .chain(
                        profile::builtin()
                            .iter()
                            .map(|p| (p.id.to_owned(), p.name.to_owned())),
                    )
                    .collect()
            }
            Choice::FrameRate => profile
                .frame_rates
                .iter()
                .map(|rate| (rate.to_string(), format!("{rate} FPS")))
                .collect(),
            Choice::Resolution => {
                let above_1080p = self
                    .report
                    .as_ref()
                    .is_none_or(|report| tune::choices(report).above_1080p);
                pairs(
                    RESOLUTIONS
                        .into_iter()
                        .filter(|r| above_1080p || resolution_pixels(r) <= 1920 * 1080)
                        .collect(),
                    resolution_label,
                )
            }
            Choice::Upscaler => {
                let mut offered: Vec<&str> =
                    rules.offered.iter().copied().filter(allowed).collect();
                let mut extra: Vec<&str> = Vec::new();
                if self.packaged.fsr411 && allowed(&"fsr411") && !offered.contains(&"fsr411") {
                    extra.push("fsr411");
                }
                if self.packaged.xess && allowed(&"xess") && !offered.contains(&"xess") {
                    extra.push("xess");
                }
                if !extra.is_empty() {
                    let insert_at = offered
                        .iter()
                        .position(|v| *v == "dlss")
                        .unwrap_or(offered.len());
                    offered.splice(insert_at..insert_at, extra);
                }
                if self.report.is_none() {
                    for known in ["fsr4", "fsr411", "xess", "dlss"] {
                        if self.stored.anti_aliasing == known
                            && allowed(&known)
                            && !offered.contains(&known)
                        {
                            let insert_at = if known == "dlss" {
                                offered.len()
                            } else {
                                offered
                                    .iter()
                                    .position(|v| *v == "dlss")
                                    .unwrap_or(offered.len())
                            };
                            offered.insert(insert_at, known);
                        }
                    }
                }
                pairs(offered, upscaler_label)
            }
            Choice::Quality => pairs(PRESETS.iter().map(|(v, _)| *v).collect(), preset_label),
            Choice::FrameGeneration => {
                let mut offered: Vec<&str> = rules
                    .frame_generation
                    .iter()
                    .copied()
                    .filter(allowed)
                    .collect();
                if self.report.is_none() {
                    for known in ["fsr3", "dlss"] {
                        if self.stored.frame_generation == known
                            && allowed(&known)
                            && !offered.contains(&known)
                        {
                            offered.push(known);
                        }
                    }
                }
                pairs(offered, frame_generation_label)
            }
            Choice::FrameGenMultiplier => {
                if !profile_allows(profile, "frame_generation", "dlss") {
                    Vec::new()
                } else {
                    let mut mults: Vec<u32> = rules.dlss_multipliers.to_vec();
                    if self.report.is_none() {
                        if let Some(saved) = self
                            .stored
                            .frame_gen_multiplier
                            .filter(|m| (2..=4).contains(m))
                        {
                            if !mults.contains(&saved) {
                                mults.push(saved);
                            }
                        }
                    }
                    mults
                        .into_iter()
                        .map(|m| (m.to_string(), format!("{m}x")))
                        .collect()
                }
            }
            Choice::StereoMode => pairs(
                STEREO_MODES.iter().map(|(v, _)| *v).collect(),
                stereo_mode_label,
            ),
            Choice::ButtonPrompts => prompts::Choice::ALL
                .into_iter()
                .map(|style| (style.id().to_owned(), style.label().to_owned()))
                .collect(),
            Choice::Language => language::setting_choices()
                .into_iter()
                .map(|code| {
                    let label = Language::from_code(code)
                        .map_or_else(String::new, |lang| lang.native_name().to_owned());
                    (code.to_owned(), label)
                })
                .collect(),
            Choice::RawMouse => vec![("0".into(), "0".into()), ("1".into(), "1".into())],
            Choice::AimSensitivity => (10..=300)
                .map(|n| {
                    let value = format!("{:.2}", f64::from(n) / 100.0);
                    (value.clone(), value)
                })
                .collect(),
        }
    }

    /// Fill empty values with the device's defaults and move every value the device does not
    /// offer to its default.
    fn fit(&mut self) {
        if profile::by_id(&self.stored.device_profile).is_none() {
            self.stored.device_profile = "auto".into();
        }
        let profile = self.profile();
        let default_upscaler = tune::upscalers(&self.report()).default;
        for choice in &Choice::ALL[1..] {
            let options = self.options(*choice);
            let value = self.stored.get(*choice);
            if options.iter().any(|(v, _)| *v == value) {
                continue;
            }
            let fallback = match choice {
                Choice::FrameRate => profile_rate(profile),
                Choice::Resolution if value.is_empty() || resolution_pixels(&value) == 0 => "auto",
                Choice::Resolution => "1920x1080",
                Choice::Upscaler if value.is_empty() => default_upscaler,
                Choice::Quality if value.is_empty() => "quality",
                Choice::FrameGenMultiplier => "2",
                _ => "off",
            };
            let fallback = if options.iter().any(|(v, _)| v == fallback) {
                fallback.to_owned()
            } else {
                // A resolution above what the GPU is offered: its largest.
                options.last().map(|(v, _)| v.clone()).unwrap_or_default()
            };
            self.stored.set(*choice, fallback);
        }
    }

    /// The probe and benchmarks came back: `Ok` with the report and the benchmark results, or
    /// `Err` with why not. Emits [`SettingsCommand::Save`] when `fit` clamped stored settings to
    /// the newly probed hardware (`#690`).
    pub fn tuned(&mut self, result: Result<(HardwareReport, Bench), String>) -> SettingsCommand {
        self.tuning = false;
        match result {
            Ok((report, bench)) => {
                let before = self.stored.clone();
                self.status = format!("Tuned for {}.", report.name);
                self.report = Some(report);
                self.bench = bench;
                self.fit();
                if self.stored != before {
                    return SettingsCommand::Save(self.stored.clone());
                }
            }
            Err(err) => self.status = format!("Could not tune this device: {err}"),
        }
        SettingsCommand::None
    }

    #[cfg(test)]
    pub fn is_tuning(&self) -> bool {
        self.tuning
    }

    fn lens(&self) -> Vec<usize> {
        let mut lens = vec![3, 1];
        lens.extend(Choice::ALL.iter().map(|_| 1));
        lens
    }

    fn choice_at(row: usize) -> Option<Choice> {
        row.checked_sub(FIRST_CHOICE)
            .and_then(|i| Choice::ALL.get(i).copied())
    }

    /// Step a choice by `by` (-1 or 1); `wrap` goes round from the last value to the first.
    fn change(&mut self, choice: Choice, by: isize, wrap: bool) -> SettingsCommand {
        let options = self.options(choice);
        if options.is_empty() {
            return SettingsCommand::None;
        }
        let here = options
            .iter()
            .position(|(v, _)| *v == self.stored.get(choice))
            .unwrap_or(0) as isize;
        let len = options.len() as isize;
        let next = if wrap {
            (here + by).rem_euclid(len)
        } else {
            (here + by).clamp(0, len - 1)
        };
        if next == here {
            return SettingsCommand::None;
        }
        self.stored.set(choice, options[next as usize].0.clone());
        self.status.clear();
        if choice == Choice::ButtonPrompts {
            return SettingsCommand::SaveButtonPrompts(self.stored.button_prompts);
        }
        if choice == Choice::Language {
            return SettingsCommand::SaveLanguage(self.stored.ui_language.clone());
        }
        self.fit();
        SettingsCommand::Save(self.stored.clone())
    }

    /// Carry out one input.
    pub fn handle(&mut self, input: Input) -> SettingsCommand {
        let choice = Self::choice_at(self.focus.row);
        match input {
            Input::Move(nav @ (Nav::Left | Nav::Right)) if choice.is_some() => {
                let by = if nav == Nav::Left { -1 } else { 1 };
                return self.change(choice.unwrap_or(Choice::Profile), by, false);
            }
            Input::Move(nav) => self.focus = self.focus.step(nav, &self.lens()),
            Input::Tab { back } => self.focus = self.focus.tab(back, &self.lens()),
            Input::Back => return SettingsCommand::Back,
            Input::PrevGame | Input::NextGame | Input::OtherSaves => {}
            Input::Activate => return self.activate(),
        }
        SettingsCommand::None
    }

    fn activate(&mut self) -> SettingsCommand {
        match (self.focus.row, Self::choice_at(self.focus.row)) {
            (0, _) => {
                let cards = self.cards();
                let card =
                    [&cards.handheld30, &cards.balanced60, &cards.max][self.focus.col.min(2)];
                self.stored = self.stored.with_card(card);
                self.picked = Some(self.focus.col.min(2));
                self.status = format!("{} is in use.", CARD_NAMES[self.focus.col.min(2)]);
                SettingsCommand::Save(self.stored.clone())
            }
            (1, _) if self.tuning => SettingsCommand::None,
            (1, _) => {
                self.tuning = true;
                self.status = "Tuning: reading this device's GPU and benchmarks...".into();
                SettingsCommand::Tune
            }
            (_, Some(choice)) => self.change(choice, 1, true),
            _ => SettingsCommand::None,
        }
    }

    /// A click or a tap: on a card or "Tune" (`col` 0) it acts as A there; on a choice row,
    /// `col` 0 is the previous value and 1 the next.
    pub fn click(&mut self, row: usize, col: usize) -> SettingsCommand {
        match (row, Self::choice_at(row)) {
            (0, _) if col < 3 => {
                self.focus = Grid::at(0, col);
                self.activate()
            }
            (1, _) => {
                self.focus = Grid::at(1, 0);
                self.activate()
            }
            (_, Some(choice)) => {
                self.focus = Grid::at(row, 0);
                self.change(choice, if col == 0 { -1 } else { 1 }, false)
            }
            _ => SettingsCommand::None,
        }
    }

    /// What to draw now.
    pub fn view(&self) -> SettingsView {
        let cards = self.cards();
        let in_use = self.in_use(&cards);
        let bench = [self.bench.handheld30, self.bench.balanced60, self.bench.max];
        let targets = ["30", "60", "60"];
        let card_views = [&cards.handheld30, &cards.balanced60, &cards.max]
            .iter()
            .enumerate()
            .map(|(i, card)| {
                let mut lines = vec![
                    format!(
                        "{} FPS · {}",
                        card.frame_rate,
                        card.render_resolution.replace('x', " x ")
                    ),
                    if card.anti_aliasing == "off" {
                        "Upscaler off".to_owned()
                    } else {
                        format!(
                            "{} · {}",
                            upscaler_label(&card.anti_aliasing),
                            preset_label(&card.upscale_preset)
                        )
                    },
                    if card.frame_generation == "off" {
                        "Frame generation off".to_owned()
                    } else {
                        frame_generation_label(&card.frame_generation)
                    },
                    match bench[i] {
                        Some(fps) => format!("Last benchmark {fps:.0} FPS"),
                        None => "Not benchmarked yet".to_owned(),
                    },
                ];
                if card.stepped_down {
                    lines.push(format!(
                        "Quality stepped down: the benchmark missed {} FPS",
                        targets[i]
                    ));
                }
                TuneCard {
                    title: CARD_NAMES[i].to_owned(),
                    lines,
                    in_use: in_use == Some(i),
                }
            })
            .collect();
        let choices = Choice::ALL
            .iter()
            .map(|choice| {
                let options = self.options(*choice);
                let value = self.stored.get(*choice);
                let at = options.iter().position(|(v, _)| *v == value);
                ChoiceView {
                    choice: *choice,
                    label: choice.label().to_owned(),
                    value: at.map_or_else(
                        || {
                            if *choice == Choice::FrameGenMultiplier {
                                "Off".to_owned()
                            } else {
                                value.to_owned()
                            }
                        },
                        |i| options[i].1.clone(),
                    ),
                    can_prev: at.is_some_and(|i| i > 0),
                    can_next: at.is_some_and(|i| i + 1 < options.len()),
                }
            })
            .collect();
        SettingsView {
            cards: card_views,
            choices,
            notes: self.notes(),
            focus: self.focus,
            tuning: self.tuning,
            status: self.status.clone(),
        }
    }

    /// The lines under the rows: the GPU, its warning, every value left out and why, and the
    /// profile's power advice.
    fn notes(&self) -> Vec<String> {
        let profile = self.profile();
        let mut notes = Vec::new();
        match &self.report {
            Some(report) => {
                notes.push(format!("GPU: {}", report.name));
                if let Some(warning) = tune::choices(report).integrated_gpu_warning {
                    notes.push(warning.to_owned());
                }
                let rules = tune::upscalers(report);
                for hidden in &rules.hidden {
                    let label = if hidden.setting == "frame_generation" {
                        frame_generation_label(hidden.value)
                    } else {
                        upscaler_label(hidden.value)
                    };
                    notes.push(format!("{label}: {}.", hidden.reason));
                }
                if !tune::choices(report).above_1080p {
                    notes.push("Resolutions above 1920 x 1080: need 6 GB of video memory.".into());
                }
                let refused = |setting: &str, values: &[&'static str]| {
                    values
                        .iter()
                        .filter(|v| !profile_allows(profile, setting, v))
                        .copied()
                        .collect::<Vec<_>>()
                };
                for value in refused("anti_aliasing", &rules.offered) {
                    notes.push(format!(
                        "{}: not with the {} profile.",
                        upscaler_label(value),
                        profile.name
                    ));
                }
                for value in refused("frame_generation", &rules.frame_generation) {
                    notes.push(format!(
                        "{}: not with the {} profile.",
                        frame_generation_label(value),
                        profile.name
                    ));
                }
            }
            None => notes.push(
                "Not tuned yet: Tune this device reads the GPU, then the cards and choices fit it."
                    .into(),
            ),
        }
        let cards = self.cards();
        if self.stored.with_card(&cards.max) == self.stored.with_card(&cards.balanced60) {
            notes.push(if self.report.is_some() {
                "Max quality is the same as Balanced 60 on this device.".into()
            } else {
                "Max quality is the same as Balanced 60 until Tune this device reads the GPU."
                    .into()
            });
        }
        if self.stored.anti_aliasing == "off" {
            notes.push(
                "With the upscaler off the game draws at the resolution: Quality does nothing."
                    .into(),
            );
        }
        if !profile.power.is_empty() {
            notes.push(format!(
                "Power: {} in Steam's performance menu is a good limit for this device.",
                profile.power
            ));
        }
        notes.push(
            "Aspect ratios: 6:5, 3:2, 16:10, 16:9, 21:9, and cover screens adapt 3D FOV with 16:9 HUD; cutscenes and other shapes fall back to bars."
                .into(),
        );
        notes
    }
}

fn resolution_label(resolution: &str) -> String {
    if resolution == "auto" {
        "Auto".into()
    } else {
        resolution.replace('x', " x ")
    }
}

/// The pixel count of a `"WxH"` resolution; `0` for `"auto"` or non-`"WxH"` values.
fn resolution_pixels(resolution: &str) -> u64 {
    let Some((w, h)) = resolution.split_once('x') else {
        return 0;
    };
    let (Ok(w), Ok(h)) = (w.parse::<u64>(), h.parse::<u64>()) else {
        return 0;
    };
    w.saturating_mul(h)
}

/// Everything the window draws on the Settings page.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SettingsView {
    pub cards: Vec<TuneCard>,
    pub choices: Vec<ChoiceView>,
    pub notes: Vec<String>,
    /// Row 0 the cards, row 1 "Tune this device", rows 2.. the choices.
    pub focus: Grid,
    pub tuning: bool,
    pub status: String,
}

/// One display card.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TuneCard {
    pub title: String,
    pub lines: Vec<String>,
    /// The saved values are this card's.
    pub in_use: bool,
}

/// One choice row.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChoiceView {
    pub choice: Choice,
    pub label: String,
    pub value: String,
    pub can_prev: bool,
    pub can_next: bool,
}

#[cfg(test)]
mod tests;
