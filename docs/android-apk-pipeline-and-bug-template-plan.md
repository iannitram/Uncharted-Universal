# Android APK, Pipeline, Architecture, and Bug-Template Drift Plan

**Repository:** `iannitram/Uncharted-Universal` (`GPL-2.0-only`)  
**Wave:** Wave 4 (`#820`, `#848`, `#821`)  
**Status:** Planning & automated audit specification (no upstream mutation during stacked wave trains)

---

## 1. `#820` — `android/apk/README.md` & `ROADMAP.md:90` Android UI & JNI Layer Sync

### Verified Drift
- `android/apk/Cargo.toml` carries **no** `slint` dependency.
- Shipped thin APKs built by `android/scripts/build_apks.sh` do **not** render via Slint; instead they use:
  - Java `Activity` classes: `Home.java` and `Screen.java` under `android/apk/java/org/uncharted/universal/` (plus save-relay Java helpers under `org/saverelay/`).
  - Native pixel rendering via `android_native_app_glue` and `ANativeWindow` in `android/apk/native/android_bridge.cpp`.
  - JNI save-relay bridge headers and implementation: `save_relay.h` / `save_relay_jni.c`.
  - Android XML/drawable resources under `res/`.
  - Rust display and save-relay modules: `src/display.rs` and `src/save_relay.rs`.
- `android/apk/README.md` retains stale references to `slint::android::init` and future-tense phrasing claiming the UI/app integration `"arrives in Stages 7.04–7.06"`.
- `ROADMAP.md:90` carries a matching stale summary delta. **Do not mutate `ROADMAP.md` directly during stacked trains**; queue the `ROADMAP.md:90` wording update alongside the standalone `#820` docs PR once stacked wave trains land.

### Remediation Plan
1. Remove stale `slint::android::init` references from `android/apk/README.md` (or explicitly state that the APK uses Java `Activity` + `ANativeWindow` rather than Slint).
2. Replace future-tense `"arrives in Stages 7.04–7.06"` text with present-tense documentation of the shipped APK layout.
3. Explicitly list `Home.java`, `Screen.java`, `org/saverelay/`, `android_bridge.cpp`, `save_relay.h` / `save_relay_jni.c`, `res/`, `src/display.rs`, and `src/save_relay.rs`.
4. Track the `ROADMAP.md:90` delta in the `#820` PR checklist for post-train landing.

### Automated Audit Gate
- Checker: `tools/check_android_apk_pipeline_and_bug_template.py`
- Check ID: `android_apk_readme_slint_and_jni_layers_820` (`[820]`)
- Finding codes:
  - `android_apk_readme_missing`
  - `apk_readme_false_slint_claim_820`
  - `apk_readme_stale_future_stages_704_706_820`
  - `apk_readme_omits_shipped_java_jni_layers_820`

---

## 2. `#848` — `PIPELINE.md` & `docs/ARCHITECTURE.md` Post-2.11 / Post-3.17e Snapshot Sync

### Verified Drift
- `PIPELINE.md:2-6` still carries a stale `2026-11-06` snapshot claiming:
  - `Linux/Windows retain the legacy C/C++/Python path`
  - `skeleton CLI (every command still says not built)`
  - `Apple and Android engine/app adoption is still planned`
  - `android (ARM64 / Adreno)` — omitting **Google Tensor / ARM Mali**, which was added on `2026-11-23` in `SPEC.md:46` / `ROADMAP.md:44-46` and implemented in `android/driver_loader.{h,cpp}` and `android/apk/src/driver.rs`.
- `docs/ARCHITECTURE.md` carries stale pre-2.11 / pre-3.17e prose:
  - Line 176 still describes the desktop UI as `GTK4 on Linux and Tkinter on Windows`.
  - Component table rows still reference deleted C runtime files (`runtime_memory.c`, `runtime_ajm.c`, `runtime_services.c`, `runtime_thread.c`, `runtime_fiber.c`), contradicting line 65's `3.17e (#619)` note.

### Remediation Plan
1. Refresh `PIPELINE.md:2-6` to reflect the post-2.11 / post-3.17e unified Rust/native pipeline and drop the stale `2026-11-06` claims (`every command still says not built`, `retain the legacy C/C++/Python path`, `adoption is still planned`).
2. Update the Android target line in `PIPELINE.md` from `ARM64 / Adreno` to explicitly cover **Google Tensor / ARM Mali** alongside Adreno (`android/driver_loader.{h,cpp}` and `android/apk/src/driver.rs`).
3. Update `docs/ARCHITECTURE.md:176` to remove the obsolete `GTK4 on Linux and Tkinter on Windows` description and align the runtime table with the `3.17e (#619)` note (retiring stale `runtime_memory.c`, `runtime_ajm.c`, `runtime_services.c`, `runtime_thread.c`, and `runtime_fiber.c` rows).

### Automated Audit Gate
- Checker: `tools/check_android_apk_pipeline_and_bug_template.py`
- Check ID: `pipeline_and_architecture_doc_snapshot_848` (`[848]`)
- Finding codes:
  - `pipeline_md_missing`
  - `pipeline_stale_skeleton_or_c_python_claim_848`
  - `pipeline_omits_tensor_mali_848`
  - `architecture_stale_gtk_tk_or_deleted_c_848`

---

## 3. `#821` — `.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, `install.sh`, `shell.nix` & `build_dlss.sh` Fork/Launcher Drift

### Verified Drift
- `.github/ISSUE_TEMPLATE/bug_report.yml` still targets `"the Linux port"` and instructs reporters to use the removed Python launcher tab `Advanced -> Copy log for GitHub`.
- `install.sh` still points to the upstream fork `repo=spacepepperoni/uncharted_Linux`, fetches `crates/core/data/icons/uncharted.png` from that fork, and writes an unhandled `"$appimage" --report` desktop action.
- `shell.nix` still names deleted files `native_probe/shell.nix` and `native_probe/run.sh`.
- `packaging/linux/build_dlss.sh` still names the deleted Python launcher `launcher/uncharted_launcher.py`.
- `README.md` should be checked alongside these files during PR review to ensure no lingering fork URLs or Python launcher instructions remain.

### Remediation Plan
1. Rewrite `.github/ISSUE_TEMPLATE/bug_report.yml` for cross-platform `iannitram/Uncharted-Universal` bug reports and replace `Advanced -> Copy log for GitHub` with current log collection instructions.
2. Update `install.sh` to target `iannitram/Uncharted-Universal`, fix the icon fetch path/repo, and remove or implement the unhandled `"$appimage" --report` desktop action.
3. Clean up `shell.nix` to remove deleted `native_probe/shell.nix` and `native_probe/run.sh` references.
4. Clean up `packaging/linux/build_dlss.sh` to remove the deleted `launcher/uncharted_launcher.py` reference.

### Automated Audit Gate
- Checker: `tools/check_android_apk_pipeline_and_bug_template.py`
- Check ID: `bug_report_template_and_install_repo_drift_821` (`[821]`)
- Finding codes:
  - `bug_report_template_missing`
  - `bug_report_stale_python_advanced_tab_821`
  - `install_sh_spacepepperoni_or_unhandled_report_821`
  - `nix_or_dlss_deleted_launcher_refs_821`
