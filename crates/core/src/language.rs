//! Teaching guide — What it does: The launcher's eight interface languages and the setting that picks one.
//! How it fits: Called by app/src/lang.rs, app/src/main.rs; coordinates with error.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! The launcher's eight interface languages and the setting that picks one. Replaces
//! `LANGUAGES` and `language_code` in `launcher/uncharted_i18n.py`; the texts themselves are
//! the app's gettext catalogues (`app/lang/<code>/LC_MESSAGES/uncharted-app.po`), not this
//! crate's. The setting is `ui_language` in the launcher's `settings.json`, the key the Python
//! launcher used: "" is Automatic (the system locale, English when the launcher has no
//! translation for it), else a language code.

use crate::error::{Error, Result};
use std::path::Path;

/// The settings key, as in the Python launcher's `APP_DEFAULTS`.
pub const SETTING_KEY: &str = "ui_language";

/// One interface language.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Language {
    English,
    Spanish,
    Portuguese,
    French,
    German,
    Italian,
    Japanese,
    ChineseSimplified,
}

impl Language {
    /// Every language, in the order the launcher offers them.
    pub const ALL: [Language; 8] = [
        Language::English,
        Language::Spanish,
        Language::Portuguese,
        Language::French,
        Language::German,
        Language::Italian,
        Language::Japanese,
        Language::ChineseSimplified,
    ];

    /// The ISO 639-1 (or IETF) code; also the catalogue folder name under `app/lang/`.
    pub fn code(self) -> &'static str {
        match self {
            Language::English => "en",
            Language::Spanish => "es",
            Language::Portuguese => "pt",
            Language::French => "fr",
            Language::German => "de",
            Language::Italian => "it",
            Language::Japanese => "ja",
            Language::ChineseSimplified => "zh-CN",
        }
    }

    /// The language's name in itself, as the launcher lists it (never translated).
    pub fn native_name(self) -> &'static str {
        match self {
            Language::English => "English",
            Language::Spanish => "Español",
            Language::Portuguese => "Português",
            Language::French => "Français",
            Language::German => "Deutsch",
            Language::Italian => "Italiano",
            Language::Japanese => "日本語",
            Language::ChineseSimplified => "简体中文",
        }
    }

    pub fn from_code(code: &str) -> Option<Language> {
        Language::ALL
            .into_iter()
            .find(|language| language.code() == code)
    }

    /// The language of a system locale ("es_ES.UTF-8", "pt-BR", "zh_CN.UTF-8", "ja"), by its
    /// language part; `None` for a language the launcher has no texts for.
    pub fn from_locale(locale: &str) -> Option<Language> {
        let mut parts = locale.split(['_', '-', '.', '@']);
        let base = parts.next().unwrap_or("").to_ascii_lowercase();
        if base == "zh" {
            let sub = parts.next().unwrap_or("").to_ascii_lowercase();
            return if matches!(sub.as_str(), "tw" | "hk" | "mo" | "hant") {
                None
            } else {
                Some(Language::ChineseSimplified)
            };
        }
        Language::from_code(&base)
    }
}

/// The setting values the launcher offers, in order: "" (Automatic), then each language code.
pub fn setting_choices() -> Vec<&'static str> {
    std::iter::once("")
        .chain(Language::ALL.iter().map(|language| language.code()))
        .collect()
}

/// The choice after `setting` (wrapping), for a button that steps through the languages.
pub fn next_setting(setting: &str) -> &'static str {
    let choices = setting_choices();
    let index = choices
        .iter()
        .position(|choice| *choice == setting)
        .unwrap_or(0);
    choices[(index + 1) % choices.len()]
}

/// The language to show: the setting when it names one, else the system locale's language,
/// else English (`language_code` in `uncharted_i18n.py`).
pub fn resolve(setting: &str, system_locale: Option<&str>) -> Language {
    Language::from_code(setting)
        .or_else(|| system_locale.and_then(Language::from_locale))
        .unwrap_or(Language::English)
}

/// Strip at most one leading UTF-8 BOM (`U+FEFF`), returning the remaining slice (`#921`, `#933`).
/// A malformed double BOM leaves the second BOM intact so downstream parsers reject corrupt headers.
pub fn strip_utf8_bom(text: &str) -> &str {
    text.strip_prefix('\u{feff}').unwrap_or(text)
}

/// Read a JSON object file, stripping an optional UTF-8 BOM. Missing or whitespace-only files
/// return an empty map; corrupt JSON or non-object JSON returns `Error::Io`.
pub fn read_json_object(path: &Path) -> Result<serde_json::Map<String, serde_json::Value>> {
    match std::fs::read_to_string(path) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(serde_json::Map::new()),
        Err(e) => Err(e.into()),
        Ok(text) => match strip_utf8_bom(&text).trim() {
            "" => Ok(serde_json::Map::new()),
            body => match serde_json::from_str::<serde_json::Value>(body) {
                Ok(serde_json::Value::Object(map)) => Ok(map),
                _ => {
                    let name = path
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("settings.json");
                    Err(Error::Io(format!("{name} is not a valid JSON object")))
                }
            },
        },
    }
}

/// Read a JSON object file if it exists and is valid, stripping an optional UTF-8 BOM.
/// Returns `None` when the file is missing, unreadable, whitespace-only, corrupt, or not an object.
pub fn read_existing_json_object(
    path: &Path,
) -> Option<serde_json::Map<String, serde_json::Value>> {
    let text = std::fs::read_to_string(path).ok()?;
    let body = strip_utf8_bom(&text).trim();
    if body.is_empty() {
        return None;
    }
    match serde_json::from_str::<serde_json::Value>(body).ok()? {
        serde_json::Value::Object(map) => Some(map),
        _ => None,
    }
}

/// Atomically write raw `bytes` to `path` via a unique sibling temp file, `sync_all`, and rename.
/// Handles bare filenames with an empty parent path without calling `create_dir_all("")`, retries
/// temp-name allocation on `AlreadyExists`, and cleans up the temp file on any failure (`#921`, `#933`).
fn open_new_tmp(path: &Path) -> std::io::Result<std::fs::File> {
    use std::fs::OpenOptions;
    OpenOptions::new().write(true).create_new(true).open(path)
}

pub fn write_atomic_bytes(path: &Path, bytes: &[u8]) -> Result<()> {
    use std::io::Write;
    use std::sync::atomic::{AtomicU64, Ordering};

    static NEXT_TMP: AtomicU64 = AtomicU64::new(0);

    let file_name = path
        .file_name()
        .ok_or_else(|| Error::Io("target path has no file name".to_owned()))?;
    let folder = match path.parent() {
        Some(parent) if !parent.as_os_str().is_empty() => {
            std::fs::create_dir_all(parent)?;
            parent
        }
        _ => Path::new("."),
    };
    let (tmp, mut file) = loop {
        let seq = NEXT_TMP.fetch_add(1, Ordering::Relaxed);
        let candidate = folder.join(format!(
            ".{}.{}-{seq}.tmp",
            file_name.to_string_lossy(),
            std::process::id()
        ));
        match open_new_tmp(&candidate) {
            Ok(file) => break (candidate, file),
            Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(err) => return Err(err.into()),
        }
    };
    let result = (|| -> std::io::Result<()> {
        file.write_all(bytes)?;
        file.sync_all()?;
        drop(file);
        std::fs::rename(&tmp, path)
    })();
    if let Err(err) = result {
        let _ = std::fs::remove_file(&tmp);
        return Err(err.into());
    }
    Ok(())
}

/// Atomically write a JSON object file via [`write_atomic_bytes`], preserving trailing newline.
/// Handles bare filenames with an empty parent path without calling `create_dir_all("")`.
pub fn write_json_object(
    path: &Path,
    map: &serde_json::Map<String, serde_json::Value>,
) -> Result<()> {
    if path.file_name().is_none() {
        return Err(Error::Io("JSON path has no file name".to_owned()));
    }
    let mut text = serde_json::to_string_pretty(map).expect("serializing a JSON map is infallible");
    text.push('\n');
    write_atomic_bytes(path, text.as_bytes())
}

/// Read a JSON object file, apply `update` to its map, and atomically write it back. Refuses
/// corrupt or non-object files without overwriting them.
pub fn update_json_object(
    path: &Path,
    update: impl FnOnce(&mut serde_json::Map<String, serde_json::Value>),
) -> Result<()> {
    let mut map = read_json_object(path)?;
    update(&mut map);
    write_json_object(path, &map)
}

/// The saved setting, "" (Automatic) when the file is missing, unreadable or holds no known
/// language code.
pub fn read_setting(settings_file: &Path) -> String {
    let Ok(map) = read_json_object(settings_file) else {
        return String::new();
    };
    match map.get(SETTING_KEY).and_then(|value| value.as_str()) {
        Some(code) if Language::from_code(code).is_some() => code.to_owned(),
        _ => String::new(),
    }
}

/// Save the setting, keeping the file's other keys. `setting` is "" or a language code. The
/// file is written next to itself and renamed over, so a crash never leaves half a file.
pub fn write_setting(settings_file: &Path, setting: &str) -> Result<()> {
    if !setting.is_empty() && Language::from_code(setting).is_none() {
        return Err(Error::Unsupported(format!(
            "The launcher has no interface language \"{setting}\"."
        )));
    }
    update_json_object(settings_file, |map| {
        map.insert(
            SETTING_KEY.to_owned(),
            serde_json::Value::String(setting.to_owned()),
        );
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn scratch(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("uncharted-language-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        dir
    }

    #[test]
    fn launcher_offers_the_eight_languages() {
        // `test_launcher_offers_selected_languages` in tests/test_uncharted_i18n.py.
        assert_eq!(
            setting_choices(),
            ["", "en", "es", "pt", "fr", "de", "it", "ja", "zh-CN"]
        );
        let names: Vec<_> = Language::ALL.iter().map(|l| l.native_name()).collect();
        assert_eq!(
            names,
            [
                "English",
                "Español",
                "Português",
                "Français",
                "Deutsch",
                "Italiano",
                "日本語",
                "简体中文",
            ]
        );
    }

    #[test]
    fn automatic_language_uses_the_system_locale() {
        // `test_automatic_language_uses_windows_locale`: "<code>_XX" picks the code, an
        // unsupported locale (Korean) falls back to English.
        for code in ["es", "pt", "fr", "de", "it", "ja"] {
            let locale = format!("{code}_XX");
            assert_eq!(resolve("", Some(&locale)).code(), code);
        }
        assert_eq!(resolve("", Some("ko_KR")), Language::English);
        assert_eq!(resolve("", None), Language::English);
        assert_eq!(resolve("", Some("pt-BR")), Language::Portuguese);
        assert_eq!(resolve("", Some("de_DE.UTF-8")), Language::German);
        assert_eq!(resolve("", Some("FR")), Language::French);
        assert_eq!(
            resolve("", Some("zh_CN.UTF-8")),
            Language::ChineseSimplified
        );
        assert_eq!(resolve("", Some("zh-CN")), Language::ChineseSimplified);
        assert_eq!(resolve("", Some("zh-Hans")), Language::ChineseSimplified);
        assert_eq!(resolve("", Some("zh_TW")), Language::English);
        assert_eq!(resolve("", Some("")), Language::English);
    }

    #[test]
    fn a_chosen_language_wins_over_the_locale() {
        assert_eq!(resolve("ja", Some("de_DE")), Language::Japanese);
        assert_eq!(resolve("en", Some("es_ES")), Language::English);
        // An unknown saved value counts as Automatic.
        assert_eq!(resolve("ru", Some("it_IT")), Language::Italian);
    }

    #[test]
    fn next_setting_steps_through_every_choice_and_wraps() {
        let mut setting = "";
        let mut seen = vec![setting];
        for _ in 0..8 {
            setting = next_setting(setting);
            seen.push(setting);
        }
        assert_eq!(seen, setting_choices());
        assert_eq!(next_setting("zh-CN"), "");
        assert_eq!(next_setting("unknown"), "en");
    }

    #[test]
    fn setting_round_trips_and_keeps_other_keys() {
        let dir = scratch("round-trip");
        let file = dir.join("settings.json");
        assert_eq!(read_setting(&file), "");
        write_setting(&file, "fr").unwrap();
        assert_eq!(read_setting(&file), "fr");

        std::fs::write(&file, r#"{"start": "u2", "ui_language": "de"}"#).unwrap();
        write_setting(&file, "ja").unwrap();
        let saved: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
        assert_eq!(saved["start"], "u2");
        assert_eq!(saved["ui_language"], "ja");
        write_setting(&file, "").unwrap();
        assert_eq!(read_setting(&file), "");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn bad_settings_read_as_automatic_and_bad_codes_are_refused() {
        let dir = scratch("bad");
        let file = dir.join("settings.json");
        std::fs::create_dir_all(&dir).unwrap();
        for text in [
            "not json",
            "[1, 2]",
            r#"{"ui_language": 3}"#,
            r#"{"ui_language": "ru"}"#,
        ] {
            std::fs::write(&file, text).unwrap();
            assert_eq!(read_setting(&file), "", "{text}");
        }
        let error = write_setting(&file, "ru").unwrap_err();
        assert_eq!(error.code(), "unsupported");
        // A damaged file is refused rather than wiped.
        std::fs::write(&file, "not json").unwrap();
        assert!(write_setting(&file, "it").is_err());
        assert_eq!(std::fs::read_to_string(&file).unwrap(), "not json");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn bare_filename_utf8_bom_and_corrupt_settings_preserve_data() {
        struct Cleanup(PathBuf);
        impl Drop for Cleanup {
            fn drop(&mut self) {
                let _ = std::fs::remove_file(&self.0);
            }
        }
        let bare_name = format!("uu-702-settings-{}.json", std::process::id());
        let _guard = Cleanup(PathBuf::from(&bare_name));
        write_setting(Path::new(&bare_name), "fr").unwrap();
        assert_eq!(read_setting(Path::new(&bare_name)), "fr");

        let dir = scratch("bom-and-corrupt");
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("settings.json");
        std::fs::write(
            &file,
            "\u{feff}{\"start\": \"u2\", \"ui_language\": \"de\"}",
        )
        .unwrap();
        assert_eq!(read_setting(&file), "de");
        write_setting(&file, "ja").unwrap();
        let saved: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
        assert_eq!(saved["start"], "u2");
        assert_eq!(saved["ui_language"], "ja");

        std::fs::write(&file, "{broken json").unwrap();
        assert!(write_setting(&file, "it").is_err());
        assert_eq!(std::fs::read_to_string(&file).unwrap(), "{broken json");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn write_json_object_directory_failure_leaves_no_tmp() {
        let dir = scratch("write-dir-fail");
        let target = dir.join("settings.json");
        std::fs::create_dir_all(&target).unwrap();
        let mut map = serde_json::Map::new();
        map.insert(
            "ui_language".to_owned(),
            serde_json::Value::String("en".to_owned()),
        );
        assert!(write_json_object(&target, &map).is_err());
        let has_tmp = std::fs::read_dir(&dir)
            .unwrap()
            .filter_map(std::result::Result::ok)
            .any(|e| e.file_name().to_string_lossy().ends_with(".tmp"));
        assert!(!has_tmp);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn read_existing_json_object_handles_missing_empty_bom_and_corrupt() {
        let dir = scratch("read-existing");
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("settings.json");

        assert_eq!(read_existing_json_object(&file), None);

        std::fs::write(&file, "   \n\t").unwrap();
        assert_eq!(read_existing_json_object(&file), None);

        std::fs::write(&file, "\u{feff}{\"ui_language\":\"es\"}").unwrap();
        let got = read_existing_json_object(&file).expect("valid BOM JSON object");
        assert_eq!(got.get("ui_language").and_then(|v| v.as_str()), Some("es"));

        std::fs::write(&file, "{not json").unwrap();
        assert_eq!(read_existing_json_object(&file), None);

        std::fs::write(&file, "[1, 2, 3]").unwrap();
        assert_eq!(read_existing_json_object(&file), None);

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn strip_utf8_bom_strips_single_leading_bom_only() {
        assert_eq!(strip_utf8_bom("plain"), "plain");
        assert_eq!(strip_utf8_bom("\u{feff}{\"k\":1}"), "{\"k\":1}");
        assert_eq!(strip_utf8_bom("\u{feff}\u{feff}{}"), "\u{feff}{}");
    }

    #[test]
    fn write_atomic_bytes_handles_nested_bare_overwrite_and_leaves_no_tmp() {
        struct Cleanup(PathBuf);
        impl Drop for Cleanup {
            fn drop(&mut self) {
                let _ = std::fs::remove_file(&self.0);
            }
        }

        let dir = scratch("atomic-bytes");
        let nested = dir.join("a/b/payload.bin");
        write_atomic_bytes(&nested, b"first").unwrap();
        assert_eq!(std::fs::read(&nested).unwrap(), b"first");
        write_atomic_bytes(&nested, b"second").unwrap();
        assert_eq!(std::fs::read(&nested).unwrap(), b"second");
        let has_tmp = std::fs::read_dir(nested.parent().unwrap())
            .unwrap()
            .filter_map(std::result::Result::ok)
            .any(|e| e.file_name().to_string_lossy().ends_with(".tmp"));
        assert!(!has_tmp);
        let _ = std::fs::remove_dir_all(&dir);

        let bare_name = format!("uu-w167-atomic-{}.bin", std::process::id());
        let _guard = Cleanup(PathBuf::from(&bare_name));
        write_atomic_bytes(Path::new(&bare_name), b"bare").unwrap();
        assert_eq!(std::fs::read(&bare_name).unwrap(), b"bare");
        assert!(write_atomic_bytes(Path::new(""), b"nope").is_err());
    }
}
