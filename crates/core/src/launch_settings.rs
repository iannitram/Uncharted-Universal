//! Teaching guide — What it does: Shared display policy and fresh persisted settings for launching.
//! How it fits: Called by app/src/main.rs, app/src/settings_store.rs; coordinates with games::Game, profile.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! Shared display policy and fresh persisted settings for launching.
use crate::profile::{self, DeviceProfile};
use crate::run_env;
use serde_json::Value;
use std::path::{Path, PathBuf};

/// Display fields shared by the app and launchers; UI-only settings remain in the app.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Display {
    pub device_profile: String,
    pub frame_rate: String,
    pub render_resolution: String,
    pub anti_aliasing: String,
    pub upscale_preset: String,
    pub frame_generation: String,
    pub frame_gen_multiplier: Option<u32>,
    pub stereo_mode: String,
}

fn parse_frame_gen_multiplier(value: Option<&Value>) -> Option<u32> {
    let n = match value? {
        Value::Number(num) => num.as_u64().and_then(|v| u32::try_from(v).ok()),
        Value::String(s) => match s.as_str() {
            "2" => Some(2),
            "3" => Some(3),
            "4" => Some(4),
            _ => None,
        },
        _ => None,
    }?;
    (2..=4).contains(&n).then_some(n)
}

impl Display {
    pub fn from_json(value: &Value) -> Self {
        let get = |key: &str| {
            value
                .get(key)
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_owned()
        };
        Self {
            device_profile: get("device_profile"),
            frame_rate: get("frame_rate"),
            render_resolution: get("render_resolution"),
            anti_aliasing: get("anti_aliasing"),
            upscale_preset: get("upscale_preset"),
            frame_generation: get("frame_generation"),
            frame_gen_multiplier: parse_frame_gen_multiplier(value.get("frame_gen_multiplier")),
            stereo_mode: parse_stereo_mode(value.get("stereo_mode")).unwrap_or_default(),
        }
    }

    /// Write all display fields into a JSON object map, preserving unrelated keys.
    pub fn write_to_map(&self, map: &mut serde_json::Map<String, Value>) {
        for (key, value) in [
            ("device_profile", &self.device_profile),
            ("frame_rate", &self.frame_rate),
            ("render_resolution", &self.render_resolution),
            ("anti_aliasing", &self.anti_aliasing),
            ("upscale_preset", &self.upscale_preset),
            ("frame_generation", &self.frame_generation),
            ("stereo_mode", &self.stereo_mode),
        ] {
            map.insert(key.to_owned(), Value::from(value.as_str()));
        }
        match self.frame_gen_multiplier.filter(|m| (2..=4).contains(m)) {
            Some(mult) => {
                map.insert("frame_gen_multiplier".to_owned(), Value::from(mult));
            }
            None => {
                map.remove("frame_gen_multiplier");
            }
        }
    }

    /// Normalize display values before launch policy resolution (`"auto"` resolution becomes empty).
    pub fn for_launch(&self) -> Self {
        let mut copy = self.clone();
        if copy.render_resolution == "auto" {
            copy.render_resolution.clear();
        }
        copy
    }

    fn has_display_values(&self) -> bool {
        [
            &self.frame_rate,
            &self.render_resolution,
            &self.anti_aliasing,
            &self.upscale_preset,
            &self.frame_generation,
        ]
        .iter()
        .any(|s| !s.is_empty())
            || self
                .frame_gen_multiplier
                .is_some_and(|m| (2..=4).contains(&m))
            || is_active_stereo_mode(&self.stereo_mode)
    }
}

/// Allowed `stereo_mode` values persisted in `settings.json` (including legacy aliases `"sbs"`
/// and `"tb"` alongside `"side-by-side"` and `"top-bottom"`).
pub const STEREO_MODE_CHOICES: [&str; 9] = [
    "off",
    "passthrough",
    "side-by-side",
    "top-bottom",
    "sbs",
    "tb",
    "anaglyph",
    "full-sbs",
    "xreal-auto",
];

/// Parse a persisted `"stereo_mode"` value; returns `None` when missing, empty, or unknown.
pub fn parse_stereo_mode(value: Option<&Value>) -> Option<String> {
    value
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|mode| STEREO_MODE_CHOICES.contains(mode))
        .map(str::to_owned)
}

/// Returns `true` when `mode` is a recognized active stereoscopic 3D mode (not empty or `"off"`).
pub fn is_active_stereo_mode(mode: &str) -> bool {
    let trimmed = mode.trim();
    !trimmed.is_empty() && trimmed != "off" && STEREO_MODE_CHOICES.contains(&trimmed)
}

/// Allowed fixed `button_prompts` values in `settings.json` (excluding `"automatic"`).
pub const BUTTON_PROMPT_CHOICES: [&str; 4] = ["xbox", "playstation", "nintendo", "keyboard"];

/// Parse a persisted `"button_prompts"` value; returns `None` for `"automatic"`, missing, or unknown.
pub fn parse_button_prompts(value: Option<&Value>) -> Option<String> {
    value
        .and_then(Value::as_str)
        .filter(|choice| BUTTON_PROMPT_CHOICES.contains(choice))
        .map(str::to_owned)
}

/// Optional packaged upscaler payloads found alongside the launcher/runtime (`#867`).
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct PackagedUpscalers {
    pub fsr411: bool,
    pub xess: bool,
}

fn upscaler_search_dirs(exe_dir: Option<&Path>) -> Vec<PathBuf> {
    let Some(dir) = exe_dir else {
        return Vec::new();
    };
    let mut dirs = vec![dir.to_path_buf(), dir.join("bin")];
    if let Some(parent) = dir.parent() {
        dirs.push(parent.join("bin"));
        dirs.push(parent.to_path_buf());
    }
    dirs
}

/// Probe for packaged `fsr4_411/` assets and `libxess.dll` in `exe_dir`, `exe_dir/bin`,
/// `exe_dir.parent()/bin`, and `exe_dir.parent()`, honoring `BB_FSR411_DIR` / `BB_XESS_DLL`
/// overrides when set.
pub fn probe_packaged_upscalers_with_env(
    exe_dir: Option<&Path>,
    fsr411_dir_env: Option<&str>,
    xess_dll_env: Option<&str>,
) -> PackagedUpscalers {
    let dirs = upscaler_search_dirs(exe_dir);
    let fsr411 = match fsr411_dir_env.map(str::trim).filter(|s| !s.is_empty()) {
        Some(path) => Path::new(path).is_dir(),
        None => dirs.iter().any(|dir| dir.join("fsr4_411").is_dir()),
    };
    let xess = match xess_dll_env.map(str::trim).filter(|s| !s.is_empty()) {
        Some(path) => Path::new(path).is_file(),
        None => dirs.iter().any(|dir| dir.join("libxess.dll").is_file()),
    };
    PackagedUpscalers { fsr411, xess }
}

/// Probe for packaged `fsr4_411/` assets and `libxess.dll` relative to `exe_dir` without env
/// overrides.
pub fn probe_packaged_upscalers(exe_dir: Option<&Path>) -> PackagedUpscalers {
    probe_packaged_upscalers_with_env(exe_dir, None, None)
}

/// Detect packaged upscaler payloads next to the running executable (or via `BB_FSR411_DIR` /
/// `BB_XESS_DLL`).
pub fn detect_packaged_upscalers() -> PackagedUpscalers {
    let exe = std::env::current_exe().ok();
    let exe_dir = exe.as_deref().and_then(Path::parent);
    let fsr411_env = std::env::var("BB_FSR411_DIR").ok();
    let xess_env = std::env::var("BB_XESS_DLL").ok();
    probe_packaged_upscalers_with_env(exe_dir, fsr411_env.as_deref(), xess_env.as_deref())
}

pub fn profile_rate(profile: &DeviceProfile) -> &'static str {
    profile
        .env
        .iter()
        .find(|(name, _)| *name == "BB_VBLANK_HZ")
        .map_or("60", |(_, value)| value)
}

/// Whether `profile` allows `value` for `setting` (a settings key). The frame rate must be one
/// the profile offers; the AMD handheld keeps Steam Deck mode's rules (`DECK_UNAVAILABLE` in
/// `launcher/uncharted_linux.py`): no FSR 4, FSR 4.1.1 or DLSS, and no DLSS Frame Generation.
pub fn profile_allows(profile: &DeviceProfile, setting: &str, value: &str) -> bool {
    match (profile.id, setting) {
        (_, "frame_rate") => profile
            .frame_rates
            .iter()
            .any(|rate| rate.to_string() == value),
        ("amd-handheld", "anti_aliasing") => !matches!(value, "fsr4" | "fsr411" | "dlss"),
        ("amd-handheld", "frame_generation") => value != "dlss",
        _ => true,
    }
}

pub fn run_settings(stored: &Display, profile: &DeviceProfile) -> run_env::Settings {
    let or_off = |setting: &str, value: &str| {
        if value.is_empty() || !profile_allows(profile, setting, value) {
            "off".to_owned()
        } else {
            value.to_owned()
        }
    };
    let upscaler = or_off("anti_aliasing", &stored.anti_aliasing);
    let rate = if profile_allows(profile, "frame_rate", &stored.frame_rate) {
        stored.frame_rate.clone()
    } else {
        profile_rate(profile).to_owned()
    };
    let mut settings = run_env::Settings {
        resolution: (!stored.render_resolution.is_empty())
            .then(|| stored.render_resolution.clone()),
        upscale_quality: Some(if upscaler == "off" || stored.upscale_preset.is_empty() {
            "off".to_owned()
        } else {
            stored.upscale_preset.clone()
        }),
        ..run_env::Settings::default()
    };
    let extra = &mut settings.extra;
    extra.insert("BB_VBLANK_HZ".into(), rate);
    if upscaler == "fsr1" {
        extra.insert("BB_FSR1".into(), "1".into());
    }
    extra.insert(
        "BB_UPSCALER".into(),
        if upscaler == "fsr1" {
            "off".into()
        } else {
            upscaler
        },
    );
    let frame_gen = or_off("frame_generation", &stored.frame_generation);
    extra.insert("BB_FRAME_GEN".into(), frame_gen.clone());
    if let Some(mult) = stored.frame_gen_multiplier.filter(|m| (2..=4).contains(m)) {
        let dlss_fg_allowed = profile_allows(profile, "frame_generation", "dlss");
        if dlss_fg_allowed && (frame_gen == "dlss" || stored.frame_generation.is_empty()) {
            extra.insert("BB_FRAME_GEN_MULTIPLIER".into(), mult.to_string());
        }
    }
    if is_active_stereo_mode(&stored.stereo_mode) {
        extra.insert(
            "BB_STEREO_MODE".into(),
            stored.stereo_mode.trim().to_owned(),
        );
    }
    settings
}

/// Profile and settings resolved from the current file, before process overrides.
#[derive(Debug)]
pub struct Resolved {
    pub profile: &'static DeviceProfile,
    pub settings: run_env::Settings,
    pub button_prompts: Option<String>,
}

/// Read the file afresh; invalid/missing data retains detected profile and launch defaults.
pub fn load_for_launch(settings_file: &Path, detected: &'static DeviceProfile) -> Resolved {
    let json = crate::language::read_existing_json_object(settings_file)
        .map(Value::Object)
        .unwrap_or(Value::Null);
    let display = Display::from_json(&json);
    let button_prompts = parse_button_prompts(json.get("button_prompts"));
    let profile = profile::by_id(&display.device_profile).unwrap_or(detected);
    let mut settings = if display.has_display_values() {
        run_settings(&display, profile)
    } else {
        run_env::Settings::default()
    };
    let mut has_cheat_key = false;
    let mut enabled_cheats = Vec::new();
    for game in crate::games::Game::ALL {
        for cheat in crate::cheats::Cheat::ALL {
            let key = format!("{}_infinite_{}", game.key(), cheat.key());
            if let Some(flag) = json.get(&key).and_then(Value::as_bool) {
                has_cheat_key = true;
                if flag {
                    enabled_cheats.push((game, cheat));
                }
            }
        }
    }
    if has_cheat_key {
        settings
            .extra
            .insert("BB_CHEATS".into(), crate::cheats::setting(&enabled_cheats));
    }
    if let Some(extra) = json.get("extra").and_then(Value::as_object) {
        settings.extra.extend(extra.iter().filter_map(|(k, v)| {
            if k.starts_with("BB_") {
                v.as_str().map(|v| (k.clone(), v.to_owned()))
            } else {
                None
            }
        }));
    }
    Resolved {
        profile,
        settings,
        button_prompts,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::games::Game;
    use std::collections::BTreeMap;
    use std::sync::atomic::{AtomicU64, Ordering};

    struct File(std::path::PathBuf);
    impl File {
        fn new() -> Self {
            static NEXT: AtomicU64 = AtomicU64::new(0);
            Self(std::env::temp_dir().join(format!(
                "uu-launch-settings-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            )))
        }
        fn write(&self, value: &str) {
            std::fs::write(&self.0, value).unwrap();
        }
    }
    impl Drop for File {
        fn drop(&mut self) {
            let _ = std::fs::remove_file(&self.0);
        }
    }

    struct Dir(std::path::PathBuf);
    impl Dir {
        fn new() -> Self {
            static NEXT: AtomicU64 = AtomicU64::new(0);
            let path = std::env::temp_dir().join(format!(
                "uu-packaged-upscalers-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            std::fs::create_dir_all(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Dir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn absent_invalid_and_non_display_data_preserve_launch_defaults() {
        let file = File::new();
        let detected = profile::by_id("amd-handheld").unwrap();
        for value in [
            None,
            Some("null"),
            Some("[]"),
            Some("{broken"),
            Some("{}"),
            Some(r#"{"device_profile":"unknown","frame_rate":3,"button_prompts":"xbox"}"#),
        ] {
            if let Some(value) = value {
                file.write(value);
            }
            let got = load_for_launch(&file.0, detected);
            assert_eq!(got.profile.id, detected.id);
            assert_eq!(got.settings, run_env::Settings::default());
        }
    }

    #[test]
    fn persisted_display_extra_and_process_precedence() {
        let file = File::new();
        file.write(r#"{"device_profile":"desktop","frame_rate":"30","render_resolution":"1280x720","anti_aliasing":"fsr1","upscale_preset":"quality","frame_generation":"off","extra":{"BB_VBLANK_HZ":"60","BB_RESOLUTION_U2":"960x540","BB_IGNORED":3,"OTHER":"x"}}"#);
        let got = load_for_launch(&file.0, profile::by_id("amd-handheld").unwrap());
        assert_eq!(got.profile.id, "desktop");
        assert_eq!(got.settings.resolution.as_deref(), Some("1280x720"));
        assert_eq!(got.settings.upscale_quality.as_deref(), Some("quality"));
        assert_eq!(got.settings.extra["BB_FSR1"], "1");
        assert_eq!(got.settings.extra["BB_UPSCALER"], "off");
        assert_eq!(got.settings.extra["BB_FRAME_GEN"], "off");
        assert_eq!(got.settings.extra["BB_VBLANK_HZ"], "60");
        assert_eq!(got.settings.extra["BB_RESOLUTION_U2"], "960x540");
        assert!(!got.settings.extra.contains_key("BB_IGNORED"));
        assert!(!got.settings.extra.contains_key("OTHER"));
        let process = BTreeMap::from([("BB_VBLANK_HZ".into(), "120".into())]);
        let env: BTreeMap<_, _> =
            run_env::build_env(Game::U2, &got.settings, got.profile, &process)
                .unwrap()
                .into_iter()
                .collect();
        assert_eq!(env["BB_VBLANK_HZ"], "120");
        assert_eq!(env["BB_RESOLUTION_U2"], "960x540");
        file.write(r#"{"frame_rate":"30"}"#);
        let reread = load_for_launch(&file.0, got.profile);
        assert_eq!(reread.settings.extra["BB_VBLANK_HZ"], "30");
        assert_eq!(got.settings.extra["BB_VBLANK_HZ"], "60");
    }

    #[test]
    fn profile_restrictions_and_invalid_profile_follow_existing_policy() {
        let detected = profile::by_id("amd-handheld").unwrap();
        let file = File::new();
        file.write(r#"{"device_profile":"invalid","frame_rate":"120","anti_aliasing":"dlss","upscale_preset":"quality","frame_generation":"dlss","frame_gen_multiplier":4}"#);
        let got = load_for_launch(&file.0, detected);
        assert_eq!(got.profile.id, detected.id);
        assert_eq!(got.settings.extra["BB_VBLANK_HZ"], profile_rate(detected));
        assert_eq!(got.settings.extra["BB_UPSCALER"], "off");
        assert_eq!(got.settings.extra["BB_FRAME_GEN"], "off");
        assert!(!got.settings.extra.contains_key("BB_FRAME_GEN_MULTIPLIER"));
        assert_eq!(got.settings.upscale_quality.as_deref(), Some("off"));
    }

    #[test]
    fn partial_settings_with_only_stereo_mode_apply_bb_stereo_mode() {
        let detected = profile::by_id("amd-handheld").unwrap();
        let file = File::new();
        for mode in [
            "passthrough",
            "side-by-side",
            "top-bottom",
            "sbs",
            "tb",
            "anaglyph",
            "full-sbs",
            "xreal-auto",
        ] {
            file.write(&format!(
                r#"{{"device_profile":"desktop","stereo_mode":"{mode}"}}"#
            ));
            let got = load_for_launch(&file.0, detected);
            assert_eq!(got.profile.id, "desktop");
            assert_eq!(
                got.settings.extra.get("BB_STEREO_MODE").map(String::as_str),
                Some(mode),
                "mode={mode}"
            );
        }

        for ignored in ["off", "", "unknown-mode"] {
            file.write(&format!(
                r#"{{"device_profile":"desktop","stereo_mode":"{ignored}"}}"#
            ));
            let off = load_for_launch(&file.0, detected);
            assert_eq!(off.settings, run_env::Settings::default(), "{ignored:?}");
        }
    }

    #[test]
    fn frame_gen_multiplier_parses_emits_for_dlss_and_respects_profile_gates() {
        let desktop = profile::by_id("desktop").unwrap();
        let handheld = profile::by_id("amd-handheld").unwrap();
        let file = File::new();

        // Integer multiplier with DLSS FG active.
        file.write(
            r#"{"device_profile":"desktop","frame_generation":"dlss","frame_gen_multiplier":4}"#,
        );
        let got = load_for_launch(&file.0, handheld);
        assert_eq!(
            got.settings
                .extra
                .get("BB_FRAME_GEN_MULTIPLIER")
                .map(String::as_str),
            Some("4")
        );

        // String multiplier in partial settings (frame_generation omitted) on desktop.
        file.write(r#"{"device_profile":"desktop","frame_gen_multiplier":"3"}"#);
        let partial = load_for_launch(&file.0, handheld);
        assert_eq!(
            partial
                .settings
                .extra
                .get("BB_FRAME_GEN_MULTIPLIER")
                .map(String::as_str),
            Some("3")
        );

        // Suppressed when frame_generation is fsr3 or off.
        for fg in ["fsr3", "off"] {
            file.write(&format!(
                r#"{{"device_profile":"desktop","frame_generation":"{fg}","frame_gen_multiplier":3}}"#
            ));
            let got = load_for_launch(&file.0, desktop);
            assert!(
                !got.settings.extra.contains_key("BB_FRAME_GEN_MULTIPLIER"),
                "multiplier should be suppressed for frame_generation={fg}"
            );
        }

        // Suppressed on handheld even when frame_generation is omitted or dlss.
        file.write(r#"{"device_profile":"amd-handheld","frame_gen_multiplier":3}"#);
        let blocked = load_for_launch(&file.0, desktop);
        assert!(!blocked
            .settings
            .extra
            .contains_key("BB_FRAME_GEN_MULTIPLIER"));

        // Out-of-range or invalid multipliers are ignored.
        for bad in ["1", "5", "\"1\"", "\"5\"", "\"3x\"", "true"] {
            file.write(&format!(
                r#"{{"device_profile":"desktop","frame_gen_multiplier":{bad}}}"#
            ));
            let got = load_for_launch(&file.0, desktop);
            assert_eq!(got.settings, run_env::Settings::default(), "bad={bad}");
        }
    }

    #[test]
    fn probe_packaged_upscalers_checks_exe_bin_parent_and_env_overrides() {
        let root = Dir::new();
        let app_dir = root.0.join("app");
        let bin_dir = root.0.join("bin");
        let app_bin = app_dir.join("bin");
        std::fs::create_dir_all(&app_bin).unwrap();
        std::fs::create_dir_all(&bin_dir).unwrap();

        assert_eq!(
            probe_packaged_upscalers(Some(&app_dir)),
            PackagedUpscalers::default()
        );

        // Parent `bin/` lookup for libxess.dll and `exe_dir/bin/` for fsr4_411/.
        std::fs::write(bin_dir.join("libxess.dll"), b"dll").unwrap();
        std::fs::create_dir_all(app_bin.join("fsr4_411")).unwrap();
        assert_eq!(
            probe_packaged_upscalers(Some(&app_dir)),
            PackagedUpscalers {
                fsr411: true,
                xess: true,
            }
        );

        // Env overrides take precedence over discovered paths.
        let custom = Dir::new();
        let custom_fsr = custom.0.join("custom_fsr411");
        let custom_xess = custom.0.join("custom_xess.dll");
        let missing_fsr = custom.0.join("missing_fsr411");
        let missing_xess = custom.0.join("missing_xess.dll");
        std::fs::create_dir_all(&custom_fsr).unwrap();
        std::fs::write(&custom_xess, b"dll").unwrap();

        assert_eq!(
            probe_packaged_upscalers_with_env(
                Some(&app_dir),
                Some(missing_fsr.to_str().unwrap()),
                Some(missing_xess.to_str().unwrap()),
            ),
            PackagedUpscalers {
                fsr411: false,
                xess: false,
            }
        );
        assert_eq!(
            probe_packaged_upscalers_with_env(
                None,
                Some(custom_fsr.to_str().unwrap()),
                Some(custom_xess.to_str().unwrap()),
            ),
            PackagedUpscalers {
                fsr411: true,
                xess: true,
            }
        );
    }

    #[test]
    fn load_for_launch_wires_persisted_cheat_booleans_into_bb_cheats() {
        let desktop = profile::by_id("amd-handheld").unwrap();
        let file = File::new();
        std::fs::write(
            &file.0,
            r#"{"u1_infinite_health": true, "u2_infinite_ammo": true, "u3_infinite_health": false}"#,
        )
        .unwrap();
        let resolved = load_for_launch(&file.0, desktop);
        assert_eq!(
            resolved.settings.extra.get("BB_CHEATS").map(String::as_str),
            Some("u1:health,u2:ammo")
        );

        // All cheat booleans disabled still emits empty BB_CHEATS so stale cheats.bin is cleared.
        std::fs::write(&file.0, r#"{"u1_infinite_health": false}"#).unwrap();
        let cleared = load_for_launch(&file.0, desktop);
        assert_eq!(
            cleared.settings.extra.get("BB_CHEATS").map(String::as_str),
            Some("")
        );

        // Explicit extra.BB_CHEATS wins over top-level booleans.
        std::fs::write(
            &file.0,
            r#"{"u1_infinite_health": true, "extra": {"BB_CHEATS": "u3:ammo"}}"#,
        )
        .unwrap();
        let overridden = load_for_launch(&file.0, desktop);
        assert_eq!(
            overridden
                .settings
                .extra
                .get("BB_CHEATS")
                .map(String::as_str),
            Some("u3:ammo")
        );
    }

    #[test]
    fn load_for_launch_accepts_utf8_bom_settings_json() {
        let file = File::new();
        let desktop = profile::by_id("amd-handheld").unwrap();
        let raw = "\u{feff}{\"device_profile\":\"amd-handheld\",\"render_resolution\":\"1920x1080\",\"button_prompts\":\"xbox\",\"u1_infinite_health\":true,\"extra\":{\"BB_TEST_KEY\":\"bom_ok\"}}";
        std::fs::write(&file.0, raw).unwrap();
        let resolved = load_for_launch(&file.0, desktop);
        assert_eq!(resolved.profile.id, "amd-handheld");
        assert_eq!(resolved.settings.resolution.as_deref(), Some("1920x1080"));
        assert_eq!(resolved.button_prompts.as_deref(), Some("xbox"));
        assert_eq!(
            resolved.settings.extra.get("BB_CHEATS").map(String::as_str),
            Some("u1:health")
        );
        assert_eq!(
            resolved
                .settings
                .extra
                .get("BB_TEST_KEY")
                .map(String::as_str),
            Some("bom_ok")
        );
    }
}
