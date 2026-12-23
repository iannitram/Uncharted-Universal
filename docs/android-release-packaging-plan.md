# Android Release Packaging Plan (`#854` Finding 1, `#930`)

Actionable engineering runbook for closing the remaining release-packaging gaps
tracked in issue **#854** (Finding 1), aligned with the single-source-of-truth
packaging pattern established in Wave Train 9's `packaging/windows/msys2-deps.txt`
(**#930**).

## Current Gaps (Verified in `#854`)

1. **Ephemeral signing key:** `android/scripts/build_apks.sh:121-134` generates a
   local/ephemeral debug keystore when `APK_KEYSTORE` is unset. Signatures differ
   across CI runs and hosts, breaking signature-enforced `SharedTokenProvider`
   token sharing (`SharedTokenProvider.java:40`) across U1/U2/U3.
2. **Hardcoded version metadata:** `android/apk/manifests/u1..u3/AndroidManifest.xml:4-5`
   hardcode `android:versionCode="1"` and `android:versionName="0.3.15"`, blocking
   in-place upgrades.
3. **Unversioned APK filenames:** `android/scripts/build_apks.sh:337` writes
   `uncharted-$game-thin.apk` instead of the canonical versioned name expected by
   `crates/core/src/hub_android.rs`.
4. **No `.apk` game-data scan in release gating:** `tools/check_no_game_data.sh:72`
   rejects `.apk` archives rather than scanning inside them for ELF/SELF headers
   or game assets.
5. **Excluded from release & Dropbox delivery:** `.github/workflows/build.yml:352-398`
   keeps Android APKs as 3-day CI artifacts excluded from the release job (L363).
   A local-only `android/scripts/export_apks.sh` helper was added in Wave Train 8
   (`#1156`) for `Dropbox/_transfers/Uncharted-Universal/android/` (mirroring
   `apple/export_ipas.sh`), while CI release-job inclusion remains open.

## Remediation Runbook

### 1. Parameterize `versionName` and `versionCode`

- Derive `VERSION_NAME` from the release tag or workspace version (e.g.
  `--version <semver>` / `APK_VERSION_NAME`, stripping any leading `v`).
- Derive `VERSION_CODE` deterministically as a strictly monotonic positive integer
  (e.g. `major * 10000 + minor * 100 + patch`, overridable via `APK_VERSION_CODE`).
- Inject both values into `u1`, `u2`, and `u3` manifests at build time (staging
  into a build directory rather than mutating tracked manifests in place) so all
  three APKs share a synchronized release version and allow upgrades.

### 2. Enforce Canonical Output Naming

- Produce APKs using the canonical pattern matching `crates/core/src/hub_android.rs`:

  ```text
  uncharted-<game>-<version>.apk
  ```

  where `<game>` is `u1`, `u2`, or `u3` and `<version>` matches `[0-9A-Za-z._-]+`.
- Write a companion SHA-256 checksum file alongside each APK:

  ```text
  uncharted-<game>-<version>.apk.sha256
  ```

- Gate release artifacts with:

  ```bash
  android/scripts/check_apk_release_naming.sh --require-sha256 <artifact-dir>
  ```

  The script exits `0` when all APKs match `^uncharted-(u1|u2|u3)-[0-9A-Za-z._-]+\.apk$`
  with valid 64-hex-char SHA-256 companion files, `1` on naming/checksum violations,
  and `2` on usage errors or missing APK inputs.

### 3. Single Non-Ephemeral Shared Keystore (`SharedTokenProvider`)

- Provision one stable release keystore shared across U1, U2, and U3:
  - Store the base64-encoded keystore and credentials in protected CI secrets
    (`ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`,
    `ANDROID_KEY_PASSWORD`).
  - Pass the same keystore to all three APK build steps in
    `android/scripts/build_apks.sh` so `SharedTokenProvider` signature checks
    succeed across U1/U2/U3.
- Fail closed in release mode (`RELEASE=1` / `--release`) if `APK_KEYSTORE` is
  unset or points to a missing file; reserve ephemeral debug keystore generation
  strictly for explicit local dev builds.
- Verify identical signing certificate SHA-256 fingerprints across all three APKs
  using `apksigner verify --print-certs` before publishing.

### 4. Wire `tools/check_apk_no_game_data.py` into Release Gating

- Once `tools/check_apk_no_game_data.py` lands (paired with Wave Train 10 release
  gating; not yet present on `swarm/wave39-roadmap-build-train`), run it on every
  built APK in CI and local release packaging before checksum generation or upload.
- Keep `tools/check_no_game_data.sh` focused on repository tree / non-APK archives
  and delegate `.apk` zip inspection (ELF/SELF headers, forbidden game paths) to
  `tools/check_apk_no_game_data.py`.

### 5. Release Job Inclusion & Dropbox Delivery

- After naming, shared-signing-cert, and game-data gates pass:
  - Upload `uncharted-{u1,u2,u3}-<version>.apk` and their `.sha256` files as
    release assets in `.github/workflows/build.yml`.
  - Reuse the local export helper `android/scripts/export_apks.sh` (added in
    Wave Train 8 `#1156`, mirroring `apple/export_ipas.sh`) to copy verified
    versioned APKs and checksums to `Dropbox/_transfers/Uncharted-Universal/android/`
    per SPEC M15/Won'ts exception (L61).

### 6. Shared Single-Source-of-Truth Pattern (`#930`)

- Follow the convention from Wave Train 9's `packaging/windows/msys2-deps.txt`
  (and `packaging/windows/install_msys2_deps.sh`, which resolves `#930` by
  removing duplicated MSYS2 CLANG64 package lists from `build.yml`, `check.yml`,
  and `packaging/windows/README.md`):
  - Keep Android release version rules, canonical filename regex, and signing
    gate commands in dedicated scripts/files (`android/scripts/check_apk_release_naming.sh`,
    `tools/check_apk_no_game_data.py`) invoked by both CI workflows and local
    release scripts instead of copy-pasting inline shell checks.
