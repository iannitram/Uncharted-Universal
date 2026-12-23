# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24-test unittest suite verifying Waves 82-84 imported bbrecomp.c and bbcpu interp.c deduplication (#928, #929).
# How it fits: Exercises tools/check_wave82_84_imported_bbrecomp_bbcpu_dedup.py against both the live repo and synthetic fixtures.
# What to read next: tools/check_wave82_84_imported_bbrecomp_bbcpu_dedup.py and tools/check_apple_vendor_recomp.py.

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_apple_vendor_recomp as wave44_vendor  # noqa: E402
import check_wave82_84_imported_bbrecomp_bbcpu_dedup as auditor  # noqa: E402


def _write_clean_fixture(root: Path) -> None:
    files = {
        auditor.BBRECOMP_C: (
            "/* SPDX-License-Identifier: GPL-2.0-or-later */\n"
            '#include "cpu/trace.h"\n'
            "#include <Zydis/Zydis.h>\n"
            '#include "cpu/x86_sem.h"\n'
            '#include "../../include/bbrecomp_elf64.h"\n'
            "extern uint64_t bb_image_base;\n"
            "static int recomp_cond_slot(int m) { return bb_x86_cc_of(m); }\n"
            "static void map_image(const char *path, const Elf64_Ehdr *eh, size_t file_size, const Elf64_Phdr *ph) {\n"
            "    (void)path;\n"
            "    if (!bbrecomp_elf64_valid_phdrs(eh, file_size)) return;\n"
            "    if (ph->p_filesz > ph->p_memsz || ph->p_vaddr > UINT64_MAX - ph->p_memsz) return;\n"
            "}\n"
        ),
        auditor.BBRECOMP_ELF64_H: (
            "/* SPDX-License-Identifier: GPL-2.0-or-later */\n"
            "static inline int bbrecomp_elf64_valid_phdrs(const void *eh, size_t n) { return eh && n > 0; }\n"
        ),
        auditor.BBCPU_INTERP_C: (
            "/* SPDX-License-Identifier: GPL-2.0-or-later */\n"
            '#include "cpu_internal.h"\n'
            '#include "x86_sem.h"\n'
            "int eval_cc(int cc) { return bb_x86_cc_eval(cc, 0, 0, 0, 0, 0); }\n"
            "int lookup_cc(int m) { return bb_x86_cc_of(m); }\n"
            "int str_w(int m) { return bb_x86_string_width(m); }\n"
            "int str_m(int m) { return bb_x86_is_string_mnemonic(m, 0); }\n"
        ),
        auditor.BBCPU_CPU_C: (
            "/* SPDX-License-Identifier: GPL-2.0-or-later */\n"
            "__attribute__((weak)) uint64_t bb_image_base = 0;\n"
            "__attribute__((weak)) void *runtime_low_map(size_t s, int p) { (void)s; (void)p; return 0; }\n"
        ),
        auditor.BBCPU_X86_SEM_H: (
            "/* SPDX-License-Identifier: GPL-2.0-or-later */\n"
            "static inline int bb_x86_cc_eval(int cc, int cf, int zf, int sf, int of, int pf) { return cc + cf + zf + sf + of + pf; }\n"
        ),
        auditor.WAVE_DOC: "# Waves 82-86\nCovers #928 and #929.\n",
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave82To84ImportedDedupTests(unittest.TestCase):
    def test_01_live_repo_strict_audit_passes(self) -> None:
        report = auditor.audit_repo(REPO_ROOT)
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["finding_count"], 0, report)
        self.assertEqual(report["missing_files"], [])

    def test_02_live_repo_cli_strict_returns_zero(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            rc = auditor.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["waves"], [82, 83, 84])

    def test_03_live_repo_clears_wave44_duplicate_runtime_low_map(self) -> None:
        report = wave44_vendor.audit_repo(REPO_ROOT)
        rules = {f["rule"] for f in report["findings"]}
        self.assertNotIn("duplicate_runtime_low_map_stubs", rules)

    def test_04_live_repo_clears_wave44_duplicate_elf64_parsers(self) -> None:
        report = wave44_vendor.audit_repo(REPO_ROOT)
        rules = {f["rule"] for f in report["findings"]}
        self.assertNotIn("duplicate_elf64_parsers", rules)

    def test_05_live_repo_clears_wave44_duplicate_x86_cc_tables(self) -> None:
        report = wave44_vendor.audit_repo(REPO_ROOT)
        rules = {f["rule"] for f in report["findings"]}
        self.assertNotIn("duplicate_x86_cc_tables", rules)

    def test_06_live_bbrecomp_uses_recomp_cond_slot_and_bb_x86_cc_of(self) -> None:
        src = (REPO_ROOT / auditor.BBRECOMP_C).read_text(encoding="utf-8")
        self.assertIn("recomp_cond_slot(", src)
        self.assertIn("bb_x86_cc_of(", src)
        self.assertNotIn("static int cc_of(", src)

    def test_07_live_bbrecomp_uses_extern_bb_image_base(self) -> None:
        src = (REPO_ROOT / auditor.BBRECOMP_C).read_text(encoding="utf-8")
        self.assertIn("extern uint64_t bb_image_base;", src)

    def test_08_live_bbrecomp_validates_elf64_phdrs_and_pt_load_bounds(self) -> None:
        src = (REPO_ROOT / auditor.BBRECOMP_C).read_text(encoding="utf-8")
        self.assertIn("bbrecomp_elf64_valid_phdrs(eh, file_size)", src)
        self.assertIn("PT_LOAD", src)
        self.assertIn("PF_X", src)

    def test_09_live_interp_uses_all_four_x86_sem_helpers(self) -> None:
        src = (REPO_ROOT / auditor.BBCPU_INTERP_C).read_text(encoding="utf-8")
        for helper in (
            "bb_x86_cc_eval(",
            "bb_x86_cc_of(",
            "bb_x86_string_width(",
            "bb_x86_is_string_mnemonic(",
        ):
            self.assertIn(helper, src)

    def test_10_clean_synthetic_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            report = auditor.audit_repo(root)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["finding_count"], 0)

    def test_11_detects_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            (root / auditor.WAVE_DOC).unlink()
            report = auditor.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            self.assertIn(auditor.WAVE_DOC, report["missing_files"])

    def test_12_detects_bbrecomp_duplicate_runtime_low_map(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8") + "\nvoid *runtime_low_map(size_t s, int pr) { return 0; }\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_duplicate_runtime_low_map", rules)

    def test_13_detects_bbrecomp_non_extern_bb_image_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8").replace("extern uint64_t bb_image_base;", "uint64_t bb_image_base;"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_duplicate_bb_image_base", rules)

    def test_14_detects_bbrecomp_inline_elf64_typedef(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8") + "\ntypedef struct { uint16_t e_phnum; } Elf64_Ehdr;\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_inline_elf64_struct", rules)

    def test_15_detects_bbrecomp_missing_phdr_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8").replace("bbrecomp_elf64_valid_phdrs(eh, file_size)", "1"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_missing_phdr_validation", rules)

    def test_16_detects_bbrecomp_missing_segment_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8").replace("ph->p_filesz > ph->p_memsz", "0"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_missing_segment_bounds", rules)

    def test_17_detects_bbrecomp_duplicate_cc_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8") + "\nstatic const int jcc[16] = {0};\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_duplicate_cc_table", rules)

    def test_18_detects_bbrecomp_missing_x86_sem_include(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBRECOMP_C
            p.write_text(p.read_text(encoding="utf-8").replace('#include "cpu/x86_sem.h"\n', ""), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbrecomp_missing_x86_sem_include", rules)

    def test_19_detects_interp_missing_x86_sem_include(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBCPU_INTERP_C
            p.write_text(p.read_text(encoding="utf-8").replace('#include "x86_sem.h"\n', ""), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("interp_missing_x86_sem_include", rules)

    def test_20_detects_interp_missing_shared_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBCPU_INTERP_C
            p.write_text(p.read_text(encoding="utf-8").replace("bb_x86_string_width(m)", "8"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("interp_missing_shared_x86_helper", rules)

    def test_21_detects_interp_duplicate_cc_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBCPU_INTERP_C
            p.write_text(p.read_text(encoding="utf-8") + "\nstatic const int jcc[16] = {0};\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("interp_duplicate_cc_table", rules)

    def test_22_detects_cpu_missing_weak_runtime_low_map(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBCPU_CPU_C
            p.write_text("/* SPDX-License-Identifier: GPL-2.0-or-later */\nint x = 0;\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("cpu_missing_weak_runtime_low_map", rules)

    def test_23_detects_forbidden_license_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.WAVE_DOC
            p.write_text("Imported from Apache-2" + ".0 module.\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("forbidden_license_token", rules)

    def test_24_cli_strict_returns_nonzero_on_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            (root / auditor.WAVE_DOC).unlink()
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = auditor.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
