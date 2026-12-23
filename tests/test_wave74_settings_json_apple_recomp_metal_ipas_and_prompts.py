# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 74 Wave 4 auditor behavior across clean synthetic repos, per-issue mutations, and CLI JSON/text modes.
# How it fits: Exercises tools/check_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py with 24 hermetic unit tests and zero skips.
# What to read next: tools/check_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py.
"""Unit tests for the Wave 74 Wave 4 static auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py"
)
_SPEC = importlib.util.spec_from_file_location("wave74_w4_auditor", _AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "app/src/settings_store.rs", "pub fn save() { std::fs::rename(a, b); }\n")
    _write(root, "crates/core/src/language.rs", "pub fn write_lang() { std::fs::rename(a, b); }\n")
    _write(root, "crates/core/src/launch_settings.rs", "pub struct LaunchSettings;\n")
    _write(root, "app/src/settings_file.rs", "pub struct SettingsFile;\n")
    _write(root, "crates/cli/src/commands.rs", "pub fn run() {}\n")

    _write(root, "crates/recomp/src/lib.rs", "// See ADR 0006 for layout.\npub fn init() {}\n")
    _write(
        root,
        "crates/recomp/src/guard.rs",
        'pub fn check_output_dir() { let _ = "recomp-out"; }\n'
        '#[cfg(test)]\nmod tests { const _S: &str = "' + "CUSA" + '00001"; }\n',
    )
    _write(root, ".github/workflows/apple-recomp.yml", "name: apple-recomp\n")

    _write(
        root,
        "tests/apple_metal/probe.m",
        "id dev = MTLCreateSystemDefaultDevice(); uint32_t crc = 0;\n",
    )
    _write(root, "docs/apple/metal-renderer-inventory.md", "# Metal inventory\n")

    _write(root, "packaging/macos/bundle.sh", "#!/bin/sh\necho bundle\n")
    _write(root, "tools/write_ci_manifest.py", "ASSET = 'uncharted-macos.zip'\n")
    _write(root, "apple/package_ipa.sh", "#!/bin/sh\necho ipa\n")
    _write(root, "apple/check_ios.sh", "#!/bin/sh\necho check\n")
    _write(root, "apple/ios/Info.plist.in", "<plist><dict></dict></plist>\n")

    _write(
        root,
        "crates/runtime/src/pad/apple.rs",
        "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Controller\n"
        "pub enum PromptFamily { PlayStation } pub fn prompt_family() {}\n",
    )

    _write(root, "apple/ios/App/RelayHost.swift", "struct RelayHost {}\n")
    _write(root, "apple/ios/components.lock.json", "{}\n")
    _write(root, "apple/ios/games.json", "[]\n")


class TestWave74Wave4Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _audit(self) -> dict:
        return _MOD.audit_repo(self.root)

    def test_01_clean_repo_passes(self) -> None:
        report = self._audit()
        self.assertEqual(report["wave"], 74)
        self.assertEqual(report["issues"], [921, 396, 408, 409, 410, 441, 523])
        self.assertTrue(report["clean"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(set(report["by_issue"].keys()), {str(i) for i in _MOD.ISSUES})

    def test_02_run_audit_alias_matches(self) -> None:
        self.assertIs(_MOD.run_audit, _MOD.audit_repo)

    def test_03_921_missing_rename_in_settings_store(self) -> None:
        _write(self.root, "app/src/settings_store.rs", "pub fn save() {}\n")
        self.assertEqual(self._audit()["by_issue"]["921"], 1)

    def test_04_921_missing_rename_in_language(self) -> None:
        _write(self.root, "crates/core/src/language.rs", "pub fn write_lang() {}\n")
        self.assertEqual(self._audit()["by_issue"]["921"], 1)

    def test_05_921_empty_cli_commands_file(self) -> None:
        _write(self.root, "crates/cli/src/commands.rs", "   \n")
        self.assertEqual(self._audit()["by_issue"]["921"], 1)

    def test_06_396_missing_adr_0006(self) -> None:
        _write(self.root, "crates/recomp/src/lib.rs", "pub fn init() {}\n")
        self.assertEqual(self._audit()["by_issue"]["396"], 1)

    def test_07_396_forbidden_hardcoded_address(self) -> None:
        _write(self.root, "crates/recomp/src/lib.rs", "// ADR 0006 0x7020000000\n")
        self.assertEqual(self._audit()["by_issue"]["396"], 1)

    def test_08_396_forbidden_title_id_in_lib(self) -> None:
        _write(self.root, "crates/recomp/src/lib.rs", "// ADR 0006 " + "CUSA" + "12345\n")
        self.assertEqual(self._audit()["by_issue"]["396"], 1)

    def test_09_396_forbidden_title_id_in_guard_prod_slice(self) -> None:
        _write(
            self.root,
            "crates/recomp/src/guard.rs",
            'pub fn check_output_dir() { let _ = "recomp-out ' + "CUSA" + '11111"; }\n',
        )
        self.assertEqual(self._audit()["by_issue"]["396"], 1)

    def test_10_396_missing_apple_recomp_workflow(self) -> None:
        (self.root / ".github/workflows/apple-recomp.yml").unlink()
        self.assertEqual(self._audit()["by_issue"]["396"], 1)

    def test_11_408_missing_metal_device_call(self) -> None:
        _write(self.root, "tests/apple_metal/probe.m", "uint32_t crc = 0;\n")
        self.assertEqual(self._audit()["by_issue"]["408"], 1)

    def test_12_408_forbidden_bbnet20_reference(self) -> None:
        _write(
            self.root,
            "tests/apple_metal/probe.m",
            "MTLCreateSystemDefaultDevice(); uint32_t crc = 0; // gpu/bbnet20\n",
        )
        self.assertEqual(self._audit()["by_issue"]["408"], 1)

    def test_13_408_missing_metal_inventory_doc(self) -> None:
        (self.root / "docs/apple/metal-renderer-inventory.md").unlink()
        self.assertEqual(self._audit()["by_issue"]["408"], 1)

    def test_14_409_obsolete_1x_in_macos_bundle(self) -> None:
        _write(self.root, "packaging/macos/bundle.sh", "#!/bin/sh\n# version 1.x\n")
        self.assertEqual(self._audit()["by_issue"]["409"], 1)

    def test_15_409_missing_macos_zip_in_manifest(self) -> None:
        _write(self.root, "tools/write_ci_manifest.py", "ASSET = 'other.zip'\n")
        self.assertEqual(self._audit()["by_issue"]["409"], 1)

    def test_16_409_forbidden_entitlement_in_package_ipa(self) -> None:
        _write(self.root, "apple/package_ipa.sh", "# increased-memory-limit\n")
        self.assertEqual(self._audit()["by_issue"]["409"], 1)

    def test_17_409_forbidden_entitlement_in_info_plist(self) -> None:
        _write(self.root, "apple/ios/Info.plist.in", "<key>extended-virtual-addressing</key>\n")
        self.assertEqual(self._audit()["by_issue"]["409"], 1)

    def test_18_410_missing_switch_pro_controller(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/apple.rs",
            "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad PromptFamily prompt_family\n",
        )
        self.assertEqual(self._audit()["by_issue"]["410"], 1)

    def test_19_441_missing_prompt_family(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/apple.rs",
            "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Controller\n",
        )
        self.assertEqual(self._audit()["by_issue"]["441"], 2)

    def test_20_523_missing_relay_host_swift(self) -> None:
        (self.root / "apple/ios/App/RelayHost.swift").unlink()
        self.assertEqual(self._audit()["by_issue"]["523"], 1)

    def test_21_523_empty_ios_games_json(self) -> None:
        _write(self.root, "apple/ios/games.json", "  \n")
        self.assertEqual(self._audit()["by_issue"]["523"], 1)

    def test_22_cli_clean_json_and_strict_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["clean"])

    def test_23_cli_repo_root_alias_text_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--repo-root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertIn("CLEAN", buf.getvalue())

    def test_24_cli_failure_returns_one(self) -> None:
        (self.root / "apple/check_ios.sh").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--strict"])
        self.assertEqual(rc, 1)
        self.assertIn("FAIL", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
