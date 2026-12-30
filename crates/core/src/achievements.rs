// SPDX-License-Identifier: GPL-2.0-only
// Adapted from iannitram/universal-libs (MIT) v0.5.0 — crates/universal-core/src/achievements.rs.
//! Teaching guide — What it does: Hangar v1 cross-platform achievement unlock event emitter and local unlocked ledger.
//! How it fits: Called by crates/core/src/trophies.rs and crates/runtime/src/trophy.rs to emit canonical Hangar v1 unlock events.
//! What to read next: crates/core/src/trophies.rs and crates/runtime/src/trophy.rs.

use crate::error::{Error, Result};
use crate::fsutil;
use crate::platform::Os;
use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

/// Wire schema version for Hangar achievement events and local ledgers.
pub const SCHEMA_VERSION: u32 = 1;

/// Environment variable injected by Hangar when launching an app on desktop.
pub const INBOX_ENV_VAR: &str = "HANGAR_ACHIEVEMENTS_DIR";

/// Hangar's internal data directory name (preserved per Hangar R8).
pub const HANGAR_DIR_NAME: &str = "craft-launcher";

/// Android ContentProvider authority exposed by Hangar for achievement unlocks.
pub const ANDROID_PROVIDER_AUTHORITY: &str = "net.potn.craft_launcher.achievements";

/// Android ContentProvider base URI for `ContentResolver.call()`.
pub const ANDROID_PROVIDER_URI: &str = "content://net.potn.craft_launcher.achievements";

/// Android signature-level permission required to write achievements to Hangar.
pub const ANDROID_WRITE_PERMISSION: &str = "net.potn.craft_launcher.permission.ACHIEVEMENTS_WRITE";

static EVENT_SEQ: AtomicU64 = AtomicU64::new(1);

/// Achievement / trophy tier.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum AchievementGrade {
    Platinum,
    Gold,
    Silver,
    Bronze,
    Standard,
}

impl AchievementGrade {
    /// Lowercase wire string for this grade.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Platinum => "platinum",
            Self::Gold => "gold",
            Self::Silver => "silver",
            Self::Bronze => "bronze",
            Self::Standard => "standard",
        }
    }

    /// Parse a lowercase grade string.
    #[must_use]
    pub fn from_wire(s: &str) -> Option<Self> {
        match s {
            "platinum" => Some(Self::Platinum),
            "gold" => Some(Self::Gold),
            "silver" => Some(Self::Silver),
            "bronze" => Some(Self::Bronze),
            "standard" => Some(Self::Standard),
            _ => None,
        }
    }
}

/// Canonical v1 achievement unlock or progress event written to Hangar's inbox.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AchievementEvent {
    pub schema_version: u32,
    pub event_id: String,
    pub app_id: Option<String>,
    pub game_id: String,
    pub achievement_id: String,
    pub numeric_id: Option<u32>,
    pub unlocked: bool,
    pub unlocked_at_utc: String,
    pub unlocked_at_ms: u64,
    pub grade: Option<AchievementGrade>,
    pub title: Option<String>,
    pub progress_current: Option<u64>,
    pub progress_max: Option<u64>,
    pub platform: String,
    pub source_app: Option<String>,
    pub source_version: Option<String>,
}

impl AchievementEvent {
    /// Construct a v1 unlock event at `unlocked_at_secs` (UTC Unix seconds).
    #[must_use]
    pub fn new(
        game_id: impl Into<String>,
        achievement_id: impl Into<String>,
        unlocked_at_secs: u64,
    ) -> Self {
        let game_id = game_id.into();
        let achievement_id = achievement_id.into();
        let ms = unlocked_at_secs.saturating_mul(1000);
        let seq = EVENT_SEQ.fetch_add(1, Ordering::Relaxed);
        let event_id = format!(
            "{ms}-{game_id}-{achievement_id}-{}-{seq}",
            std::process::id()
        );
        Self {
            schema_version: SCHEMA_VERSION,
            event_id,
            app_id: None,
            game_id,
            achievement_id,
            numeric_id: None,
            unlocked: true,
            unlocked_at_utc: format_rfc3339_utc(unlocked_at_secs),
            unlocked_at_ms: ms,
            grade: None,
            title: None,
            progress_current: None,
            progress_max: None,
            platform: Os::current().key().to_string(),
            source_app: None,
            source_version: None,
        }
    }

    /// Set the Hangar catalog app ID (e.g. `"Uncharted-Universal"`).
    #[must_use]
    pub fn with_app_id(mut self, app_id: impl Into<String>) -> Self {
        self.app_id = Some(app_id.into());
        self
    }

    /// Set the optional numeric trophy/achievement index.
    #[must_use]
    pub fn with_numeric_id(mut self, id: u32) -> Self {
        self.numeric_id = Some(id);
        self
    }

    /// Set the achievement/trophy grade.
    #[must_use]
    pub fn with_grade(mut self, grade: AchievementGrade) -> Self {
        self.grade = Some(grade);
        self
    }

    /// Set an optional fallback title (Hangar's catalog remains authoritative).
    #[must_use]
    pub fn with_title(mut self, title: impl Into<String>) -> Self {
        self.title = Some(title.into());
        self
    }

    /// Set progress `(current, max)` and `unlocked` flag.
    #[must_use]
    pub fn with_progress(mut self, current: u64, max: u64, unlocked: bool) -> Self {
        self.progress_current = Some(current);
        self.progress_max = Some(max);
        self.unlocked = unlocked;
        self
    }

    /// Override the platform key (`"linux"`, `"windows"`, `"mac"`, `"android"`, `"ios"`).
    #[must_use]
    pub fn with_platform(mut self, platform: impl Into<String>) -> Self {
        self.platform = platform.into();
        self
    }

    /// Set the emitting port slug (e.g. `"uncharted"`).
    #[must_use]
    pub fn with_source_app(mut self, source_app: impl Into<String>) -> Self {
        self.source_app = Some(source_app.into());
        self
    }

    /// Set the emitting port version string (e.g. `"0.3.15"`).
    #[must_use]
    pub fn with_source_version(mut self, version: impl Into<String>) -> Self {
        self.source_version = Some(version.into());
        self
    }

    /// Encode this event as a JSON object value.
    #[must_use]
    pub fn to_json_value(&self) -> Value {
        let mut map = Map::new();
        map.insert("schema_version".into(), Value::from(self.schema_version));
        map.insert("event_id".into(), Value::from(self.event_id.as_str()));
        if let Some(ref v) = self.app_id {
            map.insert("app_id".into(), Value::from(v.as_str()));
        }
        map.insert("game_id".into(), Value::from(self.game_id.as_str()));
        map.insert(
            "achievement_id".into(),
            Value::from(self.achievement_id.as_str()),
        );
        if let Some(v) = self.numeric_id {
            map.insert("numeric_id".into(), Value::from(v));
        }
        map.insert("unlocked".into(), Value::from(self.unlocked));
        map.insert(
            "unlocked_at_utc".into(),
            Value::from(self.unlocked_at_utc.as_str()),
        );
        map.insert("unlocked_at_ms".into(), Value::from(self.unlocked_at_ms));
        if let Some(g) = self.grade {
            map.insert("grade".into(), Value::from(g.as_str()));
        }
        if let Some(ref v) = self.title {
            map.insert("title".into(), Value::from(v.as_str()));
        }
        if let Some(v) = self.progress_current {
            map.insert("progress_current".into(), Value::from(v));
        }
        if let Some(v) = self.progress_max {
            map.insert("progress_max".into(), Value::from(v));
        }
        map.insert("platform".into(), Value::from(self.platform.as_str()));
        if let Some(ref v) = self.source_app {
            map.insert("source_app".into(), Value::from(v.as_str()));
        }
        if let Some(ref v) = self.source_version {
            map.insert("source_version".into(), Value::from(v.as_str()));
        }
        Value::Object(map)
    }

    /// Encode this event as a compact single-line JSON string.
    #[must_use]
    pub fn to_json_string(&self) -> String {
        serde_json::to_string(&self.to_json_value()).expect("JSON object serialization cannot fail")
    }

    /// Parse a JSON event payload back into an [`AchievementEvent`].
    pub fn from_json_str(raw: &str) -> Result<Self> {
        let raw = crate::language::strip_utf8_bom(raw);
        let val: Value = serde_json::from_str(raw)
            .map_err(|e| Error::Trophies(format!("achievement event: {e}")))?;
        let obj = val
            .as_object()
            .ok_or_else(|| Error::Trophies("achievement event: expected JSON object".into()))?;
        let req_str = |key: &str| -> Result<String> {
            obj.get(key)
                .and_then(Value::as_str)
                .map(ToString::to_string)
                .ok_or_else(|| Error::Trophies(format!("achievement event: missing {key}")))
        };
        let opt_str = |key: &str| -> Option<String> {
            obj.get(key)
                .and_then(Value::as_str)
                .map(ToString::to_string)
        };
        let schema_version = obj
            .get("schema_version")
            .or_else(|| obj.get("schema"))
            .and_then(Value::as_u64)
            .and_then(|v| u32::try_from(v).ok())
            .ok_or_else(|| Error::Trophies("achievement event: missing schema_version".into()))?;
        let unlocked_at_ms = obj
            .get("unlocked_at_ms")
            .and_then(Value::as_u64)
            .unwrap_or(0);
        let unlocked_at_utc =
            opt_str("unlocked_at_utc").unwrap_or_else(|| format_rfc3339_utc(unlocked_at_ms / 1000));
        let numeric_id = obj
            .get("numeric_id")
            .and_then(Value::as_u64)
            .and_then(|v| u32::try_from(v).ok());
        let grade = opt_str("grade").and_then(|g| AchievementGrade::from_wire(&g));
        Ok(Self {
            schema_version,
            event_id: req_str("event_id")?,
            app_id: opt_str("app_id"),
            game_id: req_str("game_id")?,
            achievement_id: req_str("achievement_id")?,
            numeric_id,
            unlocked: obj.get("unlocked").and_then(Value::as_bool).unwrap_or(true),
            unlocked_at_utc,
            unlocked_at_ms,
            grade,
            title: opt_str("title"),
            progress_current: obj.get("progress_current").and_then(Value::as_u64),
            progress_max: obj.get("progress_max").and_then(Value::as_u64),
            platform: opt_str("platform").unwrap_or_else(|| Os::current().key().to_string()),
            source_app: opt_str("source_app"),
            source_version: opt_str("source_version"),
        })
    }
}

/// Configuration for emitting achievement unlock events from a `-Universal` port.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AchievementsConfig {
    pub game_id: String,
    pub app_id: Option<String>,
    pub source_app: String,
    pub inbox_dir: PathBuf,
    pub ledger_path: Option<PathBuf>,
}

impl AchievementsConfig {
    /// Create an emitter config targeting `inbox_dir`.
    #[must_use]
    pub fn new(game_id: impl Into<String>, inbox_dir: impl Into<PathBuf>) -> Self {
        let game_id = game_id.into();
        Self {
            source_app: game_id.clone(),
            game_id,
            app_id: None,
            inbox_dir: inbox_dir.into(),
            ledger_path: None,
        }
    }

    /// Set the Hangar catalog app ID.
    #[must_use]
    pub fn with_app_id(mut self, app_id: impl Into<String>) -> Self {
        self.app_id = Some(app_id.into());
        self
    }

    /// Set the emitting port slug used in event filenames and metadata.
    #[must_use]
    pub fn with_source_app(mut self, source_app: impl Into<String>) -> Self {
        self.source_app = source_app.into();
        self
    }

    /// Set an optional local `unlocked.json` ledger path for restart persistence and deduplication.
    #[must_use]
    pub fn with_ledger(mut self, ledger_path: impl Into<PathBuf>) -> Self {
        self.ledger_path = Some(ledger_path.into());
        self
    }
}

/// Outcome of calling [`emit_unlock`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EmitResult {
    /// Event JSON was atomically written to `event_path`.
    Emitted {
        event_path: PathBuf,
        already_unlocked: bool,
    },
    /// Achievement was already recorded in the local ledger, so no duplicate event was written.
    SkippedAlreadyUnlocked,
}

/// Local per-game unlocked ledger persisted by a port so in-game queries stay accurate across runs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UnlockedLedger {
    pub schema_version: u32,
    pub game_id: String,
    /// Map of `achievement_id` -> earliest unlock UTC Unix seconds.
    pub unlocked: BTreeMap<String, u64>,
}

impl UnlockedLedger {
    /// Create an empty ledger for `game_id`.
    #[must_use]
    pub fn new(game_id: impl Into<String>) -> Self {
        Self {
            schema_version: SCHEMA_VERSION,
            game_id: game_id.into(),
            unlocked: BTreeMap::new(),
        }
    }

    /// Load a ledger from `path`, returning an empty ledger when the file does not exist.
    pub fn load(path: &Path, game_id: &str) -> Result<Self> {
        let bytes = match fs::read(path) {
            Ok(b) => b,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Self::new(game_id)),
            Err(e) => return Err(Error::Io(format!("{}: {e}", path.display()))),
        };
        let body = bytes.strip_prefix(&[0xEF, 0xBB, 0xBF]).unwrap_or(&bytes);
        let val: Value = serde_json::from_slice(body)
            .map_err(|e| Error::Trophies(format!("{}: {e}", path.display())))?;
        let obj = val
            .as_object()
            .ok_or_else(|| Error::Trophies(format!("{}: expected JSON object", path.display())))?;
        let schema_version = obj
            .get("schema_version")
            .or_else(|| obj.get("schema"))
            .and_then(Value::as_u64)
            .and_then(|v| u32::try_from(v).ok())
            .unwrap_or(SCHEMA_VERSION);
        let loaded_game = obj
            .get("game_id")
            .and_then(Value::as_str)
            .unwrap_or(game_id)
            .to_string();
        let mut unlocked = BTreeMap::new();
        if let Some(entries) = obj.get("unlocked").and_then(Value::as_object) {
            for (k, v) in entries {
                if let Some(ts) = v.as_u64() {
                    unlocked.insert(k.clone(), ts);
                }
            }
        }
        Ok(Self {
            schema_version,
            game_id: loaded_game,
            unlocked,
        })
    }

    /// Persist this ledger atomically to `path`.
    pub fn save(&self, path: &Path) -> Result<()> {
        if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let mut unlocked_map = Map::new();
        for (k, v) in &self.unlocked {
            unlocked_map.insert(k.clone(), Value::from(*v));
        }
        let mut root = Map::new();
        root.insert("schema_version".into(), Value::from(self.schema_version));
        root.insert("game_id".into(), Value::from(self.game_id.as_str()));
        root.insert("unlocked".into(), Value::Object(unlocked_map));
        let bytes = serde_json::to_vec_pretty(&Value::Object(root))
            .map_err(|e| Error::Trophies(format!("{}: {e}", path.display())))?;
        fsutil::atomic_write(path, &bytes)?;
        Ok(())
    }

    /// Return whether `achievement_id` is unlocked.
    #[must_use]
    pub fn is_unlocked(&self, achievement_id: &str) -> bool {
        self.unlocked.contains_key(achievement_id)
    }

    /// Record an unlock, preserving the earliest timestamp. Returns `true` if newly unlocked.
    pub fn record(&mut self, achievement_id: impl Into<String>, unlocked_at_secs: u64) -> bool {
        let key = achievement_id.into();
        if let Some(existing) = self.unlocked.get_mut(&key) {
            if unlocked_at_secs < *existing {
                *existing = unlocked_at_secs;
            }
            return false;
        }
        self.unlocked.insert(key, unlocked_at_secs);
        true
    }

    /// Return sorted unlocked achievement IDs.
    #[must_use]
    pub fn unlocked_ids(&self) -> Vec<String> {
        self.unlocked.keys().cloned().collect()
    }

    /// Return total unlocked count.
    #[must_use]
    pub fn count(&self) -> usize {
        self.unlocked.len()
    }
}

/// Convert Unix seconds to UTC `(year, month, day, hour, min, sec)` via Howard Hinnant's
/// `civil_from_days` algorithm (exact for the proleptic Gregorian calendar).
fn civil_utc(unix: u64) -> (i64, u32, u32, u32, u32, u32) {
    let secs = (unix % 60) as u32;
    let mins = ((unix / 60) % 60) as u32;
    let hours = ((unix / 3600) % 24) as u32;
    let days = (unix / 86_400) as i64;

    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = (z - era * 146_097) as u32;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = i64::from(yoe) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    (year, m, d, hours, mins, secs)
}

/// Format UTC Unix seconds as RFC 3339 (`YYYY-MM-DDTHH:MM:SSZ`).
#[must_use]
pub fn format_rfc3339_utc(unix_secs: u64) -> String {
    let (year, month, day, hour, min, sec) = civil_utc(unix_secs);
    format!("{year:04}-{month:02}-{day:02}T{hour:02}:{min:02}:{sec:02}Z")
}

/// Validate that a `game_id`, `achievement_id`, or `source_app` is a safe single-segment identifier.
pub fn validate_id(label: &str, value: &str) -> Result<()> {
    if value.is_empty() || value.len() > 128 {
        return Err(Error::Trophies(format!(
            "{label} must be 1..=128 characters"
        )));
    }
    if value == "." || value == ".." || value.contains("..") {
        return Err(Error::Trophies(format!("{label} cannot contain '..'")));
    }
    if !value
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b':'))
    {
        return Err(Error::Trophies(format!(
            "{label} contains unsupported characters"
        )));
    }
    Ok(())
}

/// Resolve Hangar's desktop achievement inbox directory for `os` using `var` for env lookups.
///
/// Honors `HANGAR_ACHIEVEMENTS_DIR` first on every OS. Otherwise resolves Hangar's default
/// `craft-launcher/achievements/inbox` path on Linux, Windows, and macOS, and returns
/// `Error::Unsupported` on Android and iOS.
pub fn resolve_inbox_dir(os: Os, var: impl Fn(&str) -> Option<String>) -> Result<PathBuf> {
    if let Some(dir) = var(INBOX_ENV_VAR).filter(|v| !v.is_empty()) {
        return Ok(PathBuf::from(dir));
    }
    let get = |name: &str| var(name).filter(|v| !v.is_empty()).map(PathBuf::from);
    let base = match os {
        Os::Linux => {
            if let Some(xdg) = get("XDG_DATA_HOME") {
                xdg
            } else if let Some(home) = get("HOME") {
                home.join(".local").join("share")
            } else {
                return Err(Error::Env("HOME is not set".into()));
            }
        }
        Os::Windows => {
            get("LOCALAPPDATA").ok_or_else(|| Error::Env("LOCALAPPDATA is not set".into()))?
        }
        Os::Mac => get("HOME")
            .map(|h| h.join("Library").join("Application Support"))
            .ok_or_else(|| Error::Env("HOME is not set".into()))?,
        Os::Android | Os::Ios => {
            return Err(Error::Unsupported(format!(
                "desktop achievements inbox is not used on {}; use ContentProvider or app spool",
                os.key()
            )));
        }
    };
    Ok(base
        .join(HANGAR_DIR_NAME)
        .join("achievements")
        .join("inbox"))
}

/// Resolve Hangar's desktop achievement inbox directory for the current OS and process environment.
pub fn default_inbox_dir() -> Result<PathBuf> {
    resolve_inbox_dir(Os::current(), |k| std::env::var(k).ok())
}

/// Emit an achievement unlock event atomically into `cfg.inbox_dir`, deduplicating against
/// `cfg.ledger_path` when configured.
pub fn emit_unlock(cfg: &AchievementsConfig, event: &AchievementEvent) -> Result<EmitResult> {
    emit_unlock_inner(cfg, event, true)
}

/// Emit an achievement unlock event even if it is already recorded in `cfg.ledger_path`.
pub fn emit_unlock_force(cfg: &AchievementsConfig, event: &AchievementEvent) -> Result<EmitResult> {
    emit_unlock_inner(cfg, event, false)
}

fn emit_unlock_inner(
    cfg: &AchievementsConfig,
    event: &AchievementEvent,
    dedup: bool,
) -> Result<EmitResult> {
    validate_id("game_id", &event.game_id)?;
    validate_id("achievement_id", &event.achievement_id)?;
    validate_id("source_app", &cfg.source_app)?;

    let mut ledger = match &cfg.ledger_path {
        Some(path) => Some((path.as_path(), UnlockedLedger::load(path, &cfg.game_id)?)),
        None => None,
    };

    let already_unlocked = ledger
        .as_ref()
        .is_some_and(|(_, l)| l.is_unlocked(&event.achievement_id));
    if dedup && event.unlocked && already_unlocked {
        return Ok(EmitResult::SkippedAlreadyUnlocked);
    }

    fs::create_dir_all(&cfg.inbox_dir)?;
    let seq = EVENT_SEQ.fetch_add(1, Ordering::Relaxed);
    let safe_ach = event.achievement_id.replace(':', "_");
    let filename = format!(
        "{}-{}-{}-{}-{seq}.json",
        event.unlocked_at_ms,
        cfg.source_app,
        safe_ach,
        std::process::id()
    );
    let event_path = cfg.inbox_dir.join(filename);
    let payload = serde_json::to_vec_pretty(&event.to_json_value())
        .map_err(|e| Error::Trophies(format!("achievement event: {e}")))?;
    fsutil::atomic_write(&event_path, &payload)?;

    if event.unlocked {
        if let Some((path, ref mut l)) = ledger {
            l.record(event.achievement_id.clone(), event.unlocked_at_ms / 1000);
            l.save(path)?;
        }
    }

    Ok(EmitResult::Emitted {
        event_path,
        already_unlocked,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn vars(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Option<String> {
        let map: HashMap<String, String> = pairs
            .iter()
            .map(|(k, v)| ((*k).to_string(), (*v).to_string()))
            .collect();
        move |k| map.get(k).cloned()
    }

    fn temp_dir(tag: &str) -> PathBuf {
        let seq = EVENT_SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!(
            "uncharted-core-ach-{tag}-{}-{seq}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn resolve_inbox_dir_honors_env_override_and_all_os_defaults() {
        let override_dir = resolve_inbox_dir(
            Os::Linux,
            vars(&[
                ("HANGAR_ACHIEVEMENTS_DIR", "/custom/inbox"),
                ("HOME", "/home/player"),
            ]),
        )
        .unwrap();
        assert_eq!(override_dir, PathBuf::from("/custom/inbox"));

        let linux_home = resolve_inbox_dir(Os::Linux, vars(&[("HOME", "/home/player")])).unwrap();
        assert_eq!(
            linux_home,
            PathBuf::from("/home/player/.local/share/craft-launcher/achievements/inbox")
        );

        let linux_xdg = resolve_inbox_dir(
            Os::Linux,
            vars(&[("HOME", "/home/player"), ("XDG_DATA_HOME", "/data/xdg")]),
        )
        .unwrap();
        assert_eq!(
            linux_xdg,
            PathBuf::from("/data/xdg/craft-launcher/achievements/inbox")
        );

        let win = resolve_inbox_dir(
            Os::Windows,
            vars(&[("LOCALAPPDATA", r"C:\Users\P\AppData\Local")]),
        )
        .unwrap();
        assert_eq!(
            win,
            PathBuf::from(r"C:\Users\P\AppData\Local")
                .join("craft-launcher")
                .join("achievements")
                .join("inbox")
        );

        let mac = resolve_inbox_dir(Os::Mac, vars(&[("HOME", "/Users/player")])).unwrap();
        assert_eq!(
            mac,
            PathBuf::from(
                "/Users/player/Library/Application Support/craft-launcher/achievements/inbox"
            )
        );

        assert!(matches!(
            resolve_inbox_dir(Os::Android, vars(&[])),
            Err(Error::Unsupported(_))
        ));
        assert!(matches!(
            resolve_inbox_dir(Os::Ios, vars(&[])),
            Err(Error::Unsupported(_))
        ));
    }

    #[test]
    fn validate_id_rejects_traversal_and_empty() {
        assert!(validate_id("game_id", "uncharted-u1").is_ok());
        assert!(validate_id("achievement_id", "27").is_ok());
        assert!(validate_id("achievement_id", "trophy:01_a.b").is_ok());
        assert!(validate_id("game_id", "").is_err());
        assert!(validate_id("game_id", "../escape").is_err());
        assert!(validate_id("game_id", "a/b").is_err());
        assert!(validate_id("game_id", "a\\b").is_err());
    }

    #[test]
    fn format_rfc3339_utc_handles_known_instants() {
        assert_eq!(format_rfc3339_utc(0), "1970-01-01T00:00:00Z");
        assert_eq!(format_rfc3339_utc(951_782_400), "2000-02-29T00:00:00Z");
        assert_eq!(format_rfc3339_utc(1_798_345_000), "2026-12-27T04:16:40Z");
    }

    #[test]
    fn emit_unlock_writes_canonical_v1_event_and_dedups_via_ledger() {
        let root = temp_dir("emit");
        let inbox = root.join("inbox");
        let ledger = root.join("user").join("trophies.json");

        let cfg = AchievementsConfig::new("uncharted-u2", &inbox)
            .with_app_id("Uncharted-Universal")
            .with_source_app("uncharted")
            .with_ledger(&ledger);

        let ev = AchievementEvent::new("uncharted-u2", "27", 1_798_345_000)
            .with_app_id("Uncharted-Universal")
            .with_numeric_id(27)
            .with_grade(AchievementGrade::Bronze)
            .with_title("First \"Treasure\"\nFound")
            .with_platform("linux")
            .with_source_app("uncharted")
            .with_source_version("0.3.15");

        let first = emit_unlock(&cfg, &ev).unwrap();
        let event_path = match first {
            EmitResult::Emitted {
                event_path,
                already_unlocked,
            } => {
                assert!(!already_unlocked);
                event_path
            }
            EmitResult::SkippedAlreadyUnlocked => panic!("first emit should not be skipped"),
        };

        let raw = fs::read_to_string(&event_path).unwrap();
        let parsed = AchievementEvent::from_json_str(&raw).unwrap();
        assert_eq!(parsed.schema_version, 1);
        assert_eq!(parsed.app_id.as_deref(), Some("Uncharted-Universal"));
        assert_eq!(parsed.game_id, "uncharted-u2");
        assert_eq!(parsed.achievement_id, "27");
        assert_eq!(parsed.numeric_id, Some(27));
        assert!(parsed.unlocked);
        assert_eq!(parsed.grade, Some(AchievementGrade::Bronze));
        assert_eq!(parsed.title.as_deref(), Some("First \"Treasure\"\nFound"));
        assert_eq!(parsed.unlocked_at_utc, "2026-12-27T04:16:40Z");
        assert_eq!(parsed.unlocked_at_ms, 1_798_345_000_000);
        assert_eq!(parsed.platform, "linux");
        assert_eq!(parsed.source_app.as_deref(), Some("uncharted"));
        assert_eq!(parsed.source_version.as_deref(), Some("0.3.15"));

        // Second emit is deduplicated against the persisted ledger.
        let second = emit_unlock(&cfg, &ev).unwrap();
        assert_eq!(second, EmitResult::SkippedAlreadyUnlocked);

        // Reload ledger and confirm persistence.
        let loaded = UnlockedLedger::load(&ledger, "uncharted-u2").unwrap();
        assert!(loaded.is_unlocked("27"));
        assert_eq!(loaded.count(), 1);
        assert_eq!(loaded.unlocked_ids(), vec!["27"]);

        // Force emit writes a second file while noting already_unlocked = true.
        let forced = emit_unlock_force(&cfg, &ev).unwrap();
        assert!(matches!(
            forced,
            EmitResult::Emitted {
                already_unlocked: true,
                ..
            }
        ));

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn ledger_keeps_earliest_timestamp() {
        let mut ledger = UnlockedLedger::new("uncharted-u1");
        assert!(ledger.record("1", 2000));
        assert!(!ledger.record("1", 3000));
        assert_eq!(ledger.unlocked.get("1"), Some(&2000));
        assert!(!ledger.record("1", 1000));
        assert_eq!(ledger.unlocked.get("1"), Some(&1000));
    }
}
