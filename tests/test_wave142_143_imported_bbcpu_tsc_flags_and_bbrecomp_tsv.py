# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (25 cases) for tools/check_wave142_143_imported_bbcpu_tsc_flags_and_bbrecomp_tsv.py.
# How it fits: Verifies live repository pass plus 24 synthetic negative/edge-case mutations with zero external subprocesses.
# What to read next: tools/check_wave142_143_imported_bbcpu_tsc_flags_and_bbrecomp_tsv.py.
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
TOOL_PATH = REPO_ROOT / "tools/check_wave142_143_imported_bbcpu_tsc_flags_and_bbrecomp_tsv.py"

SPEC = importlib.util.spec_from_file_location("check_wave142_143", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

FIXTURE_FILES = (
    "apple/vendor/bbcpu/src/cpu/x86_sem.h",
    "apple/vendor/bbcpu/src/recomp/rc.h",
    "apple/vendor/bbcpu/src/cpu/interp.c",
    "apple/vendor/bbcpu/src/cpu/interp_vec.c",
    "apple/vendor/bbcpu/VENDOR.txt",
    "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c",
    "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    "apple/vendor/bloodborne-recomp/VENDOR.txt",
    "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c",
)


class Wave142To143AuditorTests(unittest.TestCase):
    def _make_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="uu_w142_143_"))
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

    def test_06_missing_tsc_scale_counter_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_tsc_scale_counter(", "bb_x86_removed(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_07_missing_tsc_zero_divisor_guard_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "if (den == 0 || num == 0) return 0;", "")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_08_missing_lazy_flags_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_lazy_flags(", "bb_x86_old_flags(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_09_missing_vec_clamp_helper_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "bb_x86_vec_clamp_bytes(", "bb_x86_no_clamp(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_10_rc_h_missing_lazy_flags_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/recomp/rc.h", "bb_x86_lazy_flags(", "other_flags(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_11_rc_h_missing_tsc_counter_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/recomp/rc.h", "bb_x86_tsc_scale_counter(", "raw_mul(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_12_rc_h_missing_vec_clamp_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/recomp/rc.h", "bb_x86_vec_clamp_bytes(", "raw_cap(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_13_interp_c_missing_tsc_counter_delegation_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/interp.c", "return bb_x86_tsc_scale_counter(counter, num, den);", "return counter;")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_14_interp_c_missing_inc_lazy_flags_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/interp.c", "BB_X86_FK_INC", "0")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_15_interp_vec_missing_uintptr_cast_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/src/cpu/interp_vec.c", "(const void *)(uintptr_t)bbcpu_addr(", "(const void *)bbcpu_addr(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_16_bbcpu_vendor_missing_wave142_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/VENDOR.txt", "Wave 142 (#928)", "Wave XXX")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_17_test_bbcpu_missing_wave142_marker_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c", "test_wave17_bbcpu_wave142:", "removed:")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_18_elf64_missing_setjmp_classifier_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h", "bbrecomp_is_setjmp_symbol(", "removed_setjmp(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_19_elf64_missing_parent_dir_truncation_guard_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h", "if (prefix_len >= out_cap)", "if (0)")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_20_elf64_missing_tsv_overflow_guard_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h", "(UINT64_MAX - (uint64_t)d) / (uint64_t)base", "UINT64_MAX")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_21_bbrecomp_missing_xrealloc_overflow_check_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c", "SIZE_MAX / elem_size", "SIZE_MAX")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_22_bbrecomp_missing_parent_dir_call_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c", "bbrecomp_parent_dir_prefix(argv[2], dir, sizeof(dir))", "1")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_23_bbrecomp_vendor_missing_wave143_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/VENDOR.txt", "Wave 143 (#929)", "Wave YYY")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_24_test_bbrecomp_missing_tsv_coverage_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c", "bbrecomp_parent_dir_prefix(", "noop_dir(")
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])

    def test_25_bbrecomp_missing_shard_path_truncation_guard_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
            "if (shard_len < 0 || (size_t)shard_len >= sizeof(path))",
            "if (0)",
        )
        self.assertFalse(MOD.audit(tmp, strict=True)["ok"])


if __name__ == "__main__":
    unittest.main()
