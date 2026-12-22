//! Teaching guide — What it does: The player's own `BB_*` settings, as far as the after-crash screen needs them: a known issue's toggle is saved here...
//! How it fits: Called by app/src/main.rs, app/src/vm/after_crash/tests.rs; coordinates with standard library / OS primitives.
//! What to read next: app/src/main.rs and app/ui/app.slint.
//!
//! The player's own `BB_*` settings, as far as the after-crash screen needs them: a known
//! issue's toggle is saved here and every game the app starts gets these variables, which win
//! over the defaults (`run_env::build_env`, `Settings::extra`). The file is
//! `<config>/uncharted-universal/settings.json`, an object whose `extra` object maps a variable
//! name to its value; other keys are kept as they are. Piece 2.06 (Saves and Settings) adds
//! the rest of the settings page to the same file.

use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

/// The file's name in the launcher's config folder (`AppDirs::config`).
pub const SETTINGS_FILE: &str = "settings.json";

static NEXT_TMP: AtomicU64 = AtomicU64::new(0);

/// The whole file as JSON; a missing, unreadable or damaged file (or one that is not an
/// object) is `Null`.
pub fn read(path: &Path) -> Value {
    fs::read_to_string(path)
        .ok()
        .and_then(|text| serde_json::from_str::<Value>(&text).ok())
        .filter(Value::is_object)
        .unwrap_or(Value::Null)
}

/// The `extra` variables: each text value of the `extra` object (other values are skipped).
pub fn extra(path: &Path) -> BTreeMap<String, String> {
    read(path)
        .get("extra")
        .and_then(Value::as_object)
        .map(|map| {
            map.iter()
                .filter_map(|(key, value)| Some((key.clone(), value.as_str()?.to_string())))
                .collect()
        })
        .unwrap_or_default()
}

/// Set `extra.<key>` to `value`, keeping everything else in the file, and write the file
/// atomically via a sibling temporary file and rename (creating its folder). A damaged file is
/// replaced by one with only this setting.
pub fn set_extra(path: &Path, key: &str, value: &str) -> io::Result<()> {
    let mut root = match read(path) {
        Value::Object(map) => map,
        _ => Map::new(),
    };
    let extra = root
        .entry("extra")
        .or_insert_with(|| Value::Object(Map::new()));
    if !extra.is_object() {
        *extra = Value::Object(Map::new());
    }
    if let Value::Object(map) = extra {
        map.insert(key.to_string(), Value::String(value.to_string()));
    }
    let file_name = path.file_name().ok_or_else(|| {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "settings path has no file name",
        )
    })?;
    let folder = match path.parent() {
        Some(parent) if !parent.as_os_str().is_empty() => {
            fs::create_dir_all(parent)?;
            parent
        }
        _ => Path::new("."),
    };
    let text = serde_json::to_string_pretty(&Value::Object(root)).map_err(io::Error::other)?;
    let seq = NEXT_TMP.fetch_add(1, Ordering::Relaxed);
    let tmp = folder.join(format!(
        ".{}.{}-{seq}.tmp",
        file_name.to_string_lossy(),
        std::process::id()
    ));
    let result = (|| {
        let mut file = OpenOptions::new().write(true).create_new(true).open(&tmp)?;
        file.write_all(text.as_bytes())?;
        file.write_all(b"\n")?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp, path)
    })();
    if let Err(err) = result {
        let _ = fs::remove_file(&tmp);
        return Err(err);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn temp(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("uu-app-settings-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        dir
    }

    fn has_tmp_file(dir: &Path) -> bool {
        fs::read_dir(dir)
            .ok()
            .into_iter()
            .flatten()
            .filter_map(Result::ok)
            .any(|entry| entry.file_name().to_string_lossy().ends_with(".tmp"))
    }

    #[test]
    fn set_extra_keeps_the_other_settings() {
        let dir = temp("keep");
        let path = dir.join("config").join(SETTINGS_FILE);
        assert_eq!(extra(&path), BTreeMap::new());
        set_extra(&path, "BB_A", "1").unwrap();
        fs::write(
            &path,
            r#"{"language": "de", "extra": {"BB_A": "1", "BB_N": 5}}"#,
        )
        .unwrap();
        set_extra(&path, "BB_B", "2").unwrap();
        let got = read(&path);
        assert_eq!(got["language"], "de");
        assert_eq!(got["extra"]["BB_N"], 5);
        let want: BTreeMap<String, String> = [("BB_A", "1"), ("BB_B", "2")]
            .into_iter()
            .map(|(k, v)| (k.to_string(), v.to_string()))
            .collect();
        assert_eq!(extra(&path), want);
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_damaged_file_is_replaced() {
        let dir = temp("damaged");
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join(SETTINGS_FILE);
        fs::write(&path, "{not json").unwrap();
        assert_eq!(read(&path), Value::Null);
        set_extra(&path, "BB_X", "on").unwrap();
        assert_eq!(extra(&path).get("BB_X").map(String::as_str), Some("on"));
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn set_extra_writes_atomically_without_leaving_tmp() {
        let dir = temp("atomic");
        let path = dir.join("config").join(SETTINGS_FILE);
        set_extra(&path, "BB_FIRST", "1").unwrap();
        set_extra(&path, "BB_SECOND", "2").unwrap();
        let got = read(&path);
        assert_eq!(got["extra"]["BB_FIRST"], "1");
        assert_eq!(got["extra"]["BB_SECOND"], "2");
        assert!(!has_tmp_file(path.parent().unwrap()));
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn set_extra_keeps_existing_contents_on_failure_without_tmp() {
        // Case 1: target path is a directory, so rename fails and sentinel remains intact.
        let dir = temp("fail-dir");
        let target = dir.join(SETTINGS_FILE);
        fs::create_dir_all(&target).unwrap();
        let sentinel = target.join("keep.txt");
        fs::write(&sentinel, "intact").unwrap();
        assert!(set_extra(&target, "BB_FAIL", "1").is_err());
        assert_eq!(fs::read_to_string(&sentinel).unwrap(), "intact");
        assert!(!has_tmp_file(&dir));
        fs::remove_dir_all(&dir).unwrap();

        // Case 2: parent path is an existing regular file, so creating parent fails cleanly.
        let parent_dir = temp("fail-parent");
        fs::create_dir_all(&parent_dir).unwrap();
        let parent_file = parent_dir.join("not-a-dir");
        fs::write(&parent_file, "original").unwrap();
        let nested = parent_file.join(SETTINGS_FILE);
        assert!(set_extra(&nested, "BB_FAIL", "1").is_err());
        assert_eq!(fs::read_to_string(&parent_file).unwrap(), "original");
        assert!(!has_tmp_file(&parent_dir));
        fs::remove_dir_all(&parent_dir).unwrap();
    }
}
