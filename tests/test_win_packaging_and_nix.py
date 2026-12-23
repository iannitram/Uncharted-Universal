# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Regression tests for Windows packaging scripts (#805), shell.nix dependencies (#807), and C/C++ test portability (#813).
# How it fits: Run by python3 -m unittest discover -s tests; coordinates with packaging/windows/build_dlss.sh, packaging/windows/package.sh, shell.nix, and tests/portable.h.
# What to read next: packaging/windows/package.sh, shell.nix, and tests/portable.h.
"""Regression tests for #805 (Windows packaging), #807 (shell.nix), and #813 (test portability)."""

import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import ROOT, bash_executable


BUILD_DLSS_SH = ROOT / "packaging" / "windows" / "build_dlss.sh"
PACKAGE_SH = ROOT / "packaging" / "windows" / "package.sh"
SHELL_NIX = ROOT / "shell.nix"
PORTABLE_H = ROOT / "tests" / "portable.h"
TEST_FILE_MODS_C = ROOT / "tests" / "test_file_mods.c"
TEST_SETTINGS_DEFAULT_CPP = ROOT / "tests" / "test_settings_default.cpp"


class WindowsPackagingTests(unittest.TestCase):
    def test_scripts_have_valid_bash_syntax(self) -> None:
        bash = bash_executable()
        if bash is None:
            self.skipTest("bash not available")
        env = {k: v for k, v in os.environ.items() if k != "BASH_ENV"}
        for script in (BUILD_DLSS_SH, PACKAGE_SH):
            res = subprocess.run([bash, "-n", str(script)], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0, f"{script}: {res.stderr}")

    def test_build_dlss_no_hardcoded_msys64_clang64(self) -> None:
        text = BUILD_DLSS_SH.read_text(encoding="utf-8")
        code_lines = [
            line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
        ]
        joined = "\n".join(code_lines)
        self.assertNotIn("/c/msys64/clang64", joined)
        self.assertIn("${MSYS2_ROOT:-/c/msys64}", joined)
        self.assertIn("cygpath -u", joined)

    def test_build_dlss_msys2_root_normalization_with_and_without_cygpath(self) -> None:
        bash = bash_executable()
        if bash is None:
            self.skipTest("bash not available")
        with tempfile.TemporaryDirectory(prefix="bb-dlss-test-") as tmp:
            tmp_path = Path(tmp)
            # Create a fake repo layout with the real build_dlss.sh copied in.
            repo = tmp_path / "repo"
            (repo / "packaging" / "windows").mkdir(parents=True)
            script = repo / "packaging" / "windows" / "build_dlss.sh"
            script.write_text(BUILD_DLSS_SH.read_text(encoding="utf-8"), encoding="utf-8")

            # Fake MSYS2 tree at a custom root.
            msys_posix = tmp_path / "custom_msys2"
            (msys_posix / "clang64" / "include" / "vulkan").mkdir(parents=True)
            (msys_posix / "clang64" / "include" / "vk_video").mkdir(parents=True)
            (msys_posix / "clang64" / "include" / "vulkan" / "vulkan.h").write_text("// vk\n", encoding="utf-8")
            (msys_posix / "clang64" / "include" / "vk_video" / "vk_video.h").write_text("// vkv\n", encoding="utf-8")

            # Fake DLSS SDK tree.
            sdk = tmp_path / "dlss_sdk"
            (sdk / "lib" / "Windows_x86_64" / "rel").mkdir(parents=True)
            (sdk / "lib" / "Windows_x86_64" / "rel" / "nvngx_dlss.dll").write_bytes(b"dlss")
            (sdk / "lib" / "Windows_x86_64" / "rel" / "nvngx_dlssg.dll").write_bytes(b"dlssg")
            (sdk / "LICENSE.txt").write_text("NVIDIA license\n", encoding="utf-8")

            # Fake bin with stub cmake and stub cygpath.
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            fake_cmake = fake_bin / "cmake"
            fake_cmake.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "mkdir -p out/dlss-bridge/Release\n"
                "printf 'dll' > out/dlss-bridge/Release/bbport_dlss.dll\n",
                encoding="utf-8",
            )
            fake_cmake.chmod(fake_cmake.stat().st_mode | stat.S_IXUSR)

            fake_cygpath = fake_bin / "cygpath"
            fake_cygpath.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "if [[ $1 == '-u' && $2 == 'D:\\custom_msys2' ]]; then\n"
                f"    printf '%s\\n' '{msys_posix}'\n"
                "else\n"
                "    printf '%s\\n' \"$2\"\n"
                "fi\n",
                encoding="utf-8",
            )
            fake_cygpath.chmod(fake_cygpath.stat().st_mode | stat.S_IXUSR)

            # 1) Windows-style MSYS2_ROOT normalized via cygpath -u.
            env = {
                "PATH": f"{fake_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                "DLSS_SDK_ROOT": str(sdk),
                "MSYS2_ROOT": r"D:\custom_msys2",
                "CMAKE_EXE": str(fake_cmake),
            }
            res = subprocess.run([bash, str(script)], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue((repo / "out" / "vkinclude" / "vulkan" / "vulkan.h").is_file())
            self.assertTrue((repo / "out" / "vkinclude" / "vk_video" / "vk_video.h").is_file())
            self.assertTrue((repo / "out" / "bbport_dlss.dll").is_file())

            # 2) POSIX MSYS2_ROOT with cygpath absent (graceful fallback during header copy).
            fake_cygpath.unlink()
            # Test just the MSYS2_ROOT normalization logic without cygpath.
            probe = (
                "set -euo pipefail\n"
                f"export MSYS2_ROOT='{msys_posix}/'\n"
                "msys2_root=${MSYS2_ROOT:-/c/msys64}\n"
                "if command -v cygpath >/dev/null 2>&1; then\n"
                "    msys2_root=$(cygpath -u \"$msys2_root\" 2>/dev/null || printf '%s' \"$msys2_root\")\n"
                "fi\n"
                "msys2_root=${msys2_root%/}\n"
                "printf '%s' \"$msys2_root\"\n"
            )
            res2 = subprocess.run(
                [bash, "-c", probe],
                capture_output=True,
                text=True,
                env={"PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertEqual(res2.stdout, str(msys_posix))

    def test_package_sh_sets_tmp_temp_before_rust_faces(self) -> None:
        text = PACKAGE_SH.read_text(encoding="utf-8")
        m = re.search(
            r"if command -v cygpath >/dev/null 2>&1; then.*?export TMP TEMP\nfi",
            text,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "package.sh must normalize and export TMP/TEMP via cygpath -w")
        rust_faces_idx = text.find("source packaging/rust_faces.sh")
        self.assertNotEqual(rust_faces_idx, -1, "package.sh must source packaging/rust_faces.sh")
        self.assertLess(
            m.start(),
            rust_faces_idx,
            "TMP/TEMP normalization must appear before sourcing packaging/rust_faces.sh",
        )
        self.assertIn('cygpath -w "$TMP"', m.group(0))
        self.assertIn('cygpath -w "$TEMP"', m.group(0))

        bash = bash_executable()
        if bash is None:
            self.skipTest("bash not available")
        block = m.group(0)
        with tempfile.TemporaryDirectory(prefix="bb-pkg-tmp-") as tmp:
            fake_bin = Path(tmp) / "bin"
            fake_bin.mkdir()
            fake_cygpath = fake_bin / "cygpath"
            fake_cygpath.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "if [[ $1 == '-w' && $2 == '/tmp' ]]; then\n"
                "    printf '%s\\n' 'C:\\msys64\\tmp'\n"
                "elif [[ $1 == '-w' && $2 == '/custom/tmp' ]]; then\n"
                "    printf '%s\\n' 'C:\\msys64\\custom\\tmp'\n"
                "else\n"
                "    printf 'unexpected cygpath args: %s %s\\n' \"$1\" \"$2\" >&2\n"
                "    exit 2\n"
                "fi\n",
                encoding="utf-8",
            )
            fake_cygpath.chmod(fake_cygpath.stat().st_mode | stat.S_IXUSR)

            base_env = {"PATH": f"{fake_bin}:/usr/bin:/bin"}
            cases = [
                ("unset_both", {}, r"C:\msys64\tmp", r"C:\msys64\tmp"),
                ("posix_both", {"TMP": "/tmp", "TEMP": "/tmp"}, r"C:\msys64\tmp", r"C:\msys64\tmp"),
                ("custom_tmp_unset_temp", {"TMP": "/custom/tmp"}, r"C:\msys64\custom\tmp", r"C:\msys64\custom\tmp"),
                ("windows_both", {"TMP": r"C:\Temp", "TEMP": r"C:\Temp"}, r"C:\Temp", r"C:\Temp"),
            ]
            for label, extra_env, exp_tmp, exp_temp in cases:
                with self.subTest(case=label):
                    env = {**base_env, **extra_env}
                    snippet = (
                        "set -euo pipefail\n"
                        f"{block}\n"
                        'printf "%s|%s" "$TMP" "$TEMP"\n'
                    )
                    res = subprocess.run([bash, "-c", snippet], capture_output=True, text=True, env=env)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(res.stdout, f"{exp_tmp}|{exp_temp}")

    def test_package_sh_crt_glob_guarded_with_or_true(self) -> None:
        text = PACKAGE_SH.read_text(encoding="utf-8")
        m = re.search(
            r"crt=\$\{BB_VC_CRT:-\$\(ls -d .*?Microsoft\.VC14\*\.CRT.*?\|\|\s*true\)\}",
            text,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "Microsoft.VC14*.CRT lookup must be guarded with || true")

        # Execute the exact guarded expression under set -euo pipefail to confirm non-abort.
        bash = bash_executable()
        if bash is None:
            self.skipTest("bash not available")
        snippet = (
            "set -euo pipefail\n"
            "unset BB_VC_CRT\n"
            f"{m.group(0)}\n"
            'printf "crt=[%s]" "$crt"\n'
        )
        res = subprocess.run([bash, "-c", snippet], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "crt=[]")


class ShellNixTests(unittest.TestCase):
    def test_shell_nix_has_required_packages_and_clean_header(self) -> None:
        text = SHELL_NIX.read_text(encoding="utf-8")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-only", text)
        self.assertIn("Teaching guide — What it does:", text)
        self.assertIn("How it fits:", text)
        self.assertIn("What to read next:", text)
        self.assertNotIn("native_probe/shell.nix", text)
        self.assertNotIn("native_probe/run.sh", text)

        required = (
            "protobuf",
            "nlohmann_json",
            "openssl",
            "zlib",
            "miniupnpc",
            "cargo",
            "rustc",
        )
        for pkg in required:
            self.assertRegex(
                text,
                rf"(?<![A-Za-z0-9_-]){re.escape(pkg)}(?![A-Za-z0-9_-])",
                f"shell.nix is missing required package {pkg!r}",
            )


class PortableTestHelpersTests(unittest.TestCase):
    def test_portable_h_has_bb_mkdir_and_bounded_link_command(self) -> None:
        text = PORTABLE_H.read_text(encoding="utf-8")
        self.assertIn("bb_mkdir", text)
        self.assertIn("_mkdir(path)", text)
        self.assertIn("mkdir(path, 0755)", text)
        self.assertIn("char command[BB_TEST_PATH_MAX * 2 + 192];", text)
        self.assertIn("n < 0 || (size_t)n >= sizeof(command)", text)

    def test_file_mods_uses_bb_mkdir(self) -> None:
        text = TEST_FILE_MODS_C.read_text(encoding="utf-8")
        self.assertIn("bb_mkdir(game)", text)
        self.assertNotRegex(text, r"(?<!bb_)(?<!_)mkdir\(")

    def test_portable_h_has_win32_putenv_helpers(self) -> None:
        text = PORTABLE_H.read_text(encoding="utf-8")
        self.assertIn("bb_test_setenv", text)
        self.assertIn("bb_test_unsetenv", text)
        self.assertIn('_putenv_s(key, value ? value : "")', text)
        self.assertIn('_putenv_s(key, "")', text)

    def test_settings_default_uses_portable_env_helpers(self) -> None:
        text = TEST_SETTINGS_DEFAULT_CPP.read_text(encoding="utf-8")
        self.assertIn('#include "portable.h"', text)
        self.assertIn("bb_test_setenv(", text)
        self.assertIn("bb_test_unsetenv(", text)
        self.assertNotRegex(text, r"(?<!bb_test_)(?<!_)\b(?:set|unset)env\(")


if __name__ == "__main__":
    unittest.main()
