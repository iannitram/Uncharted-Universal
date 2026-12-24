# Waves 127–131: Native Patches, Runtime & UserDir Dedup + Codemap Sync

Train 61 (`train/wave127-131-native-codemap`, stacked on Train 60 `train/wave122-126-imported-code` and open `#1214` / `#1215` over `main` @ `eb28ed5ab32c`) deduplicates three native Rust helpers across `uncharted_core`, `uncharted_cli`, and `uncharted-app`, fixes packaged runtime and `BB_USER_DIR` edge cases, and synchronizes all documentation and static auditors.

## Scope by Wave

| Wave | Issues | Summary | Key Files |
| --- | --- | --- | --- |
| 127 | `#938` | Single-BOM `strip_prefix('\u{feff}')` in `setup::read_patch_selection`; `commands::read_selection` delegates to core | `crates/core/src/setup.rs`, `crates/cli/src/commands.rs` |
| 128 | `#911`, `#803`, `#639` | Shared `launch::beside_exe` and `launch::resolve_runtime_program` with packaged `bin/uncharted-run[.exe]` discovery | `crates/core/src/launch.rs`, `crates/cli/src/commands.rs`, `app/src/pages_io.rs` |
| 129 | `#670` | Shared `saves::resolve_user_dir_with_override` trimming `BB_USER_DIR` and falling back on blank/whitespace | `crates/core/src/saves.rs`, `app/src/load.rs`, `crates/cli/src/commands/hub.rs`, `crates/cli/src/commands.rs` |
| 130 | `#823`, `#824`, `#830` | Codemap, roadmap, pipeline, and wave-trains-status sync for `#1212`–`#1215` and Trains 60–61 | `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, `docs/wave-trains-status.md` |
| 131 | `#823`, `#824`, `#830` | Carbon reconciliation, unit tests, stdlib auditors, and 48 hermetic unittest checks | `docs/wave127-131-*.md`, `tools/check_wave127_*.py`, `tools/check_wave130_*.py`, `tests/test_wave127_*.py`, `tests/test_wave130_*.py` |

## Wave 127–129 Fixes & Invariants

1. **Single UTF-8 BOM hardening (`#938`):** `setup::read_patch_selection` now calls `text.strip_prefix('\u{feff}').unwrap_or(&text)` instead of `trim_start_matches('\u{feff}')`, so malformed double-BOM inputs return `Error::Patch`. `commands::read_selection` delegates directly to `uncharted_core::setup::read_patch_selection` without local `serde_json::from_str` duplication.
2. **Packaged runtime discovery (`#911`, `#803`, `#639`):** `launch::resolve_runtime_program(exe, os)` checks `dir.join("bin").join(bin_name).is_file()` on Windows (`uncharted-run.exe`) and Linux (`uncharted-run`), falling back to `launch::beside_exe(exe, "uncharted-run")`. Both `crates/cli/src/commands.rs` (`resolve_runtime`, `beside`) and `app/src/pages_io.rs` (`probe_path`, `cli_path`) delegate to these shared helpers.
3. **Trimmed `BB_USER_DIR` unification (`#670`):** `saves::resolve_user_dir_with_override(os, vars, install, lookup)` trims `BB_USER_DIR` and only overrides `saves::user_dir` when non-empty. `app/src/load.rs::user_dir`, `crates/cli/src/commands/hub.rs::install_pulled_preserving_saves`, and both `update` and `play_plan` in `crates/cli/src/commands.rs` now delegate to it, preventing whitespace-only values from creating a literal `"   "` directory.

## Carbon Reconciliation Notes

- Restored the exact `Waves 71–101` banner token in `docs/code-map.md` line 3 so `tools/check_wave100_101_codemap_roadmap_and_train_sync.py --strict` stays green.
- Replaced the two remaining raw `BB_USER_DIR` blocks in `crates/cli/src/commands.rs` (`update` and `play_plan`) with `saves::resolve_user_dir_with_override`.
- Fixed `crates/core/src/saves.rs` `resolve_user_dir_with_override_tests` to construct `Vars` via `Vars::from_lookup(Os::Linux, ...)` (since `Vars` has no `Default`/`set` and rejects `Os::Android` in `from_lookup`).
- Added CLI unit tests `play_plan_trims_bb_user_dir_and_falls_back_on_whitespace` and `hub_install_pulled_preserving_saves_falls_back_on_whitespace_bb_user_dir` in `crates/cli/src/commands/tests.rs`.
- Applied `rustfmt --edition 2021` across the touched Rust files.

## Verification

- `cargo test --offline -p uncharted_core -p uncharted_cli -p uncharted_runtime` (including `tests/header.rs` C ABI check).
- `cargo clippy --offline -p uncharted_core -p uncharted_cli -p uncharted_runtime --all-targets -- -D warnings`.
- `python3 -m unittest tests/test_wave127_129_native_patches_runtime_and_userdir_dedup.py tests/test_wave130_131_codemap_roadmap_and_train_sync.py`.
- All prior `tools/check_wave100_101_*.py` through `tools/check_wave120_121_*.py --strict`.
