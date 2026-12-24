# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Runs 24 unit tests against check_wave112_113_imported_bbcpu_x87_and_bbrecomp_elf64.py.
# How it fits: Verifies live Train 58 repo state, synthetic negative mutations for every check, and CLI flags (--strict, --json).
# What to read next: tools/check_wave112_113_imported_bbcpu_x87_and_bbrecomp_elf64.py and docs/wave112-116-imported-bbcpu-x87-bbrecomp-elf64-and-shadps4-hardening.md.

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
SCRIPT = ROOT / "tools" / "check_wave112_113_imported_bbcpu_x87_and_bbrecomp_elf64.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave112_113", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

VALID_FILES = {
    "apple/vendor/bbcpu/src/cpu/x86_sem.h": (
        "BB_X86_FSW_C0 BB_X86_FSW_C2 BB_X86_FSW_C3 BB_X86_FSW_CC\n"
        "static inline uint16_t bb_x86_fsw_compare() {}\n"
        "static inline double bb_x86_round_fcw() {}\n"
        "static inline int64_t bb_x86_x87_to_int() {}\n"
        "static inline double bb_x86_f80_to_f64() {}\n"
        "static inline void bb_x86_f64_to_f80() { if (!mant_out || !se_out) return; }\n"
    ),
    "apple/vendor/bbcpu/src/cpu/interp_x87.c": (
        '#include "x86_sem.h"\n'
        "bb_x86_f80_to_f64(0, 0);\nbb_x86_f64_to_f80(0, 0, 0);\n"
        "bb_x86_comis_flags(0, 0, 0);\nbb_x86_fsw_compare(0, 0, 0);\n"
        "bb_x86_round_fcw(0, 0, 0);\nbb_x86_x87_to_int(0, 0, 0, 0);\n(uintptr_t)a;\n"
    ),
    "apple/vendor/bbcpu/src/cpu/cpu_internal.h": (
        "extern uint64_t bb_image_base __attribute__((weak));\n"
        "static inline uint64_t bbcpu_image_base(void) { return 0; }\n"
    ),
    "apple/vendor/bbcpu/src/cpu/jit_arm64.c": "return bbcpu_image_base();\n",
    "apple/vendor/bbcpu/src/cpu/record.c": "return bbcpu_image_base();\n",
    "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": (
        "static inline int bbrecomp_elf64_valid_load_segment() {}\n"
        "static inline int bbrecomp_elf64_vaddr_to_offset() {\n"
        "  if (!elf_bytes || !file_off_out || file_size < sizeof(Elf64_Ehdr)) return 0;\n"
        "  memcpy(&eh, bytes, sizeof(eh));\n"
        "  memcpy(&ph, bytes + eh.e_phoff + (uint64_t)i * (uint64_t)eh.e_phentsize, sizeof(ph));\n"
        "}\n"
        "static inline int bbrecomp_gpr64_index_range() {}\n"
    ),
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c": (
        "memcpy(&ph, data + eh->e_phoff + (uint64_t)i * (uint64_t)eh->e_phentsize, sizeof(ph));\n"
        "bbrecomp_elf64_valid_load_segment(&ph, file_size);\n"
        "memcpy(&ph, data + eh->e_phoff + (uint64_t)i * (uint64_t)eh->e_phentsize, sizeof(ph));\n"
    ),
    "apple/vendor/bloodborne-recomp/tools/recomp/scan.c": (
        "bbrecomp_elf64_valid_load_segment(&ph, (size_t)file_size);\n"
    ),
    "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c": (
        '#include "../include/bbrecomp_elf64.h"\nbbrecomp_gpr64_index_range(0, 0, 0);\n'
    ),
    "apple/vendor/bbcpu/VENDOR.txt": "Wave 112 bbcpu_image_base\n",
    "apple/vendor/bloodborne-recomp/VENDOR.txt": "Wave 113 bbrecomp_elf64_valid_load_segment\n",
    "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c": "test_x87_sem_and_image_base_parity(); bbcpu_image_base();\n",
    "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c": (
        "test_elf64_load_vaddr_and_gpr64_helpers(); eh.e_phoff = 65;\n"
    ),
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


class Wave112To113AuditorTests(unittest.TestCase):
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
            self.assertTrue(AUDITOR.run_audit(_make_repo(td))["clean"])

    def test_04_missing_fsw_constant_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("BB_X86_FSW_C3", "")})
            self.assertFalse(AUDITOR._check_x87_sem_helpers(root)[0])

    def test_05_missing_f80_to_f64_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("static inline double bb_x86_f80_to_f64(", "")})
            self.assertFalse(AUDITOR._check_x87_sem_helpers(root)[0])

    def test_06_missing_f64_to_f80_null_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": VALID_FILES["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("if (!mant_out || !se_out) return;", "")})
            self.assertFalse(AUDITOR._check_f64_to_f80_null_guard(root)[0])

    def test_07_interp_x87_missing_include_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp_x87.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp_x87.c"].replace('#include "x86_sem.h"', "")})
            self.assertFalse(AUDITOR._check_interp_x87_delegation(root)[0])

    def test_08_interp_x87_missing_uintptr_cast_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp_x87.c": VALID_FILES["apple/vendor/bbcpu/src/cpu/interp_x87.c"].replace("(uintptr_t)", "")})
            self.assertFalse(AUDITOR._check_interp_x87_delegation(root)[0])

    def test_09_cpu_internal_missing_weak_image_base_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/cpu_internal.h": "static inline uint64_t bbcpu_image_base(void) { return 0; }\n"})
            self.assertFalse(AUDITOR._check_bbcpu_image_base_sharing(root)[0])

    def test_10_jit_duplicate_weak_image_base_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/jit_arm64.c": "extern uint64_t bb_image_base __attribute__((weak));\nreturn bbcpu_image_base();\n"})
            self.assertFalse(AUDITOR._check_bbcpu_image_base_sharing(root)[0])

    def test_11_record_missing_bbcpu_image_base_call_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/record.c": "return 0;\n"})
            self.assertFalse(AUDITOR._check_bbcpu_image_base_sharing(root)[0])

    def test_12_bbrecomp_elf64_missing_null_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": VALID_FILES["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"].replace("if (!elf_bytes || !file_off_out || file_size < sizeof(Elf64_Ehdr)) return 0;", "")})
            self.assertFalse(AUDITOR._check_bbrecomp_elf64_helpers(root)[0])

    def test_13_bbrecomp_elf64_missing_ph_memcpy_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": VALID_FILES["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"].replace("memcpy(&ph, bytes + eh.e_phoff + (uint64_t)i * (uint64_t)eh.e_phentsize, sizeof(ph));", "")})
            self.assertFalse(AUDITOR._check_bbrecomp_elf64_helpers(root)[0])

    def test_14_bbrecomp_c_raw_phdr_cast_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c": VALID_FILES["apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"] + "const Elf64_Phdr *ph = (const Elf64_Phdr *)x;\n"})
            self.assertFalse(AUDITOR._check_bbrecomp_c_memcpy_and_reuse(root)[0])

    def test_15_bbrecomp_c_single_memcpy_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c": "memcpy(&ph, data + eh->e_phoff + (uint64_t)i * (uint64_t)eh->e_phentsize, sizeof(ph));\nbbrecomp_elf64_valid_load_segment(&ph, file_size);\n"})
            self.assertFalse(AUDITOR._check_bbrecomp_c_memcpy_and_reuse(root)[0])

    def test_16_bbrecomp_c_missing_helper_reuse_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c": VALID_FILES["apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"].replace("bbrecomp_elf64_valid_load_segment(&ph, file_size)", "")})
            self.assertFalse(AUDITOR._check_bbrecomp_c_memcpy_and_reuse(root)[0])

    def test_17_scan_c_missing_helper_reuse_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/scan.c": "void f(void) {}\n"})
            self.assertFalse(AUDITOR._check_scan_and_fuzz_reuse(root)[0])

    def test_18_fuzz_recomp_missing_gpr_helper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c": '#include "../include/bbrecomp_elf64.h"\n'})
            self.assertFalse(AUDITOR._check_scan_and_fuzz_reuse(root)[0])

    def test_19_bbcpu_vendor_missing_wave112_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/VENDOR.txt": "upstream only\n"})
            self.assertFalse(AUDITOR._check_vendor_manifests(root)[0])

    def test_20_bbrecomp_vendor_missing_wave113_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/VENDOR.txt": "upstream only\n"})
            self.assertFalse(AUDITOR._check_vendor_manifests(root)[0])

    def test_21_bbcpu_test_missing_x87_func_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/tests/test_wave17_bbcpu.c": "int main(void) { return 0; }\n"})
            self.assertFalse(AUDITOR._check_wave17_c_tests(root)[0])

    def test_22_bbrecomp_test_missing_unaligned_phoff_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c": "test_elf64_load_vaddr_and_gpr64_helpers();\n"})
            self.assertFalse(AUDITOR._check_wave17_c_tests(root)[0])

    def test_23_missing_file_strict_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"apple/vendor/bbcpu/src/cpu/x86_sem.h"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())

    def test_24_missing_file_json_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])


if __name__ == "__main__":
    unittest.main()
