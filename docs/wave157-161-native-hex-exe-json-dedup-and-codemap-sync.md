# Waves 157–161: Native Hex, Exe, JSON Dedup & Codemap Sync

Train 67 (`train/wave157-161-native-codemap`, stacked atop `#1223` Train 66 `train/wave152-156-imported-code` @ `1b2f54f64f9d`) consolidates duplicated optional-prefix hexadecimal parsers, target-OS sibling executable path resolution, and UTF-8 BOM-tolerant atomic JSON persistence across `crates/core`, `crates/recomp`, `crates/cli`, `crates/runtime`, and `app/`, keeps every workspace target warning-free under `rustc 1.101.0`, and synchronizes `docs/code-map.md`, `ROADMAP.md`, `PIPELINE.md`, and `docs/wave-trains-status.md` across Trains 66–67 (`Waves 152–161`).

## Wave Summary

| Wave | Owner | Issues | Scope |
| --- | --- | --- | --- |
| 157 | Neon-67 | `#933`, `#929` | `game_download::{parse_hex_u64,parse_hex_u32}`, `cheats::parse` offset delegation to `parse_prefixed_hex_u64`, and `crates/recomp/src/pipeline.rs::hex` delegation |
| 158 | Neon-67 | `#911`, `#921`, `#857` | `launch::beside_exe_for_os` shared by `crates/cli/src/setup.rs::app_exe`, and `app/src/pages_io.rs` `read_reports`/`load_cache`/`save_cache` routed through `language::{read_existing_json_object,write_json_object}` |
| 159 | Helium-67 | `#173`, `#127`, `#959` | `crates/runtime/src/benchmark.rs::normalize_mask` (`parse_prefixed_hex_u64` + unsigned decimal digits) and `crates/runtime/src/thread.rs::parse_guest_mxcsr` (`parse_hex_u32`) |
| 160 | Helium-67 | `#823`, `#824`, `#830` | Sync `docs/code-map.md`, `ROADMAP.md` (`6,006`-byte licence section untouched), `PIPELINE.md`, and `docs/wave-trains-status.md` for Trains 66–67 |
| 161 | Carbon-67 | `#823`, `#911`, `#933` | Adversarial review fixes (preserving `beside_exe` Windows `EXE_SUFFIX` fallback, rejecting `"0x0x..."` and `"+32"` across hex/mask parsers) plus strict auditors and 50 unit tests |

## Carbon-67 Adversarial Findings & Fixes

- **Repeated `"0x0x..."` and signed `"+..."` hex rejection (`#933`, `#929`, `#127`):** `crates/recomp/src/pipeline.rs::hex` previously used `trim_start_matches("0x")`, which stripped repeated `"0x0x1000"` prefixes and passed signed `"+1000"` to `u64::from_str_radix`, while `cheats.rs` and `thread::parse_guest_mxcsr` accepted `"0x+10"` / `"0x+9fc0"`. `game_download::{parse_hex_u64,parse_hex_u32}` strip at most one `0x`/`0X` prefix and require ASCII hex digits on every nibble.
- **Cross-OS `beside_exe_for_os` without Windows CI regression (`#911`):** `launch::resolve_runtime_program(&exe, Os::Mac)` falls back to `beside_exe(exe, "uncharted-run")` using the host `EXE_SUFFIX`. Keeping `beside_exe` host-scoped while adding `beside_exe_for_os(exe, name, os)` deduplicates `crates/cli/src/setup.rs::app_exe` without breaking `windows-latest` CI.
- **BOM-safe & durable `tune.json` / `benchmark.json` persistence (`#921`, `#857`, `#173`):** `app/src/pages_io.rs` now reads `benchmark.json` and `tune.json` via `language::read_existing_json_object` and writes `tune.json` via `language::write_json_object` (`create_new` unique sibling temp + `sync_all` + atomic rename), while `benchmark::normalize_mask` rejects leading `+` on decimal bitmasks (`"+32"`).

## Verification Gates

1. `cargo fmt --all --check` and `cargo clippy --workspace --all-targets --all-features -- -D warnings` under `rustc 1.101.0` (plus `RUSTFLAGS="--cfg uncharted_loader"` on `uncharted_runtime`).
2. `cargo test --workspace --exclude uncharted-app --all-features` and `cargo test -p uncharted-app pages_io` (`1,300` passing Rust tests).
3. `python3 tools/check_wave157_159_native_hex_exe_and_json_dedup.py --strict` and `python3 tools/check_wave160_161_codemap_roadmap_and_train_sync.py --strict` (`50` hermetic Python unit tests).
