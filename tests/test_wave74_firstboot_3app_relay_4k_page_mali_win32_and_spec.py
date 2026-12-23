# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 74 Wave 5 auditor behavior across clean synthetic repos, per-issue mutations, and CLI JSON/text modes.
# How it fits: Exercises tools/check_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py with 24 hermetic unit tests and zero skips.
# What to read next: tools/check_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py.
"""Unit tests for the Wave 74 Wave 5 static auditor."""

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
    / "check_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py"
)
_SPEC = importlib.util.spec_from_file_location("wave74_w5_auditor", _AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "packaging/macos/bundle.sh", "#!/bin/sh\necho bundle\n")
    _write(root, "packaging/macos/components.lock.json", '{"tag": "v1.0.0-rc.3"}\n')

    _write(
        root,
        "packaging/save-relay/upstream.json",
        '{"tag": "v1.0.0-rc.3", "commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"}\n',
    )
    _write(root, "packaging/save-relay/uncharted-1.json", '{"include": ["SAVEDATA01*/**"]}\n')
    _write(root, "packaging/save-relay/uncharted-2.json", '{"include": ["SAVEDATA02*/**"]}\n')
    _write(root, "packaging/save-relay/uncharted-3.json", '{"include": ["SAVEDATA03*/**"]}\n')

    _write(root, "android/apk/src/entry.rs", "pub const MALI: u32 = 0x13B5;\n")
    _write(root, "android/apk/src/display.rs", "pub struct Display;\n")
    _write(root, "android/apk/native/android_bridge.cpp", "void bridge() {}\n")
    _write(
        root,
        "android/apk/src/driver.rs",
        "0x13B5 0x5143 dynamic_rendering synchronization2 timeline_semaphore "
        "buffer_device_address VK_KHR_swapchain\n",
    )

    _write(
        root,
        ".github/workflows/check.yml",
        "run: CARGO_BUILD_JOBS=2 cargo test --workspace --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        "packaging/windows/package.sh",
        "#!/bin/sh\n./rust_faces.sh\npython3 bundle_relay.py\n",
    )

    _write(root, "SPEC.md", "Host runtime lives in crates/runtime.\n")
    _write(root, "PIPELINE.md", "Built with Rust workspace crates.\n")
    _write(root, "crates/core/src/trophies.rs", "pub struct Trophy;\n")


class TestWave74Wave5Auditor(unittest.TestCase):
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
        self.assertEqual(report["issues"], [252, 1148, 853, 536, 626, 628, 850])
        self.assertTrue(report["clean"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(set(report["by_issue"].keys()), {str(i) for i in _MOD.ISSUES})

    def test_02_run_audit_alias_matches(self) -> None:
        self.assertIs(_MOD.run_audit, _MOD.audit_repo)

    def test_03_252_missing_macos_bundle_sh(self) -> None:
        (self.root / "packaging/macos/bundle.sh").unlink()
        self.assertEqual(self._audit()["by_issue"]["252"], 1)

    def test_04_252_wrong_relay_tag_in_macos_lock(self) -> None:
        _write(self.root, "packaging/macos/components.lock.json", '{"tag": "v1.0.0-rc.2"}\n')
        self.assertEqual(self._audit()["by_issue"]["252"], 1)

    def test_05_1148_missing_upstream_commit(self) -> None:
        _write(self.root, "packaging/save-relay/upstream.json", '{"tag": "v1.0.0-rc.3"}\n')
        self.assertEqual(self._audit()["by_issue"]["1148"], 1)

    def test_06_1148_wrong_u1_glob(self) -> None:
        _write(self.root, "packaging/save-relay/uncharted-1.json", '{"include": ["SAVEDATA09*/**"]}\n')
        self.assertEqual(self._audit()["by_issue"]["1148"], 1)

    def test_07_1148_wrong_u2_glob(self) -> None:
        _write(self.root, "packaging/save-relay/uncharted-2.json", '{"include": ["SAVEDATA01*/**"]}\n')
        self.assertEqual(self._audit()["by_issue"]["1148"], 1)

    def test_08_1148_missing_u3_manifest(self) -> None:
        (self.root / "packaging/save-relay/uncharted-3.json").unlink()
        self.assertEqual(self._audit()["by_issue"]["1148"], 1)

    def test_09_853_missing_android_display_rs(self) -> None:
        (self.root / "android/apk/src/display.rs").unlink()
        self.assertEqual(self._audit()["by_issue"]["853"], 1)

    def test_10_853_empty_android_bridge_cpp(self) -> None:
        _write(self.root, "android/apk/native/android_bridge.cpp", "  \n")
        self.assertEqual(self._audit()["by_issue"]["853"], 1)

    def test_11_536_missing_turnip_vendor_id(self) -> None:
        _write(
            self.root,
            "android/apk/src/driver.rs",
            "0x13B5 dynamic_rendering synchronization2 timeline_semaphore "
            "buffer_device_address VK_KHR_swapchain\n",
        )
        self.assertEqual(self._audit()["by_issue"]["536"], 1)

    def test_12_536_missing_swapchain_extension(self) -> None:
        _write(
            self.root,
            "android/apk/src/driver.rs",
            "0x13B5 0x5143 dynamic_rendering synchronization2 timeline_semaphore "
            "buffer_device_address\n",
        )
        self.assertEqual(self._audit()["by_issue"]["536"], 1)

    def test_13_536_missing_mali_id_in_entry_rs(self) -> None:
        _write(self.root, "android/apk/src/entry.rs", "pub fn entry() {}\n")
        self.assertEqual(self._audit()["by_issue"]["536"], 1)

    def test_14_626_missing_gnullvm_target(self) -> None:
        _write(self.root, ".github/workflows/check.yml", "CARGO_BUILD_JOBS=2 cargo test\n")
        self.assertEqual(self._audit()["by_issue"]["626"], 1)

    def test_15_626_missing_cargo_build_jobs_cap(self) -> None:
        _write(
            self.root,
            ".github/workflows/check.yml",
            "cargo test --workspace --target x86_64-pc-windows-gnullvm\n",
        )
        self.assertEqual(self._audit()["by_issue"]["626"], 1)

    def test_16_628_missing_rust_faces_step(self) -> None:
        _write(self.root, "packaging/windows/package.sh", "python3 bundle_relay.py\n")
        self.assertEqual(self._audit()["by_issue"]["628"], 1)

    def test_17_628_missing_bundle_relay_step(self) -> None:
        _write(self.root, "packaging/windows/package.sh", "./rust_faces.sh\n")
        self.assertEqual(self._audit()["by_issue"]["628"], 1)

    def test_18_850_missing_crates_runtime_in_spec(self) -> None:
        _write(root := self.root, "SPEC.md", "Host runtime.\n")
        self.assertEqual(self._audit()["by_issue"]["850"], 1)

    def test_19_850_forbidden_raw_title_id_in_spec(self) -> None:
        _write(self.root, "SPEC.md", "crates/runtime " + "CUSA" + "00999\n")
        self.assertEqual(self._audit()["by_issue"]["850"], 1)

    def test_20_850_missing_rust_in_pipeline(self) -> None:
        _write(self.root, "PIPELINE.md", "Pipeline doc.\n")
        self.assertEqual(self._audit()["by_issue"]["850"], 1)

    def test_21_850_missing_trophies_rs(self) -> None:
        (self.root / "crates/core/src/trophies.rs").unlink()
        self.assertEqual(self._audit()["by_issue"]["850"], 1)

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
        (self.root / "SPEC.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--strict"])
        self.assertEqual(rc, 1)
        self.assertIn("FAIL", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
