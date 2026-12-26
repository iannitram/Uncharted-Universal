# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for tools/check_wave132_133_imported_bbcpu_f16c_and_bbrecomp_rip.py.
# How it fits: Verifies real-repo pass, --strict/--json CLI output, and synthetic mutation failures.
# What to read next: tools/check_wave132_133_imported_bbcpu_f16c_and_bbrecomp_rip.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools/check_wave132_133_imported_bbcpu_f16c_and_bbrecomp_rip.py"

SPEC = importlib.util.spec_from_file_location("check_wave132_133", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

FILES = [
    "apple/vendor/bbcpu/src/cpu/x86_sem.h",
    "apple/vendor/bbcpu/src/cpu/interp_vec.c",
    "apple/vendor/bbcpu/src/recomp/rc.h",
    "apple/vendor/bbcpu/VENDOR.txt",
    "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c",
    "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
    "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
    "apple/vendor/bloodborne-recomp/VENDOR.txt",
    "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c",
]


def _clone_subset(dst: Path) -> None:
    for rel in FILES:
        src = REPO_ROOT / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def _check_map(res: dict) -> dict[str, bool]:
    return {c["id"]: c["ok"] for c in res["checks"]}


class Wave132133AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _clone_subset(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mutate(self, rel: str, old: str, new: str) -> None:
        p = self.root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new), encoding="utf-8")

    def test_01_real_repo_passes(self) -> None:
        res = MOD.audit(REPO_ROOT)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["failed"], 0)

    def test_02_strict_cli_passes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Summary:", buf.getvalue())

    def test_03_json_cli_with_repo_root_alias(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertTrue(data["strict"])

    def test_04_missing_x86_sem_fails_strict(self) -> None:
        (self.root / FILES[0]).unlink()
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_exists"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(MOD.main(["--root", str(self.root), "--strict"]), 1)

    def test_05_missing_string_h_fails(self) -> None:
        self._mutate(FILES[0], "#include <string.h>", "")
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_string_h"])

    def test_06_missing_bb_x86_fminf_fails(self) -> None:
        self._mutate(FILES[0], "bb_x86_fminf(", "removed_fminf(")
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_bb_x86_fminf"])

    def test_07_missing_bb_x86_fmaxf_fails(self) -> None:
        self._mutate(FILES[0], "bb_x86_fmaxf(", "removed_fmaxf(")
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_bb_x86_fmaxf"])

    def test_08_missing_bb_x86_fmind_fails(self) -> None:
        self._mutate(FILES[0], "bb_x86_fmind(", "removed_fmind(")
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_bb_x86_fmind"])

    def test_09_missing_bb_x86_fmaxd_fails(self) -> None:
        self._mutate(FILES[0], "bb_x86_fmaxd(", "removed_fmaxd(")
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_bb_x86_fmaxd"])

    def test_10_missing_qnan_payload_fails(self) -> None:
        self._mutate(FILES[0], "0x0200u | (mant >> 13)", "0x0200u")
        self.assertFalse(_check_map(MOD.audit(self.root))["x86_sem_qnan_payload"])

    def test_11_interp_vec_undelegated_f32_to_f16_fails(self) -> None:
        self._mutate(FILES[1], "return bb_x86_f32_to_f16(value);", "return 0;")
        self.assertFalse(_check_map(MOD.audit(self.root))["interp_vec_delegates_bb_x86_f32_to_f16"])

    def test_12_interp_vec_undelegated_f16_to_f32_fails(self) -> None:
        self._mutate(FILES[1], "return bb_x86_f16_to_f32(h);", "return 0.0f;")
        self.assertFalse(_check_map(MOD.audit(self.root))["interp_vec_delegates_bb_x86_f16_to_f32"])

    def test_13_interp_vec_legacy_wave102_removed_fails(self) -> None:
        self._mutate(FILES[1], "bb_x86_comis_flags(", "removed_comis(")
        self.assertFalse(_check_map(MOD.audit(self.root))["interp_vec_legacy_wave102"])

    def test_14_rc_h_missing_uintptr_vld_fails(self) -> None:
        self._mutate(FILES[2], "(const void *)(uintptr_t)address", "(const void *)address")
        self.assertFalse(_check_map(MOD.audit(self.root))["rc_h_uintptr_vld"])

    def test_15_rc_h_missing_uintptr_vst_fails(self) -> None:
        self._mutate(FILES[2], "(void *)(uintptr_t)address", "(void *)address")
        self.assertFalse(_check_map(MOD.audit(self.root))["rc_h_uintptr_vst"])

    def test_16_rc_h_missing_size_clamp_fails(self) -> None:
        self._mutate(FILES[2], "if (size <= 0) return", "if (0) return")
        self.assertFalse(_check_map(MOD.audit(self.root))["rc_h_clamp_size"])

    def test_17_rc_h_missing_vset_clamp_fails(self) -> None:
        self._mutate(FILES[2], "if (!d) return;", "")
        self.assertFalse(_check_map(MOD.audit(self.root))["rc_h_clamp_vset"])

    def test_18_rc_h_missing_f16c_helper_fails(self) -> None:
        self._mutate(FILES[2], "rc_f32_to_f16(", "removed_rc_f16(")
        self.assertFalse(_check_map(MOD.audit(self.root))["rc_h_rc_f32_to_f16"])

    def test_19_bbcpu_vendor_missing_wave132_fails(self) -> None:
        self._mutate(FILES[3], "Wave 132 (#928)", "Wave 100")
        self.assertFalse(_check_map(MOD.audit(self.root))["bbcpu_vendor_wave132"])

    def test_20_test_bbcpu_missing_wave132_test_fails(self) -> None:
        self._mutate(FILES[4], "test_f16c_and_minmax_sem_parity", "removed_test")
        self.assertFalse(_check_map(MOD.audit(self.root))["test_bbcpu_wave132"])

    def test_21_elf64_missing_null_guard_fails(self) -> None:
        self._mutate(FILES[5], "if (page == 0) return 0;", "")
        self.assertFalse(_check_map(MOD.audit(self.root))["elf64_rip_null_guard"])

    def test_22_fuzz_missing_rip_helper_fails(self) -> None:
        self._mutate(FILES[6], "bbrecomp_valid_rip_window(", "manual_check(")
        self.assertFalse(_check_map(MOD.audit(self.root))["fuzz_uses_rip_helper"])

    def test_23_bbrecomp_vendor_missing_wave133_fails(self) -> None:
        self._mutate(FILES[7], "Wave 133 (#929)", "Wave 100")
        self.assertFalse(_check_map(MOD.audit(self.root))["bbrecomp_vendor_wave133"])

    def test_24_test_bbrecomp_missing_wave133_test_fails(self) -> None:
        self._mutate(FILES[8], "test_rip_window_helpers", "removed_test")
        self.assertFalse(_check_map(MOD.audit(self.root))["test_bbrecomp_wave133"])


if __name__ == "__main__":
    unittest.main()
