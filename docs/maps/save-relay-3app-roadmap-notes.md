# Roadmap Revision Notes: `save-relay` & 3-App Split (U1 / U2 / U3)

> **Non-destructive companion to `ROADMAP.md`.**
> Created because `ROADMAP.md` (87 KB) could not be safely edited in place without risking truncation in a remote-only session. Fold these verified amendments into `ROADMAP.md` during the next local full-file edit.
>
> **Companion file:** `docs/maps/save-relay-3app-codemap-notes.md`
> **Audit baseline (2026-12-19):** `Uncharted-Universal` `b9e9184e`, [save-relay](https://github.com/iannitram/save-relay) `fe0615c7` (pinned `a6ce1ee9` / [v1.0.0-rc.3](https://github.com/iannitram/save-relay/releases/tag/v1.0.0-rc.3)), [universal-libs](https://github.com/iannitram/universal-libs) `b9766eba` (optional).

---

## Architecture Amendment (2026-12-19)

1. **Three Separate Apps (Uncharted 1, Uncharted 2, Uncharted 3):**
   - Each game ships as its own independently installable, balanceable app (`uncharted-1`, `uncharted-2`, `uncharted-3`) across all active platforms (Windows, Linux/SteamOS, macOS Apple silicon, Android 1.x).
   - Shared engine/runtime/launcher code stays in one repository workspace (`crates/core`, `crates/runtime`, `crates/cli`, `app/`, `android/apk/`), parameterized at build/package time by game identity, bundle/package ID, save folder, and manifest (`packaging/save-relay/uncharted-{1..3}.json`).
2. **`save-relay` Is Mandatory in All Three Apps (Save Sync + Installer Platform):**
   - **Single source-of-truth pin:** Hold `packaging/save-relay/upstream.json` at `a6ce1ee9` / `v1.0.0-rc.3` (`1bb84b88`) and all 4 active platform locks (`packaging/{linux,windows,macos}/components.lock.json`, `android/components.lock.json`) on `v1.0.0-rc.3` during the 3-app split. Defer bumping to `fe0615c7` (`#844` Drive `headRevisionId` etag, `#842` Linux hostname) until a post-split PR or a tagged `v1.0.0-rc.4` / `v1.0.0` release.
   - **Per-app manifest isolation:** Every U1/U2/U3 bundle ships **only its own manifest** (`uncharted-1.json`, `uncharted-2.json`, or `uncharted-3.json`)—never all three together and never copy-pasted inline manifests (`#917`).
   - **Dual role:** (a) pull saves before Play and push after quit with side-by-side conflict UI and offline fallback (`M18`), and (b) resumable game-file installer/downloader (`M19`, `src/gamefiles/`, Dropbox / Google Drive / WebDAV) replacing custom downloaders in `#852`.
3. **`universal-libs` Is Strictly OPTIONAL (Never Mandatory):**
   - Crates (`universal-core`, `ps4`, `linux`, `windows`, `macos`, `android`) and active `templates/*` in [iannitram/universal-libs](https://github.com/iannitram/universal-libs) may be selectively borrowed or copied when helpful, but **no** `Uncharted-Universal` build, Cargo workspace, Gradle file, or CI job may depend on `universal-libs` (private repo). `ios`, `switch`, and `templates/ios` are excluded.
4. **iOS / iPadOS Retirement Cleanup (2026-12-16 Ruling):**
   - Remove active iOS/iPadOS scope from Stage 8, Stage 9, `#249`, `#252`, `ROADMAP.md`, and `docs/code-map.md`. Close `#251` as retired/not planned. Keep `docs/audits/2026-12-15-gemini-audit.md` untouched as historical record.

---

## Stage 1 — Core, Per-Game Save Isolation & Single Upstream Pin (`M4`, `M18`, `M19`)

- **1.17 / Save-Relay Manifests:** Keep `packaging/save-relay/uncharted-{1..3}.json` as the sole source of truth for per-game IDs and `SAVEDATA0{1,2,3}*/**` include/exclude rules; gate `crates/core/src/saves.rs` embedding by target game feature/config.
- **Per-Game Save Folder Isolation (`#1022`, `#941`):** Make `#1022` a CI verification gate confirming U1, U2, and U3 saves live in isolated folders and multi-slot mappings (`BB_SAVEDATA_DIRS`) never collapse to slot 1. Clean up or deprecate unused `saves::split_saves` / `SaveLayout` helpers (`#941`).
- **M19 Save-Preserving Updater (`#872`):** Wire `crates/core::update::update` into per-app update/rebuild flows so upgrading one game backs up that game's saves first, re-prepares, and verifies save integrity.
- **Acceptance Criteria:** `python3 packaging/save-relay/sync_upstream.py --check` passes; `cargo test -p uncharted_core` verifies isolated per-game manifests and save roots; `#1022` closed with verified `path::fn` citation.

---

## Stage 7 — Android 3-APK Split (`M17`, 1.x; `#250`, `#819`, `#917`, `#852`)

- **7.03 / 7.05 (3 Thin APKs + Pinned `save-relay`):** Build 3 separate APKs from `android/apk/AndroidManifest.xml.in` (`org.uncharted.universal.u1`, `.u2`, `.u3`), each linking `save-relay` from `android/components.lock.json` (`v1.0.0-rc.3` source-build fallback `--no-default-features --features ffi` until a prebuilt Android `.a` asset is published).
- **Bridge & Manifest Cleanup (`#917`):** Delete or quarantine uncompiled `android/save_relay_bridge.cpp` (1,417 lines) after confirming Java calls `android/apk/native/save_relay_jni.c` exclusively. Bundle `packaging/save-relay/uncharted-{1..3}.json` directly into each APK's assets instead of 4x copy-pasted manifests; remove any hardcoded local developer fallback path in `android/scripts/build_apks.sh`.
- **Multi-APK Credential Co-Install Audit:** Verify `SharedTokenProvider` and `org.uncharted.universal.permission.READ_SHARED_TOKEN` across all 3 APK flavors so U1/U2/U3 co-install cleanly without `android:authorities` or duplicate permission collisions (confirming identical signing key requirement).
- **Installer Migration (`#852` Phase 2):** Freeze `android/apk/java/org/uncharted/universal/GameDownload.java` to bugfixes until the 3-app split lands, then migrate onto `save-relay` `src/gamefiles/` with `--no-default-features --features ffi,http` (enabling `webdav::PublicShare` and `dropbox::LinkSource`). Keep `hub` disabled pending owner N13 approval.
- **Docs & Licenses (`#819`):** Update `android/LICENSES.md` from stale `v1.0.0-rc.2` (`961513cb`) to `v1.0.0-rc.3`; update `android/README.md` to document the 3 thin APKs, `save-relay` lock/source-build flow, and bridge files.
- **Optional `universal-libs`:** May optionally reference `crates/android` (`driver_file.rs`, `driver_trial.rs`, `game_mode.rs`, `thermal.rs`) or `templates/android/`—never required.
- **Acceptance Criteria:** All 3 APKs co-install cleanly, carry strictly 1 matching manifest + updated license notice, and pass real-device U1/U2/U3 save round trip (`#250`); `#819` and `#917` closed.

---

## Stage 8 — macOS Apple Silicon (`M15`, 1.0; `#252`)

- **8.05 / 9.03 (3 Separate `.app` Bundles + Pinned `save-relay`):** Parameterize `packaging/macos/bundle.sh` and `packaging/macos/bundle_relay.py` to emit 3 per-game `.app` bundles (`Uncharted 1.app`, `Uncharted 2.app`, `Uncharted 3.app`), each carrying its own bundle ID, pinned `arm64` `save-relay` binary, single `uncharted-{1..3}.json` manifest in `Contents/Resources/save-relay-manifests/` (symlinked from `Contents/MacOS/`), and `save-relay-LICENSE.txt`.
- **Keychain Sharing:** Share cloud account tokens (`token_account`, `game_files_account`, `google_client_account`) across the 3 apps via macOS Keychain while keeping hub peer keys namespaced `hub/<app>/<peer>`.
- **Retire iOS References:** Remove iPhone/iPad round-trip (`#251`) and SideStore wording from `#252` and Stage 8/9 tables.
- **Optional `universal-libs`:** May optionally reference `crates/macos/src/app_bundle.rs` or `templates/macos/`—never required.
- **Acceptance Criteria:** Each `.app` passes `lipo -archs` arm64 verification, `tests/macos_relay.py`, and Keychain-backed setup/pull/push on Apple silicon (`needs-owner-device`).

---

## Stage 9 — Save Relay Across All 3 Apps & Desktop Platforms (`M18`, `#249`, `#822`, `#852`, `#913`)

- **9.01 / 9.05 (Windows & Linux/SteamOS 3-App Packaging):** Parameterize `packaging/{linux,windows}/bundle_relay.py`, `packaging/{linux,windows}/package.sh`, and `.github/workflows/build.yml` to build and verify 3 separate per-game bundles (each carrying pinned `save-relay` + strictly 1 manifest). Wire `setup relay` into CLI `--help` and `setup|playtest` into `packaging/linux/AppRun` (`#822`).
- **Installer Migration (`#852` Phase 1):** Freeze `crates/core/src/game_download.rs` to bugfixes during the split, then migrate desktop game-file downloads onto `save-relay` `src/gamefiles/` (`save-relay game-files plan|download|installed --verify|cleanup`) with read fallback from `game-files/<app>/<os>/` to legacy flat `game-files/<app>/`.
- **9.02 (1.0 Cross-Device Round Trip):** Verify U1, U2, and U3 saves round-trip across the **four active 1.0 devices** (AMD handheld, Strix Halo tablet, RTX 3090 Ti desktop, Mac) via Play only; Android joins at 7.05 (1.x). Remove iPhone/iPad from 9.02.
- **CI Gates (`#913`):** Extend packaging & no-game-data checks across all 3 app bundles on Linux, Windows, and macOS.
- **Post-Split Upstream Bump:** Once the 3-app split lands and `save-relay` cuts `v1.0.0-rc.4` or `v1.0.0` (ideally with prebuilt Android `.a` assets), open a dedicated bump PR picking up `2faae835` (`#844`) and `7d2db42c` (`#842`).
- **Acceptance Criteria:** `#249` updated for 3-app split, dual sync+installer role, and iOS retirement; `#251` closed; `#822` and `#913` closed; all 3 bundles pass CI across Linux, Windows, and macOS.
