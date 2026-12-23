# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Exercises all 24 unit tests for the Wave 78 Wave 5 auditor using clean synthetic repo trees and targeted mutations.
# How it fits: Validates CLI exit codes, JSON schema, per-issue attribution, cross-slot isolation, and repository hygiene rules without external process calls.
# What to read next: tools/check_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py.
"""Unit tests for check_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py."""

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
_TOOL_REL = "tools/check_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py"
_TOOL_PATH = _REPO_ROOT / _TOOL_REL


def _load_module():
    spec = importlib.util.spec_from_file_location("wave78_wave5_auditor", _TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {_TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MOD = _load_module()

_CLEAN_FILES: dict[str, str] = {
    "packaging/macos/bundle.sh": "#!/bin/sh\necho firstboot macOS\n",
    "packaging/macos/components.lock.json": '{"relay_version": "v1.0.0-rc.3"}\n',
    "packaging/save-relay/upstream.json": (
        '{"tag": "v1.0.0-rc.3", "commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"}\n'
    ),
    "packaging/save-relay/uncharted-1.json": '{"patterns": ["SAVEDATA01*/**"]}\n',
    "packaging/save-relay/uncharted-2.json": '{"patterns": ["SAVEDATA02*/**"]}\n',
    "packaging/save-relay/uncharted-3.json": '{"patterns": ["SAVEDATA03*/**"]}\n',
    "android/apk/src/entry.rs": "pub const MALI_VENDOR: u32 = 0x13B5;\n",
    "android/apk/src/display.rs": "pub struct DisplaySurface;\n",
    "android/apk/native/android_bridge.cpp": "extern \"C\" void bridge_init() {}\n",
    "android/apk/src/driver.rs": (
        "// 0x13B5 0x5143 dynamic_rendering synchronization2 "
        "timeline_semaphore buffer_device_address VK_KHR_swapchain\n"
    ),
    ".github/workflows/check.yml": (
        "env:\n  TARGET: x86_64-pc-windows-gnullvm\n  CARGO_BUILD_JOBS=4\n"
    ),
    "packaging/windows/package.sh": "#!/bin/sh\n./rust_faces.sh\npython3 bundle_relay.py\n",
    "SPEC.md": "# Spec\nRuntime lives under crates/runtime.\n",
    "PIPELINE.md": "# Pipeline\nWritten in Rust.\n",
    "crates/core/src/trophies.rs": "pub struct Trophy;\n",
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


class Wave78Wave5AuditorTests(unittest.TestCase):
    """24 targeted tests covering Wave 78 Wave 5 invariants and CLI behavior."""

    def test_01_exports_and_clean_repo_report(self) -> None:
        self.assertEqual(MOD.WAVE, 78)
        self.assertEqual(MOD.ISSUES, (252, 1148, 853, 536, 626, 628, 850))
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

    def test_04_252_missing_bundle_sh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "packaging/macos/bundle.sh").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["252"], 1)

    def test_05_252_components_lock_missing_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/macos/components.lock.json", '{"relay_version": "v0.9.0"}\n')
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["252"], 1)

    def test_06_252_components_lock_not_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/macos/components.lock.json", '["v1.0.0-rc.3"]\n')
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["252"], 1)

    def test_07_1148_upstream_missing_version_and_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/save-relay/upstream.json", '{"tag": "main"}\n')
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["1148"], 2)

    def test_08_1148_upstream_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/save-relay/upstream.json", "{broken\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["1148"], 1)

    def test_09_1148_uncharted_1_cross_slot_contamination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "packaging/save-relay/uncharted-1.json",
                '{"patterns": ["SAVEDATA01*/**", "SAVEDATA02*/**"]}\n',
            )
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["1148"], 1)

    def test_10_1148_uncharted_2_missing_own_glob(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/save-relay/uncharted-2.json", '{"patterns": []}\n')
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["1148"], 1)

    def test_11_1148_uncharted_3_not_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/save-relay/uncharted-3.json", '["SAVEDATA03*/**"]\n')
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["1148"], 1)

    def test_12_853_missing_display_and_empty_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "android/apk/src/display.rs").unlink()
            _write(root, "android/apk/native/android_bridge.cpp", "  \n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["853"], 2)

    def test_13_853_and_536_missing_entry_rs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "android/apk/src/entry.rs").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["853"], 1)
            self.assertEqual(report["by_issue"]["536"], 1)

    def test_14_536_driver_missing_required_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "android/apk/src/driver.rs", "// 0x13B5 only\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["536"], 6)

    def test_15_536_entry_missing_mali_vendor_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "android/apk/src/entry.rs", "pub fn entry() {}\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["536"], 1)

    def test_16_626_workflow_missing_windows_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, ".github/workflows/check.yml", "CARGO_BUILD_JOBS=2\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["626"], 1)

    def test_17_626_workflow_missing_cargo_build_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, ".github/workflows/check.yml", "x86_64-pc-windows-gnullvm\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["626"], 1)

    def test_18_628_package_sh_missing_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "packaging/windows/package.sh", "#!/bin/sh\necho done\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["628"], 2)

    def test_19_850_spec_missing_runtime_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "SPEC.md", "# Spec\nNo module path.\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["850"], 1)

    def test_20_850_spec_forbids_raw_title_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "SPEC.md", "crates/runtime " + "CUSA" + "02320" + "\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["850"], 1)

    def test_21_850_pipeline_missing_rust_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "PIPELINE.md", "# Pipeline\nSteps only.\n")
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["850"], 1)

    def test_22_850_missing_trophies_rs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "crates/core/src/trophies.rs").unlink()
            report = MOD.audit_repo(root)
            self.assertEqual(report["by_issue"]["850"], 1)

    def test_23_cli_failure_exit_code_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "packaging/windows/package.sh").unlink()
            rc, out = _run_cli(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            parsed = json.loads(out)
            self.assertFalse(parsed["ok"])
            self.assertFalse(parsed["clean"])
            self.assertEqual(parsed["by_issue"]["628"], 1)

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
