// SPDX-License-Identifier: GPL-2.0-only
//! Teaching guide — What it does: Title-specific hook facade for Uncharted 2 Monastery sniper/tunnel-gate handling (#430).
//! How it fits: Wired from `crates/runtime/src/hooks.rs` and coordinates with `crates/runtime/src/pad/u2sniper.rs` on x86_64.
//! What to read next: `crates/runtime/src/pad/u2sniper.rs` and `PEERS.md`.

/// Returns whether the Monastery tunnel gate must remain open while `live_npc_count > 0`
/// or `bridge_sniper_guard` is active (#430, Mevlock `e8d4a6b`).
#[must_use]
pub const fn monastery_gate_hold(live_npc_count: usize, bridge_sniper_guard: bool) -> bool {
    live_npc_count > 0 || bridge_sniper_guard
}

#[cfg(test)]
mod tests {
    use super::monastery_gate_hold;

    #[test]
    fn holds_gate_while_live_npcs_or_bridge_guard_remain() {
        assert!(!monastery_gate_hold(0, false));
        assert!(monastery_gate_hold(1, false));
        assert!(monastery_gate_hold(0, true));
    }
}
