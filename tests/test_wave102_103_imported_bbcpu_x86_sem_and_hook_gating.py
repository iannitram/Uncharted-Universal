# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Runs 24 unit tests against check_wave102_103_imported_bbcpu_x86_sem_and_hook_gating.py.
# How it fits: Verifies live Train 56 repo state, synthetic negative mutations for every check, and CLI flags (--strict, --json).
# What to read next: tools/check_wave102_103_imported_bbcpu_x86_sem_and_hook_gating.py and docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_wave102_103_imported_bbcpu_x86_sem_and_hook_gating.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave102_103", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

VALID_FILES = {
    "apple/vendor/bbcpu/src/cpu/x86_sem.h": (
        "BB_X86_F_ARITH\n"
        "static inline uint64_t bb_x86_mask(int size) { if (size <= 0) return 0; return size >= 8 ? ~UINT64_C(0) : 1; }\n"
        "static inline uint64_t bb_x86_sign(int size) {}\n"
        "static inline uint64_t bb_x86_szp_flags() {}\n"
        "static inline uint64_t bb_x86_carry_flags() {}\n"
        "static inline uint64_t bb_x86_shift_flags() { if (count == 0 || size <= 0) return f; am = a & m; (count - 1u) < 63u ? (count - 1u) : 63u; }\n"
        "static inline uint64_t bb_x86_comis_flags() {}\n"
        "static inline int bb_x86_atomic_cas() { (uintptr_t)address; }\n"
        "static inline int32_t bb_x86_f2i32() {}\n"
        "static inline int64_t bb_x86_f2i64() {}\n"
        "static inline double bb_x86_round_mode() {}\n"
        "static inline int bb_x86_fcompare() {}\n"
        "static inline int16_t bb_x86_sat16() {}\n"
        "static inline uint16_t bb_x86_usat16() {}\n"
        "static inline int8_t bb_x86_sat8() {}\n"
        "static inline uint8_t bb_x86_usat8() {}\n"
    ),
    "apple/vendor/bbcpu/src/cpu/interp.c": (
        "bb_x86_szp_flags()\nbb_x86_carry_flags()\nbb_x86_shift_flags()\nbb_x86_atomic_cas()\n(unsigned)(bits - 1)\n"
    ),
    "apple/vendor/bbcpu/src/cpu/interp_vec.c": (
        "bb_x86_comis_flags()\nbb_x86_f2i32()\nbb_x86_f2i64()\nbb_x86_round_mode()\n"
        "bb_x86_fcompare()\nbb_x86_sat16()\nbb_x86_usat16()\nbb_x86_sat8()\nbb_x86_usat8()\n"
    ),
    "apple/vendor/bbcpu/src/recomp/rc.h": (
        '#include "../cpu/x86_sem.h"\nbb_x86_mask(\nbb_x86_sign(\nbb_x86_szp_flags(\nbb_x86_carry_flags(\n'
        "bb_x86_shift_flags(\nbb_x86_comis_flags(\nbb_x86_atomic_cas(\nbb_x86_f2i32(\nbb_x86_f2i64(\n"
        "bb_x86_round_mode(\nbb_x86_fcompare(\nbb_x86_sat16(\n"
    ),
    "apple/vendor/bbcpu/src/cpu/bbcpu_config.h": (
        "#ifndef BBCPU_HOOKED_MAX\n#define BBCPU_HOOKED_MAX 64\n"
        "#ifndef BB_ENABLE_RECOMP_ANNOTATIONS\n#define BB_ENABLE_RECOMP_ANNOTATIONS 0\n"
    ),
    "apple/vendor/bbcpu/src/cpu/recomp.c": "#if BBCPU_HOOKED_MAX > 0\n#endif\n",
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c": (
        "#if defined(BB_ENABLE_RECOMP_ANNOTATIONS) && BB_ENABLE_RECOMP_ANNOTATIONS\n#endif\n"
    ),
    "apple/vendor/bbcpu/VENDOR.txt": "x86_sem.h and BBCPU_HOOKED_MAX\n",
    "apple/vendor/bloodborne-recomp/VENDOR.txt": "BB_ENABLE_RECOMP_ANNOTATIONS\n",
    "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c": "test_x86_sem_parity(); 0xff80u;\n",
}


def _make_repo(tmpdir: str, overrides: dict[str, str] | None = None, drop: set[str] | None = None) -> Path:
    root = Path(tmpdir)
    data = dict(VALID_FILES)
    if overrides:
        data.update(overrides)
    for rel, content in data.items():
        if drop and rel in drop:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


class Wave102To103AuditorTests(unittest.TestCase):
    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS (9/9 checks)", buf.getvalue())

    def test_02_live_repo_json_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["passed"], 9)
        self.assertEqual(payload["total"], 9)

    def test_03_synthetic_valid_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = AUDITOR.run_audit(_make_repo(td))
            self.assertTrue(report["clean"])

    def test_04_x86_sem_missing_f2i32_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("static inline int32_t bb_x86_f2i32()", "")})
            self.assertFalse(AUDITOR._check_x86_sem_helpers(root)[0])

    def test_05_x86_sem_missing_fcompare_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("static inline int bb_x86_fcompare()", "")})
            self.assertFalse(AUDITOR._check_x86_sem_helpers(root)[0])

    def test_06_x86_sem_missing_size_zero_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("if (size <= 0) return 0;", "")})
            self.assertFalse(AUDITOR._check_x86_sem_carbon_ub_guards(root)[0])

    def test_07_x86_sem_missing_am_mask_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("am = a & m", "")})
            self.assertFalse(AUDITOR._check_x86_sem_carbon_ub_guards(root)[0])

    def test_08_x86_sem_missing_uintptr_cast_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("(uintptr_t)address", "")})
            self.assertFalse(AUDITOR._check_x86_sem_carbon_ub_guards(root)[0])

    def test_09_interp_missing_carry_flags_delegation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp.c"].replace("bb_x86_carry_flags()", "")})
            self.assertFalse(AUDITOR._check_interp_delegation(root)[0])

    def test_10_interp_duplicate_local_shift_flags_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp.c"] + "static uint64_t shift_flags(void) { return 0; }\n"})
            self.assertFalse(AUDITOR._check_interp_delegation(root)[0])

    def test_11_interp_missing_unsigned_bits_cast_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp.c"].replace("(unsigned)(bits - 1)", "")})
            self.assertFalse(AUDITOR._check_interp_delegation(root)[0])

    def test_12_interp_vec_missing_comis_delegation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp_vec.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp_vec.c"].replace("bb_x86_comis_flags()", "")})
            self.assertFalse(AUDITOR._check_interp_vec_delegation(root)[0])

    def test_13_interp_vec_duplicate_local_fcompare_body_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp_vec.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp_vec.c"] + "switch (predicate & 7) {}\n"})
            self.assertFalse(AUDITOR._check_interp_vec_delegation(root)[0])

    def test_14_rc_header_missing_x86_sem_include_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/recomp/rc.h": VALID_FILES["apple/vendor/bbcpu/src/recomp/rc.h"].replace('#include "../cpu/x86_sem.h"', "")})
            self.assertFalse(AUDITOR._check_rc_header_delegation(root)[0])

    def test_15_bbcpu_config_missing_hooked_max_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/bbcpu_config.h": "#ifndef BB_ENABLE_RECOMP_ANNOTATIONS\n#define BB_ENABLE_RECOMP_ANNOTATIONS 0\n"})
            self.assertFalse(AUDITOR._check_bbcpu_config_gates(root)[0])

    def test_16_bbcpu_config_missing_annotations_macro_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/bbcpu_config.h": "#ifndef BBCPU_HOOKED_MAX\n#define BBCPU_HOOKED_MAX 64\n"})
            self.assertFalse(AUDITOR._check_bbcpu_config_gates(root)[0])

    def test_17_recomp_missing_hooked_max_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/recomp.c": "void dummy(void) {}\n"})
            self.assertFalse(AUDITOR._check_recomp_hook_gating(root)[0])

    def test_18_recomp_sickroom_lamp_comment_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/recomp.c": "#if BBCPU_HOOKED_MAX > 0\n/* Sickroom lamp */\n#endif\n"})
            self.assertFalse(AUDITOR._check_recomp_hook_gating(root)[0])

    def test_19_bbrecomp_missing_annotations_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c": "int main(void) { return 0; }\n"})
            self.assertFalse(AUDITOR._check_bbrecomp_annotations_gating(root)[0])

    def test_20_bbcpu_vendor_manifest_missing_entry_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/VENDOR.txt": "upstream only\n"})
            self.assertFalse(AUDITOR._check_vendor_manifests_and_tests(root)[0])

    def test_21_bbrecomp_vendor_manifest_missing_entry_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/VENDOR.txt": "upstream only\n"})
            self.assertFalse(AUDITOR._check_vendor_manifests_and_tests(root)[0])

    def test_22_c_test_missing_edge_assertion_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/tests/test_wave17_bbcpu.c": "test_x86_sem_parity();\n"})
            self.assertFalse(AUDITOR._check_vendor_manifests_and_tests(root)[0])

    def test_23_missing_file_reports_clean_false_in_strict_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"apple/vendor/bbcpu/src/cpu/x86_sem.h"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())

    def test_24_missing_file_json_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"apple/vendor/bbcpu/src/recomp/rc.h"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])


if __name__ == "__main__":
    unittest.main()
