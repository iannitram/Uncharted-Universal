// SPDX-License-Identifier: GPL-2.0-only
// Adapted from iannitram/universal-libs (MIT) — crates/universal-core/src/fsutil.rs.
//! Teaching guide — What it does: Shared filesystem tree checks, recursive copies, and hex/SHA-256 validators.
//! How it fits: Eliminates duplicate helpers across bundle, cheats, patches, game_download, hub, hub_android, and saves.
//! What to read next: crates/core/src/bundle.rs and crates/core/src/saves.rs.

use std::fs;
use std::io;
use std::path::{Component, Path};

/// Maximum directory recursion depth permitted by [`copy_tree`].
pub const MAX_COPY_DEPTH: usize = 64;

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
}
