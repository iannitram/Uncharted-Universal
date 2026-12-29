# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Compiles and runs a standalone C++17 test in /tmp/ verifying include/universal/{env_flag,ini_file,pad_prompts}.h.
# How it fits: Run with python3 -m unittest tests/test_universal_cpp_headers.py; zero artifacts written into the repo.
# What to read next: include/universal/env_flag.h, include/universal/ini_file.h, and include/universal/pad_prompts.h.
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

CPP_HARNESS = r"""
#include <cassert>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>

#include "universal/env_flag.h"
#include "universal/ini_file.h"
#include "universal/pad_prompts.h"

int main() {
    // env_flag.h value table
    assert(!universal::env_flag_value(nullptr));
    const char* off_values[] = {
        "", " ", "0", "false", "FALSE", "False", "off", "OFF", "Off",
        "no", "NO", "No", " 0 ", "off\n", "\t0\t", "\v0\v", "\fno\r\n"
    };
    for (const char* v : off_values) {
        assert(!universal::env_flag_value(v));
    }
    const char* on_values[] = {
        "1", "true", "TRUE", "on", "On", "yes", "YES", "2", "00", "01",
        "10", "-1", "anything", "0x0", "nope", "offline", "learn",
        "\xC2\xA0" "0", "0\xE3\x80\x80"
    };
    for (const char* v : on_values) {
        assert(universal::env_flag_value(v));
    }
    assert(universal::env_flag("BB_NONEXISTENT_FLAG_TEST_12345", true));
    assert(!universal::env_flag("BB_NONEXISTENT_FLAG_TEST_12345", false));

    // ini_file.h Missing / Ok / Failed
    namespace fs = std::filesystem;
    const fs::path tmp_dir = fs::temp_directory_path() / "universal_ini_test_dir";
    fs::remove_all(tmp_dir);
    fs::create_directories(tmp_dir);
    std::string text;
    assert(universal::read_ini(tmp_dir / "missing.ini", text) == universal::IniRead::Missing);
    assert(text.empty());
    assert(universal::read_ini(tmp_dir, text) == universal::IniRead::Failed);
    const fs::path ini_path = tmp_dir / "sample.ini";
    {
        std::ofstream ofs(ini_path, std::ios::binary);
        ofs << "[display]\nwidth=1920\n";
    }
    assert(universal::read_ini(ini_path, text) == universal::IniRead::Ok);
    assert(text == "[display]\nwidth=1920\n");
    fs::remove_all(tmp_dir);

    // pad_prompts.h geographical mapping + KeyboardState
    assert(universal::pad_kind("DualSense Wireless Controller") == universal::PadKind::PlayStation);
    assert(universal::pad_kind("Nintendo Switch Pro Controller") == universal::PadKind::Nintendo);
    assert(universal::pad_kind("Xbox Series X Controller") == universal::PadKind::Xbox);
    assert(universal::pad_kind("Unknown USB Pad") == universal::PadKind::Generic);

    assert(universal::prompt_for(universal::PadKind::PlayStation, universal::Control::Confirm).label == "Cross");
    assert(universal::prompt_for(universal::PadKind::Xbox, universal::Control::Confirm).label == "A");
    assert(universal::prompt_for(universal::PadKind::Nintendo, universal::Control::Confirm).label == "B");
    assert(universal::pad_prompt(universal::PadKind::Nintendo, universal::SourceButton::East).label == "A");
    assert(universal::pad_prompt(universal::PadKind::PlayStation, universal::SourceButton::Start).label == "Options");

    universal::KeyboardState kb{};
    assert(kb.axis_x() == 0 && kb.axis_y() == 0 && !kb.confirm_pressed());
    kb.d = true;
    kb.w = true;
    kb.enter = true;
    assert(kb.axis_x() == 1 && kb.axis_y() == -1 && kb.confirm_pressed());
    kb.left = true;
    assert(kb.axis_x() == 0);
    return 0;
}
"""


class TestUniversalCppHeaders(unittest.TestCase):
    def test_headers_compile_and_pass(self) -> None:
        compiler = shutil.which("g++") or shutil.which("c++") or shutil.which("clang++")
        if compiler is None:
            self.skipTest("No C++ compiler available")
        include_dir = REPO_ROOT / "include"
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            src = Path(tmp) / "test_universal.cpp"
            exe = Path(tmp) / "test_universal"
            src.write_text(CPP_HARNESS, encoding="utf-8")
            compile_proc = subprocess.run(
                [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", f"-I{include_dir}", str(src), "-o", str(exe)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(compile_proc.returncode, 0, msg=compile_proc.stderr)
            run_proc = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
            self.assertEqual(run_proc.returncode, 0, msg=run_proc.stderr)


if __name__ == "__main__":
    unittest.main()
