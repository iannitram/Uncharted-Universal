# SPDX-License-Identifier: GPL-2.0-only
"""Tests for android/scripts/check_apk_release_naming.sh (#854).

Static bash 3.2 safety checks run on all OSes. Subprocess tests are guarded
with shutil.which("bash") so Windows runners without bash skip cleanly.
"""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "android" / "scripts" / "check_apk_release_naming.sh"
VALID_SHA256 = "a" * 64


class TestApkReleaseNamingStatic(unittest.TestCase):
    """Cross-platform static bash 3.2 compatibility checks."""

    def test_script_exists_and_is_bash32_safe(self) -> None:
        self.assertTrue(SCRIPT.is_file(), f"Missing script: {SCRIPT}")
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", text)
        code_lines = [
            line for line in text.splitlines() if not line.lstrip().startswith("#")
        ]
        code_only = "\n".join(code_lines)
        self.assertIsNone(re.search(r"\bmapfile\b", code_only), "mapfile is not bash 3.2 safe")
        self.assertIsNone(re.search(r"\breadarray\b", code_only), "readarray is not bash 3.2 safe")
        self.assertIn("uncharted-(u1|u2|u3)-[0-9A-Za-z._-]+\\.apk", text)
        self.assertIn("--require-sha256", text)


@unittest.skipUnless(shutil.which("bash"), "bash not available")
class TestApkReleaseNamingBehavior(unittest.TestCase):
    """Behavior tests executed via bash."""

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_bash_syntax_check(self) -> None:
        proc = subprocess.run(
            ["bash", "-n", str(SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_help_exits_0(self) -> None:
        proc = self._run("--help")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("--require-sha256", proc.stdout)

    def test_no_inputs_exits_2(self) -> None:
        proc = self._run()
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_unknown_option_exits_2(self) -> None:
        proc = self._run("--bogus")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_valid_apk_names_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in (
                "uncharted-u1-0.3.15.apk",
                "uncharted-u2-1.0.0-rc1.apk",
                "uncharted-u3-2026.12_dev.apk",
            ):
                (base / name).write_bytes(b"")
            proc = self._run(str(base))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("OK: uncharted-u1-0.3.15.apk", proc.stdout)

    def test_invalid_apk_name_fails_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_game = Path(tmp) / "uncharted-u4-1.0.0.apk"
            bad_game.write_bytes(b"")
            bad_prefix = Path(tmp) / "game-u1-1.0.0.apk"
            bad_prefix.write_bytes(b"")
            proc = self._run(str(bad_game), str(bad_prefix))
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("FAIL naming: uncharted-u4-1.0.0.apk", proc.stderr)
            self.assertIn("FAIL naming: game-u1-1.0.0.apk", proc.stderr)

    def test_require_sha256_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp) / "uncharted-u1-0.4.0.apk"
            apk.write_bytes(b"")
            sha = Path(tmp) / "uncharted-u1-0.4.0.apk.sha256"
            sha.write_text(f"{VALID_SHA256}  uncharted-u1-0.4.0.apk\n", encoding="utf-8")
            proc = self._run("--require-sha256", str(apk))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_require_sha256_missing_sidecar_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp) / "uncharted-u2-0.4.0.apk"
            apk.write_bytes(b"")
            proc = self._run("--require-sha256", str(apk))
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("missing companion checksum file", proc.stderr)

    def test_require_sha256_invalid_prefix_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp) / "uncharted-u3-0.4.0.apk"
            apk.write_bytes(b"")
            sha = Path(tmp) / "uncharted-u3-0.4.0.apk.sha256"
            sha.write_text("not-a-sha256  uncharted-u3-0.4.0.apk\n", encoding="utf-8")
            proc = self._run("--require-sha256", str(apk))
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("invalid 64-hex-char SHA-256 prefix", proc.stderr)

    def test_empty_directory_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = self._run(tmp)
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
