<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
# Tech-Debt Extraction Plan (Wave 5)

- **Train / Branch:** Wave Train 8 (`swarm/wave38-roadmap-build-train`, stacked on `swarm/wave37-roadmap-build-train` / PR `#1155`)
- **Tracked Issues:** `#933`, `#937`, `#938`, `#940`, `#943`
- **Parity Guards:** [`tests/test_wave38_parity_guards.py`](../tests/test_wave38_parity_guards.py)

This document defines the scoped, non-breaking extraction plan for duplicated helpers across `crates/core`, `crates/runtime`, `app`, `gpu/shim`, and `android/apk`. No production Rust or C++ code is mutated in Train 8; each section specifies the canonical target module, duplicate call sites, safe migration sequence, and test invariants for follow-up PRs.

---

## 1. Hashing, Hex, `BBPATCH2`, and Path-Safety Helpers (`#933`)

### Duplicate Sites
- **`BBPATCH2` serialization:**
  - `crates/core/src/cheats.rs:314-325` (`pub fn to_cheats_bin(writes: &[ByteWrite]) -> Vec<u8>`)
  - `crates/core/src/patches.rs:609-620` (`to_patches_bin`)
  - Difference: `base` (`0` vs `EBOOT_BASE`).
- **Hex validation & encoding/decoding:**
  - `is_sha256_hex`: duplicated across `crates/core/src/cheats.rs:365`, `crates/core/src/bundle.rs:468`, `crates/core/src/game_download.rs:284`, `crates/core/src/hub_android.rs:80` (and a fifth copy noted in `#933`).
  - `decode_hex`: `crates/core/src/cheats.rs:372`, `crates/core/src/patches.rs:394`.
  - `hex(&[u8])`: `crates/core/src/prepare.rs:1053`, `crates/core/src/hub.rs:1504`.
- **SHA-256 / SHA-1 engines & file hashing:**
  - `crates/core/src/bundle.rs:476` (`pub(crate) fn sha256_hex(bytes: &[u8]) -> String`) — hand-rolled SHA-256.
  - `crates/core/src/game_download.rs:729` (`pub(crate) struct Sha256`) — second hand-rolled SHA-256; streams 64 KiB chunks.
  - `crates/core/src/prepare.rs:1222` — hand-rolled SHA-1.
  - `crates/core/src/hub.rs:1489` (`fn hash_file`) — streams `DATA_CHUNK` via `sha2` crate (`crates/core/Cargo.toml:38`, currently optional under `hub`).
  - `crates/core/src/hub_android.rs:121-131` (`pub fn sha256_file`) — reads entire file into memory via `std::fs::read` (OOM risk on large APKs).
- **Path-safety validators (divergent rules):**
  - `regular_file_in_tree` (3 copies).
  - `bundle::is_forbidden` (allows `.part` and DOS reserved names like `CON`).
  - `hub::safe_transfer_path` (forbids non-ASCII and DOS device names).
  - `game_download::is_safe_relative_path` (forbids `.part`).

### Target Canonical Modules
- `crates/core/src/patches.rs`: add `pub(crate) fn to_bin_with_base(base: u64, writes: &[ByteWrite]) -> Vec<u8>`.
- `crates/core/src/hash_util.rs` (new `pub(crate)` module): single `sha256_hex`, streaming `sha256_file`, `is_sha256_hex`, `decode_hex`, `hex_encode`.
- `crates/core/src/path_safety.rs` (new `pub(crate)` module): single `regular_file_in_tree` and layered relative-path validator with explicit flags for `.part`, non-ASCII, and DOS reserved names.

### Safe Migration Sequence
1. Introduce `patches::to_bin_with_base` and route `to_cheats_bin` (`base = 0`) and `to_patches_bin` (`base = EBOOT_BASE`) through it; assert byte-identical output.
2. Add `hash_util.rs` and `path_safety.rs` with unit tests covering empty input, uppercase/invalid hex, large streaming files, `.part`, `CON`/`NUL`, and traversal (`..`).
3. Promote `sha2` to an unconditional dependency in `crates/core/Cargo.toml` (if crate policy allows) and replace `bundle::sha256_hex` and `game_download::Sha256`.
4. Migrate `hub_android::sha256_file` to streaming `hash_util::sha256_file` to eliminate full-APK buffering.
5. Reconcile `is_forbidden`, `safe_transfer_path`, and `is_safe_relative_path` behind explicit policy parameters in `path_safety.rs`.

### Test Invariants
- `BBPATCH2` header layout (`magic`, `base`, `count`, then little-endian `u64` `(offset, length, bytes)` per write) remains byte-identical for both `cheats.bin` and `patches.bin`.
- Streaming `sha256_file` produces identical lowercase 64-hex digests as in-memory `sha256_hex` with bounded buffer size.
- Path validator explicitly preserves per-caller policies (`.part`, ASCII, DOS device names) without silently relaxing any existing restriction.

---

## 2. `BB_PAD_FILE` Token Table & `playtest::run_route` (`#937`)

### Duplicate Sites
- `crates/core/src/playtest.rs:23-24`: `const PAD_BUTTON_TOKENS: &[&str]` (plus `validate_pad_tokens`).
- `crates/runtime/src/pad/read.rs:790`: `const NAMES: [(&str, u32); 16]` (parsed by `read_inject`).
- `crates/core/src/playtest.rs:900`: `pub fn run_route(...)` and `PlaytestHost` (>400 lines) — zero production callers in `crates/cli/src/commands.rs:1188,1209` or `app/`.

### Target Canonical Module
- Export a single canonical `BB_PAD_FILE` button-token slice from `crates/core` (or a shared data module imported by `crates/runtime/src/pad/read.rs`).

### Safe Migration Sequence
1. Verify exact 1:1 parity between `playtest::PAD_BUTTON_TOKENS` and `crates/runtime/src/pad/read.rs::NAMES`.
2. Add a cross-crate parity test (or shared constant) ensuring any runtime token rename/addition is validated immediately.
3. Decide whether `crates/cli/src/commands.rs` should execute `playtest::run_route` directly or whether the unused `PlaytestHost` scaffolding should be gated behind `#[cfg(test)]` / trimmed.

### Test Invariants
- Every token accepted by `validate_pad_tokens` exists in `read_inject`'s `NAMES` table and vice versa.
- `Route::from_json` and `BuildReport::from_json` contracts used by `crates/cli` remain unchanged.

---

## 3. `BB_GAME_DIR` Lookup, `Game` Metadata, and ELF64/SELF Parsing (`#938`)

### Duplicate Sites
- **`BB_GAME_DIR` lookup:**
  - `crates/core/src/prepare.rs:597-617` (`pub fn locate(game: Game, env: impl Fn(&str) -> Option<String>)`)
  - `crates/core/src/setup.rs:84-95` (`dump_folder`)
  - `app/src/load.rs:49` (pass-through `dump_dir` wrapper)
- **`Game` metadata:**
  - `crates/core/src/games.rs` (`Game::{ALL, key, from_key, executable}`)
  - `android/apk/src/game.rs:15-75` (`AndroidGame`) — duplicates `"u1"`, `"u2"`, `"u3"`, `"eboot.bin"`, `"big2-ps4_Shipping.elf"`, `"big3-ps4_Shipping.elf"` because `android/apk` is a standalone workspace.
- **ELF64/SELF & SCE dynamic-table parsing:**
  - `crates/core/src/prepare.rs:753-838` (`Dynamic::read`)
  - `crates/core/src/link.rs:408-544` (`Module::read`)
  - `crates/core/src/patches.rs:517-583` (`eboot_segments` — unused outside unit tests; subtracts `EBOOT_BASE` from `vaddr` and rejects vaddr-0 images)
  - `crates/core/src/dump.rs:35-50` (`self_is_plain` — duplicates SELF entry flags `0x800`, `0x2 | 0x8` from `prepare::load_image`)

### Target Canonical Modules
- `crates/core/src/prepare.rs`: canonical `locate()` called by `setup::dump_folder`.
- Shared zero-dependency game-metadata constants (or CI-checked TOML/JSON manifest) referenced by both `crates/core/src/games.rs` and `android/apk/src/game.rs`.
- `crates/core/src/elf_sce.rs` (new `pub(crate)` module): shared `PT_DYNAMIC`, `PT_SCE_DYNLIBDATA`, `DT_SCE_JMPREL`, `DT_SCE_RELA`, and SELF plain-segment flag helper (`0x800`, `0x2 | 0x8`).

### Safe Migration Sequence
1. Delegate `setup::dump_folder` to `prepare::locate` (keeping `BB_GAME_DIR_U1..3` -> `BB_GAME_DIR` precedence identical).
2. Add a parity test asserting `games.rs` and `android/apk/src/game.rs` share identical keys (`u1`, `u2`, `u3`) and executable names.
3. Extract shared SELF plain-segment check for `dump::self_is_plain` and `prepare::load_image`.
4. Extract shared SCE dynamic-table reader for `prepare::Dynamic::read` and `link::Module::read`; remove or align unused `patches::eboot_segments` with `ProgramHeader` bounds.

### Test Invariants
- Game-directory env precedence remains `BB_GAME_DIR_U{1,2,3}` before `BB_GAME_DIR`.
- Desktop and Android executable names remain strictly synchronized.
- SELF plain-segment detection preserves flags `0x800` and `0x2 | 0x8`.

---

## 4. M21 Display Patching, `ResizeMonitor`, and C ABI Exports (`#940`)

### Duplicate Sites
- **Binary display/budget/movie patchers:**
  - `crates/core/src/render_size.rs` (`resolution_patch`, `table_entry`, `deck_720p_patches`; moves heap `0x85` to context 5 for 4K; handles REX.B `0x41`).
  - `crates/runtime/src/display.rs` (`patch_block`, `grow_budget`, `movie_slots`, `patch`; patches float aspect `0x3fe38e39`; handles `BB_GAME_TEX_MB`).
  - `render_size.rs` also has two `WxH` parsers: `parse_size` (`:120`) vs `game_res_env` (`:754`).
- **Aspect / safe-area / resize logic (4 copies):**
  - `crates/core/src/aspect.rs:152` (`resize_needs_restart`, `fov`, `fit_rect`, `safe_area`)
  - `crates/runtime/src/display.rs:493-643` (`RESIZE_DEBOUNCE_MS`, `resize_needs_restart`, `ResizeState`, `ResizeMonitor`, and C ABI exports `uncharted_runtime_display_fov`, `uncharted_runtime_movie_fit_rect`, `uncharted_runtime_resize_needs_restart`, `uncharted_runtime_safe_area`) — zero non-test callers.
  - `gpu/shim/bbgpu.cpp:219-277` & `gpu/shim/bbport_resize.h:8-104` (`bbgpu_fov_scale`, `bbgpu_movie_fit_rect`, `bbgpu_safe_area`, `bbgpu_notify_resize` / `BbResizeTracker`; PR `#640` updated baseline semantics in C++ only).
  - `android/apk/src/display.rs:93,359-439` (`render_size`, `fit_rect`, `safe_area`, `movie_fit_rect`, `fov`, `RESIZE_DEBOUNCE_MS`, `resize_needs_restart`).

### Target Canonical Modules
- `crates/core/src/aspect.rs`: single source of truth for FOV, fit-rect, safe-area, and `resize_needs_restart`.
- Single `WxH` parser in `crates/core/src/render_size.rs`.
- Explicit decision boundary between `uncharted_runtime_*` C ABI exports and `gpu/shim/bbgpu.cpp` (either route C++ through the C ABI header or retire unused Rust exports and document `#640` baseline semantics in one place).

### Safe Migration Sequence
1. Delegate `crates/runtime/src/display.rs::resize_needs_restart` (`:534`) to `uncharted_core::aspect::resize_needs_restart`.
2. Reconcile `render_size::parse_size` and `render_size::game_res_env`.
3. Align `ResizeMonitor` baseline semantics with PR `#640` (`BbResizeTracker::ObserveExtent`) before wiring or retiring C ABI exports.
4. Unify the display/budget/movie binary pattern table between `render_size.rs` and `runtime/src/display.rs`.
5. Plan Android reuse of `uncharted_core::aspect` once workspace boundaries allow (or maintain a static parity test across `aspect.rs` and `android/apk/src/display.rs`).

### Test Invariants
- `aspect::resize_needs_restart` returns identical results from `core`, `runtime`, and `android/apk`.
- PR `#640` startup-swapchain baseline behavior is preserved and never regresses on window resize.

---

## 5. `tune::*` vs `app/src/vm/settings.rs` Benchmark Parsing (`#943`)

### Duplicate Sites
- `crates/core/src/tune.rs:364` (`pub fn bench_from`), `:391` (`pub fn cards_from`), `:428-559` (`pub fn pick` — legacy pre-`#147` picker whose `anti_aliasing` and `frame_generation` are overwritten by `pick_for`). Zero callers outside `crates/core/tests/bench.rs`.
- `app/src/vm/settings.rs:201-223` (`pub fn bench_from_reports(report: &HardwareReport, reports: &[Value]) -> Bench`) — re-implements raw `serde_json::Value` parsing without `tune::parse_bench`'s validation (game match, finite positive `avg_fps`, required `frame_ms`/`seconds`/`vram` fields).
- `app/src/vm/settings.rs:297` (`upscaler_label`) — maintains `"fsr411"` and `"xess"` arms never offered by `core::tune::upscalers`.

### Target Canonical Module
- `crates/core/src/tune.rs`: `parse_bench` (extended with matched settings fields needed by `bench_from_reports`) and `pick_for`.

### Safe Migration Sequence
1. Extend `BenchReport` in `crates/core/src/tune.rs` with the three matched settings fields needed by `app/src/vm/settings.rs::bench_from_reports`.
2. Route `bench_from_reports` through `tune::parse_bench` so corrupt, `NaN`, or wrong-game benchmark JSON is rejected uniformly.
3. Migrate remaining `crates/core/tests/bench.rs` cases to `HardwareReport` / `pick_for`, then remove legacy `bench_from`, `cards_from`, and `pick`.
4. Remove unreachable `"fsr411"` / `"xess"` UI label branches in `upscaler_label`, or expose them intentionally from `core::tune::upscalers`.

### Test Invariants
- `bench_from_reports` rejects negative, zero, `NaN`, or non-finite `avg_fps` and mismatched `game` entries.
- Every arm in `app/src/vm/settings.rs::upscaler_label` corresponds to a reachable option in `core::tune`.
