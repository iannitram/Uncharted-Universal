# M19 Save-Preserving Updater Wiring Plan (`Refs #872`)

This document tracks the wiring gaps between the core save-preserving updater primitive, the CLI install/update paths, the desktop launcher update check loop, and the Linux packaging/installer scripts.

## 1. M19 Updater Gap Inventory

- **`crates/core/src/update.rs` (`update::update`):** Core save-preserving update primitive exists in `crates/core`, but production callers in `app/src/**/*.rs` and `crates/cli/src/**/*.rs` must be audited and wired so updates do not bypass save backup and rollback invariants.
- **`packaging/linux/package.sh` (`LINUX_BUILD` and `NO_UPDATE_CHECK` markers):** Packaging writes marker files intended to suppress or specialize self-update behavior in packaged Linux builds, but those markers are orphaned unless read by production Rust code.
- **`install.sh` (`spacepepperoni/uncharted_Linux` slug):** Shell installer must not reference the stale upstream repository slug `spacepepperoni/uncharted_Linux`; all release download URLs and metadata checks must target the active repository slug.
- **`crates/cli/src/commands/hub.rs` (`setup::install_all_pulled`):** Calling `setup::install_all_pulled` directly creates an unguarded overwrite path unless wrapped in `update::update` (or its save-preserving transaction boundary).
- **`app/src/work.rs` (update check loop):** Background update check loop needs to inspect packaged build markers before contacting upstream releases or offering in-place updates.

## 2. Phased Wiring Sequence

1. **Phase A — `install.sh` repository slug & release URL alignment:**
   - Replace all non-comment occurrences of `spacepepperoni/uncharted_Linux` in `install.sh` with the canonical repository slug (`iannitram/Uncharted-Universal`).
   - Verify release asset URL construction, checksum verification, and version tag parsing against the repository's current release layout.
2. **Phase B — Wrapping CLI `hub::pull` / `prepare` overwrite paths in `update::update`:**
   - Route `crates/cli/src/commands/hub.rs` overwrite paths (including `setup::install_all_pulled`) through `update::update` (or `uncharted_core::update::update`) so CLI updates share the same pre-flight backup, staging, and rollback contract as the desktop app.
   - Ensure `prepare` and CLI update paths surface actionable errors without partially mutating an existing installation on failure.
3. **Phase C — Honoring `LINUX_BUILD` & `NO_UPDATE_CHECK` adjacent to executable/install dir in `app/src/work.rs`:**
   - In `app/src/work.rs` (or a shared helper in `crates/core/src/update.rs` called by `app/src/work.rs`), check for `"LINUX_BUILD"` and `"NO_UPDATE_CHECK"` marker files adjacent to the running executable / install directory before performing network update checks or triggering self-update.
   - Add targeted unit tests covering marker-present (skip check / disable self-update) and marker-absent (normal check) paths.

## 3. Save-Preservation & Rollback Invariants

- **Pre-update save backup verification:** Before modifying binaries or game-adjacent state, snapshot save directories to a backup location and verify that the backup completed cleanly and is readable.
- **Non-decreasing synced save count invariant:** After staging and applying an update (or syncing saves across versions), verify that the post-update save count is never less than the pre-update save count; abort and roll back if any save disappears or fails validation.
- **Atomic staging & rollback on failed extraction/install:** Extract and validate new artifacts into a temporary staging directory first, swap them into place only after integrity checks pass, and automatically restore the prior installation plus verified save backup if extraction, validation, or replacement fails.

## 4. Automated Verification

Run the M19 wiring auditor from the repository root:

```bash
# Human-readable report (always exits 0)
python3 tools/check_m19_updater_wiring.py

# Strict CI gate (exits 1 when any wiring finding remains)
python3 tools/check_m19_updater_wiring.py --strict

# Machine-readable JSON output
python3 tools/check_m19_updater_wiring.py --json
```

Run the accompanying unit tests:

```bash
python3 -m unittest tests/test_wave42_m19_updater_wiring.py
```
