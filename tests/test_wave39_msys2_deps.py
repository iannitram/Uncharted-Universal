# SPDX-License-Identifier: GPL-2.0-only
"""Tests for the shared MSYS2 CLANG64 package manifest and installer (Refs #930)."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "packaging" / "windows" / "msys2-deps.txt"
INSTALLER = ROOT / "packaging" / "windows" / "install_msys2_deps.sh"

PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9@._+-]+$")
REQUIRED_PACKAGES = (
    "git",
    "patch",
    "make",
    "mingw-w64-clang-x86_64-toolchain",
    "mingw-w64-clang-x86_64-cmake",
    "mingw-w64-clang-x86_64-ninja",
    "mingw-w64-clang-x86_64-pkgconf",
    "mingw-w64-clang-x86_64-python",
    "mingw-w64-clang-x86_64-nasm",
)


def parse_manifest(path: Path) -> list[str]:
    packages: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            packages.append(line)
    return packages


class TestWave39Msys2DepsManifest(unittest.TestCase):
    def test_manifest_exists_and_has_no_duplicates(self) -> None:
        self.assertTrue(MANIFEST.is_file(), f"Missing manifest: {MANIFEST}")
        packages = parse_manifest(MANIFEST)
        self.assertGreater(len(packages), 0, "Manifest must not be empty")
        duplicates = [pkg for pkg in set(packages) if packages.count(pkg) > 1]
        self.assertEqual(duplicates, [], f"Duplicate packages in manifest: {sorted(duplicates)}")

    def test_manifest_includes_required_core_packages(self) -> None:
        packages = set(parse_manifest(MANIFEST))
        missing = [pkg for pkg in REQUIRED_PACKAGES if pkg not in packages]
        self.assertEqual(missing, [], f"Missing required packages: {missing}")

    def test_manifest_entries_have_valid_package_names(self) -> None:
        packages = parse_manifest(MANIFEST)
        invalid = [pkg for pkg in packages if not PACKAGE_NAME_RE.match(pkg)]
        self.assertEqual(invalid, [], f"Invalid package entries: {invalid}")


@unittest.skipUnless(shutil.which("bash"), "bash not available")
class TestWave39Msys2Installer(unittest.TestCase):
    def test_installer_syntax_check(self) -> None:
        result = subprocess.run(
            ["bash", "-n", str(INSTALLER)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"bash -n failed:\n{result.stderr}")

    def test_installer_print_matches_parsed_manifest(self) -> None:
        expected = parse_manifest(MANIFEST)
        result = subprocess.run(
            ["bash", str(INSTALLER), "--print"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"--print failed:\n{result.stderr}")
        actual = [line for line in result.stdout.splitlines() if line]
        self.assertEqual(actual, expected)

    def test_installer_missing_manifest_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "does-not-exist.txt"
            result = subprocess.run(
                ["bash", str(INSTALLER), "--print", "--manifest", str(missing)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr.strip(), "Expected error message on stderr")

    def test_installer_empty_manifest_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            empty = Path(tmpdir) / "empty.txt"
            empty.write_text("# only comments\n\n   # inline\n", encoding="utf-8")
            result = subprocess.run(
                ["bash", str(INSTALLER), "--print", "--manifest", str(empty)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr.strip(), "Expected error message on stderr")


if __name__ == "__main__":
    unittest.main()
