# Teaching guide — What it does: Unit tests for tools/check_post_wave30_runtime_and_cbindgen.py and docs/post-wave30-runtime-cbindgen-and-ci-plan.md.
# How it fits: Verifies Wave 50 Wave 2 auditor behavior in-process without subprocesses using synthetic trees and the live staging root.
# What to read next: tools/check_post_wave30_runtime_and_cbindgen.py and docs/post-wave30-runtime-cbindgen-and-ci-plan.md.
"""In-process unit tests for check_post_wave30_runtime_and_cbindgen."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_post_wave30_runtime_and_cbindgen.py"
PLAN_PATH = REPO_ROOT / "docs" / "post-wave30-runtime-cbindgen-and-ci-plan.md"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_post_wave30_runtime_and_cbindgen", TOOL_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel_path: str, content: str) -> None:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _all_codes(report: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


class TestPostWave30RuntimeAndCbindgen(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_json(self, argv: list[str]) -> tuple[int, dict[str, Any]]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.checker.main(argv)
        return rc, json.loads(buf.getvalue())

    def test_plan_doc_contains_required_tokens(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing plan doc: {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8")
        for token in (
            "#1147",
            "UNIX_EPOCH_TICKS",
            "GuestTimespec",
            "cbindgen",
            "uncharted_runtime.h",
            "allocate_rw",
            "50601626102",
            "50606198295",
            "#913",
            "#859",
        ):
            self.assertIn(token, text, f"Missing token {token!r} in plan doc")

    def test_live_staging_root_report_mode(self) -> None:
        rc, report = self._run_json(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["wave"], 50)
        self.assertEqual(report["issues"], [952, 880, 878, 913, 859])
        self.assertEqual(len(report["checks"]), 3)

    def test_defective_synthetic_tree_triggers_all_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/cbindgen.toml", "[export]\nexclude = []\n")
            _write(root, "crates/runtime/include/uncharted_runtime.h", "// header\n")
            _write(
                root,
                "crates/runtime/src/rtc.rs",
                "pub const UNIX_EPOCH_TICKS: u64 = 0;\n",
            )
            _write(
                root,
                "crates/runtime/src/time.rs",
                (
                    "pub struct GuestTimespec { pub seconds: i64, pub nanoseconds: i64 }\n"
                    "pub struct GuestTimeval { pub seconds: i64 }\n"
                    "pub struct GuestTimezone { pub tz_minuteswest: i32 }\n"
                ),
            )
            _write(
                root,
                "crates/runtime/src/lib.rs",
                '#[cfg(target_arch = "x86_64")]\npub mod rtc;\npub mod time;\n',
            )
            _write(
                root,
                "crates/runtime/src/file.rs",
                "fn f() { let _ = GuestTimespec { sec: 0, nsec: 0 }; }\n",
            )
            _write(
                root,
                "crates/runtime/src/loader/image.rs",
                (
                    "fn allocate_rw(size: usize) {\n"
                    '    #[cfg(target_os = "linux")]\n'
                    "    let low: *mut core::ffi::c_void = std::ptr::null_mut();\n"
                    "    if !low.is_null() {}\n"
                    "}\n"
                ),
            )

            rc_report, report = self._run_json(["--root", str(root), "--json"])
            self.assertEqual(rc_report, 0)
            self.assertFalse(report["ok"])
            expected = {
                "unignored_pub_unix_epoch_ticks_in_rtc",
                "unignored_pub_guest_time_structs_in_time",
                "gated_rtc_or_time_mod_in_lib_rs",
                "stale_guest_timespec_sec_nsec_in_file_rs",
                "unguarded_low_binding_in_loader_image_allocate_rw",
                "missing_build_sh_test_gate",
                "missing_no_game_data_gate_859",
            }
            self.assertEqual(_all_codes(report), expected)

            rc_strict, strict_report = self._run_json(
                ["--root", str(root), "--json", "--strict"]
            )
            self.assertEqual(rc_strict, 1)
            self.assertEqual(strict_report["finding_count"], len(expected))

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/cbindgen.toml", "[export]\nexclude = []\n")
            _write(
                root,
                "crates/runtime/include/uncharted_runtime.h",
                "// clean header\n",
            )
            _write(
                root,
                "crates/runtime/src/rtc.rs",
                "/// cbindgen:ignore\npub const UNIX_EPOCH_TICKS: u64 = 0;\n",
            )
            _write(
                root,
                "crates/runtime/src/time.rs",
                (
                    "/// cbindgen:ignore\n"
                    "pub struct GuestTimespec { pub seconds: i64, pub nanoseconds: i64 }\n"
                    "/// cbindgen:ignore\n"
                    "pub struct GuestTimeval { pub seconds: i64 }\n"
                    "/// cbindgen:ignore\n"
                    "pub struct GuestTimezone { pub tz_minuteswest: i32 }\n"
                ),
            )
            _write(
                root,
                "crates/runtime/src/lib.rs",
                "pub mod rtc;\npub mod time;\n",
            )
            _write(
                root,
                "crates/runtime/src/file.rs",
                "fn f() { let _ = GuestTimespec { seconds: 0, nanoseconds: 0 }; }\n",
            )
            _write(
                root,
                "crates/runtime/src/loader/image.rs",
                (
                    "fn allocate_rw(size: usize) {\n"
                    '    #[cfg(target_os = "linux")]\n'
                    "    let low: *mut core::ffi::c_void = std::ptr::null_mut();\n"
                    '    #[cfg(not(any(target_os = "linux", windows)))]\n'
                    "    let low: *mut core::ffi::c_void = std::ptr::null_mut();\n"
                    "    if !low.is_null() {}\n"
                    "}\n"
                ),
            )
            _write(root, "build.sh", "#!/bin/sh\n# supports --test\n")
            _write(root, "tools/check_no_game_data.sh", "#!/bin/sh\nexit 0\n")

            rc, report = self._run_json(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertEqual(report["finding_count"], 0)
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
