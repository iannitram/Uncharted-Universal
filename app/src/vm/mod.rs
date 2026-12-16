//! Teaching guide — What it does: One view model per page (ADR 0003): plain Rust state, focus and what each input does, with no Slint types, so every...
//! How it fits: Called by app/src/focus.rs, app/src/lang.rs; coordinates with mod about, mod after_crash.
//! What to read next: app/src/screen.rs and app/src/main.rs.
//!
//! One view model per page (ADR 0003): plain Rust state, focus and what each input does, with no
//! Slint types, so every page is tested without a window. The Continue screen's is
//! `src/screen.rs` (2.04); these are the pages one button away from it.

pub mod about;
pub mod after_crash;
pub mod fleet;
pub mod saves;
pub mod settings;
pub mod trophies;

pub use fleet::FleetVm;
pub use saves::SavesVm;
pub use settings::SettingsVm;
pub use trophies::TrophiesVm;
