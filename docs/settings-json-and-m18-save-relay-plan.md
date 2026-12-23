# `settings.json` Consolidation & M18 Universal Save Relay Parity Plan

> **Refs:** `#921`, `#249`, `#250`, `#1148`  
> **Scope:** Read-only architecture and remediation plan complementing Wave Train 18 auditors (`tools/check_settings_json_and_m18_relay.py`). Does not modify `crates/core`, `app`, `crates/cli`, `android/`, or `packaging/save-relay/` directly.

---

## 1. Four-Way `settings.json` Consolidation & Atomic Writes (`#921`)

### Current Divergence

Four separate modules independently open, parse, and mutate `<config>/uncharted-universal/settings.json`:

| Module | Functions | Write Strategy | Risk / Drift |
| --- | --- | --- | --- |
| `crates/core/src/language.rs` | `read_setting` / `write_setting` | `.tmp` + `rename` | Duplicates JSON object preservation & formatting |
| `crates/core/src/launch_settings.rs` | `load_for_launch` | Read-only loader | Independent schema parsing / defaults |
| `app/src/settings_store.rs` | `read` / `save` / `set_button_prompts` | `.tmp` + `rename` | Separate writer can clobber concurrent updates |
| `app/src/settings_file.rs` | `read` / `set_extra` | Direct `fs::write(path, ...)` | **Non-atomic write risks crash truncation of `settings.json`** |

Additionally, `crates/cli/src/commands.rs` re-parses `button_prompts` strings instead of sharing `prompts::Choice::from_id`.

### Prior Wave Train Touches

- **Train 6 (`#1154`):** Updated `app/src/settings_file.rs` (launcher settings file I/O).
- **Train 7 (`#1155`):** Updated `app/src/settings_store.rs` and `crates/core/src/language.rs`.
- **Remaining gap:** Centralization into a single atomic helper in `crates/core` and replacement of direct `fs::write` in `app/src/settings_file.rs::set_extra` remain open.

### Target Consolidation Design

1. **Single atomic helper in `crates/core`:** Add a small `settings_io` / `launch_settings` read-modify-write helper providing:
   - `read_settings_object(path: &Path) -> Result<serde_json::Map<String, Value>>`
   - `update_settings_atomic<F>(path: &Path, mutate: F) -> Result<()>` writing to a sibling `.tmp` file, flushing/syncing, and atomically calling `fs::rename`.
   - Shared `button_prompts` parsing (`Choice::from_id`) re-exported from `crates/core` for both `app` and `crates/cli/src/commands.rs`.
2. **Route all callers through the single helper:**
   - Replace `app/src/settings_file.rs::set_extra` direct `fs::write` with `update_settings_atomic`.
   - Route `app/src/settings_store.rs` and `crates/core/src/language.rs` through `update_settings_atomic` and `read_settings_object`.
   - Reuse the shared `Choice::from_id` parser in `crates/cli/src/commands.rs`.
3. **Verification gate:** `tools/check_settings_json_and_m18_relay.py --strict` checks atomic `.tmp` + `rename` in `settings_file.rs`, writer consolidation count, and `Choice::from_id` reuse in `crates/cli/src/commands.rs`.

---

## 2. M18 Universal Save Relay: 3-App Topology & Multi-Slot Sync (`#249`, `#250`, `#1148`)

### 2026-12-19 `#1148` Architectural Decisions

- **3 Separate Per-Game Apps:** Uncharted 1, Uncharted 2, and Uncharted 3 ship as isolated per-game bundles/APKs rather than a single combined app. Each bundle ships **strictly one** game manifest:
  - `packaging/save-relay/uncharted-1.json`
  - `packaging/save-relay/uncharted-2.json`
  - `packaging/save-relay/uncharted-3.json`
- **Dual Role:** The bundled `iannitram/save-relay` integration serves both **save sync** (pull before Play, push after quit, conflict choice, offline play on local saves) and **resumable game-file staging** (staged follow-on `#852`).
- **Pinned Revision (`v1.0.0-rc.3`):**
  - Tag: `v1.0.0-rc.3` (`source_commit` `1bb84b888f43c531afe3181b0888098979df71cb`)
  - Upstream commit pinned in `packaging/save-relay/upstream.json` and `android/components.lock.json`: `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50`
  - Android source-build fallback: `build_from_source: true` with `cargo build --release --lib --no-default-features --features ffi --target aarch64-linux-android` (enable `ffi,http` during `#852`).
  - Defer bumping to `fe0615c7` until post-split `v1.0.0-rc.4` / `v1.0.0`.
- **iOS/iPadOS Retirement:** Per the 2026-12-16 ruling, `#251` (Stage 9.04) is closed as `not_planned` and removed from the 1.0 gate.
- **Optional `universal-libs`:** Must remain strictly optional with zero required references in `Cargo.toml`, Gradle files, or CI workflows.

### Multi-Slot Save Directory Sync (`BB_SAVEDATA_DIRS`)

- Never hardcode Slot 1 alone. With save slots (`#246`), `BB_SAVEDATA_DIRS` points at the active slot directory:
  - Slot 1: `<saves>/<game>`
  - Slots 2+: separate slot folders resolved via `crates/core/src/saves.rs` and passed by `crates/core/src/launch.rs`
- Per-game save folder isolation (`#1022`): verify `SAVEDATA01*/**`, `SAVEDATA02*/**`, and `SAVEDATA03*/**` stay isolated across the 3 app bundles.

### Android Active JNI Bridge & Legacy Retirement (`#250`, `#917`)

- **Active bridge:** `android/apk/native/save_relay_jni.c` is the active JNI binding invoked by the thin per-game APKs.
- **Legacy retirement:** `android/save_relay_bridge.{h,cpp}` is uncompiled and pending deletion/quarantine after confirming Java calls `save_relay_jni.c` exclusively.
- **License notice sync:** Update `android/LICENSES.md` from `v1.0.0-rc.2` (`961513cb`) to `v1.0.0-rc.3` (`1bb84b888f43c531afe3181b0888098979df71cb`).

### Co-Install Uniqueness (`SharedTokenProvider`)

When Uncharted 1, Uncharted 2, and Uncharted 3 APKs are co-installed on the same Android device:
- `android/apk/AndroidManifest.xml.in` must parameterize `SharedTokenProvider`'s `android:authorities` per game flavor (e.g., `${applicationId}.shared_token` or `@PACKAGE_NAME@.shared_token`), preventing `INSTALL_FAILED_CONFLICTING_PROVIDER`.
- Confirm consistent signing key requirements across U1/U2/U3 for `org.uncharted.universal.permission.READ_SHARED_TOKEN` and audit any permission collisions.

---

## 3. Automated Audit Coverage

Run the companion read-only checker:

```bash
python3 tools/check_settings_json_and_m18_relay.py --json
python3 tools/check_settings_json_and_m18_relay.py --strict
```

Checks emitted:
1. `settings_json_atomic_and_dedup_921` (`#921`)
2. `m18_save_relay_pins_and_manifests_249` (`#249`, `#1148`)
3. `android_705_token_provider_and_slots_250` (`#250`, `#249`)
