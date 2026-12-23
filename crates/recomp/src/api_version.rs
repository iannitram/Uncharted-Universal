//! Teaching guide — What it does: Single source of truth for `BB_RECOMP_API_VERSION` shared by `build.rs` and `src/lib.rs`.
//! How it fits: Included via `#[path = "src/api_version.rs"]` in `build.rs` and re-exported by `crates/recomp/src/lib.rs`.
//! What to read next: crates/recomp/build.rs and apple/vendor/bbcpu/src/recomp/rc.h.

/// The `BB_RECOMP_API_VERSION` of the vendored bbcpu and generator (`build.rs` checks it).
pub const API_VERSION: u32 = 4;
