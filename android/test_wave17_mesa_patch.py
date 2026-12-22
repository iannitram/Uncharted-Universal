# SPDX-License-Identifier: BSD-2-Clause
# Teaching guide — What it does: Wave 17 Issue #684 verification tests for mesa-0014-cs-skip-page1.patch.
# How it fits: Run via python3 -m unittest -v android/test_wave17_mesa_patch.py.
# What to read next: android/patches/mesa/mesa-0014-cs-skip-page1.patch.
"""Verify mesa-0014-cs-skip-page1.patch (#684): tu_cs_reserve_entry, VkResult propagation, and clean git apply."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
PATCH_PATH = REPO_ROOT / "android" / "patches" / "mesa" / "mesa-0014-cs-skip-page1.patch"


def _build_prepatch_file_from_hunks(hunks):
    """Build a synthetic pre-patch file whose line numbers match each hunk's old-file start."""
    lines = []
    for old_start, hunk_lines in hunks:
        while len(lines) + 1 < old_start:
            lines.append(f"// filler line {len(lines) + 1}")
        for raw in hunk_lines:
            if raw.startswith(" ") or raw.startswith("-"):
                lines.append(raw[1:])
    return "\n".join(lines) + "\n"


def _parse_patch_hunks(patch_text):
    """Parse unified diff hunks per target file from a git format-patch file."""
    files = {}
    current_file = None
    current_hunk = None
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[len("+++ b/"):]
            files[current_file] = []
            current_hunk = None
        elif line.startswith("@@ ") and current_file is not None:
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", line)
            if not m:
                raise AssertionError(f"Unparseable hunk header: {line}")
            current_hunk = (int(m.group(1)), [])
            files[current_file].append(current_hunk)
        elif current_hunk is not None and (
            line.startswith(" ") or line.startswith("+") or line.startswith("-")
        ):
            if line == "-- ":
                current_hunk = None
                continue
            current_hunk[1].append(line)
    return files


class Wave17MesaPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patch_text = PATCH_PATH.read_text(encoding="utf-8")

    def test_patch_exists_and_targets_expected_mesa_files(self):
        self.assertTrue(PATCH_PATH.is_file(), f"Missing patch: {PATCH_PATH}")
        hunks_by_file = _parse_patch_hunks(self.patch_text)
        self.assertEqual(
            set(hunks_by_file.keys()),
            {
                "src/freedreno/vulkan/tu_cmd_buffer.cc",
                "src/freedreno/vulkan/tu_cs.cc",
                "src/freedreno/vulkan/tu_cs.h",
            },
        )

    def test_tu_cs_skip_page1_reserves_entry_and_propagates_vkresult(self):
        self.assertIn("+static VkResult\n+tu_cs_skip_page1(struct tu_cs *cs, uint32_t reserved_size)", self.patch_text)
        self.assertIn("+   if (!tu_cs_is_empty(cs)) {", self.patch_text)
        self.assertIn("+      VkResult result = tu_cs_reserve_entry(cs);", self.patch_text)
        self.assertIn("+      if (result != VK_SUCCESS)\n+         return result;", self.patch_text)
        self.assertIn("+      tu_cs_add_entry(cs);", self.patch_text)

        reserve_idx = self.patch_text.index("+      VkResult result = tu_cs_reserve_entry(cs);")
        add_idx = self.patch_text.index("+      tu_cs_add_entry(cs);")
        self.assertLess(
            reserve_idx,
            add_idx,
            "tu_cs_reserve_entry(cs) must be called before tu_cs_add_entry(cs)",
        )

    def test_tu_cs_reserve_space_propagates_skip_page1_error(self):
        expected_block = (
            "+   if (unlikely(cs->page1_skip) && cs->mode == TU_CS_MODE_GROW && cs->end && tu_page1_skip()) {\n"
            "+      VkResult result = tu_cs_skip_page1(cs, reserved_size);\n"
            "+      if (result != VK_SUCCESS)\n"
            "+         return result;\n"
            "+   }"
        )
        self.assertIn(expected_block, self.patch_text)

    def test_tu_cs_reserve_fast_path_checks_page1_skip(self):
        self.assertIn("-       cs->entry_count < cs->entry_capacity) {", self.patch_text)
        self.assertIn("+       cs->entry_count < cs->entry_capacity && likely(!cs->page1_skip)) {", self.patch_text)

    @unittest.skipUnless(shutil.which("git"), "git executable required for git apply verification")
    def test_patch_applies_and_reverses_cleanly_with_git_apply(self):
        hunks_by_file = _parse_patch_hunks(self.patch_text)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init = subprocess.run(["git", "init", "-q"], cwd=repo, capture_output=True, text=True)
            self.assertEqual(init.returncode, 0, init.stderr)

            for rel_path, hunks in hunks_by_file.items():
                target = repo / rel_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(_build_prepatch_file_from_hunks(hunks), encoding="utf-8")

            check = subprocess.run(
                ["git", "apply", "--check", str(PATCH_PATH)],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, f"git apply --check failed: {check.stderr}")

            apply_res = subprocess.run(
                ["git", "apply", str(PATCH_PATH)],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            self.assertEqual(apply_res.returncode, 0, f"git apply failed: {apply_res.stderr}")

            patched_tu_cs = (repo / "src/freedreno/vulkan/tu_cs.cc").read_text(encoding="utf-8")
            self.assertIn("VkResult result = tu_cs_reserve_entry(cs);", patched_tu_cs)
            self.assertIn("VkResult result = tu_cs_skip_page1(cs, reserved_size);", patched_tu_cs)

            reverse_check = subprocess.run(
                ["git", "apply", "--reverse", "--check", str(PATCH_PATH)],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                reverse_check.returncode,
                0,
                f"git apply --reverse --check failed: {reverse_check.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
