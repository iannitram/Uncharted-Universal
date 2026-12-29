// SPDX-License-Identifier: GPL-2.0-only
// Adapted from iannitram/universal-libs (MIT) v0.5.0 — Hangar v1 achievement event emitter.
//! Teaching guide — What it does: Hangar v1 cross-platform achievement unlock event emitter and atomic ledger.
//! How it fits: Called by crates/core/src/trophies.rs to emit portable achievement unlock payloads.
//! What to read next: crates/core/src/trophies.rs and crates/core/src/lib.rs.

use std::collections::BTreeSet;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};

/// Hangar v1 achievement event schema version.
pub const SCHEMA_VERSION: u32 = 1;
/// Environment variable overriding the Hangar achievements inbox directory.
pub const INBOX_ENV_VAR: &str = "HANGAR_ACHIEVEMENTS_DIR";
/// Standard Hangar launcher configuration directory name.
pub const HANGAR_DIR_NAME: &str = "craft-launcher";

/// Cross-platform achievement rarity/grade matching Hangar v1.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum AchievementGrade {
    /// Platinum / highest tier achievement.
    Platinum,
    /// Gold tier achievement.
    Gold,
    /// Silver tier achievement.
    Silver,
    /// Bronze / base tier achievement.
    Bronze,
}

impl AchievementGrade {
    /// Lowercase wire name for JSON serialization.
    pub const fn as_str(self) -> &'static str {
        match self {
            AchievementGrade::Platinum => "platinum",
            AchievementGrade::Gold => "gold",
            AchievementGrade::Silver => "silver",
            AchievementGrade::Bronze => "bronze",
        }
    }
}

/// Configuration for emitting Hangar v1 achievement events.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AchievementsConfig {
    /// Application / title identifier (e.g. `"uncharted-u2"`).
    pub app_id: String,
    /// Optional explicit inbox directory overriding [`resolve_inbox_dir`].
    pub inbox_dir: Option<PathBuf>,
}

/// A single Hangar v1 achievement unlock event payload.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AchievementEvent {
    /// Schema version (always [`SCHEMA_VERSION`]).
    pub schema_version: u32,
    /// Application / title identifier.
    pub app_id: String,
    /// Stable achievement identifier within the title.
    pub achievement_id: String,
    /// Human-readable achievement title.
    pub name: String,
    /// Achievement grade / tier.
    pub grade: AchievementGrade,
    /// Unix timestamp in seconds when unlocked.
    pub unlocked_at: u64,
}

impl AchievementEvent {
    /// Creates a new Hangar v1 unlock event with `schema_version = SCHEMA_VERSION`.
    pub fn new(
        app_id: impl Into<String>,
        achievement_id: impl Into<String>,
        name: impl Into<String>,
        grade: AchievementGrade,
        unlocked_at: u64,
    ) -> Self {
        Self {
            schema_version: SCHEMA_VERSION,
            app_id: app_id.into(),
            achievement_id: achievement_id.into(),
            name: name.into(),
            grade,
            unlocked_at,
        }
    }

    /// Serializes this event to a single-line Hangar v1 JSON object string.
    pub fn to_json_string(&self) -> String {
        format!(
            "{{\"schema_version\":{},\"app_id\":\"{}\",\"achievement_id\":\"{}\",\"name\":\"{}\",\"grade\":\"{}\",\"unlocked_at\":{}}}",
            self.schema_version,
            escape_json(&self.app_id),
            escape_json(&self.achievement_id),
            escape_json(&self.name),
            self.grade.as_str(),
            self.unlocked_at,
        )
    }
}

fn escape_json(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for ch in input.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c.is_control() => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

/// Resolves the Hangar achievements inbox directory from environment overrides or OS defaults.
pub fn resolve_inbox_dir(env_override: Option<&Path>) -> Option<PathBuf> {
    if let Some(dir) = env_override.filter(|p| !p.as_os_str().is_empty()) {
        return Some(dir.to_path_buf());
    }
    if let Some(val) = std::env::var_os(INBOX_ENV_VAR).filter(|v| !v.is_empty()) {
        return Some(PathBuf::from(val));
    }
    if let Some(xdg) = std::env::var_os("XDG_DATA_HOME").filter(|v| !v.is_empty()) {
        return Some(
            PathBuf::from(xdg)
                .join(HANGAR_DIR_NAME)
                .join("achievements"),
        );
    }
    #[cfg(windows)]
    if let Some(local) = std::env::var_os("LOCALAPPDATA").filter(|v| !v.is_empty()) {
        return Some(
            PathBuf::from(local)
                .join(HANGAR_DIR_NAME)
                .join("achievements"),
        );
    }
    std::env::var_os("HOME")
        .filter(|v| !v.is_empty())
        .map(|home| {
            PathBuf::from(home)
                .join(".local/share")
                .join(HANGAR_DIR_NAME)
                .join("achievements")
        })
}

fn write_atomic(path: &Path, bytes: &[u8]) -> io::Result<()> {
    if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
        fs::create_dir_all(parent)?;
    }
    let pid = std::process::id();
    let mut attempt = 0u32;
    let tmp = loop {
        let candidate = path.with_extension(format!("tmp.{pid}.{attempt}"));
        match fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&candidate)
        {
            Ok(mut file) => {
                let res = file.write_all(bytes).and_then(|()| file.sync_all());
                drop(file);
                if let Err(err) = res {
                    let _ = fs::remove_file(&candidate);
                    return Err(err);
                }
                break candidate;
            }
            Err(err) if err.kind() == io::ErrorKind::AlreadyExists && attempt < 64 => {
                attempt += 1;
            }
            Err(err) => return Err(err),
        }
    };
    if let Err(err) = fs::rename(&tmp, path) {
        let _ = fs::remove_file(&tmp);
        return Err(err);
    }
    Ok(())
}

/// Atomically emits an [`AchievementEvent`] JSON file into `inbox_dir`.
///
/// Returns the path of the emitted event file.
pub fn emit_unlock(inbox_dir: &Path, event: &AchievementEvent) -> io::Result<PathBuf> {
    fs::create_dir_all(inbox_dir)?;
    let safe_app = sanitize_filename(&event.app_id);
    let safe_id = sanitize_filename(&event.achievement_id);
    let path = inbox_dir.join(format!("{safe_app}-{safe_id}-{}.json", event.unlocked_at));
    let payload = format!("{}\n", event.to_json_string());
    write_atomic(&path, payload.as_bytes())?;
    Ok(path)
}

fn sanitize_filename(raw: &str) -> String {
    let mut out = String::with_capacity(raw.len());
    for ch in raw.chars() {
        if ch.is_ascii_alphanumeric() || ch == '-' || ch == '_' {
            out.push(ch);
        } else {
            out.push('_');
        }
    }
    if out.is_empty() {
        "item".into()
    } else {
        out
    }
}

/// Deduplicating, atomically persisted ledger of already-emitted achievement IDs.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct UnlockedLedger {
    unlocked: BTreeSet<String>,
}

impl UnlockedLedger {
    /// Creates an empty ledger.
    pub const fn new() -> Self {
        Self {
            unlocked: BTreeSet::new(),
        }
    }

    /// Loads an existing newline-delimited ledger file (missing file yields an empty ledger).
    pub fn load(path: &Path) -> io::Result<Self> {
        let content = match fs::read_to_string(path) {
            Ok(s) => s,
            Err(err) if err.kind() == io::ErrorKind::NotFound => return Ok(Self::new()),
            Err(err) => return Err(err),
        };
        let unlocked = content
            .lines()
            .map(str::trim)
            .filter(|line| !line.is_empty())
            .map(ToOwned::to_owned)
            .collect();
        Ok(Self { unlocked })
    }

    /// Atomically saves the ledger to `path`.
    pub fn save(&self, path: &Path) -> io::Result<()> {
        let mut buf = String::new();
        for id in &self.unlocked {
            buf.push_str(id);
            buf.push('\n');
        }
        write_atomic(path, buf.as_bytes())
    }

    /// Returns `true` if `achievement_id` has already been recorded.
    pub fn contains(&self, achievement_id: &str) -> bool {
        self.unlocked.contains(achievement_id)
    }

    /// Records `achievement_id` and returns `true` if it was newly inserted.
    pub fn record(&mut self, achievement_id: impl Into<String>) -> bool {
        self.unlocked.insert(achievement_id.into())
    }

    /// Number of recorded achievements.
    pub fn len(&self) -> usize {
        self.unlocked.len()
    }

    /// Returns `true` if no achievements are recorded.
    pub fn is_empty(&self) -> bool {
        self.unlocked.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "uncharted-core-achievements-{name}-{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn event_json_serializes_schema_v1_fields() {
        let event = AchievementEvent::new(
            "uncharted-u2",
            "t_01",
            "First \"Treasure\"\nFound",
            AchievementGrade::Gold,
            1_700_000_000,
        );
        let json = event.to_json_string();
        assert!(json.contains("\"schema_version\":1"));
        assert!(json.contains("\"app_id\":\"uncharted-u2\""));
        assert!(json.contains("\"achievement_id\":\"t_01\""));
        assert!(json.contains("\"name\":\"First \\\"Treasure\\\"\\nFound\""));
        assert!(json.contains("\"grade\":\"gold\""));
        assert!(json.contains("\"unlocked_at\":1700000000"));
    }

    #[test]
    fn emit_unlock_and_ledger_round_trip() {
        let dir = temp_dir("roundtrip");
        let event = AchievementEvent::new(
            "uncharted-u1",
            "001",
            "Explorer",
            AchievementGrade::Bronze,
            42,
        );
        let out = emit_unlock(&dir, &event).unwrap();
        assert!(out.is_file());
        let text = fs::read_to_string(&out).unwrap();
        assert!(text.contains("\"schema_version\":1"));

        let ledger_path = dir.join("ledger.txt");
        let mut ledger = UnlockedLedger::load(&ledger_path).unwrap();
        assert!(ledger.is_empty());
        assert!(ledger.record("001"));
        assert!(!ledger.record("001"));
        ledger.save(&ledger_path).unwrap();

        let reloaded = UnlockedLedger::load(&ledger_path).unwrap();
        assert_eq!(reloaded.len(), 1);
        assert!(reloaded.contains("001"));

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn resolve_inbox_dir_respects_explicit_override() {
        let custom = Path::new("/tmp/custom-hangar-inbox");
        assert_eq!(resolve_inbox_dir(Some(custom)), Some(custom.to_path_buf()));
    }
}
