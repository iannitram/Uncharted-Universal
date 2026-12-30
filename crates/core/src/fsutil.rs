// SPDX-License-Identifier: GPL-2.0-only
// Adapted from iannitram/universal-libs (MIT) — crates/universal-core/src/fsutil.rs.
//! Teaching guide — What it does: Shared filesystem tree checks, recursive copies, and hex/SHA-256 validators.
//! How it fits: Eliminates duplicate helpers across bundle, cheats, patches, game_download, hub, hub_android, and saves.
//! What to read next: crates/core/src/bundle.rs and crates/core/src/saves.rs.

use std::fs::{self, File, OpenOptions};
use std::io::{self, ErrorKind, Write};
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

/// Maximum directory recursion depth permitted by [`copy_tree`].
pub const MAX_COPY_DEPTH: usize = 64;

/// Additional rename attempts on Windows after a sharing, lock, or permission-denied error.
/// Waits between attempts double from 10 ms up to 200 ms.
pub const RENAME_RETRIES: u32 = 7;

/// Win32 `raw_os_error` codes indicating another process momentarily holds a file:
/// `ERROR_SHARING_VIOLATION` (32) and `ERROR_LOCK_VIOLATION` (33).
pub const RENAME_SHARING_ERRORS: [i32; 2] = [32, 33];

/// Next unique per-process sequence number for atomic sibling temp files.
static TEMP_ID: AtomicU64 = AtomicU64::new(0);

/// Maximum temp filename probes on `AlreadyExists`.
const TEMP_TRIES: u32 = 8;

/// Returns `true` when `err` represents a Windows sharing/lock violation or permission-denied
/// error caused by another process momentarily holding a file (antivirus, indexer, backup tool).
#[must_use]
pub fn is_windows_sharing_error(err: &io::Error) -> bool {
    err.kind() == ErrorKind::PermissionDenied
        || err
            .raw_os_error()
            .is_some_and(|code| RENAME_SHARING_ERRORS.contains(&code))
}

/// Runs `rename`, retrying transient sharing/lock errors with bounded exponential backoff when
/// `is_windows` is `true` (no retries on Unix/mobile).
pub fn retry_rename_for_os(
    is_windows: bool,
    mut rename: impl FnMut() -> io::Result<()>,
) -> io::Result<()> {
    let mut left = if is_windows { RENAME_RETRIES } else { 0 };
    let mut delay_ms = 10u64;
    loop {
        match rename() {
            Err(err) if left > 0 && is_windows_sharing_error(&err) => {
                left -= 1;
                std::thread::sleep(Duration::from_millis(delay_ms));
                delay_ms = (delay_ms * 2).min(200);
            }
            other => return other,
        }
    }
}

/// Runs `rename`, retrying Windows sharing/lock errors on Windows builds with zero retries on
/// Unix platforms.
pub fn retry_rename(rename: impl FnMut() -> io::Result<()>) -> io::Result<()> {
    retry_rename_for_os(cfg!(windows), rename)
}

fn open_private_new(path: &Path) -> io::Result<File> {
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path)
}

fn create_temp_in(dir: &Path, mut next: impl FnMut() -> u64) -> io::Result<(PathBuf, File)> {
    let mut tries = TEMP_TRIES;
    loop {
        let temp = dir.join(format!(".atomic-{}-{}.tmp", std::process::id(), next()));
        match open_private_new(&temp) {
            Ok(file) => return Ok((temp, file)),
            Err(err) if err.kind() == ErrorKind::AlreadyExists && tries > 1 => tries -= 1,
            Err(err) => return Err(err),
        }
    }
}

fn sync_file(file: &File) -> io::Result<()> {
    match file.sync_all() {
        #[cfg(any(target_os = "macos", target_os = "ios"))]
        Err(err)
            if err
                .raw_os_error()
                .is_some_and(|code| code == 25 || code == 45) =>
        {
            Ok(())
        }
        other => other,
    }
}

/// Atomically replaces `path` with `bytes` via a sibling temp file, `sync_all`, and rename.
/// On Windows, transient sharing/lock errors during rename are retried via [`retry_rename`].
/// The parent directory must already exist.
pub fn atomic_write(path: &Path, bytes: &[u8]) -> io::Result<()> {
    atomic_write_with(path, |file| file.write_all(bytes))
}

/// Atomically replaces `path` using `write` to populate a private sibling temp file (0600 on
/// Unix), syncing it, and renaming it over `path` with Windows sharing-violation retries.
/// On failure the original `path` is left intact and the temp file is removed.
pub fn atomic_write_with(
    path: &Path,
    write: impl FnOnce(&mut File) -> io::Result<()>,
) -> io::Result<()> {
    let dir = match path.parent() {
        Some(parent) if !parent.as_os_str().is_empty() => parent,
        _ => Path::new("."),
    };
    let (temp, mut file) = create_temp_in(dir, || TEMP_ID.fetch_add(1, Ordering::Relaxed))?;
    let result = (|| -> io::Result<()> {
        write(&mut file)?;
        sync_file(&file)?;
        drop(file);
        retry_rename(|| match fs::rename(&temp, path) {
            Err(err)
                if cfg!(windows)
                    && err.kind() == ErrorKind::PermissionDenied
                    && fs::metadata(path).is_ok_and(|m| m.is_dir()) =>
            {
                Err(io::Error::new(
                    ErrorKind::IsADirectory,
                    "target is a directory",
                ))
            }
            other => other,
        })?;
        #[cfg(unix)]
        {
            // Best effort: the rename has already committed.
            let _ = File::open(dir).and_then(|folder| sync_file(&folder));
        }
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(&temp);
    }
    result
}

/// Returns `true` if `value` is exactly 64 ASCII hexadecimal characters.
#[must_use]
pub fn is_sha256_hex(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|b| b.is_ascii_hexdigit())
}

/// Decodes an even-length ASCII hex string into bytes, returning `None` on odd length or invalid hex.
#[must_use]
pub fn decode_hex(value: &str) -> Option<Vec<u8>> {
    if !value.len().is_multiple_of(2) {
        return None;
    }
    let mut out = Vec::with_capacity(value.len() / 2);
    let bytes = value.as_bytes();
    for &pair in bytes.as_chunks::<2>().0 {
        let hi = hex_nibble(pair[0])?;
        let lo = hex_nibble(pair[1])?;
        out.push((hi << 4) | lo);
    }
    Some(out)
}

fn hex_nibble(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

/// Verifies that `rel_path` is a normal relative path inside `root` whose existing components
/// contain no symlinks and whose target is a regular file.
pub fn regular_file_in_tree(root: &Path, rel_path: &str) -> io::Result<()> {
    let rel = Path::new(rel_path);
    if rel_path.is_empty() || rel.is_absolute() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "path must be a non-empty relative path",
        ));
    }
    let mut current = root.to_path_buf();
    let mut saw_component = false;
    for comp in rel.components() {
        match comp {
            Component::Normal(part) => {
                saw_component = true;
                current.push(part);
                let meta = fs::symlink_metadata(&current)?;
                if meta.file_type().is_symlink() {
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidInput,
                        "symlinks are not allowed inside the tree",
                    ));
                }
            }
            _ => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "path must contain only normal components",
                ));
            }
        }
    }
    if !saw_component {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "path must name a file",
        ));
    }
    let meta = fs::symlink_metadata(&current)?;
    if !meta.file_type().is_file() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "target must be a regular file",
        ));
    }
    Ok(())
}

/// Recursively copies regular files and directories from `from` to `to`, skipping symlinks.
///
/// Enforces [`MAX_COPY_DEPTH`] to prevent runaway recursion.
pub fn copy_tree(from: &Path, to: &Path) -> io::Result<()> {
    copy_tree_inner(from, to, 0)
}

fn copy_tree_inner(from: &Path, to: &Path, depth: usize) -> io::Result<()> {
    if depth > MAX_COPY_DEPTH {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "directory nesting exceeded maximum copy depth",
        ));
    }
    fs::create_dir_all(to)?;
    for entry in fs::read_dir(from)? {
        let entry = entry?;
        let ftype = entry.file_type()?;
        if ftype.is_symlink() {
            continue;
        }
        let src_path = entry.path();
        let dst_path = to.join(entry.file_name());
        if ftype.is_dir() {
            copy_tree_inner(&src_path, &dst_path, depth + 1)?;
        } else if ftype.is_file() {
            fs::copy(&src_path, &dst_path)?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn temp_dir(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "uncharted-core-fsutil-{name}-{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn sha256_and_hex_helpers_validate_properly() {
        assert!(is_sha256_hex(&"a".repeat(64)));
        assert!(is_sha256_hex(&"A0".repeat(32)));
        assert!(!is_sha256_hex(&"a".repeat(63)));
        assert!(!is_sha256_hex(&"g".repeat(64)));

        assert_eq!(decode_hex("0aFF"), Some(vec![0x0a, 0xff]));
        assert_eq!(decode_hex(""), Some(vec![]));
        assert_eq!(decode_hex("abc"), None);
        assert_eq!(decode_hex("zz"), None);
    }

    #[test]
    fn regular_file_in_tree_and_copy_tree_work() {
        let dir = temp_dir("tree");
        let src = dir.join("src");
        let dst = dir.join("dst");
        fs::create_dir_all(src.join("sub")).unwrap();
        fs::write(src.join("sub/file.txt"), b"hello").unwrap();

        assert!(regular_file_in_tree(&src, "sub/file.txt").is_ok());
        assert!(regular_file_in_tree(&src, "../escape.txt").is_err());
        assert!(regular_file_in_tree(&src, "sub").is_err());

        copy_tree(&src, &dst).unwrap();
        assert_eq!(fs::read(dst.join("sub/file.txt")).unwrap(), b"hello");

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn rename_retry_constants_match_win32_sharing_codes() {
        assert_eq!(RENAME_SHARING_ERRORS, [32, 33]);
        const { assert!(RENAME_RETRIES > 0) };
    }

    #[test]
    fn is_windows_sharing_error_matches_codes_and_permission_denied() {
        assert!(is_windows_sharing_error(&io::Error::from_raw_os_error(32)));
        assert!(is_windows_sharing_error(&io::Error::from_raw_os_error(33)));
        assert!(is_windows_sharing_error(&io::Error::from(
            ErrorKind::PermissionDenied
        )));
        assert!(!is_windows_sharing_error(&io::Error::from(
            ErrorKind::NotFound
        )));
        assert!(!is_windows_sharing_error(&io::Error::from(
            ErrorKind::InvalidInput
        )));
    }

    #[test]
    fn retry_rename_for_os_retries_windows_sharing_errors_then_succeeds() {
        use std::cell::Cell;

        let calls = Cell::new(0u32);
        let result = retry_rename_for_os(true, || {
            let n = calls.get() + 1;
            calls.set(n);
            match n {
                1 => Err(io::Error::from_raw_os_error(32)),
                2 => Err(io::Error::from(ErrorKind::PermissionDenied)),
                3 => Err(io::Error::from_raw_os_error(33)),
                _ => Ok(()),
            }
        });
        assert!(result.is_ok());
        assert_eq!(calls.get(), 4);
    }

    #[test]
    fn retry_rename_for_os_gives_up_after_bounded_retries() {
        use std::cell::Cell;

        let calls = Cell::new(0u32);
        let result = retry_rename_for_os(true, || {
            calls.set(calls.get() + 1);
            Err(io::Error::from_raw_os_error(32))
        });
        assert_eq!(result.unwrap_err().raw_os_error(), Some(32));
        assert_eq!(calls.get(), RENAME_RETRIES + 1);
    }

    #[test]
    fn retry_rename_for_os_does_not_retry_on_unix_or_non_sharing_errors() {
        use std::cell::Cell;

        for (is_windows, err) in [
            (true, io::Error::from(ErrorKind::NotFound)),
            (false, io::Error::from_raw_os_error(32)),
            (false, io::Error::from(ErrorKind::PermissionDenied)),
        ] {
            let calls = Cell::new(0u32);
            let kind = err.kind();
            let mut err = Some(err);
            let result = retry_rename_for_os(is_windows, || {
                calls.set(calls.get() + 1);
                Err(err.take().unwrap())
            });
            assert_eq!(result.unwrap_err().kind(), kind);
            assert_eq!(calls.get(), 1);
        }
    }

    #[test]
    fn atomic_write_replaces_atomically_and_cleans_up_on_failure() {
        let dir = temp_dir("atomic");
        let path = dir.join("state.json");
        atomic_write(&path, b"first").unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"first");
        atomic_write(&path, b"second-longer").unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"second-longer");

        let failed = atomic_write_with(&path, |file| {
            file.write_all(b"partial")?;
            Err(io::Error::other("simulated write failure"))
        });
        assert!(failed.is_err());
        assert_eq!(fs::read(&path).unwrap(), b"second-longer");

        let missing_parent = dir.join("missing").join("file.txt");
        assert!(atomic_write(&missing_parent, b"x").is_err());

        let subdir = dir.join("folder");
        fs::create_dir(&subdir).unwrap();
        assert!(atomic_write(&subdir, b"x").is_err());

        let mut names: Vec<String> = fs::read_dir(&dir)
            .unwrap()
            .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        names.sort();
        assert_eq!(names, ["folder", "state.json"]);

        let _ = fs::remove_dir_all(&dir);
    }
}
