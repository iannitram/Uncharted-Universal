# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/ci_unittest.py platform selection and CMake GPU test discovery (#913).
# How it fits: Run by python -m unittest discover -s tests; coordinates with tools/ci_unittest.py.
# What to read next: tools/ci_unittest.py and build.sh.
"""Tests for multi-platform tools/ci_unittest.py and Windows package game-data guard (#913)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from paths import ROOT, bash_executable


CI_UNITTEST = ROOT / "tools" / "ci_unittest.py"
EXPECTED_SKIPS_JSON = ROOT / "tools" / "expected-test-skips.json"
LINUX_PACKAGE_SH = ROOT / "packaging" / "linux" / "package.sh"
WIN_PACKAGE_SH = ROOT / "packaging" / "windows" / "package.sh"


class CiUnittestAndWindowsGuardTests(unittest.TestCase):
    def _make_synthetic_suite(self, tmp_dir: Path, skips_obj: dict) -> tuple[Path, Path]:
        tests_dir = tmp_dir / "synthetic_tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        (tests_dir / "test_sample.py").write_text(
            "import unittest\n"
            "class SampleTests(unittest.TestCase):\n"
            "    def test_pass(self):\n"
            "        self.assertEqual(1 + 1, 2)\n"
            "    @unittest.skip('platform skip fixture')\n"
            "    def test_platform_skip(self):\n"
            "        pass\n",
            encoding="utf-8",
        )
        skips_file = tmp_dir / "expected-test-skips.json"
        skips_file.write_text(json.dumps(skips_obj), encoding="utf-8")
        return tests_dir, skips_file

    def _run_ci_unittest(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CI_UNITTEST), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_accepts_linux_windows_macos_and_all_platforms(self) -> None:
        skip_id = "test_sample.SampleTests.test_platform_skip"
        with tempfile.TemporaryDirectory() as tmp:
            tests_dir, skips_file = self._make_synthetic_suite(
                Path(tmp),
                {
                    "linux": [skip_id],
                    "windows": [skip_id],
                    "macos": [skip_id],
                },
            )
            for platform in ("linux", "windows", "macos", "all"):
                with self.subTest(platform=platform):
                    res = self._run_ci_unittest(
                        "--platform",
                        platform,
                        "--tests-dir",
                        str(tests_dir),
                        "--skips-file",
                        str(skips_file),
                    )
                    self.assertEqual(
                        res.returncode,
                        0,
                        f"platform={platform} failed:\nstdout={res.stdout}\nstderr={res.stderr}",
                    )

    def test_rejects_unexpected_skip_on_each_platform(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tests_dir, skips_file = self._make_synthetic_suite(
                Path(tmp),
                {"linux": [], "windows": [], "macos": []},
            )
            for platform in ("linux", "windows", "macos", "all"):
                with self.subTest(platform=platform):
                    res = self._run_ci_unittest(
                        "--platform",
                        platform,
                        "--tests-dir",
                        str(tests_dir),
                        "--skips-file",
                        str(skips_file),
                    )
                    self.assertEqual(res.returncode, 1, f"platform={platform} unexpectedly passed")
                    self.assertIn("Unexpected unittest skips:", res.stderr)
                    self.assertIn("test_sample.SampleTests.test_platform_skip", res.stderr)

    def test_rejects_duplicate_entries_in_skips_file(self) -> None:
        dup_id = "test_sample.SampleTests.test_platform_skip"
        with tempfile.TemporaryDirectory() as tmp:
            tests_dir, skips_file = self._make_synthetic_suite(
                Path(tmp),
                {"linux": [], "windows": [dup_id, dup_id], "macos": []},
            )
            res = self._run_ci_unittest(
                "--platform",
                "windows",
                "--tests-dir",
                str(tests_dir),
                "--skips-file",
                str(skips_file),
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("duplicate entries", res.stderr)

    def test_windows_macos_and_all_work_when_skips_json_only_lists_linux(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tests_dir = tmp_path / "clean_tests"
            tests_dir.mkdir()
            (tests_dir / "test_ok.py").write_text(
                "import unittest\n"
                "class OkTest(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            skips_file = tmp_path / "linux_only.json"
            skips_file.write_text(json.dumps({"linux": []}), encoding="utf-8")
            for platform in ("linux", "windows", "macos", "all"):
                with self.subTest(platform=platform):
                    res = self._run_ci_unittest(
                        "--platform",
                        platform,
                        "--tests-dir",
                        str(tests_dir),
                        "--skips-file",
                        str(skips_file),
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)

    def test_expected_test_skips_json_populates_linux_windows_and_macos(self) -> None:
        skips = json.loads(EXPECTED_SKIPS_JSON.read_text(encoding="utf-8"))
        for key in ("linux", "windows", "macos"):
            self.assertIn(key, skips, f"missing platform key {key!r} in expected-test-skips.json")
            self.assertIsInstance(skips[key], list)
            self.assertEqual(len(skips[key]), len(set(skips[key])), f"duplicate entries in {key!r}")

        self.assertEqual(skips["linux"], [])
        macos_set = set(skips["macos"])
        windows_set = set(skips["windows"])

        for native_probe_id in (
            "test_boot_smoke.BootSmokeTests.test_guest_boots_through_the_rust_runtime_and_exits_cleanly",
            "test_probe.LoaderTests.test_base_relative_address_is_relocated",
            "test_runtime.RuntimeTests.test_runtime_contracts",
        ):
            self.assertIn(native_probe_id, macos_set)
            self.assertIn(native_probe_id, windows_set)

        self.assertTrue(macos_set.issubset(windows_set))
        for posix_shell_id in (
            "test_apprun.AppRunEnvironmentTests.test_rust_faces_are_cleaned_too",
            "test_check_no_game_data.CheckNoGameDataTests.test_tar_gz_and_tgz_are_unpacked_and_scanned",
            "test_linux_system_libraries.SystemLibrariesTests.test_the_app_needs_only_system_libraries",
        ):
            self.assertNotIn(posix_shell_id, macos_set)
            self.assertIn(posix_shell_id, windows_set)

        never_skipped_prefixes = (
            "test_apprun.AppRunListsTests.",
            "test_ci_unittest.",
            "test_dll_imports.",
            "test_licence_check.",
            "test_linux_system_libraries.PackageScriptTests.",
            "test_rust_licences.",
            "test_save_relay_bundle.",
            "test_write_ci_manifest.",
        )
        for plat in ("macos", "windows"):
            for entry in skips[plat]:
                self.assertFalse(
                    entry.startswith(never_skipped_prefixes),
                    f"pure-Python test {entry!r} must not be exempted on {plat}",
                )

        with tempfile.TemporaryDirectory() as tmp:
            tests_dir = Path(tmp) / "default_skips_suite"
            tests_dir.mkdir()
            (tests_dir / "test_ok.py").write_text(
                "import unittest\n"
                "class OkTest(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            for platform in ("linux", "windows", "macos", "all"):
                with self.subTest(platform=platform):
                    res = self._run_ci_unittest("--platform", platform, "--tests-dir", str(tests_dir))
                    self.assertEqual(res.returncode, 0, res.stderr)

    def test_windows_package_sh_runs_check_no_game_data_and_has_valid_syntax(self) -> None:
        text = WIN_PACKAGE_SH.read_text(encoding="utf-8")
        code_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        joined = "\n".join(code_lines)
        self.assertIn("tools/check_no_game_data.sh", joined)
        self.assertIn("dist/uncharted-windows.zip", joined)

        bash = bash_executable()
        if bash is not None:
            env = {k: v for k, v in os.environ.items() if k != "BASH_ENV"}
            res = subprocess.run(
                [bash, "-n", str(WIN_PACKAGE_SH)], capture_output=True, text=True, env=env
            )
            self.assertEqual(res.returncode, 0, res.stderr)


    def test_linux_package_sh_runs_check_no_game_data_on_tarball_and_appdir(self) -> None:
        text = LINUX_PACKAGE_SH.read_text(encoding="utf-8")
        code_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        check_lines = [line for line in code_lines if "tools/check_no_game_data.sh" in line]
        self.assertTrue(
            any("dist/uncharted-linux.tar.gz" in line for line in check_lines),
            f"dist/uncharted-linux.tar.gz not checked in {check_lines!r}",
        )
        self.assertTrue(
            any('"$appdir"' in line for line in check_lines),
            f'"$appdir" not checked in {check_lines!r}',
        )

        bash = bash_executable()
        if bash is not None:
            env = {k: v for k, v in os.environ.items() if k != "BASH_ENV"}
            res = subprocess.run(
                [bash, "-n", str(LINUX_PACKAGE_SH)], capture_output=True, text=True, env=env
            )
            self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
