# Train 75 / Waves 197–201: Native Rust BOM Stripping & Atomic I/O Hardening

Follows Train 73 (`#1230`) by routing the remaining native Rust metadata/table readers through `language::strip_utf8_bom` and converting report exports, guest argv files, and AOT pipeline output artifacts to `language::write_atomic_bytes`.

## Hardened Sites

| File | Scope | Hardening |
|---|---|---|
| `crates/core/src/update.rs` | `LINUX_BUILD_FILE` (`read_build_stamp`) | Strips leading UTF-8 BOM via `crate::language::strip_utf8_bom` before trimming. |
| `crates/core/src/logs.rs` | `WHERE_FILE` (`parse_where`), `create_report`, `write_redacted` | Routes `parse_where` through `crate::language::strip_utf8_bom`; writes redacted logs and report JSON files atomically via `crate::language::write_atomic_bytes`. |
| `crates/core/src/launch.rs` | `WHERE_FILE` (`Session::env`), `write_guest_argv` | Strips UTF-8 BOM from `where.json` before `chapter_env`; writes guest argv files atomically via `crate::language::write_atomic_bytes`. |
| `crates/recomp/src/pipeline.rs` | `functions.tsv`, `slots.tsv`, `claim_output`, pipeline artifact writer | Strips UTF-8 BOM on `functions.tsv` and `slots.tsv` in `imports_tsv` and `run_with_render_patch`; writes `.uu-recomp` marker and generated pipeline outputs via `uncharted_core::language::write_atomic_bytes`. |

## Deferred Large Doc Syncs

Syncing `docs/code-map.md`, `ROADMAP.md`, and `docs/wave-trains-status.md` (>80 KB each) is intentionally deferred from this stacked PR and can be performed in a follow-up local sync once Trains 72–75 land on `main`.

## Verification

1. Strict audit: `python3 tools/check_wave197_201_native_bom_atomic_and_codemap_sync.py --strict`.
2. Python unit tests: `python3 -m unittest tests/test_wave197_201_native_bom_atomic_and_codemap_sync.py`.
3. Rust unit tests: `cargo test -p uncharted_core --lib -- update:: logs:: launch::` (and macOS/iOS CI `apple-recomp` jobs verify `crates/recomp/src/pipeline.rs`, which is gated on `all(target_os = "macos", target_arch = "aarch64")`).
