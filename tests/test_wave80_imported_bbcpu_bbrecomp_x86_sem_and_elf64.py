# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 80 audit tool with 24 focused stdlib unit tests.
# How it fits: Discovered by unittest and executed against synthetic fixture repositories.
# What to read next: tools/check_wave80_imported_bbcpu_bbrecomp_x86_sem_and_elf64.py.
"""Unit tests for Wave 80 bbcpu x86 semantics and ELF64 audit."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_wave80_imported_bbcpu_bbrecomp_x86_sem_and_elf64.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave80_mod", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {MODULE_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _make_valid_repo(root: Path) -> None:
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/x86_sem.h",
        "static inline int bb_x86_cc_eval(int cc, int cf, int zf, int sf, int of, int pf) { return 0; }\n"
        "#ifdef ZYDIS_H\n"
        "static inline int bb_x86_cc_of(int m) { return -1; }\n"
        "static inline int bb_x86_is_string_mnemonic(int m, int v) { return 0; }\n"
        "static inline int bb_x86_string_width(int m) { return 0; }\n"
        "#endif\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/recomp/rc.h",
        '#include "../cpu/x86_sem.h"\n'
        "static inline int rc_cond(int cc) { return bb_x86_cc_eval(cc, 0, 0, 0, 0, 0); }\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/cpu.c",
        "__attribute__((weak)) uint64_t bb_image_base = 0;\n"
        "__attribute__((weak)) void *runtime_low_map(size_t s, int p) { return 0; }\n",
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
        "enum { PT_LOAD = 1, PT_GNU_EH_FRAME = 0x6474e550, PF_X = 1 };\n"
        "static inline int bbrecomp_elf64_valid_phdrs(const void *eh, size_t n) { return 1; }\n",
    )
    _write(
        root,
        "tests/recomp/host.c",
        '#include "../../apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"\n'
        "extern uint64_t bb_image_base;\n"
        "int ok(void) { return bbrecomp_elf64_valid_phdrs(0, 0); }\n",
    )
    _write(
        root,
        "tests/apple_nojit/backend_bbcpu.c",
        "extern uint64_t bb_image_base;\n"
        "void *runtime_low_map(size_t s, int p);\n",
    )
    _write(root, "crates/runtime/src/memory/apple.rs", "pub fn ok() {}\n")
    _write(root, "apple/vendor/bbcpu/src/cpu/bbcpu.h", "uint64_t bbcpu_call(void);\n")
    _write(root, "crates/recomp/src/pipeline.rs", "pub fn run() {}\n")
    _write(root, "crates/core/src/prepare.rs", "pub fn prepare() {}\n")
    _write(root, "tests/apple_nojit/run.sh", "echo bbcpu\n")


class Wave80AuditTests(unittest.TestCase):
    def test_wave_constant_is_80(self):
        self.assertEqual(CHECKER.WAVE, 80)

    def test_issues_tuple_matches_contract(self):
        self.assertEqual(CHECKER.ISSUES, (928, 929, 878, 880, 874, 873, 860))

    def test_run_audit_alias_matches_audit_repo(self):
        self.assertIs(CHECKER.run_audit, CHECKER.audit_repo)

    def test_valid_repo_passes_all_checks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            res = CHECKER.audit_repo(root)
            self.assertTrue(res["ok"])
            self.assertEqual(res["failures"], [])
            self.assertEqual(len(res["checks"]), 11)

    def test_missing_x86_sem_fails_928(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            (root / "apple/vendor/bbcpu/src/cpu/x86_sem.h").unlink()
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("x86_sem_cc_eval", [f["name"] for f in res["failures"]])

    def test_x86_sem_missing_string_width_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h", "int bb_x86_cc_eval(void);\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("x86_sem_cc_eval", [f["name"] for f in res["failures"]])

    def test_rc_h_missing_include_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bbcpu/src/recomp/rc.h", "int rc_cond(void) { return 0; }\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("rc_h_uses_x86_sem", [f["name"] for f in res["failures"]])

    def test_rc_h_missing_cc_eval_call_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bbcpu/src/recomp/rc.h", '#include "../cpu/x86_sem.h"\n')
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("rc_h_uses_x86_sem", [f["name"] for f in res["failures"]])

    def test_cpu_c_missing_weak_attr_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/cpu.c", "void *runtime_low_map(size_t s, int p);\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("cpu_c_weak_defaults", [f["name"] for f in res["failures"]])

    def test_cpu_c_missing_bb_image_base_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/cpu.c", "__attribute__((weak)) void *runtime_low_map(size_t s, int p);\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("cpu_c_weak_defaults", [f["name"] for f in res["failures"]])

    def test_elf64_header_missing_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            (root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h").unlink()
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("bbrecomp_elf64_header", [f["name"] for f in res["failures"]])

    def test_elf64_header_missing_validator_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h", "enum { PT_LOAD = 1 };\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("bbrecomp_elf64_header", [f["name"] for f in res["failures"]])

    def test_host_c_missing_elf64_include_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "tests/recomp/host.c", "extern uint64_t bb_image_base;\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("recomp_host_uses_elf64_header", [f["name"] for f in res["failures"]])

    def test_host_c_missing_extern_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(
                root,
                "tests/recomp/host.c",
                '#include "bbrecomp_elf64.h"\nint ok(void) { return bbrecomp_elf64_valid_phdrs(0, 0); }\n',
            )
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("recomp_host_uses_elf64_header", [f["name"] for f in res["failures"]])

    def test_backend_bbcpu_with_map_failed_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(
                root,
                "tests/apple_nojit/backend_bbcpu.c",
                "extern uint64_t bb_image_base;\nint bad(void *p) { return p == MAP_FAILED; }\n",
            )
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("backend_bbcpu_uses_weak_defaults", [f["name"] for f in res["failures"]])

    def test_backend_bbcpu_missing_extern_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "tests/apple_nojit/backend_bbcpu.c", "uint64_t bb_image_base = 0;\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("backend_bbcpu_uses_weak_defaults", [f["name"] for f in res["failures"]])

    def test_apple_memory_empty_fails_878(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "crates/runtime/src/memory/apple.rs", "   \n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("runtime_memory_apple_nonempty", [f["name"] for f in res["failures"]])

    def test_bbcpu_h_missing_call_fails_880(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/bbcpu.h", "void noop(void);\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("bbcpu_h_declares_call", [f["name"] for f in res["failures"]])

    def test_pipeline_empty_fails_874(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "crates/recomp/src/pipeline.rs", "")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("recomp_pipeline_nonempty", [f["name"] for f in res["failures"]])

    def test_prepare_empty_fails_873(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "crates/core/src/prepare.rs", "")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("core_prepare_nonempty", [f["name"] for f in res["failures"]])

    def test_run_sh_missing_bbcpu_fails_860(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            _write(root, "tests/apple_nojit/run.sh", "echo other\n")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("apple_nojit_run_sh_bbcpu", [f["name"] for f in res["failures"]])

    def test_cli_json_and_root_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["wave"], 80)

    def test_cli_repo_root_alias_and_strict_fail(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())

    def test_invalid_utf8_file_handled_gracefully(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_valid_repo(root)
            (root / "apple/vendor/bbcpu/src/cpu/x86_sem.h").write_bytes(b"\xff\xfe\x00")
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])
            self.assertIn("x86_sem_cc_eval", [f["name"] for f in res["failures"]])


if __name__ == "__main__":
    unittest.main()
