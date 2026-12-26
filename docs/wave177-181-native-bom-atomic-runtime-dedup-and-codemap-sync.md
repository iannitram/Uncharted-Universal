<!-- SPDX-License-Identifier: GPL-2.0-only -->
# Waves 177–181 (Train 71): Native Atomic Writes, Runtime Hex Dedup, and Codemap/Roadmap Sync

## Scope

Train 71 stacks atop Train 70 (`train/wave172-176-imported-code`) and hardens native Rust configuration, atomic persistence, and runtime hex escape parsing while keeping `ROADMAP.md` (`## Open-source pieces and where they fit` exact `6,006` UTF-8 bytes) and all legacy banner tokens synchronized.

## Summary by Wave

### Waves 177–178 — `crates/core` & `app/` Shared Atomic/BOM/Hex Hardening (`#921`, `#933`)
- Neon's slice covers `launch_settings::load_for_launch`, `tune::parse_probe`, `playtest::Route::from_json`, `trophies::write_cache`, and `after_crash::{unfinished,mark_started}`.

### Wave 179 — `crates/runtime` Atomic State Writes & Hex Escape Deduplication (`#168`, `#933`, `#959`)
- `crates/runtime/src/memory.rs` (`apply_chapter_toggles`): replaces raw `std::fs::write` on `BB_TOGGLE_FILE` with `crate::os::write_atomic_file` and adds `wave179_apply_chapter_toggles_writes_atomically_without_tmp_files`.
- `crates/runtime/src/savedata/store.rs` (`write_param`, `save_icon`): replaces both `fs::write` calls with `crate::os::write_atomic_file` (`0` remaining `fs::write(` calls) and adds `wave179_write_param_and_save_icon_are_atomic_without_tmp_files` in `crates/runtime/src/savedata/store_tests.rs`.
- `crates/runtime/src/file.rs` (`unescape_json_str` / `file::parse_json_string`): replaces `u32::from_str_radix(&hex, 16)` with `uncharted_core::game_download::parse_hex_u32(&hex)?` (`0` remaining `from_str_radix` calls) and adds `wave179_parse_json_string_uses_strict_hex_u32` in `crates/runtime/src/file/tests.rs`.

### Wave 180 — Codemap, Roadmap, Pipeline & Wave-Trains Status Sync (`#823`, `#824`, `#830`)
- Updates `docs/code-map.md` (line 3 banner preserving all legacy tokens, `Waves 172–181 Quick Index:`, and 9 file table rows), `ROADMAP.md` (preserving exact `6,006`-byte licence block), `PIPELINE.md`, and `docs/wave-trains-status.md` (`### Trains 70–71`).
- Adds `tools/check_wave180_181_codemap_roadmap_and_train_sync.py` and `tests/test_wave180_181_codemap_roadmap_and_train_sync.py`.

### Wave 181 — Adversarial Audit & Reconciliation
- Carbon audits all Train 71 changes end-to-end before push.

## Verification

- `python3 tools/check_wave170_171_codemap_roadmap_and_train_sync.py --strict`
- `python3 tools/check_wave180_181_codemap_roadmap_and_train_sync.py --strict`
- `python3 -m unittest tests/test_wave170_171_codemap_roadmap_and_train_sync.py tests/test_wave180_181_codemap_roadmap_and_train_sync.py -v`
