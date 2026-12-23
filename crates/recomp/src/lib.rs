//! Teaching guide — What it does: The Apple AOT recompiler foundation (ADR 0006, #396).
//! How it fits: Called by CLI/launcher/build entry points; coordinates with mod guard, mod pipeline.
//! What to read next: crates/recomp/src/pipeline.rs and apple/vendor/bbcpu/VENDOR.txt.
//!
//! The Apple AOT recompiler foundation (ADR 0006, #396).
//!
//! `build.rs` compiles the vendored bbcpu (the x86-64 interpreter, the arm64 translator and the
//! loader of recompiled libraries) and Zydis for Apple arm64 targets, and builds the host tools
//! `uu-scan` (function discovery), `uu-bbrecomp` (the C generator) and `uu-fuzz-recomp` on a Mac.
//! `uu-recomp` (`main.rs`, [`pipeline`]) runs the owner's executable through them:
//!
//! ```text
//! load_image -> normalized ELF -> uu-scan -> imports.tsv, pointers.txt -> uu-bbrecomp -> clang -dynamiclib
//! ```
//!
//! Everything is written outside any git checkout ([`guard`]) and only counts are reported
//! ([`pipeline::Summary`]). Nothing here ever reads a game file in a test: the tests run on
//! authored synthetic code (`tests/recomp/`).
//!
//! `API_VERSION` is exported on every host, and [`guard`] compiles and runs its unit tests on
//! every Unix host (`#827`).
mod api_version;

#[cfg(all(target_os = "macos", target_arch = "aarch64"))]
pub mod c_flags;
#[cfg(unix)]
pub mod guard;
#[cfg(all(target_os = "macos", target_arch = "aarch64"))]
pub mod pipeline;
#[cfg(all(target_os = "macos", target_arch = "aarch64"))]
pub mod tools;

pub use api_version::API_VERSION;

#[cfg(test)]
mod tests {
    use super::API_VERSION;

    #[test]
    fn api_version_matches_vendored_bbcpu_rc_header() {
        let rc = include_str!("../../../apple/vendor/bbcpu/src/recomp/rc.h");
        let version = rc
            .lines()
            .find_map(|line| line.strip_prefix("#define BB_RECOMP_API_VERSION "))
            .map(|rest| {
                rest.trim_end_matches(|c: char| c == 'u' || c.is_whitespace())
                    .to_string()
            });
        let expected = API_VERSION.to_string();
        assert_eq!(version.as_deref(), Some(expected.as_str()));
    }
}
