# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Exercises all 24 unit tests for the Wave 78 Wave 4 auditor using clean synthetic repo trees and targeted mutations.
# How it fits: Validates CLI exit codes, JSON schema, per-issue attribution, and repository hygiene rules without external process calls.
# What to read next: tools/check_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py.
"""Unit tests for check_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOL_REL = "tools/check_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py"
_TOOL_PATH = _REPO_ROOT / _TOOL_REL


def _load_module():
    spec = importlib.util.spec_from_file_location("wave78_wave4_auditor", _TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {_TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MOD = _load_module()

_CLEAN_FILES: dict[str, str] = {
    "app/src/settings_store.rs": "pub fn save() { std::fs::rename(a, b).unwrap(); }\n",
    "crates/core/src/language.rs": "pub fn write_lang() { std::fs::rename(a, b).unwrap(); }\n",
    "crates/core/src/launch_settings.rs": "pub struct LaunchSettings;\n",
    "app/src/settings_file.rs": "pub struct SettingsFile;\n",
    "crates/cli/src/commands.rs": "pub fn run_cli() {}\n",
    "crates/recomp/src/lib.rs": "// Implements ADR 0006 layout.\npub fn recomp() {}\n",
    "crates/recomp/src/guard.rs": (
        "pub fn check_output_dir(p: &str) -> bool { p.contains(\"recomp-out\") }\n"
        "#[cfg(test)]\n"
        "mod tests { const _SAMPLE: &str = \"" + "CUSA" + "02320\"; }\n"
    ),
    ".github/workflows/apple-recomp.yml": "name: apple-recomp\non: [push]\n",
    "tests/apple_metal/probe.m": (
        "id dev = MTLCreateSystemDefaultDevice();\n"
        "unsigned int crc = 0;\n"
    ),
    "docs/apple/metal-renderer-inventory.md": "# Metal renderer inventory\n",
    "packaging/macos/bundle.sh": "#!/bin/sh\necho bundling macOS\n",
    "tools/write_ci_manifest.py": "ARTIFACT = 'uncharted-macos.zip'\n",
    "apple/package_ipa.sh": "#!/bin/sh\necho packaging ipa\n",
    "apple/check_ios.sh": "#!/bin/sh\necho checking ios\n",
    "apple/ios/Info.plist.in": "<plist><dict><key>CFBundleName</key><string>App</string></dict></plist>\n",
    "crates/runtime/src/pad/apple.rs": (
        "pub enum PromptFamily { PlayStation, Xbox }\n"
        "pub fn prompt_family() -> PromptFamily { PromptFamily::Xbox }\n"
        "// Supports GCXboxGamepad, GCDualShockGamepad, GCDualSenseGamepad, Switch Pro Controller.\n"
    ),
    "apple/ios/App/RelayHost.swift": "final class RelayHost {}\n",
    "apple/ios/components.lock.json": '{"version": "1.0"}\n',
    "apple/ios/games.json": '{"games": []}\n',
}


def _populate_clean_repo(root: Path) -> None:
    for rel_path, content in _CLEAN_FILES.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = MOD.main(argv)
    return rc, buf.getvalue()


class Wave78Wave4AuditorTests(unittest.TestCase):
    """24 targeted tests covering Wave 78 Wave 4 invariants and CLI behavior."""

    def test_01_exports_and_clean_repo_report(self) -> None:
        self.assertEqual(MOD.WAVE, 78)
        self.assertEqual(MOD.ISSUES, (921, 396, 408, 409, 410, 441, 523))
        self.assertIs(MOD.run_audit, MOD.audit_repo)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            report = MOD.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["warning_count"], 0)
            self.assertEqual(report["by_issue"], {str(i): 0 for i in MOD.ISSUES})

    def test_02_cli_clean_strict_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            rc, out = _run_cli(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(out)
            self.assertEqual(parsed["wave"], 78)
            self.assertTrue(parsed["clean"])

    def test_03_cli_repo_root_alias_and_text_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            rc, out = _run_cli(["--repo-root", str(root)])
            self.assertEqual(rc, 0)
            self.assertIn("Wave 78 audit:", out)
            self.assertIn("clean=True", out)

    def test_04_921_missing_rename_in_settings_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "app/src/settings_store.rs", "pub fn save() {}\n")
            report = MOD.audit_repo(root)
            self.assertGreaterEqual(report["by_issue"]["921"], 1)
            self.assertTrue(any(f["issue"] == 921 for f in report["findings"]))

    def test_05_921_missing_rename_in_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/language.rs", "pub fn write_lang() {}\n")
            report = MOD.audit_repo(root)
            self.assertGreaterEqual(report["by_issue"]["921"], 1)

    def test_06_921_empty_cli_commands_and_missing_settings_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/cli/src/commands.rs", "   \n")
            (root / "app/src/settings_file.rs").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["921"], 2)

    def test_07_396_lib_missing_adr_0006(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/recomp/src/lib.rs", "pub fn recomp() {}\n")
            report = MOD.audit_repo(root)
            self.assertGreaterEqual(report["by_issue"]["396"], 1)

    def test_08_396_lib_forbidden_addr_and_title_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            bad = "ADR 0006 0x7020000000 " + "CUSA" + "02320" + "\n"
            _write(root, "crates/recomp/src/lib.rs", bad)
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["396"], 2)

    def test_09_396_guard_missing_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/recomp/src/guard.rs", "pub fn noop() {}\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["396"], 2)

    def test_10_396_guard_title_id_in_production_slice_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            bad = (
                "pub fn check_output_dir(p: &str) -> bool { p.contains(\"recomp-out\") }\n"
                "pub const ID: &str = \"" + "CUSA" + "02320\";\n"
                "#[cfg(test)]\nmod tests {}\n"
            )
            _write(root, "crates/recomp/src/guard.rs", bad)
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["396"], 1)

    def test_11_396_missing_apple_recomp_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / ".github/workflows/apple-recomp.yml").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["396"], 1)

    def test_12_408_probe_missing_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "tests/apple_metal/probe.m", "int main() { return 0; }\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["408"], 2)

    def test_13_408_probe_forbidden_gpu_bbnet20(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            bad = "MTLCreateSystemDefaultDevice crc gpu/bbnet20\n"
            _write(root, "tests/apple_metal/probe.m", bad)
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["408"], 1)

    def test_14_408_empty_metal_inventory_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "docs/apple/metal-renderer-inventory.md", "")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["408"], 1)

    def test_15_409_bundle_forbids_1x_and_manifest_requires_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/macos/bundle.sh", "echo 1.x\n")
            _write(root, "tools/write_ci_manifest.py", "ARTIFACT = 'other.zip'\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["409"], 2)

    def test_16_409_ipa_and_plist_forbid_entitlements(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "apple/package_ipa.sh", "increased-memory-limit\n")
            _write(root, "apple/ios/Info.plist.in", "<key>extended-virtual-addressing</key>\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["409"], 2)

    def test_17_409_optional_plist_absent_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "apple/ios/Info.plist.in").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["409"], 0)

    def test_18_410_missing_controller_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/pad/apple.rs",
                "pub enum PromptFamily { PlayStation }\npub fn prompt_family() {}\n",
            )
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["410"], 4)
            self.assertEqual(report["by_issue"]["441"], 0)

    def test_19_441_missing_prompt_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/pad/apple.rs",
                "GCXboxGamepad GCDualShockGamepad GCDualSenseGamepad Switch Pro Controller\n",
            )
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["441"], 2)
            self.assertEqual(report["by_issue"]["410"], 0)

    def test_20_410_and_441_missing_apple_pad_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "crates/runtime/src/pad/apple.rs").unlink()
            report = MOD.audit_repo(root)
            self.assertGreaterEqual(report["by_issue"]["410"], 1)
            self.assertGreaterEqual(report["by_issue"]["441"], 1)

    def test_21_523_missing_relay_host_swift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "apple/ios/App/RelayHost.swift").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["523"], 1)

    def test_22_523_malformed_json_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "apple/ios/components.lock.json", "{bad json\n")
            _write(root, "apple/ios/games.json", "[1, 2,\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["523"], 2)

    def test_23_cli_failure_exit_code_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "apple/check_ios.sh").unlink()
            rc, out = _run_cli(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            parsed = json.loads(out)
            self.assertFalse(parsed["ok"])
            self.assertFalse(parsed["clean"])
            self.assertEqual(parsed["by_issue"]["409"], 1)

    def test_24_own_file_header_and_hygiene(self) -> None:
        for path in (_TOOL_PATH, Path(__file__).resolve()):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
            self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[2].startswith("# How it fits:"))
            self.assertTrue(lines[3].startswith("# What to read next:"))
            text = "\n".join(lines)
            for forbidden in ("sub" + "process", "GPL" + "-3", "skip" + "Test"):
                self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
