# Waves 167–171: Native Atomic IO, Hex Dedup & Codemap Sync

Train 69 (`train/wave167-171-native-codemap`, stacked atop Train 68 `train/wave162-166-imported-code` and `#1224` @ `7f702c2cb4ee`) unifies crash-safe atomic file writes and BOM-tolerant JSON persistence across `crates/core`, `crates/runtime`, and `app/`, consolidates remaining hex parsers across `crates/core` and `crates/recomp`, and synchronizes `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, and `docs/wave-trains-status.md` across Trains 68–69 (`Waves 162–171`).

## Wave Summary

| Wave | Owner | Issues | Scope |
| --- | --- | --- | --- |
| 167 | Neon-69 | `#921` | `language::write_atomic_bytes` shared across `language.rs`, `saves.rs`, `fleet.rs`, `shader_preload.rs`, `mods.rs`, and `app/src/input_settings.rs`; `saves.rs` BOM-tolerant `read_existing_json_object` & `write_json_object` |
| 168 | Neon-69 | `#933`, `#946` | Hex unification across `patches::parse_u64`, `hub::{peer_key,hex}`, `crates/recomp/tests/common/mod.rs`, and `crates/recomp/build.rs::parse_address` |
| 169 | Helium-69 | `#168`, `#173`, `#959` | `crates/runtime/src/os.rs::{write_atomic_file,replace_atomic_file}` unifying `savedata::commit` and `benchmark::Report::write_to` with Windows `MoveFileExW` write-through parity |
| 170 | Helium-69 | `#823`, `#824`, `#830` | Sync `docs/code-map.md`, `ROADMAP.md` (`6,006`-byte licence section untouched), `PIPELINE.md`, and `docs/wave-trains-status.md` for Trains 68–69 |
| 171 | Carbon-69 | `#823`, `#168`, `#173` | Adversarial review fixes, strict auditors, and hermetic unit tests |

## Key Engineering Highlights

- **Single crash-safe atomic writer in `crates/runtime` (`#168`, `#173`, `#959`):** `savedata.rs::commit` previously used plain `fs::rename` while `benchmark.rs::Report::write_to` used `MoveFileExW(..., MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)` on Windows. Routing both through `os::write_atomic_file` + `os::replace_atomic_file` removes ~45 lines of duplicated temp-file loops, rejects empty/traversal file names (`""`, `/`, `\`, `..`) with `InvalidInput`, creates missing parent directories, calls `sync_all` and closes handles before replacement, and cleans up temporary files on failure.
- **No C ABI or unsafe-invariant drift:** Zero `pub extern "C"` or `#[no_mangle]` signatures changed in `crates/runtime`; the Windows `MoveFileExW` `unsafe` block carries an explicit `// SAFETY:` justification.
- **Backwards-compatible Train 66–69 codemap & roadmap sync (`#823`, `#824`, `#830`):** Every legacy and Train 66–67 token checked by `check_wave160_161_codemap_roadmap_and_train_sync.py` is preserved alongside Trains 68–69 (`Waves 162–171`), and the `6,006`-byte `## Open-source pieces and where they fit` table in `ROADMAP.md` remains byte-identical.

## Verification Gates

1. `python3 tools/check_wave160_161_codemap_roadmap_and_train_sync.py --strict` (`12 passed, 0 failed`).
2. `python3 tools/check_wave170_171_codemap_roadmap_and_train_sync.py --strict` (`12 passed, 0 failed`).
3. `python3 -m unittest tests/test_wave170_171_codemap_roadmap_and_train_sync.py` (`25` hermetic unit tests).
4. `crates/runtime/src/os.rs` standalone `write_atomic_file` unit tests (nested dirs, overwrite without `.tmp` leftovers, invalid `file_name` rejection, concurrent writers).
