# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 70 Wave 5 auditor covering 7 issues and CLI modes.
# How it fits: Verifies clean, error, warning, and JSON/--strict contracts in-process with tempfile fixtures.
# What to read next: tools/check_wave70_firstboot_3app_relay_4k_page_mali_win32_and_spec.py.
"""Unit tests for Wave 70 Wave 5 auditor (24 test methods)."""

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
    / "check_wave70_firstboot_3app_relay_4k_page_mali_win32_and_spec.py"
)
SPEC = importlib.util.spec_from_file_location("wave70_wave5_checker", CHECKER_PATH)
assert SPEC is not None and SPEC.loader is not None
CHECKER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CHECKER
SPEC.loader.exec_module(CHECKER)


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "packaging/macos/bundle.sh", "#!/bin/sh\necho uncharted-macos.zip codesign uncharted-1.app\n")
    _write(
        root,
        "packaging/macos/components.lock.json",
        '{"tag":"v1.0.0-rc.3","asset":"save-relay-1.0.0-rc.3-aarch64-apple-darwin"}\n',
    )
    _write(
        root,
        "packaging/save-relay/upstream.json",
        '{"tag":"v1.0.0-rc.3","commit":"a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"}\n',
    )
    for idx in (1, 2, 3):
        _write(
            root,
            f"packaging/save-relay/uncharted-{idx}.json",
            f'{{"saves":["SAVEDATA0{idx}*/**"]}}\n',
        )
    _write(root, "android/LICENSES.md", "# Licenses\nsave-relay v1.0.0-rc.3\n")
    _write(root, "android/apk/src/entry.rs", "const PAGE: usize = 4096; const MALI: u32 = 0x13B5;\n")
    _write(root, "android/apk/src/display.rs", "pub struct DisplayAdaptation;\n")
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        "// DisplayAdaptation\nlong p = sysconf(_SC_PAGESIZE);\n",
    )
    _write(
        root,
        "android/apk/src/driver.rs",
        "0x13B5 0x5143 dynamic_rendering synchronization2 timeline_semaphore "
        "buffer_device_address VK_KHR_swapchain\n",
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "target: x86_64-pc-windows-gnullvm\nCARGO_BUILD_JOBS=2 # avoids 0xc0000409\n",
    )
    _write(
        root,
        "packaging/windows/package.sh",
        "#!/bin/sh\nexport CARGO_TARGET_DIR=target\nrustc --print sysroot\nrust_faces.sh\nbundle_relay.py\n",
    )
    _write(root, "SPEC.md", "# Spec\ncrates/runtime and shadp2p\n")
    _write(root, "PIPELINE.md", "# Pipeline\nBuilt in Rust.\n")
    _write(root, "crates/core/src/trophies.rs", "pub struct Trophy;\n")


def _issue_severities(report: dict, issue: int) -> list[str]:
    return [item["severity"] for item in report["by_issue"][str(issue)]]


class TestWave70Wave5Auditor(unittest.TestCase):
    """24 tests covering all 7 Wave 5 issues and CLI contracts."""

    def _run_clean(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        _make_clean_repo(root)
        return tmp, root

    def test_252_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["252"], [])

    def test_252_error_wrong_tag(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "packaging/macos/components.lock.json", '{"tag":"v1.0.0-rc.2"}')
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 252))

    def test_252_warning_single_app(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "packaging/macos/bundle.sh", "uncharted-macos.zip codesign")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 252), ["warning"])

    def test_1148_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["1148"], [])

    def test_1148_error_bad_glob(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "packaging/save-relay/uncharted-2.json", '{"saves":["SAVEDATA99*/**"]}')
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 1148))

    def test_1148_warning_stale_licenses_and_legacy_bridge(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "android/LICENSES.md", "save-relay v1.0.0-rc.2 961513cb")
            _write(root, "android/save_relay_bridge.cpp", "// legacy")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 1148), ["warning", "warning"])

    def test_853_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["853"], [])

    def test_853_error_missing_display(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            (root / "android/apk/src/display.rs").unlink()
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 853))

    def test_853_warning_missing_pagesize_and_4096(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "android/apk/native/android_bridge.cpp", "// empty")
            _write(root, "android/apk/src/entry.rs", "const MALI: u32 = 0x13B5;")
            report = CHECKER.run_audit(root)
            self.assertEqual(len(_issue_severities(report, 853)), 3)
            self.assertTrue(all(s == "warning" for s in _issue_severities(report, 853)))

    def test_536_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["536"], [])

    def test_536_error_missing_vulkan_token(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "android/apk/src/driver.rs", "0x13B5 0x5143")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 536))

    def test_536_warning_entry_missing_mali_id(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "android/apk/src/entry.rs", "const PAGE: usize = 4096;")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 536), ["warning"])

    def test_626_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["626"], [])

    def test_626_error_missing_job_cap(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, ".github/workflows/check.yml", "x86_64-pc-windows-gnullvm 0xc0000409")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 626))

    def test_626_warning_missing_oom_note(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, ".github/workflows/check.yml", "x86_64-pc-windows-gnullvm CARGO_BUILD_JOBS=2")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 626), ["warning"])

    def test_628_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["628"], [])

    def test_628_error_missing_bundle_relay(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "packaging/windows/package.sh", "CARGO_TARGET_DIR rustc --print sysroot rust_faces.sh")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 628))

    def test_628_warning_missing_isolation(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "packaging/windows/package.sh", "rust_faces.sh bundle_relay.py")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 628), ["warning"])

    def test_850_clean(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            report = CHECKER.run_audit(root)
            self.assertEqual(report["by_issue"]["850"], [])

    def test_850_error_missing_runtime_in_spec(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "SPEC.md", "# Spec\nshadp2p\n")
            report = CHECKER.run_audit(root)
            self.assertIn("error", _issue_severities(report, 850))

    def test_850_warning_drift_items(self) -> None:
        tmp, root = self._run_clean()
        with tmp:
            _write(root, "SPEC.md", "# Spec\ncrates/runtime make_uncharted_art.py\n")
            _write(root, "crates/core/src/trophies.rs", "// Won't implement\npub struct Trophy;\n")
            report = CHECKER.run_audit(root)
            self.assertEqual(_issue_severities(report, 850), ["warning", "warning"])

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
            _write(root, "packaging/macos/bundle.sh", "uncharted-macos.zip codesign")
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
