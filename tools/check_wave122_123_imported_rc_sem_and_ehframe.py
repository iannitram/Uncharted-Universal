# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 122-123 imported bbcpu rc/TSC semantics and bbrecomp .eh_frame_hdr helpers.
# How it fits: Verifies C11 atomic TSC init, negative timespec guards, .eh_frame_hdr bounds, and OOM realloc guards without external tools.
# What to read next: tests/test_wave122_123_imported_rc_sem_and_ehframe.py and docs/wave122-126-imported-rc-sem-ehframe-buffercache-and-movie-parse.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_bbcpu_hooked_max_and_recomp(root: Path) -> tuple[bool, str]:
    cfg = _read(root, "apple/vendor/bbcpu/src/cpu/bbcpu_config.h")
    rec = _read(root, "apple/vendor/bbcpu/src/cpu/recomp.c")
    if "#define BBCPU_HOOKED_MAX 64" not in cfg:
        return False, "bbcpu_config.h missing default BBCPU_HOOKED_MAX 64"
    if "#if BBCPU_HOOKED_MAX > 0" not in rec or "_Static_assert(BBCPU_HOOKED_MAX == 64" not in rec:
        return False, "recomp.c missing BBCPU_HOOKED_MAX guard or _Static_assert"
    return True, "bbcpu_config.h and recomp.c gate and assert BBCPU_HOOKED_MAX == 64"


def _check_x86_sem_tsc_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    needed = (
        "static inline void bb_x86_tsc_scale_factors(",
        "if (!num_out || !den_out) return;",
        "if (tsc_hz == 0)",
        "UINT64_C(24000000)",
        "static inline uint64_t bb_x86_tsc_from_timespec(",
        "UINT64_C(1600000000)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"x86_sem.h missing TSC helpers or guards: {missing}"
    return True, "x86_sem.h defines overflow-safe bb_x86_tsc_scale_factors and bb_x86_tsc_from_timespec"


def _check_rc_h_delegation_and_atomics(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/recomp/rc.h")
    needed = (
        "bb_x86_mask(size)",
        "bb_x86_szp_flags(",
        "bb_x86_cc_eval(",
        "bb_x86_atomic_cas(",
        "bb_x86_carry_flags(",
        "bb_x86_shift_flags(",
        "bb_x86_comis_flags(",
        "bb_x86_tsc_scale_factors(BBCPU_TSC_HZ, hz, &n, &d);",
        "__atomic_store_n(&num, n, __ATOMIC_RELAXED);",
        "__atomic_store_n(&den, d, __ATOMIC_RELEASE);",
        "__atomic_load_n(&num, __ATOMIC_RELAXED)",
        "t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0",
        "t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"rc.h missing x86_sem delegation, atomic fix, or timespec guard: {missing}"
    return True, "rc.h delegates rc_* helpers to x86_sem.h with race-free atomic rc_tsc()"


def _check_interp_c_tsc_delegation_and_atomics(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/interp.c")
    needed = (
        "bb_x86_tsc_scale_factors(BBCPU_TSC_HZ, hz, &n, &d);",
        "__atomic_store_n(&tsc_num, n, __ATOMIC_RELAXED);",
        "__atomic_store_n(&tsc_den, d, __ATOMIC_RELEASE);",
        "__atomic_load_n(&tsc_num, __ATOMIC_RELAXED)",
        "t.tv_sec > 0 ? (uint64_t)t.tv_sec : 0",
        "t.tv_nsec > 0 ? (uint64_t)t.tv_nsec : 0",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"interp.c missing TSC delegation, atomic fix, or timespec guard: {missing}"
    return True, "interp.c delegates TSC scaling/conversion to x86_sem.h with race-free atomics"


def _check_eh_frame_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    needed = (
        "static inline int bbrecomp_elf64_valid_eh_frame_segment(",
        "static inline int bbrecomp_elf64_parse_eh_frame_hdr(",
        "static inline int bbrecomp_elf64_eh_frame_entry(",
        "eh_ph->p_offset > file_size || eh_ph->p_filesz > file_size - eh_ph->p_offset",
        "if (bad_enc_out)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbrecomp_elf64.h missing .eh_frame_hdr helpers or bounds guards: {missing}"
    return True, "bbrecomp_elf64.h defines bounds-checked .eh_frame_hdr helpers"


def _check_scan_c_routing_and_oom(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bloodborne-recomp/tools/recomp/scan.c")
    needed = (
        "bbrecomp_elf64_valid_eh_frame_segment(",
        "bbrecomp_elf64_parse_eh_frame_hdr(",
        "bbrecomp_elf64_eh_frame_entry(",
        "SIZE_MAX / 2",
        "SIZE_MAX / sizeof(*l->v)",
        "SIZE_MAX / sizeof(Function)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"scan.c missing .eh_frame_hdr routing or OOM realloc guards: {missing}"
    return True, "scan.c routes .eh_frame_hdr through helpers with overflow-safe realloc checks"


def _check_bbcpu_wave122_tests(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c")
    needed = ("test_tsc_scaling_and_hooked_max", "rc_cas(", "BBCPU_HOOKED_MAX == 64", "8 passed")
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"test_wave17_bbcpu.c missing Wave 122 TSC/CAS coverage: {missing}"
    return True, "test_wave17_bbcpu.c covers Wave 122 TSC scaling, rc_cas, and BBCPU_HOOKED_MAX"


def _check_scan_wave123_tests(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c")
    needed = (
        "test_eh_frame_helpers",
        "bbrecomp_elf64_valid_eh_frame_segment(",
        "bbrecomp_elf64_parse_eh_frame_hdr(",
        "bbrecomp_elf64_eh_frame_entry(",
        "4 passed",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"test_wave17_scan.c missing Wave 123 .eh_frame_hdr coverage: {missing}"
    return True, "test_wave17_scan.c covers Wave 123 .eh_frame_hdr helpers"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("bbcpu_hooked_max_and_recomp", _check_bbcpu_hooked_max_and_recomp),
    ("x86_sem_tsc_helpers", _check_x86_sem_tsc_helpers),
    ("rc_h_delegation_and_atomics", _check_rc_h_delegation_and_atomics),
    ("interp_c_tsc_delegation_and_atomics", _check_interp_c_tsc_delegation_and_atomics),
    ("eh_frame_helpers", _check_eh_frame_helpers),
    ("scan_c_routing_and_oom", _check_scan_c_routing_and_oom),
    ("bbcpu_wave122_tests", _check_bbcpu_wave122_tests),
    ("scan_wave123_tests", _check_scan_wave123_tests),
)


def run_audit(root: Path) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except (OSError, UnicodeDecodeError) as exc:
            ok, detail = False, f"read error: {exc}"
        results.append({"name": name, "ok": ok, "detail": detail})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 122-123 imported rc/TSC and .eh_frame_hdr helpers.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any check fails.")
    args = parser.parse_args(argv)

    results = run_audit(args.root)
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    if args.json:
        print(json.dumps({"wave": "122-123", "passed": passed, "total": total, "checks": results}, indent=2))
    else:
        status = "PASS" if passed == total else "FAIL"
        print(f"[wave122-123] {status} ({passed}/{total} checks)")
        for r in results:
            if not r["ok"]:
                print(f"  FAIL {r['name']}: {r['detail']}")
    return 1 if (args.strict and passed != total) else 0


if __name__ == "__main__":
    sys.exit(main())
