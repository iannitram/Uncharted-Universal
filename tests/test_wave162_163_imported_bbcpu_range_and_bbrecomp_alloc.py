# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 162-163 bbcpu range/parse helpers and bloodborne-recomp alloc/line/path hardening.
# How it fits: 25 unittest checks covering --strict auditor pass, negative mutations, licence hygiene, and compiled C11 helper behavior.
# What to read next: tools/check_wave162_163_imported_bbcpu_range_and_bbrecomp_alloc.py.
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_wave162_163_imported_bbcpu_range_and_bbrecomp_alloc as auditor  # noqa: E402

OWNED_C_FILES = [
    "apple/vendor/bbcpu/src/cpu/x86_sem.h",
    "apple/vendor/bbcpu/src/cpu/recomp.c",
    "apple/vendor/bbcpu/src/cpu/record.c",
    "apple/vendor/bbcpu/src/cpu/cpu.c",
    "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
    "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
]


def _copy_stage(dst: Path) -> None:
    for rel in OWNED_C_FILES:
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / rel, out)


class TestWave162163Auditor(unittest.TestCase):
    def test_01_strict_repo_passes(self) -> None:
        result = auditor.audit(REPO_ROOT, strict=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["failed"], 0)

    def test_02_cli_strict_exit_zero(self) -> None:
        rc = auditor.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)

    def test_03_x86_sem_has_spdx(self) -> None:
        text = (REPO_ROOT / "apple/vendor/bbcpu/src/cpu/x86_sem.h").read_text(encoding="utf-8")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", text)

    def test_04_bbrecomp_elf64_has_spdx(self) -> None:
        text = (REPO_ROOT / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h").read_text(encoding="utf-8")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", text)

    def test_05_mutation_missing_range_valid_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
            p.write_text(p.read_text(encoding="utf-8").replace("size <= UINT64_MAX - start", "1"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_06_mutation_missing_overlap_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
            p.write_text(p.read_text(encoding="utf-8").replace("bb_x86_range_valid(a_start, a_size)", "1"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_07_mutation_missing_erange_check_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
            p.write_text(p.read_text(encoding="utf-8").replace("errno == ERANGE", "0"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_08_mutation_recomp_missing_load_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/recomp.c"
            p.write_text(p.read_text(encoding="utf-8").replace("!bb_x86_range_valid(image_base, functions[i].offset)", "0"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_09_mutation_recomp_missing_overlap_call_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/recomp.c"
            p.write_text(p.read_text(encoding="utf-8").replace("bb_x86_ranges_overlap(", "old_overlap("), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_10_mutation_record_log_wrap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/record.c"
            p.write_text(p.read_text(encoding="utf-8").replace("size > LOG_LIMIT || r->log_size > LOG_LIMIT - size", "r->log_size + size > LOG_LIMIT"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_11_mutation_record_path_truncation_unchecked_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/record.c"
            p.write_text(p.read_text(encoding="utf-8").replace("(size_t)path_len >= sizeof(path)", "0"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_12_mutation_cpu_watch_init_unvalidated_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/cpu.c"
            p.write_text(p.read_text(encoding="utf-8").replace("bb_x86_parse_u64_token(env, &end, &target)", "0"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_13_mutation_elf64_missing_xrealloc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
            p.write_text(p.read_text(encoding="utf-8").replace("count > SIZE_MAX / elem_size", "0"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_14_mutation_elf64_missing_flush_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
            p.write_text(p.read_text(encoding="utf-8").replace("bbrecomp_flush_line_tail(", "removed_flush("), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_15_mutation_scan_raw_realloc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/tools/recomp/scan.c"
            p.write_text(p.read_text(encoding="utf-8") + "\n/* raw realloc(p, 1); */\n", encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_16_mutation_scan_missing_flush_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/tools/recomp/scan.c"
            p.write_text(p.read_text(encoding="utf-8").replace("bbrecomp_flush_line_tail(line, f);", ""), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_17_mutation_bbrecomp_unshared_xrealloc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"
            p.write_text(
                p.read_text(encoding="utf-8").replace(
                    "bbrecomp_realloc_checked(ptr, count, elem_size)", "ptr"
                ),
                encoding="utf-8",
            )
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_18_mutation_bbrecomp_raw_realloc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"
            p.write_text(p.read_text(encoding="utf-8") + "\n/* realloc(x, 8); */\n", encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_19_mutation_bbrecomp_small_line_buf_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"
            p.write_text(p.read_text(encoding="utf-8").replace("char line[256];", "char line[64];"), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_20_mutation_bbrecomp_missing_join_dir_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"
            p.write_text(p.read_text(encoding="utf-8").replace('"imports.tsv"', '"other.tsv"'), encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_21_mutation_forbidden_licence_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_stage(root)
            p = root / "apple/vendor/bbcpu/src/cpu/cpu.c"
            bad = "GPL" + "-3"
            p.write_text(p.read_text(encoding="utf-8") + f"\n/* {bad} */\n", encoding="utf-8")
            self.assertFalse(auditor.audit(root, strict=True)["ok"])

    def test_22_scan_and_bbrecomp_zero_raw_realloc(self) -> None:
        scan = (REPO_ROOT / "apple/vendor/bloodborne-recomp/tools/recomp/scan.c").read_text(encoding="utf-8")
        bb = (REPO_ROOT / "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c").read_text(encoding="utf-8")
        self.assertEqual(auditor._raw_realloc_count(scan), 0)
        self.assertEqual(auditor._raw_realloc_count(bb), 0)

    def test_23_python_files_have_gpl2_only(self) -> None:
        aud = (REPO_ROOT / "tools/check_wave162_163_imported_bbcpu_range_and_bbrecomp_alloc.py").read_text(encoding="utf-8")
        tst = Path(__file__).read_text(encoding="utf-8")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-only", aud)
        self.assertIn("SPDX-License-Identifier: GPL-2.0-only", tst)

    def test_24_non_strict_missing_root_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rc = auditor.main(["--repo-root", td])
            self.assertEqual(rc, 0)

    def test_25_c11_behavioral_harness_passes(self) -> None:
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("gcc not available")
        x86_hdr = REPO_ROOT / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
        elf_hdr = REPO_ROOT / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
        code = f"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "{x86_hdr}"
#include "{elf_hdr}"

int main(void) {{
    assert(bb_x86_range_valid(UINT64_MAX - 1, 1) == 1);
    assert(bb_x86_range_valid(UINT64_MAX - 1, 2) == 0);
    assert(bb_x86_ranges_overlap(0x100, 0x10, 0x10f, 0x10) == 1);
    assert(bb_x86_ranges_overlap(0x100, 0x10, 0x110, 0x10) == 0);
    assert(bb_x86_ranges_overlap(UINT64_MAX - 4, 5, UINT64_MAX - 2, 2) == 0);
    uint64_t v = 0, off = 0, sz = 0;
    const char *end = NULL;
    assert(bb_x86_parse_u64_token(" , 0x20,0x30", &end, &v) == 1 && v == 0x20 && *end == ',');
    assert(bb_x86_parse_u64_token("-1", &end, &v) == 0);
    assert(bb_x86_parse_u64_token("foo123", &end, &v) == 0);
    assert(bb_x86_parse_u64_token("0xffffffffffffffff0", &end, &v) == 0);
    assert(bb_x86_parse_offset_size_pair("0x100:0x40", &end, &off, &sz, 1) == 1 && off == 0x100 && sz == 0x40);
    assert(bb_x86_parse_offset_size_pair("0x100 0x40", &end, &off, &sz, 1) == 0);
    assert(bb_x86_parse_offset_size_pair("0x100 0x40 # c", &end, &off, &sz, 0) == 1 && off == 0x100 && sz == 0x40);
    assert(bb_x86_parse_offset_size_pair("0xffffffffffffffff:1", &end, &off, &sz, 0) == 0);
    assert(bb_x86_parse_offset_size_pair("0x1000: ,0x20", &end, &off, &sz, 1) == 0);
    uint64_t *p = bbrecomp_xrealloc_array(NULL, 4, sizeof(*p));
    p[0] = 7;
    p = bbrecomp_xrealloc_array(p, 8, sizeof(*p));
    assert(p[0] == 7);
    free(p);
    FILE *f = tmpfile();
    assert(f != NULL);
    fputs("123456789\\nok\\n", f);
    rewind(f);
    char b[4];
    assert(fgets(b, sizeof(b), f) != NULL);
    bbrecomp_flush_line_tail(b, f);
    char n[8];
    assert(fgets(n, sizeof(n), f) != NULL && strcmp(n, "ok\\n") == 0);
    fclose(f);
    return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "harness.c"
            exe = Path(td) / "harness"
            src.write_text(code, encoding="utf-8")
            subprocess.run([gcc, "-std=c11", "-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
