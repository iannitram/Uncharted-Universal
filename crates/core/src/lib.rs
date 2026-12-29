//! Teaching guide — What it does: uncharted_core: the launcher's engine (docs/code-map.md).
//! How it fits: Called by CLI/launcher/build entry points; coordinates with mod artwork, mod aspect.
//! What to read next: crates/core/src/prepare.rs and crates/core/src/launch.rs.
//!
//! uncharted_core: the launcher's engine (docs/code-map.md). The Slint app (`app/`)
//! and the `uncharted-universal` command line both drive it; neither has logic of its own.
//!
//! Every Stage 1 module is implemented here, one file per module of the code map's
//! `crates/core` table. `relay` invokes the bundled Save Relay CLI.
//!
//! Never in this crate: game data, keys, firmware, or code that copies, uploads or logs them
//! (SPEC.md M9, Won'ts).

#![forbid(unsafe_code)]

pub mod achievements;
pub mod artwork;
pub mod aspect;
pub mod backup;
pub mod bundle;
pub mod cheats;
pub mod content_profile;
pub mod dump;
pub mod envflag;
pub mod error;
pub mod fleet;
pub mod fsutil;
pub mod game_download;
pub mod games;
pub mod host_env;
#[cfg(feature = "hub")]
pub mod hub;
pub mod hub_android;
pub mod language;
pub mod launch;
pub mod launch_settings;
pub mod launcher_input;
pub mod link;
pub mod logs;
pub mod mods;
pub mod pad_prompts;
pub mod patches;
pub mod pkg;
pub mod platform;
pub mod playtest;
pub mod prepare;
pub mod profile;
pub mod recipe;
pub mod relay;
pub mod render_size;
pub mod run_env;
pub mod savecard;
pub mod saves;
pub mod setup;
pub mod sfo;
pub mod shader_preload;
pub mod steam;
pub mod trophies;
pub mod tune;
pub mod update;
pub mod vdf;

pub use error::{Error, Result};
