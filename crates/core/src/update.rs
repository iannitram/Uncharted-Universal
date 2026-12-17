//! Teaching guide — What it does: Updating the launcher or the port (SPEC.md M19): back the saves up first, re-prepare, and check the saves are still...
//! How it fits: Called by crates/core/src/lib.rs, crates/core/tests/update.rs; coordinates with backup, error.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! Updating the launcher or the port (SPEC.md M19): back the saves up first, re-prepare, and
//! check the saves are still there. Replaces the update check in
//! `launcher/uncharted_launcher.py`; the shape is copied from iannitram/totk-native's
//! `update.rs` (MIT).

use crate::backup;
use crate::error::{Error, Result};
use crate::games::Game;
use crate::saves;
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};

/// What an update did.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Updated {
    /// The backup made before the rebuild (`backup::backup_saves`).
    pub backup: PathBuf,
    /// Synced files in the save root before and after; equal on success.
    pub files_before: usize,
    pub files_after: usize,
}

/// How many files under `dir` sync (`saves::is_synced`, by their path relative to `save_root`
/// with `/`). A missing `dir` holds none.
fn count_synced(game: Game, save_root: &Path, dir: &Path) -> Result<usize> {
    let entries = match fs::read_dir(dir) {
        Ok(entries) => entries,
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(0),
        Err(e) => return Err(e.into()),
    };
    let mut count = 0;
    for entry in entries {
        let entry = entry?;
        let path = entry.path();
        let kind = entry.file_type()?;
        if kind.is_dir() {
            count += count_synced(game, save_root, &path)?;
        } else if kind.is_file() {
            let relative = path
                .strip_prefix(save_root)
                .map_err(|e| Error::Io(e.to_string()))?;
            let rel = relative
                .components()
                .map(|part| part.as_os_str().to_string_lossy())
                .collect::<Vec<_>>()
                .join("/");
            if saves::is_synced(game, &rel) {
                count += 1;
            }
        }
    }
    Ok(count)
}

/// Back up `save_root` into `backups` under `stamp`, run `rebuild`, then count the synced files
/// again. A rebuild error is returned after the backup (the backup stays). Fewer synced files
/// after than before is `Error::Saves("saves changed during the update; restore <backup>")` and
/// nothing is deleted. Keeps the newest `backup::KEEP` backups.
pub fn update(
    game: Game,
    save_root: &Path,
    backups: &Path,
    stamp: &str,
    rebuild: &mut dyn FnMut() -> Result<()>,
) -> Result<Updated> {
    let backup = backup::backup_saves(game, save_root, backups, stamp)?;
    let files_before = count_synced(game, save_root, save_root)?;
    rebuild()?;
    let files_after = count_synced(game, save_root, save_root)?;
    if files_after < files_before {
        return Err(Error::Saves(format!(
            "saves changed during the update; restore {}",
            backup.display()
        )));
    }
    backup::prune(backups, backup::KEEP)?;
    Ok(Updated {
        backup,
        files_before,
        files_after,
    })
}

/// Marker file written by `packaging/linux/package.sh` holding the packaged build tag.
pub const LINUX_BUILD_FILE: &str = "LINUX_BUILD";
/// Marker file written by `packaging/linux/package.sh` when `NO_UPDATE_CHECK=1`.
pub const NO_UPDATE_CHECK_FILE: &str = "NO_UPDATE_CHECK";

/// Read the packaged build stamp from `LINUX_BUILD` inside `dir`, trimming surrounding
/// whitespace. Returns `None` when the file is absent, unreadable, or blank.
pub fn read_build_stamp(dir: &Path) -> Option<String> {
    fs::read_to_string(dir.join(LINUX_BUILD_FILE))
        .ok()
        .map(|s| s.trim().to_owned())
        .filter(|s| !s.is_empty())
}

/// True when the `NO_UPDATE_CHECK` marker file exists inside `dir`.
pub fn update_check_disabled(dir: &Path) -> bool {
    dir.join(NO_UPDATE_CHECK_FILE).is_file()
}

/// Packaged build identity and update-check opt-out metadata (`packaging/linux/package.sh`).
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct BuildMetadata {
    /// Packaged Linux build identifier from `LINUX_BUILD` file or environment variable.
    pub linux_build: Option<String>,
    /// True when `NO_UPDATE_CHECK` marker file exists beside the binary or `NO_UPDATE_CHECK=1`.
    pub update_check_disabled: bool,
}

impl BuildMetadata {
    /// Inspect `bundle_dir` (typically `exe.parent()`) and `env` for `LINUX_BUILD` and
    /// `NO_UPDATE_CHECK`.
    pub fn discover(bundle_dir: &Path, env: impl Fn(&str) -> Option<String>) -> Self {
        let linux_build = read_build_stamp(bundle_dir).or_else(|| {
            env(LINUX_BUILD_FILE)
                .map(|s| s.trim().to_owned())
                .filter(|s| !s.is_empty())
        });
        let update_check_disabled = update_check_disabled(bundle_dir)
            || env(NO_UPDATE_CHECK_FILE)
                .is_some_and(|v| matches!(v.trim(), "1" | "true" | "TRUE" | "yes" | "YES"));
        Self {
            linux_build,
            update_check_disabled,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(name: &str) -> Self {
            let path =
                std::env::temp_dir().join(format!("uu-update-unit-{name}-{}", std::process::id()));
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
    fn read_build_stamp_trims_whitespace_and_ignores_blank_or_missing() {
        let dir = TempDir::new("build-stamp");
        assert_eq!(read_build_stamp(&dir.0), None);

        fs::write(dir.0.join(LINUX_BUILD_FILE), " \t\n\t \n").unwrap();
        assert_eq!(read_build_stamp(&dir.0), None);

        fs::write(dir.0.join(LINUX_BUILD_FILE), "\t v0.3.15-linux.7 \t\n").unwrap();
        assert_eq!(read_build_stamp(&dir.0).as_deref(), Some("v0.3.15-linux.7"));
    }

    #[test]
    fn update_check_disabled_requires_marker_file() {
        let dir = TempDir::new("no-update-check");
        assert!(!update_check_disabled(&dir.0));

        fs::create_dir(dir.0.join(NO_UPDATE_CHECK_FILE)).unwrap();
        assert!(!update_check_disabled(&dir.0));
        fs::remove_dir(dir.0.join(NO_UPDATE_CHECK_FILE)).unwrap();

        fs::write(dir.0.join(NO_UPDATE_CHECK_FILE), "1\n").unwrap();
        assert!(update_check_disabled(&dir.0));
    }

    #[test]
    fn build_metadata_discover_delegates_to_files_and_falls_back_to_env() {
        let dir = TempDir::new("discover-fallback");
        let from_env = BuildMetadata::discover(&dir.0, |key| match key {
            LINUX_BUILD_FILE => Some("\tv0.3.15-env\n".into()),
            NO_UPDATE_CHECK_FILE => Some(" YES\t\n".into()),
            _ => None,
        });
        assert_eq!(
            from_env,
            BuildMetadata {
                linux_build: Some("v0.3.15-env".into()),
                update_check_disabled: true,
            }
        );

        let false_env = BuildMetadata::discover(&dir.0, |key| match key {
            LINUX_BUILD_FILE => Some(" \t\n".into()),
            NO_UPDATE_CHECK_FILE => Some("0\n".into()),
            _ => None,
        });
        assert_eq!(false_env, BuildMetadata::default());

        fs::write(dir.0.join(LINUX_BUILD_FILE), "v0.3.15-file\n").unwrap();
        fs::write(dir.0.join(NO_UPDATE_CHECK_FILE), "").unwrap();
        let file_wins = BuildMetadata::discover(&dir.0, |key| match key {
            LINUX_BUILD_FILE => Some("v0.3.15-env\n".into()),
            NO_UPDATE_CHECK_FILE => Some("0\n".into()),
            _ => None,
        });
        assert_eq!(
            file_wins,
            BuildMetadata {
                linux_build: Some("v0.3.15-file".into()),
                update_check_disabled: true,
            }
        );
    }
}
