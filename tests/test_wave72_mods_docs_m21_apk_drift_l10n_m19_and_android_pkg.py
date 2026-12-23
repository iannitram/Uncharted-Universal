# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py covering live repo cleanliness and synthetic regressions for Wave 5 issues.
# How it fits: Verifies Wave 72 Wave 5 static invariants (#832, #940, #915, #882, #872, #855, #854).
# What to read next: tests/test_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = ROOT / "tools" / "check_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("wave72_wave5_auditor", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()
LIVE_REPO = Path(os.environ.get("UNCHARTED_TEST_REPO_ROOT", str(ROOT))).resolve()
LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")
TR_TOKEN = "@" + "tr("


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_valid_tree(base: Path) -> None:
    _write(
        base,
        "docs/continue-screen.md",
        "\n".join(
            [
                "# The Continue screen brief: Uncharted 1, 2 and 3",
                "## Save card fields",
                "## Actions",
                "## Controller path, all states",
                "<data>/input.ini mouse_raw mouse_aim_sensitivity",
                "BB_SAVEDATA_DIRS",
            ]
        ),
    )
    slint_lines = ["FocusButton", "GameStrip", "SavesRow", "Prompt"]
    slint_lines.extend(f'text: {TR_TOKEN}"key_{i}");' for i in range(12))
    _write(base, "app/ui/app.slint", "\n".join(slint_lines))
    _write(
        base,
        "crates/runtime/src/display.rs",
        "pub struct ResizeMonitor;\npub extern \"C\" fn uncharted_runtime_safe_area() {}\n"
        "pub extern \"C\" fn uncharted_runtime_display_fov() {}\n",
    )
    _write(base, "crates/core/src/aspect.rs", "pub fn render_size() {}\n")
    _write(base, "crates/core/src/render_size.rs", "pub fn to_byte_write() {}\nError::RenderSize\n")
    _write(base, "android/apk/src/game.rs", "pub const fn key(self) -> &'static str {}\n")
    _write(
        base,
        "android/apk/AndroidManifest.xml.in",
        '<manifest package="@PACKAGE_NAME@"><application><activity/></application></manifest>\n',
    )
    _write(base, "crates/core/src/games.rs", "/// Uncharted\npub fn key(self) -> &'static str {}\n")
    _write(base, "app/src/lang.rs", "LC_MESSAGES/uncharted-app.po\n" + "\n".join(LOCALES))
    po_body = "\n".join(f'msgid "k{i}"\nmsgstr "v{i}"' for i in range(55)) + "\n"
    for loc in LOCALES:
        _write(base, f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po", po_body)
    _write(
        base,
        "crates/core/src/update.rs",
        "pub struct Updated {}\npub fn update() { backup::backup_saves(); saves::is_synced(); }\n",
    )
    _write(base, "crates/cli/src/commands/hub.rs", "// update flow\npub fn hub() {}\n")
    _write(base, "app/src/main.rs", "// hub setup\n")
    cpp_test = "#include <cassert>\nint main() { return 0; }\n"
    for rel in (
        "android/test_save_relay_bridge.cpp",
        "android/test_save_relay_real.cpp",
        "android/test_wave17_driver_loader.cpp",
    ):
        _write(base, rel, cpp_test)
    _write(base, "android/driver_loader.h", "typedef struct BbAndroidVulkanCaps {} BbAndroidVulkanCaps;\n")
    _write(base, "android/driver_loader.cpp", '#include "driver_loader.h"\n')
    _write(base, "android/save_relay_bridge.h", "typedef struct SaveRelayHttpSink SaveRelayHttpSink;\n")
    _write(base, "android/save_relay_bridge.cpp", "// save_relay bridge\n")
    _write(base, "android/scripts/build_apks.sh", "#!/bin/sh\naapt2\nzipalign\napksigner\n")
    _write(base, "crates/core/src/hub_android.rs", "pub fn sha256_file() {}\npub fn is_valid_apk_path() {}\n")


def _issue_findings(report: dict[str, object], issue: str) -> list[dict[str, str]]:
    return [f for f in report["findings"] if f["issue"] == issue]


class Wave72Wave5AuditorTests(unittest.TestCase):
    def _run_synthetic(self, mutator=None) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _build_valid_tree(base)
            if mutator is not None:
                mutator(base)
            return AUDITOR.run_audit(base)

    def test_01_live_repo_clean(self) -> None:
        report = AUDITOR.run_audit(LIVE_REPO)
        self.assertTrue(report["clean"], report["findings"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_02_live_repo_cli_strict_json_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(LIVE_REPO), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["issues_checked"], ["#832", "#940", "#915", "#882", "#872", "#855", "#854"])

    def test_03_synthetic_baseline_clean(self) -> None:
        report = self._run_synthetic()
        self.assertTrue(report["clean"], report["findings"])
        self.assertEqual(report["wave"], 72)
        self.assertEqual(report["group"], "wave5")

    def test_04_json_schema_fields(self) -> None:
        report = self._run_synthetic()
        for key in ("wave", "group", "repo_root", "clean", "error_count", "warning_count", "issues_checked", "findings"):
            self.assertIn(key, report)

    def test_05_832_missing_continue_doc_errors(self) -> None:
        report = self._run_synthetic(lambda b: (b / "docs/continue-screen.md").unlink())
        self.assertTrue(_issue_findings(report, "#832"))

    def test_06_832_missing_input_ini_keys_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "docs/continue-screen.md"
            p.write_text(p.read_text().replace("mouse_aim_sensitivity", "removed"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#832"))

    def test_07_832_missing_slint_widget_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "app/ui/app.slint"
            p.write_text(p.read_text().replace("SavesRow", "RemovedRow"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#832"))

    def test_08_940_missing_safe_area_export_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "crates/runtime/src/display.rs"
            p.write_text(p.read_text().replace("uncharted_runtime_safe_area", "removed"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#940"))

    def test_09_940_missing_aspect_render_size_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "crates/core/src/aspect.rs", "// empty"))
        self.assertTrue(_issue_findings(report, "#940"))

    def test_10_940_missing_render_size_byte_write_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "crates/core/src/render_size.rs", "// empty"))
        self.assertTrue(_issue_findings(report, "#940"))

    def test_11_915_missing_manifest_package_placeholder_errors(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "android/apk/AndroidManifest.xml.in", "<manifest><application><activity/></application></manifest>")
        )
        self.assertTrue(_issue_findings(report, "#915"))

    def test_12_915_missing_apk_game_key_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "android/apk/src/game.rs", "// empty"))
        self.assertTrue(_issue_findings(report, "#915"))

    def test_13_882_too_few_tr_calls_errors(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "app/ui/app.slint", "FocusButton\nGameStrip\nSavesRow\nPrompt\n")
        )
        self.assertTrue(any(f["severity"] == "error" for f in _issue_findings(report, "#882")))

    def test_14_882_missing_po_catalogue_errors(self) -> None:
        report = self._run_synthetic(lambda b: (b / "app/lang/ja/LC_MESSAGES/uncharted-app.po").unlink())
        self.assertTrue(any(f["severity"] == "error" for f in _issue_findings(report, "#882")))

    def test_15_882_short_po_catalogue_warns(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "app/lang/de/LC_MESSAGES/uncharted-app.po", 'msgid "a"\nmsgstr "b"\n')
        )
        self.assertTrue(any(f["severity"] == "warning" for f in _issue_findings(report, "#882")))

    def test_16_872_missing_backup_saves_call_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "crates/core/src/update.rs"
            p.write_text(p.read_text().replace("backup::backup_saves(", "noop("))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#872"))

    def test_17_872_missing_hub_fn_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "crates/cli/src/commands/hub.rs", "// empty"))
        self.assertTrue(_issue_findings(report, "#872"))

    def test_18_855_missing_host_cpp_test_errors(self) -> None:
        report = self._run_synthetic(lambda b: (b / "android/test_save_relay_real.cpp").unlink())
        self.assertTrue(_issue_findings(report, "#855"))

    def test_19_855_missing_driver_loader_caps_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "android/driver_loader.h", "// empty"))
        self.assertTrue(_issue_findings(report, "#855"))

    def test_20_855_optional_runner_script_clean_when_valid(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "android/scripts/run_host_cpp_tests.sh", "#!/bin/sh\ntest_save_relay_bridge.cpp\n")
        )
        self.assertEqual(_issue_findings(report, "#855"), [])

    def test_21_855_optional_runner_script_warns_when_incomplete(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "android/scripts/run_host_cpp_tests.sh", "#!/bin/sh\necho hi\n")
        )
        self.assertTrue(any(f["severity"] == "warning" for f in _issue_findings(report, "#855")))

    def test_22_854_missing_apksigner_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "android/scripts/build_apks.sh", "aapt2\nzipalign\n"))
        self.assertTrue(_issue_findings(report, "#854"))

    def test_23_854_missing_sha256_file_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "crates/core/src/hub_android.rs", "pub fn is_valid_apk_path() {}\n"))
        self.assertTrue(_issue_findings(report, "#854"))

    def test_24_cli_strict_fails_on_warning_and_normal_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _build_valid_tree(base)
            _write(base, "app/lang/fr/LC_MESSAGES/uncharted-app.po", 'msgid "only"\nmsgstr "one"\n')
            with contextlib.redirect_stdout(io.StringIO()):
                rc_normal = AUDITOR.main(["--repo-root", str(base)])
                rc_strict = AUDITOR.main(["--repo-root", str(base), "--strict"])
        self.assertEqual(rc_normal, 0)
        self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
