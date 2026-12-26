# Waves 187-191: Native BOM-Tolerant JSON Parsing, Atomic Writes & Codemap Sync

## Scope & Stacked Train Architecture

Train 73 (`train/wave187-191-native-codemap`, Waves 187-191) hardens native Rust JSON parsing against leading UTF-8 BOMs using the shared `uncharted_core::language::strip_utf8_bom` helper and converts three remaining direct file writes to atomic temp-file/sync/rename writes via `uncharted_core::language::write_atomic_bytes`.

| Wave | Builder | Targets | Outcome |
|---|---|---|---|
| 187-188 | Neon | `crates/core/src/{tune,setup,mods,shader_preload}.rs`, `crates/cli/src/commands.rs` | Routes all 5 JSON parsing sites through `language::strip_utf8_bom` (replacing manual `strip_prefix('\u{feff}')` and unstripped `serde_json::from_str` calls) |
| 189 | Helium | `app/src/load.rs`, `crates/core/src/{cheats,prepare}.rs` | Converts `last_game`, `cheats.bin`, and `install.json` manifest writes to `language::write_atomic_bytes`, removing redundant `create_dir_all` guards where `write_atomic_bytes` already handles parent creation |
| 190 | Helium | `docs/wave187-191-native-bom-atomic-and-codemap-sync.md`, `tools/check_wave187_191_native_bom_atomic_and_codemap_sync.py`, `tests/test_wave187_191_native_bom_atomic_and_codemap_sync.py` | Documents Train 73 scope, adds pure-stdlib `--strict` auditor covering all 5 BOM sites and 3 atomic-write sites, and adds synthetic + live `unittest` suite |
| 191 | Carbon | Integration & verification | Reconciles Neon + Helium changes, verifies formatting/tests, and confirms live `--strict` checker passes |

## BOM-Tolerant JSON Sites (5)

| File | Helper | Notes |
|---|---|---|
| `crates/core/src/tune.rs` | `crate::language::strip_utf8_bom` | `parse_bench` and `parse_bench_summary` benchmark report JSON parsing (`serde_json::from_str`) |
| `crates/core/src/setup.rs` | `crate::language::strip_utf8_bom` | Replaces ad-hoc `strip_prefix('\u{feff}')` before `serde_json::from_str` |
| `crates/core/src/mods.rs` | `crate::language::strip_utf8_bom` | `ModConfig::parse` for `mods.json` |
| `crates/core/src/shader_preload.rs` | `crate::language::strip_utf8_bom` | Shader preload manifest JSON parsing |
| `crates/cli/src/commands.rs` | `uncharted_core::language::strip_utf8_bom` | CLI JSON parsing using shared core helper |

## Atomic-Write Sites (3)

| File | Site | Helper | Notes |
|---|---|---|---|
| `app/src/load.rs` | `remember_started` (`LAST_GAME`) | `uncharted_core::language::write_atomic_bytes` | Maps `uncharted_core::Error` via `std::io::Error::other`; removes redundant `fs::create_dir_all(config)?` |
| `crates/core/src/cheats.rs` | `cheats_bin` (`BBPATCH2`) | `crate::language::write_atomic_bytes` | Writes `&to_cheats_bin(&compiled.writes)` atomically; removes manual non-empty parent `create_dir_all` guard |
| `crates/core/src/prepare.rs` | `install_dir.join(MANIFEST_FILE)` (`install.json`) | `crate::language::write_atomic_bytes` | Writes `manifest.to_json().as_bytes()` atomically as the final commit marker for a prepared install |

## Verification Contract

- Checker: `python3 tools/check_wave187_191_native_bom_atomic_and_codemap_sync.py --strict --json`
- Tests: `python3 -m unittest tests/test_wave187_191_native_bom_atomic_and_codemap_sync.py`
