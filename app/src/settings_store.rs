//! Teaching guide — What it does: The Settings page's values in `<config>/settings.json` (roadmap 2.06): one JSON object, the display keys at the top...
//! How it fits: Called by app/src/main.rs; coordinates with load::tests::Temp, prompts.
//! What to read next: app/src/main.rs and app/ui/app.slint.
//!
//! The Settings page's values in `<config>/settings.json` (roadmap 2.06): one JSON object, the
//! display keys at the top (`device_profile`, `frame_rate`, `render_resolution`,
//! `anti_aliasing`, `upscale_preset`, `frame_generation`, `frame_gen_multiplier`, the Python
//! launcher's names). Every other key in the file, the `extra` object of `BB_*` variables among
//! them, is kept as it was: this page owns only its own keys.

use crate::prompts;
use crate::vm::settings::Stored;
use serde_json::Value;
use std::io;
use std::path::Path;
use uncharted_core::language::{read_json_object, update_json_object, write_json_object};

/// The file in the config folder.
pub const FILE: &str = "settings.json";

/// The stored values; a key that is missing or not a string is empty (the device default).
pub fn load(config: &Path) -> Stored {
    let map = read_json_object(&config.join(FILE)).unwrap_or_default();
    let display = uncharted_core::launch_settings::Display::from_json(&Value::Object(map.clone()));
    Stored {
        display,
        button_prompts: prompts::Choice::from_id(
            map.get("button_prompts")
                .and_then(Value::as_str)
                .unwrap_or(""),
        ),
        ..Stored::default()
    }
}

/// Write the values, keeping every other key of the file. Written to a temporary file first,
/// then renamed over the old one, so a crash never leaves half a file. Refuses corrupt or
/// non-object JSON without overwriting the damaged file.
pub fn save(config: &Path, stored: &Stored) -> io::Result<()> {
    let path = config.join(FILE);
    let mut map = read_json_object(&path).map_err(|e| io::Error::other(e.to_string()))?;
    stored.display.write_to_map(&mut map);
    write_json_object(&path, &map).map_err(|e| io::Error::other(e.to_string()))
}

/// Save the prompt choice without rewriting the other settings on the page.
pub fn set_button_prompts(config: &Path, choice: prompts::Choice) -> io::Result<()> {
    update_json_object(&config.join(FILE), |map| {
        map.insert("button_prompts".to_owned(), Value::from(choice.id()));
    })
    .map_err(|e| io::Error::other(e.to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::load::tests::Temp;
    use std::fs;
    use std::path::PathBuf;

    #[test]
    fn a_missing_file_is_all_defaults() {
        let temp = Temp::new();
        assert_eq!(load(&temp.0), Stored::default());
    }

    #[test]
    fn save_then_load_keeps_other_keys() {
        let temp = Temp::new();
        fs::write(
            temp.0.join(FILE),
            r#"{"close_on_play": true, "extra": {"BB_TOGGLE2": "12"}, "frame_rate": 30}"#,
        )
        .unwrap();
        // A number where a string belongs is not set.
        assert_eq!(load(&temp.0).frame_rate, "");
        let stored = Stored {
            display: uncharted_core::launch_settings::Display {
                device_profile: "auto".into(),
                frame_rate: "60".into(),
                render_resolution: "2560x1440".into(),
                anti_aliasing: "fsr3".into(),
                upscale_preset: "balanced".into(),
                frame_generation: "off".into(),
                ..Default::default()
            },
            ..Stored::default()
        };
        save(&temp.0, &stored).unwrap();
        assert_eq!(load(&temp.0), stored);
        let text = fs::read_to_string(temp.0.join(FILE)).unwrap();
        let value: Value = serde_json::from_str(&text).unwrap();
        assert_eq!(value["close_on_play"], true);
        assert_eq!(value["extra"]["BB_TOGGLE2"], "12");
        assert!(!temp.0.join("settings.json.tmp").exists());
    }

    #[test]
    fn frame_gen_multiplier_persists_loads_and_clears() {
        let temp = Temp::new();
        let path = temp.0.join(FILE);
        fs::write(&path, r#"{"frame_gen_multiplier":"3"}"#).unwrap();
        assert_eq!(load(&temp.0).frame_gen_multiplier, Some(3));

        let stored = Stored {
            display: uncharted_core::launch_settings::Display {
                device_profile: "desktop".into(),
                frame_generation: "dlss".into(),
                frame_gen_multiplier: Some(4),
                ..Default::default()
            },
            ..Stored::default()
        };
        save(&temp.0, &stored).unwrap();
        assert_eq!(load(&temp.0).frame_gen_multiplier, Some(4));
        let value: Value = serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
        assert_eq!(value["frame_gen_multiplier"], 4);

        let cleared = Stored {
            display: uncharted_core::launch_settings::Display {
                frame_gen_multiplier: None,
                ..stored.display.clone()
            },
            ..stored
        };
        save(&temp.0, &cleared).unwrap();
        assert_eq!(load(&temp.0).frame_gen_multiplier, None);
        let value: Value = serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
        assert!(value.get("frame_gen_multiplier").is_none());
    }

    #[test]
    fn button_prompts_round_trip_and_preserve_other_settings() {
        let temp = Temp::new();
        let path = temp.0.join(FILE);
        fs::write(
            &path,
            r#"{"language":"de","extra":{"BB_TOGGLE2":"12"},"button_prompts":"unknown"}"#,
        )
        .unwrap();
        assert_eq!(load(&temp.0).button_prompts, prompts::Choice::Automatic);
        for choice in prompts::Choice::ALL {
            set_button_prompts(&temp.0, choice).unwrap();
            assert_eq!(load(&temp.0).button_prompts, choice);
            let value: Value = serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
            assert_eq!(value["language"], "de");
            assert_eq!(value["extra"]["BB_TOGGLE2"], "12");
            assert_eq!(value["button_prompts"], choice.id());
        }
        save(&temp.0, &Stored::default()).unwrap();
        assert_eq!(
            load(&temp.0).button_prompts,
            prompts::Choice::Fixed(prompts::Style::Keyboard)
        );
    }

    #[test]
    fn bom_corrupt_and_non_object_files_are_handled_safely() {
        let temp = Temp::new();
        let path = temp.0.join(FILE);

        // UTF-8 BOM is accepted on load and preserved across save.
        fs::write(
            &path,
            "\u{feff}{\"frame_rate\":\"60\",\"extra\":{\"BB_TOGGLE2\":\"12\"}}",
        )
        .unwrap();
        assert_eq!(load(&temp.0).frame_rate, "60");
        let stored = Stored {
            display: uncharted_core::launch_settings::Display {
                frame_rate: "30".into(),
                ..Default::default()
            },
            ..Stored::default()
        };
        save(&temp.0, &stored).unwrap();
        assert_eq!(load(&temp.0).frame_rate, "30");
        let saved: Value = serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
        assert_eq!(saved["extra"]["BB_TOGGLE2"], "12");

        // Corrupt JSON is refused without overwriting the damaged file.
        fs::write(&path, "not json").unwrap();
        assert_eq!(load(&temp.0), Stored::default());
        assert!(save(&temp.0, &stored).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "not json");
        assert!(set_button_prompts(&temp.0, prompts::Choice::Automatic).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "not json");

        // Non-object JSON is refused without overwriting the damaged file.
        fs::write(&path, "[1, 2, 3]").unwrap();
        assert_eq!(load(&temp.0), Stored::default());
        assert!(save(&temp.0, &stored).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "[1, 2, 3]");
    }

    #[test]
    fn bare_filename_with_empty_parent_works() {
        struct Cleanup(PathBuf);
        impl Drop for Cleanup {
            fn drop(&mut self) {
                let _ = fs::remove_file(&self.0);
            }
        }
        let bare = PathBuf::from(format!("uu-921-settings-{}.json", std::process::id()));
        let _guard = Cleanup(bare.clone());
        let mut map = serde_json::Map::new();
        map.insert("frame_rate".to_owned(), Value::from("60"));
        write_json_object(&bare, &map).unwrap();
        let read_back = read_json_object(&bare).unwrap();
        assert_eq!(read_back["frame_rate"], "60");
    }
}
