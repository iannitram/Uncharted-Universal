# Waves 107–111: Native Display, Core/CLI Dedup, and Codemap Sync

Train 57 (`train/wave107-111-native-codemap`, Waves 107–111) deduplicates native Rust display/resize monitoring, dump-folder discovery, child-process command construction, SHA-256 hashing, and `BBPATCH2` binary serialization across `crates/runtime`, `crates/core`, and `crates/cli`, then synchronizes `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, and `docs/wave-trains-status.md` with merged Trains `#1209`–`#1211` and active Train 56.

## Summary of Waves 107–111

| Wave | Owner | Scope | Key Symbols | Refs |
|---|---|---|---|---|
| 107 | Neon | `crates/runtime/src/display.rs` | `uncharted_core::aspect::resize_needs_restart`, `from_first_extent`, `observe_extent`, `parse_resolution` | `#940` |
| 108 | Neon | `crates/core/src/{prepare,setup,launch}.rs`, `crates/cli/src/commands.rs` | `prepare::env_dump_folder`, `ChildRunner::build_command`, `SHORTCUT_NAME`, `FLEET_FILE` | `#938`, `#931`, `#925` |
| 109 | Helium | `crates/core/src/{game_download,bundle,patches,cheats,render_size}.rs` | `game_download::sha256_bytes_hex`, `patches::encode_bbpatch2` | `#933` |
| 110 | Helium | `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, `docs/wave-trains-status.md` | Train 56/57 status, `#1209`–`#1211` SHAs, `Waves 102–111` | `#823`, `#824`, `#830` |
| 111 | Carbon | Adversarial review, codemap body sync, auditors & 48 unit tests | `check_wave107_109_*`, `check_wave110_111_*` | `#23` |

## Adversarial Review Notes (Carbon Wave 111)

- **Catch 1 (`docs/code-map.md` body rows):** Train 57 Wave 110 updated the top `Updated:` banner in `docs/code-map.md`, leaving the individual module table rows and `apple/vendor/` bullet stale for the Wave 102–109 helpers. Carbon patched all seven locations (`game_download.rs`, `launch.rs`, `patches.rs`, `prepare.rs`, `display.rs`, `gpu/CMakeLists.txt`, and `apple/vendor/`) to document `sha256_bytes_hex`, `ChildRunner::build_command`, `encode_bbpatch2`, `env_dump_folder`, `ResizeMonitor::observe_extent`, `option(BB_ONLINE ... OFF)` / `bbnet_configure`, and `x86_sem.h` (`bb_x86_f2i32`, `bb_x86_fcompare`, `bb_x86_carry_flags`, `BBCPU_HOOKED_MAX`, `BB_ENABLE_RECOMP_ANNOTATIONS`) while keeping every Wave 90–101 substring intact.
- **Unconditional `game_download::sha256_bytes_hex` check:** Verified `uncharted_core` compiles and passes `429` unit tests under `--no-default-features --lib` and `464` unit tests under `--all-features`, confirming `game_download` is not gated behind an optional Cargo feature.
- **Semantic parity checks:**
  - `crates/runtime/src/display.rs`: `ResizeMonitor::observe_extent` ignores `(0, 0)` both before and after latching `startup`; when `debounce_ms == 0`, the first non-zero extent latches with `needs_restart = false` and subsequent divergent extents settle immediately; backwards timestamps (`now_ms < since_ms`) do not settle early. `BB_RESOLUTION` uses `render_size::parse_resolution(&size, render_size::ParseMode::Extent)` (`<= 16_384`, accepting `'x'|'X'|'×'`), and all `display.rs` and `display_env.rs` tests pass.
  - `crates/core/src/launch.rs`: `ChildRunner::build_command` calls `host_env::apply_to_command` only when `!host.is_empty()`, matching both `ChildRunner::run` (`&[]`) and `RuntimeRunner::with_args` (`&self.host`).
- **Workspace gates verified:** `cargo fmt --all -- --check`, `cargo clippy` (`-D warnings`) on `uncharted_core --all-features`, `uncharted_runtime`, and `uncharted_cli --all-features`, full test suites on all three crates (including `header` and `display_env`), Wave 90/97/100 `--strict` auditors, `test_licence_check.py` (`28` tests), and byte-for-byte identity of `## Open-source pieces and where they fit` in `ROADMAP.md` (`6006` bytes).
- **Hygiene & scope:** `SPEC.md`, `Cargo.lock`, and `.github/workflows/` untouched; all new `.py` files are pure stdlib with SPDX + 3-line teaching guides and zero skipped tests.

## Verification Commands

- `python3 tools/check_wave107_109_runtime_display_and_core_cli_dedup.py --strict`
- `python3 tools/check_wave110_111_codemap_roadmap_and_train_sync.py --strict`
- `python3 -m unittest -v tests/test_wave107_109_runtime_display_and_core_cli_dedup.py tests/test_wave110_111_codemap_roadmap_and_train_sync.py`
