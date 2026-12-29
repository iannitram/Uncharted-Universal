//! Shared integration-test helpers for `crates/cli/tests/*`: temporary directories,
//! synthetic `param.sfo`/dump creation, and clean-environment binary execution.

#![allow(dead_code)]

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};

pub const BIN: &str = env!("CARGO_BIN_EXE_uncharted-universal");

static NEXT: AtomicU64 = AtomicU64::new(0);

pub struct TempDir(pub PathBuf);

impl TempDir {
    pub fn new(label: &str) -> Self {
        let nonce = NEXT.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "uu-cli-smoke-{}-{label}-{nonce}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }

    pub fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// `param.sfo` with `TITLE_ID` CUSA02320 and `APP_VER` 01.00.
pub fn sfo() -> Vec<u8> {
    let pairs = [("TITLE_ID", "CUSA02320"), ("APP_VER", "01.00")];
    let (mut keys, mut values, mut entries) = (Vec::new(), Vec::new(), Vec::new());
    for (key, value) in pairs {
        let key_offset = keys.len() as u16;
        keys.extend_from_slice(key.as_bytes());
        keys.push(0);
        let value_offset = values.len() as u32;
        values.extend_from_slice(value.as_bytes());
        values.push(0);
        let len = (value.len() + 1) as u32;
        entries.extend_from_slice(&key_offset.to_le_bytes());
        entries.extend_from_slice(&0x0204u16.to_le_bytes());
        entries.extend_from_slice(&len.to_le_bytes());
        entries.extend_from_slice(&len.to_le_bytes());
        entries.extend_from_slice(&value_offset.to_le_bytes());
    }
    let key_base = 20 + entries.len();
    let value_base = key_base + keys.len();
    let mut data = b"\0PSF".to_vec();
    data.extend_from_slice(&0x0000_0101u32.to_le_bytes());
    data.extend_from_slice(&(key_base as u32).to_le_bytes());
    data.extend_from_slice(&(value_base as u32).to_le_bytes());
    data.extend_from_slice(&(pairs.len() as u32).to_le_bytes());
    data.extend(entries);
    data.extend(keys);
    data.extend(values);
    data
}

pub fn dump(root: &Path) -> PathBuf {
    let dump = root.join("dump");
    for name in ["sce_sys", "u1data", "u2data", "u3data"] {
        fs::create_dir_all(dump.join(name)).unwrap();
    }
    for exe in [
        "eboot.bin",
        "big2-ps4_Shipping.elf",
        "big3-ps4_Shipping.elf",
    ] {
        fs::write(dump.join(exe), b"\x7fELF\x02fake header").unwrap();
    }
    fs::write(dump.join("sce_sys/param.sfo"), sfo()).unwrap();
    dump
}

pub fn make_dump(root: &Path) -> PathBuf {
    dump(root)
}

/// Builds a command for the binary with a clean environment whose user folders are under `root`.
pub fn command(root: &Path, args: &[&str]) -> Command {
    let mut command = Command::new(BIN);
    command.args(args).env_clear();
    for (name, sub) in [
        ("HOME", "home"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_CONFIG_HOME", "config"),
        ("USERPROFILE", "home"),
        ("LOCALAPPDATA", "data"),
        ("APPDATA", "config"),
    ] {
        command.env(name, root.join(sub));
    }
    // Windows needs its system folder to start any process.
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", system_root);
    }
    command
}

/// Runs the binary with a clean environment whose user folders are under `root`.
pub fn uu(root: &Path, args: &[&str]) -> Output {
    command(root, args).output().unwrap()
}

pub fn code(output: &Output) -> i32 {
    output.status.code().unwrap()
}
