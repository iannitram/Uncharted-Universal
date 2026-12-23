# Waves 87–91: Native Recomp, Runtime Intra-FFI, Settings Auto-Tune & Codemap/Roadmap Sync

## Scope & Train Baseline

Stacked directly on top of merged `#1207` (`54936347f26e`, Waves 78–79 & 81) and merged `#1208` (`e3a0354e3f44`, Train 1 Waves 82–86 imported `bbrecomp.c`, `bbcpu` `interp.c`, `shadps4` `BufferCache::SideQueue::SubmitCopy`, and `gpu/CMakeLists.txt` deduplication), Train 2 (`Waves 87–91`) completes the 10-wave swarm across native Rust hygiene and repository-wide codemap/roadmap synchronization.

## Wave 87 — `crates/recomp` Build Gating, Shared `API_VERSION` & Unix `guard` (`#944`, `#946`, `#827`)

- **`crates/recomp/Cargo.toml` (`#944`):** Moved `cc = "1"` under `[target.'cfg(target_vendor = "apple")'.build-dependencies]` so Linux and Windows builds do not compile `cc` while keeping `Cargo.lock` byte-identical for `--locked` CI runs.
- **`crates/recomp/src/api_version.rs` & `crates/recomp/build.rs` (`#946`):** Consolidated `pub const API_VERSION: u32 = 4;` into `src/api_version.rs` shared by `build.rs` and `src/lib.rs`, gated all Apple C compilation helpers behind `#[cfg(target_vendor = "apple")]`, and removed dead `cargo:rustc-env=UU_RECOMP_LIB_DIR=`.
- **`crates/recomp/src/lib.rs` & `crates/recomp/src/main.rs` (`#946`, `#827`):** Exported `API_VERSION` unconditionally (with `api_version_matches_vendored_bbcpu_rc_header`), widened `pub mod guard;` to `#[cfg(unix)]` so all 8 `guard.rs` unit tests run on Linux and macOS CI, and replaced `main.rs`'s duplicate `expand_home_path` with `uncharted_recomp::guard::expand_home`.

## Wave 88 — `crates/runtime` Intra-Crate FFI & Dialog Teardown Deduplication (`#959`)

- **`crates/runtime/src/pad/hooks.rs`:** Removed the intra-crate `extern "C" { pub fn runtime_ndgi_set(open: i32); }` roundtrip and routed `ndgi_open` directly to `crate::fiber::runtime_ndgi_set(i32::from(open))` on `x86_64` Linux/Windows, covered by `ndgi_open_toggles_thread_local_fiber_flag_directly`.
- **`crates/runtime/src/services.rs`:** Replaced `invitation_term`'s direct `lock(&DIALOGS)[INVITATION]` struct assignment with `let _ = dialog_term(INVITATION); 0`, eliminating boundary duplication flagged by `tools/check_runtime_intra_ffi.py` while preserving the `0` teardown contract when `InvitationDialog` was never initialized.

## Wave 89 — Launcher Settings Benchmark Report Validation (`#943`)

- **`app/src/vm/settings.rs` & `app/src/vm/settings/tests.rs`:** Routed `bench_from_reports` through `uncharted_core::tune::parse_bench_summary` instead of ad-hoc JSON key extraction, rejecting damaged, zero-FPS, `reached_gameplay: false`, `"no_gameplay"`, and `"crash"` reports in `benchmarks_match_their_card`.

## Wave 90 — Codemap, Roadmap & Pipeline Synchronization (`#823`, `#824`, `#830`)

- **`docs/code-map.md`:** Added `crates/recomp/src/api_version.rs` (`333` production source files), updated `crates/recomp`, `crates/runtime/src/{pad/hooks.rs,services.rs}`, `app/src/vm/settings.rs`, `Wave 71–91 verification suites`, and Section 3 vendor summaries (`SideQueue::SubmitCopy` `#967`, `bbrecomp.c`/`interp.c` `#928`/`#929`).
- **`ROADMAP.md`, `PIPELINE.md` & `docs/wave-trains-status.md`:** Synced status through merged `#1207`/`#1208` and Waves 82–91 while preserving `## Open-source pieces and where they fit` and all `2026-12-16` owner rulings byte-for-byte.

## Wave 91 — Adversarial Verification Suites (`48` Unit Tests)

- **`tools/check_wave87_89_recomp_runtime_and_settings_dedup.py`** + **`tests/test_wave87_89_recomp_runtime_and_settings_dedup.py`** (`24` tests).
- **`tools/check_wave90_91_codemap_roadmap_and_pipeline_sync.py`** + **`tests/test_wave90_91_codemap_roadmap_and_pipeline_sync.py`** (`24` tests).
