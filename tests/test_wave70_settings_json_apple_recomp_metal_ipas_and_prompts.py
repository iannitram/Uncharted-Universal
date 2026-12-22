# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 70 Wave 4 auditor covering 7 issues and CLI modes.
# How it fits: Verifies clean, error, warning, and JSON/--strict contracts in-process with tempfile fixtures.
# What to read next: tools/check_wave70_settings_json_apple_recomp_metal_ipas_and_prompts.py.
"""Unit tests for Wave 70 Wave 4 auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

CHECKER_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave70_settings_json_apple_recomp_metal_ipas_and_prompts.py"
)
SPEC = importlib.util.spec_from_file_location("wave70_wave4_checker", CHECKER_PATH)
assert SPEC is not None and SPEC.loader is not None
CHECKER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CHECKER
SPEC.loader.exec_module(CHECKER)


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "app/src/settings_store.rs", 'const F: &str = "settings.json"; fs::rename(a, b);')
    _write(root, "crates/core/src/language.rs", 'const F: &str = "settings.json"; fs::rename(a, b);')
    _write(root, "crates/core/src/launch_settings.rs", 'const F: &str = "settings.json";')
    _write(root, "app/src/settings_file.rs", 'const F: &str = "settings.json"; fs::rename(a, b);')
    _write(root, "crates/cli/src/commands.rs", "let p = Choice::from_id(button_prompts);")
    _write(root, "crates/recomp/src/lib.rs", "// ADR 0006\npub const API_VERSION: u32 = 1; // bbcpu\n")
    _write(root, "crates/recomp/src/guard.rs", 'pub fn check_output_dir() { let _ = "recomp-out"; }\n')
    _write(root, ".github/workflows/apple-recomp.yml", "name: apple-recomp\n")
    _write(root, "tests/apple_metal/probe.m", "id dev = MTLCreateSystemDefaultDevice(); uint32_t crc = 0;")
    _write(root, "docs/apple/metal-renderer-inventory.md", "# Metal inventory\n")
    _write(root, "packaging/macos/bundle.sh", "#!/bin/sh\necho uncharted-macos.zip codesign\n")
    _write(root, "tools/write_ci_manifest.py", 'ARCHIVE = "uncharted-macos.zip"\n')
    _write(root, "apple/package_ipa.sh", "#!/bin/sh\nmkdir -p Payload\n")
    _write(root, "apple/check_ios.sh", "#!/bin/sh\necho entitlements\n")
    _write(root, "apple/ios/Info.plist.in", "<plist><dict></dict></plist>\n")
    _write(
        root,
        "crates/runtime/src/pad/apple.rs",
        "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad GCExtendedGamepad "
        "Switch Pro Controller PromptFamily PROMPTS_PLAYSTATION PROMPTS_NINTENDO "
        "PROMPTS_XBOX prompt_family manual_override\n",
    )
    _write(
        root,
        "apple/ios/App/TitleViewController.swift",
        'let touchControlsHidden = true\nlet p = "Would you like to download the rest of the game files?"\n',
    )
    _write(root, "apple/ios/App/RelayHost.swift", "final class RelayHost {}\n")
    _write(root, "apple/ios/components.lock.json", "{}\n")
    _write(root, "apple/ios/games.json", "[]\n")


def _issue_severities(report: dict, issue: int) -> list[str]:
    return [item["severity"] for item in report["by_issue"][str(issue)]]


class TestWave70Wave4Auditor(unittest.TestCase):
    """24 tests covering all 7 Wave 4 issues and CLI contracts."""

    def _run_clean(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        _make_clean_repo(root)
        return tmp, root

    def test_921_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["921"], [])

    def test_921_error_missing_rename(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "app/src/settings_store.rs", 'const F: &str = "settings.json";')
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 921))

    def test_921_warning_non_atomic_and_manual_prompt(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "app/src/settings_file.rs", "fs::write(path, data);")
            _write(root, "crates/cli/src/commands.rs", "let _ = button_prompts;")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 921), ["warning", "warning"])

    def test_396_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["396"], [])

    def test_396_error_hardcoded_addr(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "crates/recomp/src/lib.rs", "// ADR 0006\nconst BASE: u64 = 0x7020000000;\n")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 396))

    def test_396_warning_workflow_missing(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            (root / ".github/workflows/apple-recomp.yml").unlink()
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 396), ["warning"])

    def test_408_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["408"], [])

    def test_408_error_forbidden_ref(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "tests/apple_metal/probe.m", "MTLCreateSystemDefaultDevice(); crc; gpu/bbnet20")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 408))

    def test_408_warning_inventory_missing(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            (root / "docs/apple/metal-renderer-inventory.md").unlink()
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 408), ["warning"])

    def test_409_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["409"], [])

    def test_409_error_forbidden_entitlement(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "apple/package_ipa.sh", "Payload increased-memory-limit")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 409))

    def test_409_warning_obsolete_1x(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "packaging/macos/bundle.sh", "uncharted-macos.zip codesign 1.x")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 409), ["warning"])

    def test_410_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["410"], [])

    def test_410_error_missing_controller(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "crates/runtime/src/pad/apple.rs", "PromptFamily prompt_family manual_override")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 410))

    def test_410_warning_missing_touch_hidden(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(
                root,
                "apple/ios/App/TitleViewController.swift",
                '"Would you like to download the rest of the game files?"',
            )
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 410), ["warning"])

    def test_441_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["441"], [])

    def test_441_error_missing_prompt_family(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(
                root,
                "crates/runtime/src/pad/apple.rs",
                "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Controller",
            )
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 441))

    def test_441_warning_missing_manual_override(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(
                root,
                "crates/runtime/src/pad/apple.rs",
                "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Controller "
                "PromptFamily prompt_family",
            )
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 441), ["warning"])

    def test_523_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["523"], [])

    def test_523_error_missing_games_json(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            (root / "apple/ios/games.json").unlink()
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 523))

    def test_523_warning_missing_first_boot_prompt(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "apple/ios/App/TitleViewController.swift", "let touchControlsHidden = true")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 523), ["warning"])

    def test_cli_json_clean_schema(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            expected_keys = (
                "wave",
                "issues",
                "total_findings",
                "error_count",
                "warning_count",
                "clean",
                "by_issue",
                "findings",
            )
            for key in expected_keys:
                self.assertIn(key, payload)
            self.assertEqual(payload["wave"], 70)
            self.assertTrue(payload["clean"])

    def test_cli_strict_passes_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)

    def test_cli_strict_fails_on_warning(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            (root / ".github/workflows/apple-recomp.yml").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])
            self.assertEqual(payload["error_count"], 0)
            self.assertEqual(payload["warning_count"], 1)


if __name__ == "__main__":
    unittest.main()
