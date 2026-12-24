//! Teaching guide — What it does: Save backups before an update (SPEC.md M19).
//! How it fits: Called by app/src/pages_io.rs, crates/core/src/lib.rs; coordinates with error, games::Game.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! Save backups before an update (SPEC.md M19). A backup is a plain folder `<backups>/<stamp>/`
//! holding the synced files of a save root at their relative paths, so a person can restore one by
//! hand; the newest 10 are kept. New module; the shape and code are copied from
//! iannitram/totk-native's `backup.rs` (MIT), with the game passed to `saves::is_synced`.

use crate::error::{Error, Result};
use crate::games::Game;
use crate::saves;
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};

/// How many backups `update` keeps.
pub const KEEP: usize = 10;

/// Copy every synced file ([`saves::synced_files_matching`]) under `save_root` into `<backups>/<stamp>/`
/// and return that folder. An existing `<backups>/<stamp>` is `Error::Saves("backup <stamp> exists")`
/// and nothing is written; a missing `save_root` is `Error::Saves("no save folder at <save_root>")`.
pub fn backup_saves(game: Game, save_root: &Path, backups: &Path, stamp: &str) -> Result<PathBuf> {
    if !save_root.is_dir() {
        return Err(Error::Saves(format!(
            "no save folder at {}",
            save_root.display()
        )));
    }
    let folder = backups.join(stamp);
    if folder.exists() {
        return Err(Error::Saves(format!("backup {stamp} exists")));
    }
    fs::create_dir_all(&folder)?;
    for relative in saves::synced_files_matching(save_root, |rel| saves::is_synced(game, rel))? {
        let destination = folder.join(&relative);
        if let Some(parent) = destination.parent() {
            fs::create_dir_all(parent)?;
        }
        fs::copy(save_root.join(&relative), &destination)?;
    }
    Ok(folder)
}

/// The backups in `backups`, by folder name, oldest first (names are stamps, which sort by
/// time). A missing `backups` folder is an empty list.
pub fn list(backups: &Path) -> Result<Vec<String>> {
    let entries = match fs::read_dir(backups) {
        Ok(entries) => entries,
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(e.into()),
    };
    let mut names = Vec::new();
    for entry in entries {
        let entry = entry?;
        if entry.file_type()?.is_dir() {
            names.push(entry.file_name().to_string_lossy().into_owned());
        }
    }
    names.sort();
    Ok(names)
}

/// Per-game backups directory: `<backups_root>/<game key>`.
pub fn game_backups_dir(backups_root: &Path, game: Game) -> PathBuf {
    backups_root.join(game.key())
}

/// Pick `base` if `<backups_dir>/<base>` does not exist yet (including broken symlinks);
/// otherwise `<base>-2`, `<base>-3`, ... up to `9_999`, falling back to `<base>-<pid>`.
pub fn unique_stamp(backups_dir: &Path, base: &str) -> String {
    if backups_dir.join(base).symlink_metadata().is_err() {
        return base.to_owned();
    }
    for n in 2..10_000u32 {
        let candidate = format!("{base}-{n}");
        if backups_dir.join(&candidate).symlink_metadata().is_err() {
            return candidate;
        }
    }
    format!("{base}-{}", std::process::id())
}

/// Collision-free stamp for an update backup (`update-<unix_secs>`, with `-2`, `-3`, ... suffix).
pub fn unique_update_stamp(backups_dir: &Path, unix_secs: u64) -> String {
    unique_stamp(backups_dir, &format!("update-{unix_secs}"))
}

/// Delete the oldest backups so that `keep` remain; return the deleted names, oldest first.
pub fn prune(backups: &Path, keep: usize) -> Result<Vec<String>> {
    let mut names = list(backups)?;
    names.truncate(names.len().saturating_sub(keep));
    for name in &names {
        fs::remove_dir_all(backups.join(name))?;
    }
    Ok(names)
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(name: &str) -> Self {
            let path =
                std::env::temp_dir().join(format!("uu-backup-unit-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&path);
            fs::create_dir_all(&path).unwrap();
            Self(path)
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn game_backups_dir_appends_game_key() {
        let root = Path::new("/tmp/backups");
        assert_eq!(game_backups_dir(root, Game::U1), root.join("u1"));
        assert_eq!(game_backups_dir(root, Game::U2), root.join("u2"));
        assert_eq!(game_backups_dir(root, Game::U3), root.join("u3"));
    }

    #[test]
    fn unique_stamp_progresses_past_collisions() {
        let dir = TempDir::new("unique-stamp");
        assert_eq!(unique_stamp(&dir.0, "2026-12-23"), "2026-12-23");
        fs::create_dir_all(dir.0.join("2026-12-23")).unwrap();
        assert_eq!(unique_stamp(&dir.0, "2026-12-23"), "2026-12-23-2");
        fs::create_dir_all(dir.0.join("2026-12-23-2")).unwrap();
        assert_eq!(unique_stamp(&dir.0, "2026-12-23"), "2026-12-23-3");
    }

    #[test]
    fn unique_update_stamp_uses_update_prefix() {
        let dir = TempDir::new("unique-update-stamp");
        assert_eq!(unique_update_stamp(&dir.0, 12345), "update-12345");
        fs::create_dir_all(dir.0.join("update-12345")).unwrap();
        assert_eq!(unique_update_stamp(&dir.0, 12345), "update-12345-2");
    }

    #[cfg(unix)]
    #[test]
    fn unique_stamp_skips_broken_symlink() {
        let dir = TempDir::new("broken-symlink");
        let dangling = dir.0.join("2026-12-23T12-00-00Z-s1");
        std::os::unix::fs::symlink(dir.0.join("does-not-exist"), &dangling).unwrap();
        assert!(!dangling.exists());
        assert!(dangling.symlink_metadata().is_ok());
        assert_eq!(
            unique_stamp(&dir.0, "2026-12-23T12-00-00Z-s1"),
            "2026-12-23T12-00-00Z-s1-2"
        );
    }
}
