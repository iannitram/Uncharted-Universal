//! Teaching guide — What it does: Where `uu-recomp` may write.
//! How it fits: Called by crates/recomp/src/lib.rs, crates/recomp/src/main.rs; coordinates with standard library / OS primitives.
//! What to read next: crates/recomp/src/pipeline.rs and apple/vendor/bbcpu/VENDOR.txt.
//!
//! Where `uu-recomp` may write. The library carries the owner's game code, so the output is
//! never inside a git checkout (it could be committed) or inside the dump.

use std::fmt;
use std::path::{Component, Path, PathBuf};

/// Why an output folder was refused, or could not be resolved.
#[derive(Debug, PartialEq, Eq)]
pub enum Refused {
    /// The folder, or one above it, is a git checkout (has a `.git`).
    InGitCheckout(PathBuf),
    /// The folder is inside the game dump it is built from.
    InGameDir,
    /// The path could not be resolved (a component is not a folder, or a symlink loops).
    Unresolvable(String),
}

impl fmt::Display for Refused {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Refused::InGitCheckout(root) => write!(
                f,
                "the output folder is inside the git checkout {}: generated code must never be committed",
                root.display()
            ),
            Refused::InGameDir => write!(f, "the output folder is inside the game folder"),
            Refused::Unresolvable(why) => write!(f, "the output folder cannot be resolved: {why}"),
        }
    }
}

impl std::error::Error for Refused {}

/// `~` and `~/...` at the start of a path, with `home` for the home folder.
pub fn expand_home(path: &str, home: Option<&Path>) -> PathBuf {
    match (path.strip_prefix("~/"), path == "~", home) {
        (Some(rest), _, Some(home)) => home.join(rest),
        (_, true, Some(home)) => home.to_path_buf(),
        _ => PathBuf::from(path),
    }
}

/// The absolute, symlink-free form of `path` even where the last components do not exist yet:
/// each component is resolved left-to-right, canonicalizing existing prefixes before evaluating
/// `..` and rejecting existing non-directory prefixes.
pub fn resolve(path: &Path) -> Result<PathBuf, Refused> {
    let absolute = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .map_err(|e| Refused::Unresolvable(e.to_string()))?
            .join(path)
    };
    let mut resolved = PathBuf::new();
    let mut missing_depth: usize = 0;

    for component in absolute.components() {
        match component {
            Component::Prefix(prefix) => resolved.push(prefix.as_os_str()),
            Component::RootDir => resolved.push(Component::RootDir.as_os_str()),
            Component::CurDir => {
                if missing_depth == 0 && !resolved.is_dir() {
                    return Err(Refused::Unresolvable(format!(
                        "{}: not a directory",
                        resolved.display()
                    )));
                }
            }
            Component::ParentDir => {
                if missing_depth > 0 {
                    resolved.pop();
                    missing_depth -= 1;
                } else {
                    if !resolved.is_dir() {
                        return Err(Refused::Unresolvable(format!(
                            "{}: not a directory",
                            resolved.display()
                        )));
                    }
                    resolved.pop();
                }
            }
            Component::Normal(name) => {
                if missing_depth > 0 {
                    resolved.push(name);
                    missing_depth += 1;
                    continue;
                }
                if !resolved.is_dir() {
                    return Err(Refused::Unresolvable(format!(
                        "{}: not a directory",
                        resolved.display()
                    )));
                }
                let candidate = resolved.join(name);
                match std::fs::symlink_metadata(&candidate) {
                    Ok(_) => {
                        resolved = candidate.canonicalize().map_err(|e| {
                            Refused::Unresolvable(format!("{}: {e}", candidate.display()))
                        })?;
                    }
                    Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                        resolved = candidate;
                        missing_depth = 1;
                    }
                    Err(e) => {
                        return Err(Refused::Unresolvable(format!(
                            "{}: {e}",
                            candidate.display()
                        )));
                    }
                }
            }
        }
    }

    if missing_depth == 0 && !resolved.is_dir() {
        return Err(Refused::Unresolvable(format!(
            "{}: not a directory",
            resolved.display()
        )));
    }

    Ok(resolved)
}

/// The nearest folder at or above `path` that holds a `.git` (a folder, or the file a worktree
/// or submodule has).
pub fn git_checkout_of(path: &Path) -> Option<PathBuf> {
    path.ancestors()
        .find(|dir| dir.join(".git").symlink_metadata().is_ok())
        .map(Path::to_path_buf)
}

/// The resolved output folder, or why it is refused.
// Why: AOT-recompiled C and object files are derived from the owner's game executable and must
// never land inside a git working tree (risking accidental commits, M9) or inside the read-only
// game dump folder.
pub fn check_output_dir(out: &Path, game_dir: &Path) -> Result<PathBuf, Refused> {
    let out = resolve(out)?;
    if let Some(root) = git_checkout_of(&out) {
        return Err(Refused::InGitCheckout(root));
    }
    if let Ok(game) = resolve(game_dir) {
        if out.starts_with(&game) {
            return Err(Refused::InGameDir);
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn temp(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("uu-recomp-guard-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir.canonicalize().unwrap()
    }

    #[test]
    fn home_is_expanded_only_at_the_start() {
        let home = Path::new("/Users/someone");
        assert_eq!(
            expand_home("~/Games/x", Some(home)),
            Path::new("/Users/someone/Games/x")
        );
        assert_eq!(expand_home("~", Some(home)), home);
        assert_eq!(expand_home("a/~/b", Some(home)), Path::new("a/~/b"));
        assert_eq!(expand_home("~/x", None), Path::new("~/x"));
    }

    #[test]
    fn a_folder_that_does_not_exist_yet_is_resolved_under_its_ancestor() {
        let dir = temp("resolve");
        let out = resolve(&dir.join("a/b/../c")).unwrap();
        assert_eq!(out, dir.join("a/c"));
    }

    #[test]
    fn a_git_checkout_refuses_every_folder_in_it_even_one_not_yet_made() {
        let dir = temp("git");
        fs::create_dir_all(dir.join(".git")).unwrap();
        let game = temp("git-game");
        for inside in [dir.clone(), dir.join("recomp-out/u1"), dir.join("a/b/c")] {
            assert_eq!(
                check_output_dir(&inside, &game),
                Err(Refused::InGitCheckout(dir.clone())),
                "{}",
                inside.display()
            );
        }
    }

    #[test]
    fn a_worktree_git_file_counts_as_a_checkout() {
        let dir = temp("worktree");
        fs::write(dir.join(".git"), "gitdir: /elsewhere\n").unwrap();
        let game = temp("worktree-game");
        assert!(matches!(
            check_output_dir(&dir.join("out"), &game),
            Err(Refused::InGitCheckout(_))
        ));
    }

    #[cfg(unix)]
    #[test]
    fn a_symlink_into_a_checkout_does_not_get_around_it() {
        let dir = temp("symlink");
        fs::create_dir_all(dir.join("repo/.git")).unwrap();
        fs::create_dir_all(dir.join("elsewhere")).unwrap();
        // std::os portability exception: Apple/Unix symlink guard
        std::os::unix::fs::symlink(dir.join("repo"), dir.join("elsewhere/link")).unwrap();
        let game = temp("symlink-game");
        assert!(matches!(
            check_output_dir(&dir.join("elsewhere/link/out"), &game),
            Err(Refused::InGitCheckout(_))
        ));
    }

    #[cfg(unix)]
    #[test]
    fn a_symlink_with_parent_dir_cannot_bypass_game_dir_or_git_checkout() {
        let dir = temp("symlink-dotdot");
        let holder = dir.join("holder");
        let nested = holder.join("nested");
        let game = holder.join("TEST00001");
        let repo = holder.join("repo");
        fs::create_dir_all(&nested).unwrap();
        fs::create_dir_all(&game).unwrap();
        fs::create_dir_all(repo.join(".git")).unwrap();
        fs::create_dir_all(dir.join("elsewhere")).unwrap();
        // std::os portability exception: Apple/Unix symlink guard
        std::os::unix::fs::symlink(&nested, dir.join("elsewhere/link")).unwrap();

        assert_eq!(
            check_output_dir(&dir.join("elsewhere/link/../TEST00001"), &game),
            Err(Refused::InGameDir)
        );
        assert_eq!(
            check_output_dir(&dir.join("elsewhere/link/../TEST00001/out"), &game),
            Err(Refused::InGameDir)
        );
        assert_eq!(
            check_output_dir(&dir.join("elsewhere/link/../repo/out"), &game),
            Err(Refused::InGitCheckout(repo))
        );
    }

    #[test]
    fn a_regular_file_ancestor_is_unresolvable() {
        let dir = temp("regular-file");
        let file = dir.join("not-a-dir");
        fs::write(&file, b"plain file").unwrap();
        let game = temp("regular-file-game");

        assert!(matches!(resolve(&file), Err(Refused::Unresolvable(_))));
        assert!(matches!(
            resolve(&file.join("child")),
            Err(Refused::Unresolvable(_))
        ));
        assert!(matches!(
            resolve(&file.join("../other")),
            Err(Refused::Unresolvable(_))
        ));
        assert!(matches!(
            check_output_dir(&file.join("out"), &game),
            Err(Refused::Unresolvable(_))
        ));
    }

    #[test]
    fn the_game_folder_is_refused_and_a_plain_folder_is_not() {
        let dir = temp("plain");
        let game = dir.join("game");
        fs::create_dir_all(&game).unwrap();
        assert_eq!(
            check_output_dir(&game.join("out"), &game),
            Err(Refused::InGameDir)
        );
        assert_eq!(
            check_output_dir(&dir.join("out/u1"), &game),
            Ok(dir.join("out/u1"))
        );
    }
}
