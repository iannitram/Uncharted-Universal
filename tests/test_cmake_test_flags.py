#!/usr/bin/env python3
# Teaching guide — What it does: Verifies CMake GPU test targets keep -UNDEBUG so release-build assert() checks remain active (#634).
# How it fits: Run by python -m unittest discover -s tests; coordinates with gpu/CMakeLists.txt.
# What to read next: gpu/CMakeLists.txt and build.sh.
"""Regression check for CMake C++ unit-test compile flags (#634)."""

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
CMAKE_LISTS = REPO_ROOT / "gpu" / "CMakeLists.txt"
DREF_GRAD_TEST_CPP = REPO_ROOT / "tests" / "test_image_sample_dref_grad.cpp"


def strip_cmake_comments(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        out: list[str] = []
        in_quotes = False
        escaped = False
        for ch in line:
            if escaped:
                out.append(ch)
                escaped = False
                continue
            if ch == "\\":
                out.append(ch)
                escaped = True
                continue
            if ch == '"':
                in_quotes = not in_quotes
                out.append(ch)
                continue
            if ch == "#" and not in_quotes:
                break
            out.append(ch)
        lines.append("".join(out))
    return "\n".join(lines)


def target_compile_option_tokens(cmake_text: str, target: str) -> list[str]:
    cleaned = strip_cmake_comments(cmake_text)
    pattern = re.compile(
        r"\btarget_compile_options\s*\(\s*"
        + re.escape(target)
        + r"\b([^)]*)\)",
        re.DOTALL,
    )
    tokens: list[str] = []
    for match in pattern.finditer(cleaned):
        tokens.extend(match.group(1).split())
    return tokens


class TestCmakeTestFlags(unittest.TestCase):
    def test_image_sample_dref_grad_test_enables_asserts_with_undebug(self) -> None:
        """image-sample-dref-grad-test relies on <cassert> and must pass -UNDEBUG (#634)."""
        cmake_text = CMAKE_LISTS.read_text(encoding="utf-8")
        cleaned = strip_cmake_comments(cmake_text)
        self.assertRegex(
            cleaned,
            r"\badd_executable\s*\(\s*image-sample-dref-grad-test\b",
            "Expected image-sample-dref-grad-test target in gpu/CMakeLists.txt",
        )

        cpp_text = DREF_GRAD_TEST_CPP.read_text(encoding="utf-8")
        self.assertIn("assert(", cpp_text)

        tokens = target_compile_option_tokens(cmake_text, "image-sample-dref-grad-test")
        self.assertIn(
            "PRIVATE",
            tokens,
            f"Expected target_compile_options(image-sample-dref-grad-test PRIVATE -UNDEBUG), got: {tokens}",
        )
        self.assertIn(
            "-UNDEBUG",
            tokens,
            f"image-sample-dref-grad-test is missing -UNDEBUG in gpu/CMakeLists.txt: {tokens}",
        )
        self.assertNotIn(
            "-DNDEBUG",
            tokens[tokens.index("-UNDEBUG") :],
            f"-DNDEBUG must not override -UNDEBUG for image-sample-dref-grad-test: {tokens}",
        )


if __name__ == "__main__":
    unittest.main()
