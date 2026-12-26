# Waves 147–151: Native BOM, Hex, Shortcut, Pattern Dedup & Codemap Sync

Train 65 (`train/wave147-151-native-codemap`, stacked atop Train 64 `train/wave142-146-imported-code`) consolidates duplicated UTF-8 BOM, prefixed-hex, AppImage Steam shortcut, fleet drift, runtime byte-pattern scanning, and guest Orbis error helpers across `crates/core`, `crates/cli`, `crates/runtime`, `app/`, and `android/apk`, keeps every workspace target warning-free under `rustc 1.101.0`, and synchronizes `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, and `docs/wave-trains-status.md`.

## Wave Summary

| Wave | Owner | Issues | Scope |
| --- | --- | --- | --- |
| 147 | Neon-65 | `#921`, `#933` | `language::strip_utf8_bom` (`language.rs`, `mods.rs`, `trophies.rs`), `TrophyKey::from_hex` via `decode_hex_bytes`, and `game_download::{parse_prefixed_hex_u64,parse_prefixed_hex_u32}` in `shader_preload.rs` |
| 148 | Neon-65 | `#862`, `#942` | `setup::resolve_shortcut_target` across `crates/cli/src/{commands,setup}.rs` & `app/src/work.rs` plus `fleet::describe_drift` |
| 149 | Helium-65 | `#911`, `#959`, `#853` | `loader::{parse_byte_pattern,find_unique_pattern}` unifying `loader.rs` & `loader/game_patches.rs`, `sync::orbis_u32`, and `android/apk` `aarch64` `c_char` clippy 1.101 hygiene |
| 150 | Helium-65 | `#823`, `#824`, `#830` | Sync `docs/code-map.md`, `ROADMAP.md` (`6,006`-byte licence section untouched), `PIPELINE.md`, and `docs/wave-trains-status.md` |
| 151 | Carbon-65 | `#823`, `#911`, `#933` | Adversarial review fixes (`as_chunks` for `clippy 0.1.101`, all-wildcard scanner support, FUSE `current_exe()` fallback) plus strict auditors and 50 unit tests |

## Carbon-65 Adversarial Findings & Fixes

- **Sign-prefixed hex rejection (`#933`, `#911`):** `u64::from_str_radix` and `u8::from_str_radix` silently accept leading `+` signs (and 1-nibble byte tokens like `"a"`). `game_download::parse_prefixed_hex_u64` and `loader::parse_byte_pattern` validate explicit ASCII hex digits per nibble.
- **Empty/whitespace `APPIMAGE` & FUSE fallback (`#862`):** `crates/cli/src/commands.rs::shortcut_target` previously turned `APPIMAGE=""` on Linux into an empty `PathBuf`; `setup::resolve_shortcut_target` trims and rejects empty values while `app/src/work.rs` still honors a valid `APPIMAGE` even if `std::env::current_exe()` fails inside a FUSE mount.
- **All-wildcard pattern & `rustc 1.101.0` `as_chunks` parity (`#911`, `#959`):** `loader::find_unique_pattern` handles patterns with no concrete anchor byte (`"?? ??"`), uses `raw.as_chunks::<2>().0` for `clippy::chunks_exact_to_as_chunks`, and exits on the second hit without allocating a hit vector.

## Verification Gates

1. `cargo fmt --all --check` and `cargo clippy --workspace --all-targets --all-features -- -D warnings` under `rustc 1.101.0` (plus `--cfg uncharted_loader`, `aarch64-linux-android`, `android/apk`, `aarch64-apple-darwin`, and `x86_64-pc-windows-gnullvm`).
2. `cargo test --workspace --exclude uncharted-app --all-features` (`1,284` passing Rust tests).
3. `python3 tools/check_wave147_149_native_bom_hex_shortcut_and_pattern_dedup.py --strict` and `python3 tools/check_wave150_151_codemap_roadmap_and_train_sync.py --strict` (`50` hermetic Python unit tests).
