# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave122_123_imported_rc_sem_and_ehframe.py (24 tests, 0 skips).
# How it fits: Verifies Wave 122-123 auditor behavior on the live repo, synthetic clean repos, negative mutations, and non-UTF-8 files.
# What to read next: tools/check_wave122_123_imported_rc_sem_and_ehframe.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave122_123_imported_rc_sem_and_ehframe.py"

spec = importlib.util.spec_from_file_location("check_wave122_123", TOOL_PATH)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def _clean_files() -> dict[str, str]:
    return {
        "apple/vendor/bbcpu/src/cpu/bbcpu_config.h": "#ifndef BBCPU_HOOKED_MAX\n#define BBCPU_HOOKED_MAX 64\n#endif\n",
        "apple/vendor/bbcpu/src/cpu/recomp.c": (
            "#if BBCPU_HOOKED_MAX > 0\n"
            '_Static_assert(BBCPU_HOOKED_MAX == 64, "ok");\n'
            "#endif\n"
        ),
        "apple/vendor/bbcpu/src/cpu/x86_sem.h": (
            "static inline void bb_x86_tsc_scale_factors(uint64_t t, uint64_t c, uint64_t *num_out, uint64_t *den_out) {\n"
            "  if (!num_out || !den_out) return;\n"
            "  if (tsc_hz == 0) { *num_out = 0; *den_out = 1; return; }\n"
            "  const uint64_t e = c ? c : UINT64_C(24000000);\n"
            "}\n"
            "static inline uint64_t bb_x86_tsc_from_timespec(uint64_t s, uint64_t ns) {\n"
            "  return s * UINT64_C(1600000000) + ns;\n"
            "}\n"
        ),
        "apple/vendor/bbcpu/src/recomp/rc.h": (
            "bb_x86_mask(size); bb_x86_szp_flags(f, r, s); bb_x86_cc_eval(cc, 0,0,0,0,0);\n"
            "bb_x86_atomic_cas(a, s, e, d, p); bb_x86_carry_flags(f,0,a,b,0,r,s);\n"
            "bb_x86_shift_flags(f,0,a,c,r,s); bb_x86_comis_flags(f,a,b);\n"
            "bb_x86_tsc_scale_factors(BBCPU_TSC_HZ, hz, &n, &d);\n"
            "__atomic_store_n(&num, n, __ATOMIC_RELAXED);\n"
            "__atomic_store_n(&den, d, __ATOMIC_RELEASE);\n"
            "return counter * __atomic_load_n(&num, __ATOMIC_RELAXED) / d;\n"
            "t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0,\n"
            "t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0\n"
        ),
        "apple/vendor/bbcpu/src/cpu/interp.c": (
            "bb_x86_tsc_scale_factors(BBCPU_TSC_HZ, hz, &n, &d);\n"
            "__atomic_store_n(&tsc_num, n, __ATOMIC_RELAXED);\n"
            "__atomic_store_n(&tsc_den, d, __ATOMIC_RELEASE);\n"
            "*num = __atomic_load_n(&tsc_num, __ATOMIC_RELAXED);\n"
            "t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0,\n"
            "t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0\n"
        ),
        "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": (
            "static inline int bbrecomp_elf64_valid_eh_frame_segment(const Elf64_Phdr *ph, size_t fs) { return 1; }\n"
            "static inline int bbrecomp_elf64_parse_eh_frame_hdr(const void *b, size_t file_size, const Elf64_Phdr *eh_ph, uint32_t *c, unsigned char bad_enc_out[3]) {\n"
            "  if (eh_ph->p_offset > file_size || eh_ph->p_filesz > file_size - eh_ph->p_offset) return -1;\n"
            "  if (bad_enc_out) { bad_enc_out[0] = 0; }\n"
            "  return 0;\n"
            "}\n"
            "static inline int bbrecomp_elf64_eh_frame_entry(const void *b, size_t file_size, const Elf64_Phdr *eh_ph, uint32_t i, uint64_t *l, uint64_t *f) {\n"
            "  if (eh_ph->p_offset > file_size || eh_ph->p_filesz > file_size - eh_ph->p_offset) return 0;\n"
            "  return 1;\n"
            "}\n"
        ),
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c": (
            "bbrecomp_elf64_valid_eh_frame_segment(&ph, n);\n"
            "bbrecomp_elf64_parse_eh_frame_hdr(d, n, &eh, &c, bad);\n"
            "bbrecomp_elf64_eh_frame_entry(d, n, &eh, i, &loc, &fde);\n"
            "if (l->cap > SIZE_MAX / 2) exit(1);\n"
            "if (new_cap > SIZE_MAX / sizeof(*l->v)) exit(1);\n"
            "if (n > SIZE_MAX / sizeof(Function)) exit(1);\n"
        ),
        "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c": (
            "static void test_tsc_scaling_and_hooked_max(void) { rc_cas(0,1,0,0,0); CHECK(BBCPU_HOOKED_MAX == 64); }\n"
            'printf("test_wave17_bbcpu: %d/8 passed\\n", tests_passed);\n'
        ),
        "apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c": (
            "static void test_eh_frame_helpers(void) {\n"
            "  bbrecomp_elf64_valid_eh_frame_segment(0, 0);\n"
            "  bbrecomp_elf64_parse_eh_frame_hdr(0, 0, 0, 0, 0);\n"
            "  bbrecomp_elf64_eh_frame_entry(0, 0, 0, 0, 0, 0);\n"
            "}\n"
            'printf("test_wave17_scan: %d/4 passed\\n", tests_passed);\n'
        ),
    }


def _make_repo(td: str, overrides: dict[str, str | bytes]) -> Path:
    root = Path(td)
    files = _clean_files()
    files.update({k: v for k, v in overrides.items() if isinstance(v, str)})
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    for rel, content in overrides.items():
        if isinstance(content, bytes):
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
    return root


class TestWave122123Auditor(unittest.TestCase):
    def _run_one(self, root: Path, name: str) -> dict[str, object]:
        return next(r for r in mod.run_audit(root) if r["name"] == name)

    def test_01_live_repo_strict_passes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("PASS (8/8 checks)", buf.getvalue())

    def test_02_synthetic_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = mod.run_audit(_make_repo(td, {}))
            self.assertEqual(len(res), 8)
            self.assertTrue(all(r["ok"] for r in res), res)

    def test_03_missing_hooked_max_default_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/bbcpu_config.h": ""})
            self.assertFalse(self._run_one(root, "bbcpu_hooked_max_and_recomp")["ok"])

    def test_04_missing_recomp_static_assert_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/recomp.c": "#if BBCPU_HOOKED_MAX > 0\n#endif\n"})
            self.assertFalse(self._run_one(root, "bbcpu_hooked_max_and_recomp")["ok"])

    def test_05_missing_tsc_scale_factors_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": "static inline uint64_t bb_x86_tsc_from_timespec(void) { return 0; }\n"})
            self.assertFalse(self._run_one(root, "x86_sem_tsc_helpers")["ok"])

    def test_06_missing_tsc_null_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("if (!num_out || !den_out) return;", "")
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": txt})
            self.assertFalse(self._run_one(root, "x86_sem_tsc_helpers")["ok"])

    def test_07_missing_tsc_zero_hz_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("if (tsc_hz == 0)", "if (0)")
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": txt})
            self.assertFalse(self._run_one(root, "x86_sem_tsc_helpers")["ok"])

    def test_08_missing_tsc_from_timespec_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/cpu/x86_sem.h"].replace("bb_x86_tsc_from_timespec(", "old_tsc(")
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/x86_sem.h": txt})
            self.assertFalse(self._run_one(root, "x86_sem_tsc_helpers")["ok"])

    def test_09_rc_h_non_atomic_num_store_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/recomp/rc.h"].replace(
                "__atomic_store_n(&num, n, __ATOMIC_RELAXED);", "num = n;"
            )
            root = _make_repo(td, {"apple/vendor/bbcpu/src/recomp/rc.h": txt})
            self.assertFalse(self._run_one(root, "rc_h_delegation_and_atomics")["ok"])

    def test_10_rc_h_non_atomic_num_load_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/recomp/rc.h"].replace(
                "__atomic_load_n(&num, __ATOMIC_RELAXED)", "num"
            )
            root = _make_repo(td, {"apple/vendor/bbcpu/src/recomp/rc.h": txt})
            self.assertFalse(self._run_one(root, "rc_h_delegation_and_atomics")["ok"])

    def test_11_rc_h_missing_negative_timespec_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/recomp/rc.h"].replace(
                "t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0", "(uint64_t)t.tv_sec"
            )
            root = _make_repo(td, {"apple/vendor/bbcpu/src/recomp/rc.h": txt})
            self.assertFalse(self._run_one(root, "rc_h_delegation_and_atomics")["ok"])

    def test_12_rc_h_missing_atomic_cas_delegation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/recomp/rc.h"].replace("bb_x86_atomic_cas(", "inline_cas(")
            root = _make_repo(td, {"apple/vendor/bbcpu/src/recomp/rc.h": txt})
            self.assertFalse(self._run_one(root, "rc_h_delegation_and_atomics")["ok"])

    def test_13_interp_c_non_atomic_tsc_num_store_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/cpu/interp.c"].replace(
                "__atomic_store_n(&tsc_num, n, __ATOMIC_RELAXED);", "tsc_num = n;"
            )
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp.c": txt})
            self.assertFalse(self._run_one(root, "interp_c_tsc_delegation_and_atomics")["ok"])

    def test_14_interp_c_non_atomic_tsc_num_load_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/cpu/interp.c"].replace(
                "__atomic_load_n(&tsc_num, __ATOMIC_RELAXED)", "tsc_num"
            )
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp.c": txt})
            self.assertFalse(self._run_one(root, "interp_c_tsc_delegation_and_atomics")["ok"])

    def test_15_interp_c_missing_negative_tv_nsec_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bbcpu/src/cpu/interp.c"].replace(
                "t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0", "(uint64_t)t.tv_nsec"
            )
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/interp.c": txt})
            self.assertFalse(self._run_one(root, "interp_c_tsc_delegation_and_atomics")["ok"])

    def test_16_eh_frame_missing_helper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"].replace(
                "bbrecomp_elf64_valid_eh_frame_segment", "old_seg"
            )
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": txt})
            self.assertFalse(self._run_one(root, "eh_frame_helpers")["ok"])

    def test_17_eh_frame_missing_bounds_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"].replace(
                "eh_ph->p_offset > file_size || eh_ph->p_filesz > file_size - eh_ph->p_offset", "0"
            )
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": txt})
            self.assertFalse(self._run_one(root, "eh_frame_helpers")["ok"])

    def test_18_eh_frame_missing_bad_enc_null_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"].replace("if (bad_enc_out)", "")
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h": txt})
            self.assertFalse(self._run_one(root, "eh_frame_helpers")["ok"])

    def test_19_scan_c_missing_helper_routing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bloodborne-recomp/tools/recomp/scan.c"].replace(
                "bbrecomp_elf64_eh_frame_entry(", "raw_read("
            )
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/scan.c": txt})
            self.assertFalse(self._run_one(root, "scan_c_routing_and_oom")["ok"])

    def test_20_scan_c_missing_oom_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["apple/vendor/bloodborne-recomp/tools/recomp/scan.c"].replace(
                "SIZE_MAX / sizeof(Function)", "999999"
            )
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tools/recomp/scan.c": txt})
            self.assertFalse(self._run_one(root, "scan_c_routing_and_oom")["ok"])

    def test_21_test_wave17_bbcpu_missing_coverage_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/tests/test_wave17_bbcpu.c": "int main(void) { return 0; }\n"})
            self.assertFalse(self._run_one(root, "bbcpu_wave122_tests")["ok"])

    def test_22_test_wave17_scan_missing_coverage_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c": "int main(void) { return 0; }\n"})
            self.assertFalse(self._run_one(root, "scan_wave123_tests")["ok"])

    def test_23_non_utf8_file_handled_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/recomp/rc.h": b"\xff\xfe\x00\x01"})
            r = self._run_one(root, "rc_h_delegation_and_atomics")
            self.assertFalse(r["ok"])
            self.assertIn("read error", str(r["detail"]))

    def test_24_cli_json_and_strict_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"apple/vendor/bbcpu/src/cpu/bbcpu_config.h": ""})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], "122-123")
            self.assertEqual(payload["passed"], 7)
            self.assertEqual(payload["total"], 8)


if __name__ == "__main__":
    unittest.main()
