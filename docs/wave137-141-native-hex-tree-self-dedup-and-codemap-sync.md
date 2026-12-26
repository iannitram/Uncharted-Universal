# Waves 137–141: Native Hex, Tree Walk, SELF & Codemap Sync (Train 63)

Updated: 2026-12-24 (`train/wave137-141-native-codemap`, stacked over Train 62 `train/wave132-136-imported-code` and `main` after `#1214` @ `8408954a63bd` and `#1215` @ `963704c4b67d`).

## Scope & Goals

Train 63 finishes native Rust deduplication across `crates/core` without changing any public ABI, C header, workflow, or `ROADMAP.md` open-source block (`6,006` UTF-8 bytes exact). All `crates/core` modules stay under `#![forbid(unsafe_code)]` and `clippy -D warnings`.

| Wave | Issue(s) | Primary Files | Key Helpers & Contract |
| --- | --- | --- | --- |
| 137 | `#933` | `game_download.rs`, `bundle.rs`, `cheats.rs`, `hub_android.rs`, `patches.rs`, `prepare.rs`, `hub.rs` | `is_sha256_hex`, `encode_hex_lower`, `decode_hex_bytes` |
| 138 | `#933` | `bundle.rs`, `hub.rs`, `hub_android.rs` | `bundle::verify_regular_file_in_tree` |
| 139 | `#938`, `#940`, `#952` | `prepare.rs`, `dump.rs`, `render_size.rs` | `PS4_SELF_MAGIC`, `SELF_ENTRY_SEGMENT`, `self_entry_is_plain`, `ParseMode::MovieBounds` |
| 140 | `#823`, `#824`, `#830` | `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, `docs/wave-trains-status.md` | Index Trains 62–63 & keep legacy tokens |
| 141 | `#823`, `#824`, `#830` | `tools/check_wave137_139_*.py`, `tools/check_wave140_141_*.py`, `tests/test_wave*.py` | Strict zero-subprocess auditors (48 tests) |

## Wave 137: Shared Hex & SHA-256 Helpers

`crates/core/src/game_download.rs` exports three pure-Rust helpers alongside `sha256_bytes_hex`:

- `pub fn is_sha256_hex(value: &str) -> bool` checks 64 lowercase ASCII hex bytes; `bundle.rs`, `cheats.rs`, and `hub_android.rs` delegate directly.
- `pub fn encode_hex_lower(bytes: &[u8]) -> String` formats lowercase ASCII hex with single allocation; `prepare.rs::hex` and `hub.rs::hex` delegate directly.
- `pub fn decode_hex_bytes(value: &str, skip_ascii_whitespace: bool) -> Result<Vec<u8>, &'static str>` validates character count with `chars()` before pairing nibbles, preserving `"0é"` even-length non-hexadecimal error precedence over odd-length errors for `patches.rs` (`skip_ascii_whitespace = true`) and `cheats.rs` (`skip_ascii_whitespace = false`).

## Wave 138: Symlink-Safe Tree Walk

`crates/core/src/bundle.rs` exports `pub(crate) fn verify_regular_file_in_tree(root: &Path, rel_path: &str) -> std::io::Result<()>`:

- Rejects empty `rel_path` and any `'/'`-separated component that is empty, `.`, `..`, or contains `\` or `\0` with `ErrorKind::InvalidData`.
- Walks every component from `root` using `std::fs::symlink_metadata`, refusing symlinks at both parent directories and leaf files.
- `bundle.rs::regular_file_in_tree`, `hub.rs::regular_file_in_tree`, and `hub_android.rs::regular_file_in_tree` route through it while preserving each caller's error type and path-safety checks.

## Wave 139: PS4 SELF Constants & Movie Bounds Parity

- `crates/core/src/prepare.rs` exports `PS4_SELF_MAGIC`, `SELF_ENTRY_SEGMENT` (`0x800`), `SELF_ENTRY_ENCRYPTED_OR_COMPRESSED` (`0x2 | 0x8`), and `pub const fn self_entry_is_plain(flags: u64) -> bool`. `prepare::load_image` replaces magic literals `0x800` and `10`; `dump.rs` imports `PS4_SELF_MAGIC` and `self_entry_is_plain` with `checked_mul(32)` table bounds.
- `crates/core/src/render_size.rs` adds `pub const MIN_MOVIE_SIZE: (u32, u32) = (64, 64)` and `ParseMode::MovieBounds` (`64x64..=7680x4320`), matching `gpu/shim/bbport_render_size.h::BbRenderSizeParse::ParseMode::MovieBounds`.

## Waves 140–141: Documentation Sync & Auditors

- `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, and `docs/wave-trains-status.md` reflect merged `#1214` (`8408954a63bd`), `#1215` (`963704c4b67d`), synced Trains 60–61, and active stacked Trains 62–63.
- Legacy Wave 100–131 banner substrings and the `6,006`-byte `## Open-source pieces and where they fit` block in `ROADMAP.md` remain intact.
- Both Python auditors accept `--root` / `--repo-root`, `--strict`, and `--json`, run with zero subprocesses, and are covered by `24` `unittest` cases each (`48` total).
