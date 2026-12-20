"""Unit tests for android/scripts/run_host_cpp_tests.sh (#855)."""

from pathlib import Path
import shutil
import subprocess
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "android" / "scripts" / "run_host_cpp_tests.sh"


class TestRunHostCppTestsScript(unittest.TestCase):
    def test_script_exists_and_has_strict_bash_header(self) -> None:
        self.assertTrue(SCRIPT.is_file(), f"missing script: {SCRIPT}")
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", text)
        self.assertIn("mktemp -d", text)
        self.assertIn("trap cleanup EXIT", text)

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_bash_syntax_check(self) -> None:
        proc = subprocess.run(
            ["bash", "-n", str(SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_dry_run_references_real_cpp_tests_and_skips_real_relay(self) -> None:
        proc = subprocess.run(
            ["bash", str(SCRIPT), "--dry-run", "--cxx", "clang++"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        out = proc.stdout
        self.assertIn("clang++", out)
        self.assertIn("-std=c++17", out)
        self.assertIn("tests/test_android_vulkan_loader.cpp", out)
        self.assertIn("android/driver_loader.cpp", out)
        self.assertIn("android/test_save_relay_bridge.cpp", out)
        self.assertIn("android/save_relay_bridge.cpp", out)
        self.assertIn("skip: android/test_save_relay_real.cpp", out)

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_missing_cxx_value_fails_gracefully(self) -> None:
        proc = subprocess.run(
            ["bash", str(SCRIPT), "--cxx"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--cxx requires a compiler argument", proc.stderr)

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_nonexistent_cxx_fails_gracefully(self) -> None:
        proc = subprocess.run(
            ["bash", str(SCRIPT), "--cxx", "uu-nonexistent-cxx-compiler-12345"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("C++ compiler not found", proc.stderr)

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_require_real_relay_fails_when_missing(self) -> None:
        proc = subprocess.run(
            ["bash", str(SCRIPT), "--dry-run", "--require-real-relay"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--require-real-relay", proc.stderr)


if __name__ == "__main__":
    unittest.main()
