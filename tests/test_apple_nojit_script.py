# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies tests/apple_nojit/run.sh uses vendored apple/vendor/bbcpu and zydis without live git clone (#1016).
# How it fits: Run by python -m unittest discover -s tests; coordinates with tests/apple_nojit/run.sh and packaging/licence_check.py.
# What to read next: tests/apple_nojit/run.sh and docs/code-map.md.
"""Regression tests for tests/apple_nojit/run.sh and vendored bbcpu x86_64 Apple guards (#1016)."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from paths import ROOT, bash_executable


RUN_SH = ROOT / "tests" / "apple_nojit" / "run.sh"
BBCPU_H = ROOT / "apple" / "vendor" / "bbcpu" / "src" / "cpu" / "bbcpu.h"
BBCPU_VENDOR = ROOT / "apple" / "vendor" / "bbcpu" / "VENDOR.txt"
ZYDIS_H = ROOT / "apple" / "vendor" / "zydis" / "include" / "Zydis" / "Zydis.h"
LICENCE_CHECK = ROOT / "packaging" / "licence_check.py"


class AppleNojitVendoredTests(unittest.TestCase):
    def test_run_sh_valid_bash_syntax(self) -> None:
        self.assertTrue(RUN_SH.is_file(), f"Missing {RUN_SH}")
        bash = bash_executable()
        if bash is None:
            return
        env = {k: v for k, v in os.environ.items() if k != "BASH_ENV"}
        res = subprocess.run([bash, "-n", str(RUN_SH)], capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_run_sh_has_zero_git_clone_or_network_fetch(self) -> None:
        text = RUN_SH.read_text(encoding="utf-8")
        self.assertNotIn("git clone", text)
        code_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        joined = "\n".join(code_lines)
        for forbidden in (
            r"\bgit\b[^\n]*\bclone\b",
            r"\bgit\b[^\n]*\bfetch\b",
            r"\bgit\b[^\n]*\bpull\b",
            r"\bcurl\b",
            r"\bwget\b",
            r"https?://",
        ):
            self.assertIsNone(
                re.search(forbidden, joined),
                f"Forbidden network/clone pattern {forbidden!r} in {RUN_SH}",
            )

    def test_run_sh_uses_vendored_bbcpu_and_zydis(self) -> None:
        self.assertTrue(BBCPU_H.is_file(), f"Missing vendored {BBCPU_H}")
        self.assertTrue(ZYDIS_H.is_file(), f"Missing vendored {ZYDIS_H}")
        text = RUN_SH.read_text(encoding="utf-8")
        code_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        joined = "\n".join(code_lines)
        self.assertIn("apple/vendor/bbcpu", joined)
        self.assertIn("apple/vendor/zydis", joined)

    def test_bbcpu_header_gates_bb_have_bbcpu_on_apple_arm64(self) -> None:
        header = BBCPU_H.read_text(encoding="utf-8")
        self.assertRegex(
            header,
            r"#if\s+defined\(__APPLE__\)\s*&&\s*defined\(__aarch64__\)",
            "bbcpu.h must gate default BB_HAVE_BBCPU on defined(__APPLE__) && defined(__aarch64__)",
        )
        vendor_notes = BBCPU_VENDOR.read_text(encoding="utf-8")
        if "uu-local" in header:
            self.assertIn("bbcpu.h", vendor_notes)

        cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
        if cc is not None:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                src = tmp_dir / "x86_64_apple_stub_check.c"
                exe = tmp_dir / "x86_64_apple_stub_check"
                src.write_text(
                    '#include "cpu/bbcpu.h"\n'
                    "#ifdef BB_HAVE_BBCPU\n"
                    '#error "BB_HAVE_BBCPU must not default to 1 on x86_64 Apple"\n'
                    "#endif\n"
                    "int main(void) {\n"
                    "    if (bbcpu_enabled() != 0) return 1;\n"
                    "    if (bb_guest_call0(NULL) != 0) return 2;\n"
                    "    return 0;\n"
                    "}\n",
                    encoding="utf-8",
                )
                compile_res = subprocess.run(
                    [
                        cc,
                        "-std=c11",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-U__aarch64__",
                        "-D__APPLE__=1",
                        f"-I{BBCPU_H.parents[1]}",
                        str(src),
                        "-o",
                        str(exe),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(compile_res.returncode, 0, compile_res.stderr)
                run_res = subprocess.run([str(exe)], capture_output=True, text=True)
                self.assertEqual(run_res.returncode, 0, run_res.stderr)

    def test_apple_licence_check_passes(self) -> None:
        res = subprocess.run(
            [sys.executable, str(LICENCE_CHECK), "apple"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
