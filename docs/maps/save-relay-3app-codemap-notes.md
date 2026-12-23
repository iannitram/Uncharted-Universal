# Code Map Revision Notes: `save-relay` & 3-App Split (U1 / U2 / U3)

> **Non-destructive companion to `docs/code-map.md`.**
> Created because `docs/code-map.md` (259 KB) could not be safely edited in place without risking truncation in a remote-only session. Fold these verified amendments into `docs/code-map.md` during the next local full-file edit.
>
> **Audit baseline (2026-12-19):**
> - `iannitram/Uncharted-Universal` `main`: `b9e9184eb715d248a88e1e919e702bc77c050ff4` (2026-12-19T03:53:05Z)
> - [iannitram/save-relay](https://github.com/iannitram/save-relay) `main`: `fe0615c703a27c59b9ec7abd56fe958af761978a` (2026-12-19T00:27:03Z)
> - `save-relay` latest release: [v1.0.0-rc.3](https://github.com/iannitram/save-relay/releases/tag/v1.0.0-rc.3) (`1bb84b888f43c531afe3181b0888098979df71cb`, 2026-11-26)
> - [iannitram/universal-libs](https://github.com/iannitram/universal-libs) (private, optional) `main`: `b9766eba18fad132cf24f34225b66f62abd141dc` (2026-12-16T08:10:55Z)

---

## 1. Platform Pin & Lock Matrix (Current vs. Target)

| Platform / File | Current Pin | Source Mode | 3-App Decision | Drift / Notes |
| --- | --- | --- | --- | --- |
| `packaging/save-relay/upstream.json` | `a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50` (`v1.0.0-rc.3`) | Synced files: `packaging/save-relay/LICENSE`, `android/apk/native/save_relay.h` | **Keep shared across U1/U2/U3** | Hold at `a6ce1ee9`; `include/save_relay.h` & `src/gamefiles/` unchanged vs `fe0615c7`. |
| `packaging/linux/components.lock.json` | `v1.0.0-rc.3` (PR `#1086`, `3a63be8f`) | Prebuilt `x86_64-unknown-linux-musl` | **Keep shared across U1/U2/U3** | Currently single-app packager; split into 3 per-game bundles. |
| `packaging/windows/components.lock.json` | `v1.0.0-rc.3` (PR `#1086`, `3a63be8f`) | Prebuilt `x86_64-pc-windows-msvc.exe` | **Keep shared across U1/U2/U3** | Currently single-app packager; split into 3 per-game bundles. |
| `packaging/macos/components.lock.json` | `v1.0.0-rc.3` (PR `#1086`, `3a63be8f`) | Prebuilt `aarch64-apple-darwin` (`lipo -archs` arm64 check) | **Keep shared across U1/U2/U3** | Currently single-app packager; split into 3 per-game `.app` bundles. |
| `android/components.lock.json` | `v1.0.0-rc.3` (PR `#1086`, `3a63be8f`) | Source-build fallback (`--no-default-features --features ffi`) | **Keep shared across U1/U2/U3** | `v1.0.0-rc.3` has no prebuilt Android `.a` asset. Upgrade to `ffi,http` during `#852`. |
| `android/LICENSES.md` | **STALE:** `v1.0.0-rc.2` (`961513cb`) | Documentation | Update to `v1.0.0-rc.3` | Drift vs `android/components.lock.json`. |
| `apple/ios/*`, `packaging/ios/*` | Retired (2026-12-16) | N/A | **Excluded / retire** | Remove from active code-map claims; close `#251`. |

### Upstream Gap Analysis (`a6ce1ee9` -> `fe0615c7` in [save-relay](https://github.com/iannitram/save-relay))

| Commit | Issue / PR | Area | Impact on Uncharted 3-App Split |
| --- | --- | --- | --- |
| `2faae835` | `#844` | `src/gdrive.rs` | Google Drive `headRevisionId` etag stability. Non-blocking; take in post-split bump. |
| `7d2db42c` / `2a27e76c` | `#842` | `src/platform.rs` | Linux hostname hardening. Non-blocking; take in post-split bump. |
| `8b8bca58` / `19337e72` | `#518` / `#536` | `bindings/android/example/` | 11 download-job + hub test checks (test-only harness). |
| Docs commits | `#710` | Docs (Q4 ruling) | Keeps existing Dropbox App folder save trees & game files for ACNH and Uncharted. |
| *(none)* | `#818` | `include/save_relay.h`, `src/gamefiles/` | **Zero changes.** C-FFI interface remains v4 (`4bf763ed`). |

*CI status on `fe0615c7`:* Win + Linux green; macOS/iOS/decky/publish/verify red (accepted per owner ruling).

---

## 2. Module & Packaging Map

| Repository Path | Role | Current State | Required 3-App State |
| --- | --- | --- | --- |
| `packaging/save-relay/uncharted-1.json` | Save manifest (U1) | Exists; `id: "uncharted-1"`, `SAVEDATA01*/**` | Bundled **only** in Uncharted 1 app |
| `packaging/save-relay/uncharted-2.json` | Save manifest (U2) | Exists; `id: "uncharted-2"`, `SAVEDATA02*/**` | Bundled **only** in Uncharted 2 app |
| `packaging/save-relay/uncharted-3.json` | Save manifest (U3) | Exists; `id: "uncharted-3"`, `SAVEDATA03*/**` | Bundled **only** in Uncharted 3 app |
| `packaging/save-relay/sync_upstream.py` | Upstream pin & lock consistency checker | Verifies `upstream.json`, synced files, and platform locks | Extend to verify per-game 3-app bundle manifest parity |
| `crates/core/src/saves.rs` | Desktop save integration | Embeds all 3 manifests via `include_str!` | Gate manifest embedding by target app/feature flag (U1, U2, or U3) so each binary resolves only its own save tree |
| `crates/core/src/relay.rs`, `crates/core/src/relay/contract.rs`, `crates/core/src/launch.rs` | Desktop `DesktopRelay` CLI adapter & contract tests | Spawns `beside(&ctx.exe, "save-relay")` | Scope default manifest resolution to the single game built into each app |
| `packaging/linux/bundle_relay.py`, `packaging/linux/package.sh` | Linux/SteamOS packager | Bundles all 3 manifests in 1 app | Parameterize `--game u1|u2|u3`; emit 3 isolated app bundles, each carrying 1 manifest |
| `packaging/windows/bundle_relay.py`, `packaging/windows/package.sh`, `packaging/windows/dll_imports.py` | Windows packager | Bundles all 3 manifests in 1 app | Parameterize `--game u1|u2|u3`; emit 3 isolated app bundles, each carrying 1 manifest |
| `packaging/macos/bundle_relay.py`, `packaging/macos/bundle.sh` | macOS packager | Bundles all 3 manifests in `Contents/Resources/save-relay-manifests` + symlink from `Contents/MacOS/` | Parameterize `--game u1|u2|u3`; emit 3 isolated `.app` bundles, each carrying 1 manifest |
| `.github/workflows/build.yml` | CI build matrix | Single-app check asserting all 3 manifests exist together | Matrix/verify 3 separate bundles + `#1022` isolation assertion |
| `crates/core/src/game_download.rs` | Desktop custom HTTP downloader | Active outside `save-relay` | Freeze to bugfixes; migrate -> `save-relay` `src/gamefiles/` (`#852` Phase 1) |
| `android/apk/java/org/uncharted/universal/GameDownload.java` | Android custom HTTP downloader | Active outside `save-relay` | Freeze to bugfixes; migrate -> `save-relay` `ffi,http` (`#852` Phase 2) |
| `android/apk/native/save_relay.h` | Synced C-FFI v4 header | Synced from `save-relay` | Keep synced from `packaging/save-relay/upstream.json` |
| `android/apk/native/save_relay_jni.c` | Active Android JNI bridge | Called directly by Java (`org.saverelay.*`) | Active bridge; extend for `save_relay_game_files_*` during `#852` Phase 2 |
| `android/save_relay_bridge.cpp`, `android/save_relay_bridge.h` | Unused C++ bridge (1,417 lines) | **Uncompiled dead code** (`#917`) | Remove or quarantine after confirming zero references in build scripts |
| `android/apk/AndroidManifest.xml.in` | Android manifest template | Defines `READ_SHARED_TOKEN` / `SharedTokenProvider` | Parameterize per-APK package/authority for U1/U2/U3 co-installation without collisions |
| `android/README.md` | Android docs | Stale (`#819`) | Update for `v1.0.0-rc.3`, source-build fallback, and 3-app flavors |

---

## 3. `save-relay` Capability, CLI, C-FFI & Credential Contracts

### Save Sync & Mirroring
- Backends: Nextcloud/WebDAV, Google Drive (`drive.file`), Dropbox (`Apps/save-relay`; Q4 ruling `#710` keeps existing Dropbox App folder trees for ACNH and Uncharted).
- Two-cloud mirroring: `M22`, configured via `mirror.json`.

### Resumable Game-File Installer (`M19`, `src/gamefiles/`)
- Remote layout: `game-files/<app>/<os>/` (with legacy flat fallback `game-files/<app>/`).
- CLI verbs: `save-relay game-files plan|download|installed [--verify]|cleanup|manifest|publish [--mirror]`.
- C-FFI v4 symbols (`android/apk/native/save_relay.h`): `save_relay_game_files_*`, `save_relay_game_files_installed_with_verify`.
- Public no-sign-in sources: `webdav::PublicShare`, `dropbox::LinkSource` (requires Cargo feature `http`).
- Mirroring source adapter: `gamefiles::mirror::MirrorSources`.

### Home-Network Hub (`M23`, feature `hub`)
- Status: **Gated on owner N13 approval** (do not enable by default on Android or desktop builds yet).
- Interface: `save_relay_hub_*`, mDNS `_save-relay._tcp.local.`, ChaCha20-Poly1305 encryption.

### Credential Sharing Contract (U1 / U2 / U3)
- **Desktop:** OS credential store (Secret Service / Credential Manager / Keychain).
  - *Shared across U1/U2/U3:* `token_account`, `game_files_account`, `google_client_account`.
  - *Isolated per app:* hub peer keys namespaced `hub/<app>/<peer>`.
- **Android:** Host-provided `CredentialStore` callbacks via `SharedTokenProvider`, gated by `org.uncharted.universal.permission.READ_SHARED_TOKEN`.
  - **Co-install watch-outs for 3 separate APKs:**
    1. All three APKs must be signed with the same signing key when `protectionLevel="signature"` is used.
    2. Do not duplicate an identical `android:authorities` string across U1/U2/U3 APKs—assign distinct per-flavor authorities (or designate a single canonical provider with fallback discovery) to prevent `INSTALL_FAILED_CONFLICTING_PROVIDER` / `INSTALL_FAILED_DUPLICATE_PERMISSION`.

---

## 4. Downloader Migration Map (`#852`)

| Phase | Legacy Component | Target `save-relay` Surface | Feature Flag | Transition Rule |
| --- | --- | --- | --- | --- |
| Phase 1 (Desktop) | `crates/core/src/game_download.rs` | `src/gamefiles/` CLI/library (`plan`, `download`, `installed --verify`, `cleanup`) | Default desktop build | Keep `game-files/<app>/` flat fallback while migrating publishers to `game-files/<app>/<os>/`. |
| Phase 2 (Android) | `android/apk/java/org/uncharted/universal/GameDownload.java` | C-FFI v4 (`save_relay_game_files_*`, `save_relay_game_files_installed_with_verify`) via `android/apk/native/save_relay_jni.c` | `--no-default-features --features ffi,http` | Retain old downloader only until resumable resume + `--verify` parity passes in CI/device tests. |

---

## 5. Optional Boundary: `iannitram/universal-libs`

- Repo: [iannitram/universal-libs](https://github.com/iannitram/universal-libs) (private, `main` HEAD `b9766eba18fad132cf24f34225b66f62abd141dc`, 2026-12-16).
- **Hard policy:** Strictly **OPTIONAL**. Never add as a Cargo workspace dependency, required submodule, Gradle dependency, or CI gate.
- **Permitted selective opt-in / reference modules:**
  - `universal-core`: `relay_pull.rs`, `hub.rs`, `ffi_header.rs`, `screen_fit.rs`, `mac_app.rs`, `build_version.rs`
  - `macos`: `app_bundle.rs`
  - `android`: `driver_file.rs`, `driver_trial.rs`, `game_mode.rs`, `thermal.rs`
  - `ps4`, `linux`, `windows` crates
  - `templates/{android,macos,windows,release,ci,tools,codecs,include,tests,docs}`
- **Excluded (N/A):** `ios`, `switch`, `templates/ios`.
