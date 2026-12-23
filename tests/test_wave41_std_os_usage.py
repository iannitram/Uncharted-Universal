#!/usr/bin/env python3
"""Unit tests for tools/check_std_os_usage.py (Refs #827)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_std_os_usage.py"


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


class TestStdOsUsageAuditor(unittest.TestCase):
    def test_allowed_modules_pass_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/runtime/src/os.rs", "use std::os::unix::fs::MetadataExt;\n")
            _write_file(root, "crates/runtime/src/os/linux.rs", "use std::os::fd::RawFd;\n")
            _write_file(root, "crates/core/src/platform.rs", "use std::os::windows::ffi::OsStrExt;\n")
            _write_file(root, "crates/core/src/steam/mod.rs", "use std::os::unix::ffi::OsStrExt;\n")

            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["allowed_count"], 4)
            self.assertEqual(data["known_host_io"], [])
            self.assertEqual(data["apple_only_exception"], [])
            self.assertEqual(data["unexpected_violations"], [])
            self.assertEqual(data["total_findings"], 0)

    def test_known_host_io_strict_and_include_known(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/runtime/src/file.rs", "use std::os::unix::fs::OpenOptionsExt;\n")
            _write_file(root, "crates/runtime/src/trophy.rs", "use std::os::unix::fs::PermissionsExt;\n")

            strict_proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(strict_proc.returncode, 0, msg=strict_proc.stdout + strict_proc.stderr)
            data = json.loads(strict_proc.stdout)
            self.assertEqual(len(data["known_host_io"]), 2)
            self.assertEqual(
                [item["file"] for item in data["known_host_io"]],
                ["crates/runtime/src/file.rs", "crates/runtime/src/trophy.rs"],
            )
            self.assertEqual(data["unexpected_violations"], [])

            strict_known_proc = _run_tool(root, "--strict", "--include-known", "--json")
            self.assertEqual(strict_known_proc.returncode, 1)

    def test_apple_only_exception_classified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/recomp/src/guard.rs", "use std::os::unix::process::CommandExt;\n")

            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(len(data["apple_only_exception"]), 1)
            self.assertEqual(data["apple_only_exception"][0]["file"], "crates/recomp/src/guard.rs")
            self.assertEqual(data["unexpected_violations"], [])

    def test_unexpected_violation_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/core/src/foo.rs",
                "fn bar() {\n    let _ = std::os::unix::ffi::OsStrExt::as_bytes;\n}\n",
            )
            default_proc = _run_tool(root, "--json")
            self.assertEqual(default_proc.returncode, 0)
            data = json.loads(default_proc.stdout)
            self.assertEqual(len(data["unexpected_violations"]), 1)
            self.assertEqual(data["unexpected_violations"][0]["file"], "crates/core/src/foo.rs")
            self.assertEqual(data["unexpected_violations"][0]["line"], 2)

            strict_proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(strict_proc.returncode, 1)

    def test_comments_and_strings_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/core/src/clean.rs",
                (
                    "// std::os::unix::fs::MetadataExt\n"
                    "/*\n"
                    " * std::os::windows::fs::OpenOptionsExt\n"
                    " */\n"
                    'const DOC: &str = "avoid std::os::unix::io";\n'
                    "fn ok() {}\n"
                ),
            )
            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["unexpected_violations"], [])
            self.assertEqual(data["total_findings"], 0)

    def test_missing_directories_and_json_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = _run_tool(root, "--strict", "--json")
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            data = json.loads(proc.stdout)
            expected_keys = {
                "allowed_count",
                "known_host_io",
                "apple_only_exception",
                "unexpected_violations",
                "total_findings",
            }
            self.assertEqual(set(data.keys()), expected_keys)
            self.assertEqual(data["allowed_count"], 0)
            self.assertEqual(data["total_findings"], 0)


if __name__ == "__main__":
    unittest.main()
