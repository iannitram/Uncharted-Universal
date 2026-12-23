# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 66 (Wave 4) auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest


def _load_checker():
    checker_path = (
        Path(__file__).resolve().parent.parent
        / "tools"
        / "check_wave66_settings_json_apple_recomp_metal_sidestore_and_prompts.py"
    )
    spec = importlib.util.spec_from_file_location("check_wave66_w4", checker_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(
        root,
        "app/src/settings_file.rs",
        "pub fn save_atomic() { let _ = std::fs::rename(\"a.tmp\", \"settings.json\"); }\n",
    )
    for rel in (
        "crates/core/src/language.rs",
        "crates/core/src/launch_settings.rs",
        "app/src/settings_store.rs",
    ):
        _write(root, rel, "use crate::settings_json::atomic_write;\n")
    _write(
        root,
        "crates/cli/src/commands.rs",
        "let _ = prompts::Choice::from_id(button_prompts);\n",
    )
    _write(
        root,
        "crates/recomp/README.md",
        "# AOT Recompiler\nNo JIT; interpreter fallback.\n"
        "Output: ~/Games/Uncharted-Universal/recomp-out/\n"
        "Configurable guest ranges. Never import bbnet20.\n",
    )
    _write(
        root,
        "apple/README.md",
        "# Apple Metal Renderer\nNarrow C ABI boundary (M20).\n"
        "Synthetic triangle + texture checksum probe.\n"
        "NOTICE attribution included. Never import gpu/bbnet20.\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "#!/usr/bin/env bash\n# Publishes uncharted-macos.zip\n",
    )
    _write(
        root,
        "tools/write_ci_manifest.py",
        "# SPDX-License-Identifier: GPL-2.0-only\nARTIFACT = 'uncharted-macos.zip'\n",
    )
    _write(
        root,
        "apple/ios/Entitlements.plist",
        "<?xml version='1.0'?><plist><dict/></plist>\n",
    )
    _write(
        root,
        "apple/controller/GameControllerMap.swift",
        "import GameController\n// GCController: Xbox, PlayStation, Switch Pro, Joy-Con, MFi\n"
        "final class GameControllerMap { var touchControlsHidden = false; func hotPlug() {} }\n",
    )
    _write(
        root,
        "apple/controller/ButtonPrompts.swift",
        "// GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad manualOverride\n",
    )
    _write(
        root,
        "bindings/ios/SaveRelay.swift",
        'let prompt = "Would you like to download the rest of the game files?"\n'
        "// HTTP Range resume, SHA256 verify, .part atomic move, Keychain PKCE\n",
    )


class Wave66Wave4AuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # #921 (3 tests)
    def test_921_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_921(self.root), [])

    def test_921_flags_non_atomic_fs_write(self) -> None:
        _write(self.root, "app/src/settings_file.rs", 'std::fs::write("settings.json", "{}");\n')
        findings = CHECKER.check_issue_921(self.root)
        self.assertTrue(any(f.severity == "error" and "Non-atomic" in f.message for f in findings))

    def test_921_flags_cli_manual_button_prompts_parse(self) -> None:
        _write(self.root, "crates/cli/src/commands.rs", "let _ = button_prompts;\n")
        findings = CHECKER.check_issue_921(self.root)
        self.assertTrue(any("Choice::from_id" in f.message for f in findings))

    # #396 (3 tests)
    def test_396_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_396(self.root), [])

    def test_396_flags_hardcoded_guest_base_address(self) -> None:
        _write(self.root, "crates/recomp/README.md", "base = 0x7020000000 interpreter recomp-out\n")
        findings = CHECKER.check_issue_396(self.root)
        self.assertTrue(any("0x7020000000" in f.message for f in findings))

    def test_396_flags_disallowed_bbnet20_reference(self) -> None:
        _write(self.root, "crates/recomp/README.md", "imports bbnet20 interpreter recomp-out\n")
        findings = CHECKER.check_issue_396(self.root)
        self.assertTrue(any("bbnet20" in f.message for f in findings))

    # #408 (3 tests)
    def test_408_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_408(self.root), [])

    def test_408_flags_gpu_bbnet20_import(self) -> None:
        _write(self.root, "apple/README.md", "uses gpu/bbnet20 c abi checksum notice\n")
        findings = CHECKER.check_issue_408(self.root)
        self.assertTrue(any("gpu/bbnet20" in f.message for f in findings))

    def test_408_warns_when_checksum_probe_missing(self) -> None:
        _write(self.root, "apple/README.md", "c abi notice\n")
        findings = CHECKER.check_issue_408(self.root)
        self.assertTrue(any(f.severity == "warning" and "checksum" in f.message for f in findings))

    # #409 (3 tests)
    def test_409_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_409(self.root), [])

    def test_409_flags_forbidden_ios_entitlements(self) -> None:
        _write(
            self.root,
            "apple/ios/Entitlements.plist",
            "<key>com.apple.developer.kernel.increased-memory-limit</key><true/>\n",
        )
        findings = CHECKER.check_issue_409(self.root)
        self.assertTrue(any("increased-memory-limit" in f.message for f in findings))

    def test_409_flags_missing_macos_zip_in_ci_manifest(self) -> None:
        _write(self.root, "tools/write_ci_manifest.py", "ARTIFACTS = []\n")
        findings = CHECKER.check_issue_409(self.root)
        self.assertTrue(any("uncharted-macos.zip" in f.message for f in findings))

    # #410 (3 tests)
    def test_410_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_410(self.root), [])

    def test_410_flags_missing_touch_hiding_symbol(self) -> None:
        _write(
            self.root,
            "apple/controller/GameControllerMap.swift",
            "GCController hotPlug Xbox PlayStation Switch\n",
        )
        findings = CHECKER.check_issue_410(self.root)
        self.assertTrue(any("touchControlsHidden" in f.message for f in findings))

    def test_410_flags_missing_controller_file(self) -> None:
        (self.root / "apple/controller/GameControllerMap.swift").unlink()
        findings = CHECKER.check_issue_410(self.root)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].severity, "error")

    # #441 (3 tests)
    def test_441_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_441(self.root), [])

    def test_441_flags_missing_dualsense_profile(self) -> None:
        _write(
            self.root,
            "apple/controller/ButtonPrompts.swift",
            "GCXboxGamepad GCDualShockGamepad manualOverride\n",
        )
        findings = CHECKER.check_issue_441(self.root)
        self.assertTrue(any("GCDualSenseGamepad" in f.message for f in findings))

    def test_441_warns_without_manual_override(self) -> None:
        _write(
            self.root,
            "apple/controller/ButtonPrompts.swift",
            "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad\n",
        )
        findings = CHECKER.check_issue_441(self.root)
        self.assertTrue(any("manual override" in f.message for f in findings))

    # #523 (3 tests)
    def test_523_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_523(self.root), [])

    def test_523_flags_missing_exact_first_boot_prompt(self) -> None:
        _write(
            self.root,
            "bindings/ios/SaveRelay.swift",
            "Range SHA256 .part Keychain\n",
        )
        findings = CHECKER.check_issue_523(self.root)
        self.assertTrue(
            any("Would you like to download the rest of the game files?" in f.message for f in findings)
        )

    def test_523_flags_missing_range_resume_primitive(self) -> None:
        _write(
            self.root,
            "bindings/ios/SaveRelay.swift",
            '"Would you like to download the rest of the game files?" SHA256 .part Keychain\n',
        )
        findings = CHECKER.check_issue_523(self.root)
        self.assertTrue(any("Range" in f.message for f in findings))

    # CLI / JSON / strict contract (3 tests)
    def test_cli_json_report_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 66)
        self.assertEqual(payload["issues"], [921, 396, 408, 409, 410, 441, 523])
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["total_findings"], 0)

    def test_cli_strict_returns_nonzero_on_finding(self) -> None:
        (self.root / "bindings/ios/SaveRelay.swift").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["clean"])
        self.assertGreaterEqual(payload["error_count"], 1)

    def test_cli_non_strict_text_mode_exits_zero(self) -> None:
        (self.root / "apple/README.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertIn("Wave 66 audit:", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
