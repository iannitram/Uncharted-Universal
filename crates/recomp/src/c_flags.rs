//! Teaching guide — What it does: Single source of truth for C compiler flags, include directories, and Zydis static defines.
//! How it fits: Included directly by `build.rs` and re-exported from `crates/recomp/src/lib.rs` on macOS arm64.
//! What to read next: crates/recomp/build.rs and crates/recomp/src/pipeline.rs.
//!
//! Shared C compiler arguments, include folder lists, and Zydis static defines for `build.rs`,
//! `tools.rs`, `pipeline.rs`, and `tests/snippets.rs`.

use std::path::{Path, PathBuf};

/// Preprocessor macro names required when linking against static Zydis/Zycore.
#[allow(dead_code)]
pub const ZYDIS_DEFINES: [&str; 2] = ["ZYDIS_STATIC_BUILD", "ZYCORE_STATIC_BUILD"];

/// Command-line `-D` flags matching [`ZYDIS_DEFINES`].
#[allow(dead_code)]
pub const ZYDIS_DEFINE_FLAGS: [&str; 2] = ["-DZYDIS_STATIC_BUILD", "-DZYCORE_STATIC_BUILD"];

/// Include folders needed to build `libuu_zydis.a`, `libuu_bbcpu.a`, and the host tools.
#[allow(dead_code)]
pub fn build_include_dirs(vendor: &Path) -> [PathBuf; 3] {
    let zydis = vendor.join("zydis");
    let zycore = zydis.join("dependencies/zycore");
    [
        zydis.join("include"),
        zycore.join("include"),
        zydis.join("src"),
    ]
}

/// Include folders needed to compile generated C against bbcpu and static Zydis/Zycore headers.
#[allow(dead_code)]
pub fn generated_include_dirs(vendor: &Path) -> [PathBuf; 3] {
    let zydis = vendor.join("zydis");
    let zycore = zydis.join("dependencies/zycore");
    [
        vendor.join("bbcpu/src"),
        zydis.join("include"),
        zycore.join("include"),
    ]
}

/// Common `clang` arguments for compiling generated C files (`pipeline.rs` and `tests/snippets.rs`).
#[allow(dead_code)]
pub fn clang_c_args(opt_level: &str, hide_visibility: bool) -> Vec<&'static str> {
    let mut args = vec![
        "-std=gnu11",
        match opt_level {
            "-O1" | "O1" | "1" => "-O1",
            _ => "-O2",
        },
        "-ffp-contract=off",
        "-fno-strict-aliasing",
    ];
    if hide_visibility {
        args.push("-fvisibility=hidden");
    }
    args.extend(["-Wno-unused-label", "-Wno-unused-variable"]);
    args.extend(ZYDIS_DEFINE_FLAGS);
    args
}
