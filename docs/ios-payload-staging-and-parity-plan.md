# iOS Payload Staging & Cross-Platform Parity Plan

*Wave 5 implementation spec — Refs #858, #938, #942*

## 1. iOS Dropbox Payload Stager (`#858`)

### Mac-Hub Producer Contract (`GameAssetManifest`)
The Mac hub stages game assets into Dropbox as immutable, chunked archive bundles indexed by a JSON manifest file (`manifest.json`):

```json
{
  "schema_version": 1,
  "game": "u1",
  "title_id": "CUSA00900",
  "created_at": "2026-12-19T00:00:00Z",
  "total_bytes": 4294967296,
  "chunk_bytes": 67108864,
  "chunks": [
    {
      "index": 0,
      "filename": "u1-part-000.tar",
      "size_bytes": 67108864,
      "sha256": "<64-hex-lowercase>"
    }
  ]
}
```

Requirements:
- **`"game"` field is required** (one of `"u1"`, `"u2"`, `"u3"`) so the iOS stager binds each download strictly to the selected title directory and rejects cross-title manifests.
- **Chunked archives:** Fixed maximum chunk size (e.g., 64 MiB) keeps HTTP timeouts bounded and enables per-chunk resume without restarting multi-GB transfers.
- **Integrity:** Every chunk carries a lowercase hex `sha256` digest verified incrementally while streaming to disk before committing.
- **Atomic `.part` download & rename:**
  1. Download each chunk to `<staging_dir>/<filename>.part`.
  2. Flush and close the file handle, then verify byte count and SHA-256 against the manifest entry.
  3. On mismatch or interruption, either resume via HTTP `Range` (if the partial file matches a prefix) or delete `<filename>.part` and retry.
  4. Only after verification succeeds, atomically rename `<filename>.part` → `<filename>`.
  5. Record completed chunk indices in a local checkpoint file so interrupted sessions skip already-verified chunks.

---

## 2. `save-relay` Download C FFI & Streaming HTTP Gap (`#858`)

### Current Surface (`android/apk/native/save_relay.h`)
The C header currently exposes **9 existing save-sync functions** focused on save-bundle relay rather than large game-asset downloads. As of this wave, verify the exact declarations in `android/apk/native/save_relay.h` before extending the ABI.

### Missing Resumable Download Entry Points
To support large payload staging over the shared native relay layer without duplicating protocol logic in Swift and Kotlin, add streaming/resumable download C FFI entry points:
- `save_relay_download_manifest(...)` — fetch and parse `GameAssetManifest`, validating required `"game"` field.
- `save_relay_download_chunk(...)` — stream a single chunk to a `.part` path with `offset` (`Range`) resume, incremental SHA-256 verification, and optional progress callback.
- `save_relay_download_cancel(...)` — cooperative cancellation token for in-flight transfers.

*(Exact ABI types and ownership rules must match the existing error-code and string-freeing conventions in `android/apk/native/save_relay.h`.)*

### Jetsam OOM Risk (`URLSessionNetwork`)
Buffering full HTTP response bodies into memory via `Data()` in `URLSessionNetwork` will trigger iOS Jetsam termination on large chunks (64 MiB–multiple GiB) under foreground memory limits.
- **Required fix:** Replace full-body `dataTask` accumulation with `URLSessionDownloadTask` (or `URLSessionDataDelegate` streaming directly into an open `FileHandle` / `OutputStream` on `<filename>.part`) and compute SHA-256 via `CryptoKit.SHA256` incrementally as bytes arrive.

### OAuth PKCE Redirect Wiring (`apple/ios/Info.plist.in` & `SceneDelegate.swift`)
Dropbox OAuth PKCE requires a registered custom URL scheme callback:
1. **`apple/ios/Info.plist.in`:** Add a `CFBundleURLTypes` entry containing `CFBundleURLSchemes` with the app's Dropbox redirect scheme (e.g. `db-<APP_KEY>` or the configured bundle scheme placeholder).
2. **`apple/ios/SceneDelegate.swift`:** Implement `scene(_:openURLContexts:)` to intercept the PKCE redirect URL, validate the `state` parameter, extract `code`, and forward it to the active OAuth session coordinator.

---

## 3. Cross-Platform `Game` Metadata & `BB_GAME_DIR` Consolidation (`#938`)

### Metadata Parity (`crates/core/src/games.rs` ↔ `android/apk/src/game.rs`)
Both crates maintain game identifiers (`u1`, `u2`, `u3`) and their associated PS4 executable names (`eboot.bin`, `big2-ps4_Shipping.elf`, `big3-ps4_Shipping.elf`).
- **Drift guard:** Run `python3 tools/check_game_metadata_parity.py --strict` in CI to fail immediately if executable names or game keys diverge between `crates/core/src/games.rs` and `android/apk/src/game.rs`.
- **Consolidation path:** Long term, expose the canonical `Game` metadata table from `crates/core` (or a shared generated constant table) and delete the duplicate mapping in `android/apk/src/game.rs`.

### `BB_GAME_DIR` Lookup Unification
Unify `prepare::locate` and `setup::dump_folder` into a single resolver helper in `crates/core`:
1. Check explicit CLI / function argument if provided.
2. Check `BB_GAME_DIR` environment variable (rejecting empty/whitespace-only values and validating directory existence).
3. Fall back to platform default dump root scan.
4. Return a typed error detailing every path checked so callers share consistent diagnostics.

---

## 4. Pairing-Code & Hub Helper Deduplication (`#942`)

Consolidate duplicated pairing and host-discovery helpers into a single source of truth in `crates/core` (or the shared hub module):

- **Pairing codes:** Unify `hub::parse_pairing_code`, `setup::pairing_code`, and `commands/hub.rs::pair_plan` around one canonical parser/validator that normalizes whitespace/casing, validates code length/alphabet, and returns a structured pairing plan.
- **`device_name` sanitization/clamping:** Centralize character allowlisting, whitespace trimming, fallback naming, and maximum UTF-8/code-point clamping into one helper reused across desktop, Android, and iOS clients.
- **Steam helpers:** Consolidate `steam::user_dirs` and `steam_running` into a single platform-aware module so setup and hub commands share identical directory discovery and process detection logic.

---

## 5. Automated Verification

Run the parity checker locally or in CI:

```bash
# Report status and gaps (always exits 0)
python3 tools/check_game_metadata_parity.py

# Enforce core <-> android Game metadata parity only
python3 tools/check_game_metadata_parity.py --strict

# Enforce metadata parity AND fail while iOS OAuth / download FFI gaps remain
python3 tools/check_game_metadata_parity.py --strict-gaps

# Machine-readable JSON output
python3 tools/check_game_metadata_parity.py --json
```
