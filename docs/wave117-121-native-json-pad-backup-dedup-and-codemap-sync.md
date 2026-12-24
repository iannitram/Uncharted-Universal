# Train 59 Blueprint: Waves 117–121 (Native JSON, Pad, Backup Dedup & Codemap Sync)

Train 59 (`train/wave117-121-native-codemap`, GPL-2.0-only, 2026-12-23) consolidates duplicated JSON persistence, `BB_PAD_FILE` token parsing, and save-backup path/stamp helpers across `uncharted_core`, `uncharted_runtime`, `uncharted_cli`, and `uncharted-app`, and syncs `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, and `docs/wave-trains-status.md` across Trains 58–59 (`#1212`–`#1213` merged context).

| Wave | Scope | Key Files | Helpers / Invariants | Issues |
|---|---|---|---|---|
| 117 | Atomic JSON persistence | `crates/core/src/language.rs`, `app/src/settings_file.rs` | `read_existing_json_object`, crash-safe `write_json_object` | `#921` |
| 118 | Pad token parsing | `crates/core/src/playtest.rs`, `crates/runtime/src/pad/read.rs` | `PAD_BUTTON_TOKENS`, `is_pad_button_token`, `parse_pad_axis_token`, `parse_pad_mouse_token` | `#937`, `#829` |
| 119 | Backup path & stamp | `crates/core/src/backup.rs`, `app/src/pages_io.rs`, `crates/cli/src/commands.rs`, `crates/cli/src/commands/hub.rs` | `game_backups_dir`, `unique_stamp`, `unique_update_stamp` | `#941`, `#932` |
| 120 | Codemap & roadmaps | `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, `docs/wave-trains-status.md` | Trains 58–59 sync, intact 6,006 B licence table | `#823`, `#824`, `#830` |
| 121 | Adversarial review & tests | `tools/check_wave117_119_*.py`, `tools/check_wave120_121_*.py`, `tests/test_wave117_119_*.py`, `tests/test_wave120_121_*.py` | Broken-symlink guard, auditor prefix fix, 48 stdlib tests | `#941`, `#921`, `#937` |

## Wave 117 — Shared Atomic JSON Object Persistence (`#921`)

- `crates/core/src/language.rs` exports `read_existing_json_object(path)` (strips optional UTF-8 BOM, trims whitespace, rejects missing/empty/corrupt/non-object payloads) and upgrades `write_json_object(path, map)` to create a unique sibling temp file via `OpenOptions::create_new(true)`, write + `sync_all`, drop, and `std::fs::rename`, removing the temp file on any error.
- `app/src/settings_file.rs` deletes its duplicated `NEXT_TMP` / `OpenOptions` implementation and delegates `read` and `set_extra` to `uncharted_core::language::{read_existing_json_object, write_json_object}`, keeping an explicit `path.file_name().is_none()` guard returning `io::ErrorKind::InvalidInput`.

## Wave 118 — Shared `BB_PAD_FILE` Token Parsing (`#937`, `#829`)

- `crates/core/src/playtest.rs` exports `PAD_BUTTON_TOKENS`, `PAD_AXIS_PREFIXES`, `PAD_MOUSE_PREFIXES`, `is_pad_button_token`, `parse_pad_axis_token` (`0..=255`), and `parse_pad_mouse_token` (finite `f32`, rejecting `NaN` and infinity).
- `crates/runtime/src/pad/read.rs` delegates `lx=`/`ly=`/`rx=`/`ry=` and `mx=`/`my=` parsing to `playtest::{parse_pad_axis_token, parse_pad_mouse_token}` with preserved stick index mapping (`0..=3`) and adds `pad_token_parity_tests::pad_file_button_names_match_core_playtest_tokens`.

## Wave 119 — Shared Save-Backup Directory & Collision-Free Stamps (`#941`, `#932`)

- `crates/core/src/backup.rs` exports `game_backups_dir`, `unique_stamp`, and `unique_update_stamp`.
- `app/src/pages_io.rs`, `crates/cli/src/commands.rs`, and `crates/cli/src/commands/hub.rs` replace duplicated `.join(game.key())` and stamp-collision loops with `backup::{game_backups_dir, unique_stamp, unique_update_stamp}`.

## Wave 121 — Carbon Adversarial Catches & Verification

- Catch 1: `backup::unique_stamp` used `!backups_dir.join(...).exists()`, missing broken symlinks. Upgraded both checks to `symlink_metadata().is_err()` and added `#[cfg(unix)] fn unique_stamp_skips_broken_symlink()` in `crates/core/src/backup.rs`.
- Catch 2: `ROADMAP.md` and `docs/wave-trains-status.md` collapsed auditor prefixes to `check_wave112_116_*` and `check_wave117_121_*`. Fixed to `check_wave112_113_*`, `check_wave114_116_*`, `check_wave117_119_*`, and `check_wave120_121_*`.
- Catch 3: Closed Rust `fmt`, `clippy -D warnings` (plus `--all-features` for core/cli), and tests across core, runtime (`tests/header.rs`), cli, and app (`settings_file`, `pages_io`).
- Verified `ROADMAP.md` licence table stays 6,006 bytes identical to baseline.
