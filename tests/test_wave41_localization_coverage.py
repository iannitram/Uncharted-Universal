#!/usr/bin/env python3
"""Unit tests for tools/check_localization_coverage.py (Refs #882)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_localization_coverage.py"
ALL_LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")


def _write_file(root: Path, rel_path: str, content: str) -> None:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _run_tool(root: Path, *extra_args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL_PATH), "--root", str(root), *extra_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _create_all_locales(root: Path, po_content: str | None = None) -> None:
    for loc in ALL_LOCALES:
        loc_dir = root / "app" / "lang" / loc
        loc_dir.mkdir(parents=True, exist_ok=True)
        if po_content is not None:
            (loc_dir / "app.po").write_text(po_content, encoding="utf-8", newline="\n")


class TestLocalizationCoverageChecker(unittest.TestCase):
    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "app/ui/app.slint",
                (
                    "export component App {\n"
                    '    text: @tr("Play");\n'
                    '    label: active ? @tr("Saves") : @tr("Settings");\n'
                    '    text: "";\n'
                    '    text: " : / - ";\n'
                    "}\n"
                ),
            )
            _create_all_locales(
                root,
                (
                    'msgid ""\n'
                    'msgstr ""\n'
                    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
                    "\n"
                    'msgid "Play"\n'
                    'msgstr "Jugar"\n'
                ),
            )
            _write_file(
                root,
                "app/src/main.rs",
                (
                    "fn apply_settings(ui: &App, texts: &Texts) {}\n"
                    "fn apply_first(ui: &App, texts: &Texts) {}\n"
                    "fn apply_saves(ui: &App, texts: &Texts) {}\n"
                    "fn apply_trophies(ui: &App, texts: &Texts) {}\n"
                    "fn show_fleet(ui: &App, texts: &Texts) {}\n"
                ),
            )
            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["total_findings"], 0)
            self.assertEqual(data["slint_untranslated"], [])
            self.assertEqual(data["locales_missing"], [])
            self.assertEqual(data["rust_gaps"], [])
            self.assertEqual(len(data["locales_found"]), 7)

    def test_ternary_and_concat_untranslated_exact_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_all_locales(root)
            _write_file(
                root,
                "app/ui/app.slint",
                (
                    "export component App {\n"
                    '    text: @tr("OK");\n'
                    '    label: cond ? "Saves" : "Settings";\n'
                    '    text: @tr("Count") + " items";\n'
                    "}\n"
                ),
            )
            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            lines = [item["line"] for item in data["slint_untranslated"]]
            self.assertEqual(lines, [3, 3, 4])
            self.assertEqual(data["total_findings"], 3)

    def test_comments_containing_text_properties_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_all_locales(root)
            _write_file(
                root,
                "app/ui/app.slint",
                (
                    "export component App {\n"
                    '    // text: "Foo"\n'
                    "    /*\n"
                    '     * label: "Bar"\n'
                    "     */\n"
                    '    text: @tr("Valid");\n'
                    "}\n"
                ),
            )
            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["slint_untranslated"], [])
            self.assertEqual(data["total_findings"], 0)

    def test_missing_locales_and_empty_msgstr_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for loc in ("de", "fr", "ja"):
                (root / "app" / "lang" / loc).mkdir(parents=True, exist_ok=True)
            _write_file(
                root,
                "app/lang/de/app.po",
                (
                    'msgid ""\n'
                    'msgstr ""\n'
                    '"Language: de\\n"\n'
                    "\n"
                    'msgid "Play"\n'
                    'msgstr ""\n'
                    "\n"
                    'msgid "Quit"\n'
                    'msgstr "Beenden"\n'
                    "\n"
                    'msgid "Long "\n'
                    '"label"\n'
                    'msgstr ""\n'
                ),
            )
            proc = _run_tool(root, "--json")
            self.assertEqual(proc.returncode, 0)
            data = json.loads(proc.stdout)
            self.assertEqual(data["locales_found"], ["de", "fr", "ja"])
            self.assertEqual(data["locales_missing"], ["es", "it", "pt", "zh-CN"])
            self.assertEqual(data["empty_msgstr_counts"], {"de": 2})
            self.assertEqual(data["total_findings"], 6)

    def test_rust_handler_missing_texts_and_wildcard_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_all_locales(root)
            _write_file(
                root,
                "app/src/main.rs",
                (
                    "fn apply_settings(ui: &App) {\n"
                    "    let _ = match choice.id {\n"
                    '        "a" => String::from("A"),\n'
                    "        _ => choice.label.clone(),\n"
                    "    };\n"
                    "}\n"
                    "fn show_fleet(ui: &App, texts: &Texts) {\n"
                    "    // _ => choice.label.clone()\n"
                    "}\n"
                ),
            )
            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertEqual(len(data["rust_gaps"]), 2)
            details = [g["detail"] for g in data["rust_gaps"]]
            self.assertTrue(any("&Texts" in d for d in details))
            self.assertTrue(any("choice.label.clone()" in d for d in details))

    def test_missing_optional_files_do_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = _run_tool(root, "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["slint_untranslated"], [])
            self.assertEqual(data["rust_gaps"], [])
            self.assertEqual(len(data["locales_missing"]), 7)
            self.assertEqual(data["total_findings"], 7)

    def test_json_schema_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = _run_tool(root, "--json")
            self.assertEqual(proc.returncode, 0)
            data = json.loads(proc.stdout)
            expected_keys = {
                "slint_untranslated",
                "locales_found",
                "locales_missing",
                "empty_msgstr_counts",
                "rust_gaps",
                "total_findings",
            }
            self.assertEqual(set(data.keys()), expected_keys)


if __name__ == "__main__":
    unittest.main()
