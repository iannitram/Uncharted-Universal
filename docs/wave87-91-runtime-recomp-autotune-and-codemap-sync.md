# Waves 87–91: Native Rust Recomp, Runtime Intra-Crate FFI, Auto-Tune Validation & Codemap Sync

Updated: 2026-12-22 (`train/wave87-91-runtime-codemap`, stacked atop `train/wave82-86-imported-code`)

## Scope & Sequencing

Following the imported-code train (`Waves 82–86`, PR `#1208`), Train 2 (`Waves 87–91`) completes the native Rust build/FFI/autotune deduplications across `crates/recomp`, `crates/runtime`, and `app/`, refreshes `PIPELINE.md`, `ROADMAP.md`, `docs/code-map.md`, and `docs/wave-trains-status.md`, and adds deterministic verification auditors with 48 unit tests.

## Wave Breakdown

### Wave 87 — `crates/recomp` Build Hygiene, Shared `API_VERSION` & Unix Guard Coverage (`#944`, `#946`, `#827`)

- **Target-gated `cc` build dependency (`crates/recomp/Cargo.toml`, `crates/recomp/build.rs`):** Moved `cc = "1"` from unconditional `[build-dependencies]` to `[target.'cfg(target_vendor = "apple")'.build-dependencies]` and gated the vendored C build helpers behind `#[cfg(target_vendor = "apple")]`, eliminating `cc` build-script compilation overhead on Linux, Windows, and Android builds.
- **Single `API_VERSION` source of truth (`crates/recomp/src/api_version.rs`, `crates/recomp/build.rs`, `crates/recomp/src/lib.rs`):** Extracted `pub const API_VERSION: u32 = 4;` into `src/api_version.rs` shared via `#[path = "src/api_version.rs"]` in `build.rs` and re-exported unconditionally from `src/lib.rs`, with an unconditional unit test verifying `API_VERSION` against `apple/vendor/bbcpu/src/recomp/rc.h` on every CI platform.
- **Dead env removal, CLI path expansion dedup & Unix guard tests (`crates/recomp/build.rs`, `crates/recomp/src/main.rs`, `crates/recomp/src/lib.rs`):** Removed unused `cargo:rustc-env=UU_RECOMP_LIB_DIR=...`, replaced local `expand_home_path` in `uu-recomp` with `uncharted_recomp::guard::expand_home`, and widened `pub mod guard;` to `#[cfg(unix)]` so symlink-escape and git-checkout output guards execute on both Linux and macOS CI.

### Wave 88 — `crates/runtime` Intra-Crate FFI & Dialog Termination Deduplication (`#959`)

- **Direct Rust call for `runtime_ndgi_set` (`crates/runtime/src/pad/hooks.rs`):** Removed the intra-crate `extern "C"` declaration block `mod fiber { extern "C" { pub fn runtime_ndgi_set(open: i32); } }` in `pad/hooks.rs` and routed `ndgi_open` directly to `crate::fiber::runtime_ndgi_set(i32::from(open))` on `x86_64` Linux and Windows targets, with unit tests verifying thread-local `ndgi` state transitions through `crate::fiber::runtime_ndgi_is_open()`.
- **Unified `sceInvitationDialogTerminate` lifecycle (`crates/runtime/src/services.rs`):** Replaced `invitation_term`'s direct `DIALOGS[INVITATION]` struct overwrite with `dialog_term(INVITATION)`, aligning termination status checks (`DIALOG_NOT_INITIALIZED` `0x80B8_0003`) with `plain_term` and `save_term`.

### Wave 89 — `app/src/vm/settings.rs` Benchmark Report Validation Deduplication (`#943`)

- **Shared `tune::parse_bench_summary` validation (`app/src/vm/settings.rs`, `app/src/vm/settings/tests.rs`):** Replaced raw `serde_json::Value` field reads (`r["ended"]`, `r["avg_fps"].as_f64()`) in `bench_from_reports` with `uncharted_core::tune::parse_bench_summary`, ensuring damaged reports, zero-FPS runs, and `reached_gameplay: false` runs are rejected consistently across CLI and Slint GUI auto-tune paths.

### Waves 90–91 — Codemap, Roadmap & Pipeline Refresh + Verification Auditors (`#823`, `#824`, `#830`)

- **Documentation & Status Sync (`PIPELINE.md`, `ROADMAP.md`, `docs/code-map.md`, `docs/wave-trains-status.md`):** Updated `PIPELINE.md`, `ROADMAP.md` (preserving `## Open-source pieces and where they fit` verbatim), `docs/code-map.md`, and `docs/wave-trains-status.md` to record merged PRs `#1201`–`#1203`, `#1207`, and stacked wave trains `#1208` (`Waves 82–86`) and `#1209` (`Waves 87–91`), plus newly added modules (`x86_sem.h`, `bbrecomp_elf64.h`, `crates/runtime/src/errno.rs`, `crates/recomp/src/api_version.rs`).
- **Deterministic Auditors & 48 Unit Tests:** Added `tools/check_wave87_89_recomp_runtime_and_settings_dedup.py` (`tests/test_wave87_89_recomp_runtime_and_settings_dedup.py`, 24 tests) and `tools/check_wave90_91_codemap_roadmap_and_pipeline_sync.py` (`tests/test_wave90_91_codemap_roadmap_and_pipeline_sync.py`, 24 tests).
