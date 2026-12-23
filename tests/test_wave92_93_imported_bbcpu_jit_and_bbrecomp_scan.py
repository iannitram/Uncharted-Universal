# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 92-93 imported bbcpu jit_arm64.c x86_sem/BB_NO_JIT gating (#928) and bloodborne-recomp scan.c ELF64 bounds/leak hardening (#929).
# How it fits: Pure Python 3 stdlib unittest suite exercising tools/check_wave92_93_imported_bbcpu_jit_and_bbrecomp_scan.py on the live tree and synthetic fixtures.
# What to read next: tools/check_wave92_93_imported_bbcpu_jit_and_bbrecomp_scan.py and docs/wave92-96-imported-bbcpu-bbrecomp-and-shadps4-dedup.md.
"""24 unit tests for Waves 92-93 imported bbcpu and bloodborne-recomp implementation (#928, #929)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave92_93_imported_bbcpu_jit_and_bbrecomp_scan.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave92_93", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_fixture(root: Path) -> None:
    _write(
        root,
        CHECKER.SEM_REL,
        "/* Included by interp.c, jit_arm64.c, record.c */\nstatic inline int bb_x86_cc_of(int m) { return m; }\n",
    )
    _write(
        root,
        CHECKER.JIT_REL,
        "#ifndef BB_NO_JIT\n#if TARGET_OS_IPHONE\n#define BB_NO_JIT 1\n#else\n#define BB_NO_JIT 0\n#endif\n#endif\n"
        '#if !BB_NO_JIT\n#include "x86_sem.h"\nstatic void init_cc(void) { (void)bb_x86_cc_of(0); }\n'
        "#else\n#ifdef BB_HAVE_BBCPU\nint bbcpu_fault_guest_regs(void *c, void *r) { return 0; }\n#endif\n#endif\n",
    )
    _write(
        root,
        CHECKER.ELF_REL,
        "enum { PT_LOAD = 1, PT_GNU_EH_FRAME = 0x6474e550 };\n"
        "static inline int bbrecomp_elf64_valid_phdrs(const void *eh, size_t n) { return 1; }\n",
    )
    _write(
        root,
        CHECKER.SCAN_REL,
        '#include "../../include/bbrecomp_elf64.h"\n'
        "static void free_scan_data(void) { free(data); data = NULL; data_size = 0; }\n"
        "int main(void) {\n"
        "  if (!bbrecomp_elf64_valid_phdrs(&eh, (size_t)file_size)) { free_scan_data(); return 1; }\n"
        "  if (ph.p_type == PT_GNU_EH_FRAME &&\n      ph.p_offset <= file_size && ph.p_filesz <= file_size - ph.p_offset) {}\n"
        "  const uint64_t eh_avail = eh_frame.p_filesz;\n"
        "  free_scan_data(); free_scan_data(); free_scan_data(); free_scan_data(); free_scan_data(); free_scan_data();\n"
        "  return 0;\n}\n",
    )
    _write(
        root,
        CHECKER.SCAN_TEST_REL,
        "void t(void) { ph_eh.p_filesz = 4096; CHECK(data == NULL); }\n",
    )


class TestWave92And93ImportedBbcpuAndBbrecomp(unittest.TestCase):
    def test_01_live_repo_passes_strict_audit(self) -> None:
        report = CHECKER.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], msg=json.dumps(report["failures"], indent=2))
        self.assertEqual(report["failure_count"], 0)

    def test_02_live_cli_strict_json_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["waves"], [92, 93])

    def test_03_live_cli_human_summary_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("[wave92-93] PASS", buf.getvalue())

    def test_04_live_jit_arm64_uses_x86_sem_without_dup_arrays(self) -> None:
        jit = (REPO_ROOT / CHECKER.JIT_REL).read_text(encoding="utf-8")
        self.assertIn('#include "x86_sem.h"', jit)
        self.assertIn("bb_x86_cc_of(", jit)
        self.assertNotIn("static const int jcc[16]", jit)
        self.assertNotIn("static const int setcc[16]", jit)
        self.assertNotIn("static const int cmovcc[16]", jit)

    def test_05_live_jit_arm64_ios_gate_and_bbcpu_stub_guard(self) -> None:
        jit = (REPO_ROOT / CHECKER.JIT_REL).read_text(encoding="utf-8")
        self.assertIn("#ifndef BB_NO_JIT", jit)
        self.assertIn("#if !BB_NO_JIT", jit)
        self.assertIn("TARGET_OS_IPHONE", jit)
        self.assertIn("#ifdef BB_HAVE_BBCPU", jit)

    def test_06_live_scan_c_uses_bbrecomp_elf64_valid_phdrs(self) -> None:
        scan = (REPO_ROOT / CHECKER.SCAN_REL).read_text(encoding="utf-8")
        self.assertIn("bbrecomp_elf64_valid_phdrs(&eh, (size_t)file_size)", scan)
        self.assertNotIn("eh.e_phentsize < sizeof(Elf64_Phdr)", scan)

    def test_07_live_scan_c_checks_eh_frame_filesz_and_frees_data(self) -> None:
        scan = (REPO_ROOT / CHECKER.SCAN_REL).read_text(encoding="utf-8")
        self.assertIn("ph.p_filesz <= file_size - ph.p_offset", scan)
        self.assertIn("static void free_scan_data(void)", scan)
        self.assertGreaterEqual(scan.count("free_scan_data();"), 7)

    def test_08_live_test_wave17_scan_covers_bad_magic_and_eh_bounds(self) -> None:
        t17 = (REPO_ROOT / CHECKER.SCAN_TEST_REL).read_text(encoding="utf-8")
        self.assertIn("CHECK(data == NULL);", t17)
        self.assertIn("ph_eh.p_filesz = 4096;", t17)

    def test_09_synthetic_valid_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            self.assertTrue(CHECKER.audit_repo(root)["ok"])

    def test_10_missing_x86_sem_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            (root / CHECKER.SEM_REL).unlink()
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])

    def test_11_x86_sem_missing_jit_doc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.SEM_REL, "static inline int bb_x86_cc_of(int m) { return m; }\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("x86_sem_exports_cc_of", [f["check"] for f in res["failures"]])

    def test_12_jit_missing_x86_sem_include_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.JIT_REL, "#ifndef BB_NO_JIT\n#endif\n#if !BB_NO_JIT\n#endif\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("jit_includes_x86_sem", [f["check"] for f in res["failures"]])

    def test_13_jit_duplicate_jcc_table_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            jit = (root / CHECKER.JIT_REL).read_text(encoding="utf-8")
            _write(root, CHECKER.JIT_REL, jit + "\nstatic const int jcc[16] = {0};\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("jit_no_duplicate_cc_tables", [f["check"] for f in res["failures"]])

    def test_14_jit_duplicate_cmovcc_table_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            jit = (root / CHECKER.JIT_REL).read_text(encoding="utf-8")
            _write(root, CHECKER.JIT_REL, jit + "\nstatic const int cmovcc[16] = {0};\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("jit_no_duplicate_cc_tables", [f["check"] for f in res["failures"]])

    def test_15_jit_missing_bb_no_jit_gate_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.JIT_REL, '#include "x86_sem.h"\nvoid f(void) { (void)bb_x86_cc_of(0); }\n')
            res = CHECKER.audit_repo(root)
            self.assertIn("jit_ios_bb_no_jit_gate", [f["check"] for f in res["failures"]])

    def test_16_jit_missing_bb_have_bbcpu_stub_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            jit = (root / CHECKER.JIT_REL).read_text(encoding="utf-8").replace("#ifdef BB_HAVE_BBCPU", "")
            _write(root, CHECKER.JIT_REL, jit)
            res = CHECKER.audit_repo(root)
            self.assertIn("jit_ios_bb_no_jit_gate", [f["check"] for f in res["failures"]])

    def test_17_elf64_header_missing_validator_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.ELF_REL, "enum { PT_LOAD = 1 };\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("elf64_header_validator", [f["check"] for f in res["failures"]])

    def test_18_scan_inline_e_phentsize_regression_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            scan = (root / CHECKER.SCAN_REL).read_text(encoding="utf-8")
            _write(root, CHECKER.SCAN_REL, scan + "\nif (eh.e_phentsize < sizeof(Elf64_Phdr)) return 1;\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("scan_uses_shared_elf64_validator", [f["check"] for f in res["failures"]])

    def test_19_scan_missing_eh_frame_filesz_bounds_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            scan = (root / CHECKER.SCAN_REL).read_text(encoding="utf-8").replace("eh_avail", "rem")
            _write(root, CHECKER.SCAN_REL, scan)
            res = CHECKER.audit_repo(root)
            self.assertIn("scan_eh_frame_filesz_bounds", [f["check"] for f in res["failures"]])

    def test_20_scan_insufficient_free_scan_data_calls_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            scan = (root / CHECKER.SCAN_REL).read_text(encoding="utf-8").replace("free_scan_data();", "", 4)
            _write(root, CHECKER.SCAN_REL, scan)
            res = CHECKER.audit_repo(root)
            self.assertIn("scan_free_scan_data_cleanup", [f["check"] for f in res["failures"]])

    def test_21_scan_test_missing_null_data_assertion_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.SCAN_TEST_REL, "int main(void) { return 0; }\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("scan_wave17_tests_cover_magic_and_eh_bounds", [f["check"] for f in res["failures"]])

    def test_22_invalid_utf8_rejected_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            (root / CHECKER.SCAN_REL).write_bytes(b"\xff\xfe\x00")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("valid_utf8", [f["check"] for f in res["failures"]])

    def test_23_non_strict_cli_returns_zero_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp])
            self.assertEqual(rc, 0)
            self.assertIn("[wave92-93] FAIL", buf.getvalue())

    def test_24_strict_cli_returns_one_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp, "--strict"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
