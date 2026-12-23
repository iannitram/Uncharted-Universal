# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 66 (Wave 5) auditor (24 test methods)."""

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
        / "check_wave66_mac_android_3app_relay_706_708_win32_oom_and_spec.py"
    )
    spec = importlib.util.spec_from_file_location("check_wave66_w5", checker_path)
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
        "packaging/macos/bundle.sh",
        "#!/usr/bin/env bash\n"
        "# v1.0.0-rc.3 a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50\n"
        "# Contents/Resources/licenses/\n"
        "# uncharted-1.json uncharted-2.json uncharted-3.json\n",
    )
    _write(
        root,
        "android/LICENSES.md",
        "save-relay v1.0.0-rc.3 (a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50)\n",
    )
    for idx in (1, 2, 3):
        _write(
            root,
            f"packaging/manifests/uncharted-{idx}.json",
            f'{{"saves": ["SAVEDATA0{idx}*/**"]}}\n',
        )
    _write(
        root,
        "android/apk/cpp/android_bridge.cpp",
        "// DisplayAdaptation WindowMetrics InputDeviceListener\n"
        "if (sysconf(_SC_PAGESIZE) != 4096) return false;\n",
    )
    _write(
        root,
        "android/apk/src/entry.rs",
        "pub const REQUIRED_PAGE_SIZE_BYTES: usize = 4096;\n"
        "pub fn validate_page_size(p: usize) -> bool { p == REQUIRED_PAGE_SIZE_BYTES }\n"
        "// ARM 0x13B5 Qualcomm 0x5143\n"
        "// dynamicRendering synchronization2 timelineSemaphore bufferDeviceAddress VK_KHR_swapchain\n",
    )
    _write(
        root,
        "docs/win32-gnullvm-testing.md",
        "Use CARGO_BUILD_JOBS=4 to avoid rustc-LLVM OOM (exit code 0xc0000409).\n",
    )
    _write(
        root,
        "packaging/windows/package.sh",
        "#!/usr/bin/env bash\nexport CARGO_TARGET_DIR=\"${TMPDIR}/target\"\nrustc --print sysroot\n",
    )
    _write(
        root,
        "SPEC.md",
        "# Spec\ncrates/runtime\nlauncher/uncharted_art.py\n"
        "bbnet provenance: Wozzardman/shadp2p + np_tus.cpp\n"
        "Windows CMake-invokes-Cargo order. Trophies shipped (#12). 5120x2160 (#158).\n",
    )
    _write(root, "PIPELINE.md", "# Pipeline\nRust workspace pipeline.\n")
    _write(root, "crates/core/src/trophies.rs", "// Shipped trophy support (#12).\n")


class Wave66Wave5AuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # #252 (3 tests)
    def test_252_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_252(self.root), [])

    def test_252_flags_missing_per_game_manifest(self) -> None:
        _write(
            self.root,
            "packaging/macos/bundle.sh",
            "uncharted-1.json uncharted-2.json Contents/Resources/licenses v1.0.0-rc.3\n",
        )
        findings = CHECKER.check_issue_252(self.root)
        self.assertTrue(any("uncharted-3.json" in f.message for f in findings))

    def test_252_warns_when_license_dir_missing(self) -> None:
        _write(
            self.root,
            "packaging/macos/bundle.sh",
            "uncharted-1.json uncharted-2.json uncharted-3.json v1.0.0-rc.3\n",
        )
        findings = CHECKER.check_issue_252(self.root)
        self.assertTrue(any("Contents/Resources/licenses" in f.message for f in findings))

    # #1148 (3 tests)
    def test_1148_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_1148(self.root), [])

    def test_1148_flags_stale_rc2_commit_and_legacy_bridge(self) -> None:
        _write(self.root, "android/LICENSES.md", "v1.0.0-rc.2 961513cb\n")
        _write(self.root, "android/save_relay_bridge.cpp", "// legacy\n")
        findings = CHECKER.check_issue_1148(self.root)
        self.assertTrue(any("961513cb" in f.message for f in findings))
        self.assertTrue(any("save_relay_bridge.cpp" in f.message for f in findings))

    def test_1148_flags_missing_save_folder_isolation_glob(self) -> None:
        _write(self.root, "packaging/manifests/uncharted-2.json", '{"saves": ["*"]}\n')
        findings = CHECKER.check_issue_1148(self.root)
        self.assertTrue(any("SAVEDATA02*/**" in f.message for f in findings))

    # #853 (3 tests)
    def test_853_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_853(self.root), [])

    def test_853_flags_missing_cpp_pagesize_guard(self) -> None:
        _write(
            self.root,
            "android/apk/cpp/android_bridge.cpp",
            "// DisplayAdaptation WindowMetrics InputDeviceListener\n",
        )
        findings = CHECKER.check_issue_853(self.root)
        self.assertTrue(any("sysconf(_SC_PAGESIZE)" in f.message for f in findings))

    def test_853_flags_missing_rust_pagesize_helper(self) -> None:
        _write(self.root, "android/apk/src/entry.rs", "pub fn init() {}\n")
        findings = CHECKER.check_issue_853(self.root)
        self.assertTrue(any("validate_page_size" in f.message for f in findings))

    # #536 (3 tests)
    def test_536_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_536(self.root), [])

    def test_536_flags_missing_arm_mali_vendor_id(self) -> None:
        _write(
            self.root,
            "android/apk/src/entry.rs",
            "0x5143 dynamicRendering synchronization2 timelineSemaphore bufferDeviceAddress VK_KHR_swapchain\n",
        )
        findings = CHECKER.check_issue_536(self.root)
        self.assertTrue(any("0x13B5" in f.message for f in findings))

    def test_536_flags_missing_vulkan_13_feature(self) -> None:
        _write(
            self.root,
            "android/apk/src/entry.rs",
            "0x13B5 0x5143 dynamicRendering synchronization2 bufferDeviceAddress VK_KHR_swapchain\n",
        )
        findings = CHECKER.check_issue_536(self.root)
        self.assertTrue(any("timelineSemaphore" in f.message for f in findings))

    # #626 (3 tests)
    def test_626_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_626(self.root), [])

    def test_626_flags_missing_jobs_cap(self) -> None:
        _write(self.root, "docs/win32-gnullvm-testing.md", "0xc0000409 OOM\n")
        findings = CHECKER.check_issue_626(self.root)
        self.assertTrue(any("CARGO_BUILD_JOBS=4" in f.message for f in findings))

    def test_626_warns_without_exit_code_note(self) -> None:
        _write(self.root, "docs/win32-gnullvm-testing.md", "Use CARGO_BUILD_JOBS=4.\n")
        findings = CHECKER.check_issue_626(self.root)
        self.assertTrue(any(f.severity == "warning" and "0xc0000409" in f.message for f in findings))

    # #628 (3 tests)
    def test_628_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_628(self.root), [])

    def test_628_flags_missing_isolated_target_dir(self) -> None:
        _write(self.root, "packaging/windows/package.sh", "rustc --print sysroot\n")
        findings = CHECKER.check_issue_628(self.root)
        self.assertTrue(any("CARGO_TARGET_DIR" in f.message for f in findings))

    def test_628_warns_missing_rustc_sysroot_check(self) -> None:
        _write(self.root, "packaging/windows/package.sh", "export CARGO_TARGET_DIR=/tmp/t\n")
        findings = CHECKER.check_issue_628(self.root)
        self.assertTrue(any("rustc --print sysroot" in f.message for f in findings))

    # #850 (3 tests)
    def test_850_clean_repo_has_no_findings(self) -> None:
        self.assertEqual(CHECKER.check_issue_850(self.root), [])

    def test_850_flags_deleted_make_uncharted_art_reference(self) -> None:
        _write(
            self.root,
            "SPEC.md",
            "packaging/windows/make_uncharted_art.py crates/runtime shadp2p np_tus.cpp\n",
        )
        findings = CHECKER.check_issue_850(self.root)
        self.assertTrue(any("make_uncharted_art.py" in f.message for f in findings))

    def test_850_warns_on_stale_trophies_wont_comment(self) -> None:
        _write(self.root, "crates/core/src/trophies.rs", "// After-1.0 Won't\n")
        findings = CHECKER.check_issue_850(self.root)
        self.assertTrue(any("trophies" in f.message.lower() for f in findings))

    # CLI / JSON / strict contract (3 tests)
    def test_cli_json_report_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 66)
        self.assertEqual(payload["issues"], [252, 1148, 853, 536, 626, 628, 850])
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["total_findings"], 0)

    def test_cli_strict_returns_nonzero_on_finding(self) -> None:
        (self.root / "android/LICENSES.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["clean"])
        self.assertGreaterEqual(payload["error_count"], 1)

    def test_cli_non_strict_text_mode_exits_zero(self) -> None:
        (self.root / "PIPELINE.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertIn("Wave 66 audit:", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
