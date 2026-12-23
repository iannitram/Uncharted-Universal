# Waves 97-101: Native Runtime Intra-FFI, Core/CLI Deduplication & Codemap/Roadmap Sync

## Scope & Stacked Train Architecture

Stacked atop Train 54 (`train/wave92-96-imported-code`, Waves 92-96 imported `bbcpu`, `bloodborne-recomp`, and `shadps4` implementation), Train 55 (`train/wave97-101-native-codemap`, Waves 97-101) deduplicates native Rust runtime, core, and CLI subsystems and synchronizes the repository codemap and roadmaps.

| Wave | Builder | Targets | Issues | Outcome |
|---|---|---|---|---|
| 97 | Neon | `crates/runtime/src/{benchmark_run.rs,pad/host.rs,trophy.rs}` | `#959` | Adds safe `benchmark_run::current_pad()` eliminating raw-pointer `uncharted_benchmark_pad` FFI in `pad/host.rs`, and routes unbound `trophy::Bound::user_dir()` directly to `crate::file::user_dir()` with zero `cbindgen` header drift |
| 98 | Neon | `crates/core/src/hub.rs`, `crates/cli/src/{commands.rs,commands/hub.rs}` | `#942` | Consolidates pairing-code parsing onto `uncharted_core::setup::pairing_code` (removing duplicate `#[cfg(not(feature = "hub"))]` CLI parser) and delegates `commands::{user_dirs,steam_running}` to `setup::{steam_users,steam_running}` |
| 99 | Helium | `crates/core/src/{saves,backup,update}.rs` | `#941` | Extracts `saves::synced_files_matching` and `saves::synced_files`, eliminating duplicate recursive save-root directory walkers in `backup.rs` and `update.rs` while preserving explicit `saves::is_synced` predicates |
| 100 | Helium | `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, `docs/wave-trains-status.md` | `#823`, `#824`, `#830` | Synchronizes codemap, roadmap (preserving `## Open-source pieces and where they fit` byte-for-byte), pipeline, and wave-train status ledger through Waves 92-101 |
| 101 | Carbon | `tools/check_wave97_99_*.py`, `tools/check_wave100_101_*.py`, `tests/test_wave97_99_*.py`, `tests/test_wave100_101_*.py` | `#959`, `#942`, `#941`, `#823`, `#824`, `#830` | Adversarial review, `rustfmt`/`clippy`/`cargo test`/`cbindgen` header verification, 2 `--strict` stdlib auditors, and 48 unit tests |

## Carbon Adversarial Findings Resolved Before Push

1. **Cross-wave `saves::is_synced(` token contract (`test_wave40` & `test_wave72`):** Passing `|rel| saves::is_synced(game, rel)` into `saves::synced_files_matching(save_root, ...)` removes both recursive directory-traversal clones (`fn copy_synced` and `fn count_synced`) while keeping live `saves::is_synced(` calls at both sites.
2. **Zero `uncharted_runtime.h` ABI drift:** Verified via `cargo test -p uncharted_runtime --test header` that keeping `pub unsafe extern "C" fn uncharted_benchmark_pad` and `pub extern "C" fn runtime_trophy_bind` intact preserves C probe link compatibility while eliminating intra-crate FFI overhead.
3. **Wave 90-91 codemap/pipeline token preservation:** Verified all `CODEMAP_TOKENS`, `ROADMAP_LICENCE_ROWS`, `PIPELINE_TOKENS`, and `STATUS_LEDGER_TOKENS` remain intact alongside Waves 92-101 entries.
