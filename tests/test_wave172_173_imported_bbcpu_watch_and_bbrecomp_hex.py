# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Pure-stdlib unit tests for tools/check_wave172_173_imported_bbcpu_watch_and_bbrecomp_hex.py.
# How it fits: Verifies live repo passes and every Wave 172-173 helper, call-site, VENDOR.txt, and licence mutation fails.
# What to read next: tools/check_wave172_173_imported_bbcpu_watch_and_bbrecomp_hex.py.
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave172_173_imported_bbcpu_watch_and_bbrecomp_hex.py"

_SPEC = importlib.util.spec_from_file_location("check_wave172_173", CHECKER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
CHECKER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(CHECKER)


class Wave172And173CheckerTests(unittest.TestCase):
    def _copy_owned(self, dst: Path) -> None:
        for rel in CHECKER.OWNED_FILES:
            src = REPO_ROOT / rel
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"mutation anchor missing in {rel}: {old!r}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def _failed_ids(self, root: Path) -> set[str]:
        report = CHECKER.audit(root, strict=True)
        return {c["id"] for c in report["checks"] if not c["ok"]}

    def test_01_live_repo_passes(self) -> None:
        report = CHECKER.audit(REPO_ROOT, strict=True)
        self.assertTrue(report["ok"], report["checks"])
        self.assertEqual(report["failed"], 0)
        self.assertGreaterEqual(report["total"], 24)

    def test_02_cli_json_and_strict_exit_zero(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(CHECKER_PATH), "--root", str(REPO_ROOT), "--strict", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["failed"], 0)

    def test_03_missing_x86_sem_range_contains(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_range_contains(", "bb_x86_range_x(")
            self.assertIn("x86_sem_range_contains", self._failed_ids(root))

    def test_04_missing_x86_sem_snprintf_clamped_len(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bbcpu/src/cpu/x86_sem.h",
                "bb_x86_snprintf_clamped_len(int ret, size_t cap)",
                "bb_x86_snprintf_bad(int ret, size_t cap)",
            )
            self.assertIn("x86_sem_snprintf_clamped_len", self._failed_ids(root))

    def test_05_missing_x86_sem_parse_int_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "strtol(p, &end, 10)", "strtol(p, &end, 0)")
            self.assertIn("x86_sem_parse_int_bounded", self._failed_ids(root))

    def test_06_cpu_c_missing_include(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(root, "apple/vendor/bbcpu/src/cpu/cpu.c", '#include "x86_sem.h"', "/* dropped */")
            self.assertIn("cpu_c_include_x86_sem", self._failed_ids(root))

    def test_07_cpu_c_watch_write_raw_bounds_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bbcpu/src/cpu/cpu.c",
                "bb_x86_range_contains((uint64_t)address, (uint64_t)size, target, 8u)",
                "target >= address",
            )
            self.assertIn("cpu_c_watch_write_contains", self._failed_ids(root))

    def test_08_cpu_c_watch_dump_unclamped_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bbcpu/src/cpu/cpu.c",
                "bb_x86_snprintf_clamped_len(len, sizeof(line))",
                "(size_t)len",
            )
            self.assertIn("cpu_c_watch_dump_clamped", self._failed_ids(root))

    def test_09_record_c_atoi_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bbcpu/src/cpu/record.c",
                "max_calls = bb_x86_parse_int_bounded(env, 1, INT_MAX, max_calls);",
                "max_calls = atoi(env);",
            )
            self.assertIn("record_c_bounded_env_ints", self._failed_ids(root))

    def test_10_record_c_every_missing_bounded_parse_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bbcpu/src/cpu/record.c",
                "every = bb_x86_parse_int_bounded(env, 1, INT_MAX, every);",
                "every = 1;",
            )
            self.assertIn("record_c_bounded_env_ints", self._failed_ids(root))

    def test_11_bbcpu_test_missing_marker_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c",
                "test_wave17_bbcpu_wave172:",
                "removed_marker:",
            )
            self.assertIn("bbcpu_test_wave172_coverage", self._failed_ids(root))

    def test_12_bbcpu_vendor_missing_wave172_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(root, "apple/vendor/bbcpu/VENDOR.txt", "Wave 172 (#928):", "Wave 000:")
            self.assertIn("bbcpu_vendor_wave172", self._failed_ids(root))

    def test_13_elf64_missing_hex_nibble_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
                "bbrecomp_hex_nibble(unsigned char c)",
                "bbrecomp_hex_bad(unsigned char c)",
            )
            self.assertIn("elf64_hex_nibble", self._failed_ids(root))

    def test_14_elf64_missing_parse_hex_bytes_line_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
                "bbrecomp_parse_hex_bytes_line(const char *line, uint8_t *out, size_t max_bytes)",
                "bbrecomp_parse_hex_bad(const char *line, uint8_t *out, size_t max_bytes)",
            )
            self.assertIn("elf64_parse_hex_bytes_line", self._failed_ids(root))

    def test_15_elf64_missing_parse_hex_span_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
                "bbrecomp_parse_hex_span(const char *s, size_t len, uint64_t *val_out)",
                "bbrecomp_parse_span_bad(const char *s, size_t len, uint64_t *val_out)",
            )
            self.assertIn("elf64_parse_hex_span", self._failed_ids(root))

    def test_16_elf64_missing_errno_header_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(root, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h", "#include <errno.h>\n", "")
            self.assertIn("elf64_parse_int_bounded", self._failed_ids(root))

    def test_17_elf64_missing_buf_append_advance_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
                "bbrecomp_buf_append_advance(size_t pos, size_t cap, int snprintf_ret)",
                "bbrecomp_buf_bad(size_t pos, size_t cap, int snprintf_ret)",
            )
            self.assertIn("elf64_buf_append_advance", self._failed_ids(root))

    def test_18_bbrecomp_c_sscanf_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
                "bbrecomp_parse_hex_bytes_line(line, bytes, 15u)",
                'sscanf(p, "%2x", &v)',
            )
            self.assertIn("bbrecomp_c_hex_bytes_line", self._failed_ids(root))

    def test_19_bbrecomp_c_goto_strtoull_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
                "bbrecomp_parse_hex_span(s + k + 2, end_lbl - (k + 2), &target_off)",
                "strtoull(s + k + 2, NULL, 16)",
            )
            self.assertIn("bbrecomp_c_goto_hex_span", self._failed_ids(root))

    def test_20_fuzz_compare_missing_size_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                "size > 200 && n < size - 200",
                "n < size - 200",
            )
            self.assertIn("fuzz_c_compare_safe", self._failed_ids(root))

    def test_21_fuzz_missing_rip_oom_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                "!rip_jit || !rip_start",
                "0",
            )
            self.assertIn("fuzz_c_bounded_args_and_oom", self._failed_ids(root))

    def test_22_fuzz_missing_calloc_oom_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                "!ci || !cj || !c0",
                "0",
            )
            self.assertIn("fuzz_c_bounded_args_and_oom", self._failed_ids(root))

    def test_23_fuzz_sscanf_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(
                root,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                "bbrecomp_parse_hex_bytes_line(line, bytes, 15u)",
                'sscanf(p, "%2x", &v)',
            )
            self.assertIn("fuzz_c_hex_bytes_line", self._failed_ids(root))

    def test_24_bbrecomp_vendor_and_licence_gates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            self._mutate(root, "apple/vendor/bloodborne-recomp/VENDOR.txt", "Wave 173 (#929):", "Wave 000:")
            self.assertIn("bbrecomp_vendor_wave173", self._failed_ids(root))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_owned(root)
            path = root / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
            path.write_text(path.read_text(encoding="utf-8") + "\n/* " + "bbnet" + "20 */\n", encoding="utf-8")
            self.assertIn("licence_gate", self._failed_ids(root))


if __name__ == "__main__":
    unittest.main()
