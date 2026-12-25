# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (25 cases) for tools/check_wave152_153_imported_bbcpu_recomp_and_bbrecomp_scan.py.
# How it fits: Verifies live repository pass plus 24 synthetic negative/edge-case mutations with zero external subprocesses.
# What to read next: tools/check_wave152_153_imported_bbcpu_recomp_and_bbrecomp_scan.py.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools/check_wave152_153_imported_bbcpu_recomp_and_bbrecomp_scan.py"

SPEC = importlib.util.spec_from_file_location("check_wave152_153", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

FIXTURE_FILES = (
    "apple/vendor/bbcpu/src/cpu/x86_sem.h",
    "apple/vendor/bbcpu/src/cpu/recomp.c",
    "apple/vendor/bbcpu/src/cpu/interp_x87.c",
    "apple/vendor/bbcpu/VENDOR.txt",
    "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c",
    "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
    "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
    "apple/vendor/bloodborne-recomp/VENDOR.txt",
    "apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c",
)


class Wave152To153AuditorTests(unittest.TestCase):
    def _make_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="uu_w152_153_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for rel in FIXTURE_FILES:
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dst)
        return tmp

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        p = root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new), encoding="utf-8")

    def test_01_live_repo_passes_strict(self) -> None:
        res = MOD.audit(REPO_ROOT, strict=True)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["failed"], 0)

    def test_02_cli_json_and_repo_root_alias(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_03_non_strict_returns_zero_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "apple/vendor/bbcpu/VENDOR.txt").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)

    def test_04_strict_returns_one_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / "apple/vendor/bbcpu/VENDOR.txt").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 1)

    def test_05_missing_x86_sem_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "apple/vendor/bbcpu/src/cpu/x86_sem.h").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_06_missing_fnv1a64_helper_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_fnv1a64_byte(", "bb_x86_bad_fnv(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_07_missing_csv_substr_helper_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_csv_contains_substr(", "bb_x86_bad_csv(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_08_missing_pow2_table_bits_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_pow2_table_bits(", "bb_x86_bad_bits(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_09_missing_x87_arith_helper_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_x87_arith(", "bb_x86_bad_x87(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_10_missing_recomp_c_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "apple/vendor/bbcpu/src/cpu/recomp.c").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_11_recomp_c_missing_pow2_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/recomp.c", "bb_x86_pow2_table_bits(count, 10, 30)", "10")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_12_recomp_c_strtok_regression_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bbcpu/src/cpu/recomp.c",
            "return bb_x86_csv_contains_substr(list, name);",
            "strtok(NULL, \",\"); return 0;",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_13_recomp_c_missing_frame_overflow_guard_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bbcpu/src/cpu/recomp.c",
            "if (frame_capacity > UINT32_MAX / 2u) abort();",
            "",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_14_interp_x87_missing_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bbcpu/src/cpu/interp_x87.c",
            "return bb_x86_x87_arith(kind, a, b);",
            "return a + b;",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_15_bbcpu_vendor_missing_wave152_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/VENDOR.txt", "Wave 152 (#928)", "Wave 000")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_16_test_bbcpu_missing_wave152_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c", "test_wave17_bbcpu_wave152:", "old:")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_17_missing_elf64_header_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_18_elf64_missing_join_dir_file_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
            "bbrecomp_join_dir_file(",
            "bbrecomp_removed_join(",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_19_elf64_missing_parse_pointer_line_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
            "bbrecomp_parse_pointer_line(",
            "bbrecomp_removed_ptr(",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_20_missing_scan_c_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "apple/vendor/bloodborne-recomp/tools/recomp/scan.c").unlink()
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_21_scan_c_missing_single_segment_c_string_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
            "at(va, (uint64_t)n + 1)",
            "1",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_22_scan_c_missing_end_of_code_bounds_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
            "code_hi - pc >= 16 && pc - end < 0x10000",
            "pc < code_hi",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_23_scan_c_missing_join_dir_file_in_open_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
            "bbrecomp_join_dir_file(argv[2], name, path, sizeof(path))",
            "1",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_24_bbrecomp_vendor_missing_wave153_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/VENDOR.txt", "Wave 153 (#929)", "Wave 000")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_25_test_scan_missing_wave153_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c",
            "test_wave17_scan_wave153:",
            "old:",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])


if __name__ == "__main__":
    unittest.main()
