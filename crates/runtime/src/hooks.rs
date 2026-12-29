// SPDX-License-Identifier: GPL-2.0-only
//! Teaching guide — What it does: Groups game-specific runtime input and camera hook modules.
//! How it fits: Declared from `crates/runtime/src/lib.rs` to expose title-specific hooks such as `u2_monastery_sniper`.
//! What to read next: `crates/runtime/src/hooks/u2_monastery_sniper.rs` and `crates/runtime/src/pad/u2sniper.rs`.

pub mod u2_monastery_sniper;
