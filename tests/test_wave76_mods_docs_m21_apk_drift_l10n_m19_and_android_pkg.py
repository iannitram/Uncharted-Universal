# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 76 Wave 5 invariant auditor across all 7 issues and CLI modes.
# How it fits: Verifies positive, negative, optional-file, UTF-8 error, and CLI contracts in-process or skips.
# What to read next: tools/check_wave76_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py.
"""Unit tests for Wave 76 Wave 5 auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave76_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py"
)
SPEC = importlib.util.spec_from_file_location("wave76_w5_auditor", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _sample_po(count: int = 5) -> str:
    return "\n".join(f'msgid "k{i}"\nmsgstr "v{i}"\n' for i in range(count))


def _build_clean_repo(root: Path) -> None:
    tr_tok = "@" + "tr("
    _write(
        root,
        "docs/continue-screen.md",
        "# The Continue screen brief: Uncharted 1, 2 and 3\n"
        "## Save card fields\n## Actions\n## Controller path, all states\n"
        "<data>/input.ini mouse_raw mouse_aim_sensitivity BB_SAVEDATA_DIRS\n",
    )
    calls = "\n".join(f'  text: {tr_tok}"Item {i}");' for i in range(10))
    _write(
        root,
        "app/ui/app.slint",
        "export component FocusButton {}\nexport component GameStrip {}\n"
        "export component SavesRow {}\nexport component Prompt {}\n"
        f"{calls}\n",
    )
    _write(
        root,
        "crates/runtime/src/display.rs",
        "pub struct ResizeMonitor;\npub fn uncharted_runtime_safe_area() {}\n"
        "pub fn uncharted_runtime_display_fov() {}\n",
    )
    _write(root, "crates/core/src/aspect.rs", "pub fn render_size() {}\n")
    _write(
        root,
        "crates/core/src/render_size.rs",
        "pub fn to_byte_write() {}\n// Error::RenderSize\n",
    )
    _write(root, "android/apk/src/game.rs", "pub const fn key() -> &'static str { \"u1\" }\n")
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        '<manifest package="@PACKAGE_NAME@"><application><activity/></application></manifest>\n',
    )
    _write(root, "crates/core/src/games.rs", "pub fn key() {}\n// Uncharted\n")
    _write(root, "app/src/lang.rs", "const PATH: &str = \"LC_MESSAGES/uncharted-app.po\";\n")
    for locale in MOD.LOCALES:
        _write(root, f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po", _sample_po(5))
    _write(
        root,
        "crates/core/src/update.rs",
        "pub struct Updated;\npub fn update() { backup::backup_saves(); saves::is_synced(); }\n",
    )
    _write(root, "crates/cli/src/commands/hub.rs", "pub fn hub() { update(); }\n")
    _write(root, "app/src/main.rs", "fn main() { hub(); }\n")
    for cpp in (
        "android/test_save_relay_bridge.cpp",
        "android/test_save_relay_real.cpp",
        "android/test_wave17_driver_loader.cpp",
    ):
        _write(root, cpp, "#include <cassert>\nint main() { assert(true); return 0; }\n")
    _write(root, "android/driver_loader.h", "struct BbAndroidVulkanCaps {};\n")
    _write(root, "android/driver_loader.cpp", '#include "driver_loader.h"\n')
    _write(root, "android/save_relay_bridge.h", "struct SaveRelayHttpSink {};\n")
    _write(root, "android/save_relay_bridge.cpp", "// save_relay implementation\n")
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/usr/bin/env bash\naapt2 version\nzipalign -c 4 a.apk\napksigner verify a.apk\n",
    )
    _write(
        root,
        "crates/core/src/hub_android.rs",
        "pub fn sha256_file() {}\npub fn is_valid_apk_path() -> bool { true }\n",
    )


class TestWave76Wave5(unittest.TestCase):
    def _with_repo(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        _build_clean_repo(root)
        return root

    def _issue_errors(self, report: dict, issue: int) -> list[dict]:
        return [f for f in report["findings"] if f["issue"] == issue]

    def test_01_wave_and_issues_constants(self) -> None:
        self.assertEqual(MOD.WAVE, 76)
        self.assertEqual(MOD.ISSUES, (832, 940, 915, 882, 872, 855, 854))

    def test_02_clean_repo_passes(self) -> None:
        root = self._with_repo()
        report = MOD.audit_repo(root)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["by_issue"], {str(i): 0 for i in MOD.ISSUES})

    def test_03_run_audit_alias(self) -> None:
        root = self._with_repo()
        self.assertIs(MOD.run_audit, MOD.audit_repo)
        self.assertEqual(MOD.run_audit(root), MOD.audit_repo(root))

    def test_04_empty_root_reports_all_issues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = MOD.audit_repo(Path(td))
            self.assertFalse(report["ok"])
            for issue in MOD.ISSUES:
                self.assertGreater(report["by_issue"][str(issue)], 0)

    def test_05_832_missing_doc_marker(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "docs/continue-screen.md",
            "# The Continue screen brief: Uncharted 1, 2 and 3\n"
            "## Save card fields\n## Actions\n## Controller path, all states\n"
            "<data>/input.ini mouse_raw mouse_aim_sensitivity\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 832)
        self.assertEqual(len(errs), 1)
        self.assertIn("BB_SAVEDATA_DIRS", errs[0]["message"])

    def test_06_832_missing_slint_widget(self) -> None:
        root = self._with_repo()
        tr_tok = "@" + "tr("
        calls = "\n".join(f'  text: {tr_tok}"Item {i}");' for i in range(10))
        _write(root, "app/ui/app.slint", f"FocusButton GameStrip SavesRow\n{calls}\n")
        errs = self._issue_errors(MOD.audit_repo(root), 832)
        self.assertEqual(len(errs), 1)
        self.assertIn("Prompt", errs[0]["message"])

    def test_07_940_missing_fov_symbol(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "crates/runtime/src/display.rs",
            "ResizeMonitor uncharted_runtime_safe_area\n",
        )
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 940)), 1)

    def test_08_940_missing_render_size_error(self) -> None:
        root = self._with_repo()
        _write(root, "crates/core/src/render_size.rs", "pub fn to_byte_write() {}\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 940)), 1)

    def test_09_915_missing_manifest_package_placeholder(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "android/apk/AndroidManifest.xml.in",
            "<manifest><application><activity/></application></manifest>\n",
        )
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 915)), 1)

    def test_10_915_missing_games_rs_key(self) -> None:
        root = self._with_repo()
        _write(root, "crates/core/src/games.rs", "// Uncharted only\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 915)), 1)

    def test_11_882_insufficient_slint_tr_calls(self) -> None:
        root = self._with_repo()
        tr_tok = "@" + "tr("
        calls = "\n".join(f'  text: {tr_tok}"Item {i}");' for i in range(9))
        _write(
            root,
            "app/ui/app.slint",
            f"FocusButton GameStrip SavesRow Prompt\n{calls}\n",
        )
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 882)), 1)

    def test_12_882_missing_locale_file(self) -> None:
        root = self._with_repo()
        (root / "app/lang/zh-CN/LC_MESSAGES/uncharted-app.po").unlink()
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 882)), 1)

    def test_13_882_locale_too_few_msgid(self) -> None:
        root = self._with_repo()
        _write(root, "app/lang/de/LC_MESSAGES/uncharted-app.po", _sample_po(4))
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 882)), 1)

    def test_14_882_missing_po_path_in_lang_rs(self) -> None:
        root = self._with_repo()
        _write(root, "app/src/lang.rs", "// no catalog path\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 882)), 1)

    def test_15_872_missing_backup_call(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "crates/core/src/update.rs",
            "pub struct Updated;\npub fn update() { saves::is_synced(); }\n",
        )
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 872)), 1)

    def test_16_872_missing_hub_in_main(self) -> None:
        root = self._with_repo()
        _write(root, "app/src/main.rs", "fn main() {}\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 872)), 1)

    def test_17_855_optional_runner_script_valid(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "android/scripts/run_host_cpp_tests.sh",
            "#!/usr/bin/env bash\nclang++ android/test_save_relay_bridge.cpp\n",
        )
        self.assertTrue(MOD.audit_repo(root)["clean"])

    def test_18_855_optional_runner_script_missing_entry(self) -> None:
        root = self._with_repo()
        _write(root, "android/scripts/run_host_cpp_tests.sh", "#!/usr/bin/env bash\necho ok\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 855)), 1)

    def test_19_855_cpp_missing_cassert(self) -> None:
        root = self._with_repo()
        _write(root, "android/test_save_relay_real.cpp", "int main() { return 0; }\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 855)), 1)

    def test_20_854_missing_apksigner(self) -> None:
        root = self._with_repo()
        _write(root, "android/scripts/build_apks.sh", "aapt2 zipalign\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 854)), 1)

    def test_21_854_missing_apk_validator(self) -> None:
        root = self._with_repo()
        _write(root, "crates/core/src/hub_android.rs", "pub fn sha256_file() {}\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 854)), 1)

    def test_22_invalid_utf8_emits_error(self) -> None:
        root = self._with_repo()
        (root / "android/driver_loader.h").write_bytes(b"\xff\xfe\xfd")
        errs = self._issue_errors(MOD.audit_repo(root), 855)
        self.assertTrue(errs)
        self.assertEqual(errs[0]["severity"], "error")

    def test_23_cli_json_and_error_exit(self) -> None:
        root = self._with_repo()
        (root / "android/scripts/build_apks.sh").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(root), "--json"])
        self.assertEqual(rc, 1)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["wave"], 76)
        self.assertFalse(parsed["ok"])

    def test_24_cli_strict_text_mode(self) -> None:
        root = self._with_repo()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(root), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Wave 76 (OK)", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
