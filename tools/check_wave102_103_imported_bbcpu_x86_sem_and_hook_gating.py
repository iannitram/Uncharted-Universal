# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 102-103 imported bbcpu x86_sem.h helpers and hook/annotation compile-out gates.
# How it fits: Verifies vendor C deduplication, UB guards, and VENDOR.txt provenance in Train 56 without spawning external tools.
# What to read next: tests/test_wave102_103_imported_bbcpu_x86_sem_and_hook_gating.py and docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_x86_sem_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    needed = (
        "BB_X86_F_ARITH",
        "static inline uint64_t bb_x86_mask(int size)",
        "static inline uint64_t bb_x86_sign(int size)",
        "static inline uint64_t bb_x86_szp_flags(",
        "static inline uint64_t bb_x86_carry_flags(",
        "static inline uint64_t bb_x86_shift_flags(",
        "static inline uint64_t bb_x86_comis_flags(",
        "static inline int bb_x86_atomic_cas(",
        "static inline int32_t bb_x86_f2i32(",
        "static inline int64_t bb_x86_f2i64(",
        "static inline double bb_x86_round_mode(",
        "static inline int bb_x86_fcompare(",
        "static inline int16_t bb_x86_sat16(",
        "static inline uint16_t bb_x86_usat16(",
        "static inline int8_t bb_x86_sat8(",
        "static inline uint8_t bb_x86_usat8(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"x86_sem.h missing shared helpers: {missing}"
    return True, "x86_sem.h defines all shared RFLAGS, scalar, atomic, FP, and SIMD helpers"


def _check_x86_sem_carbon_ub_guards(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    needed = (
        "if (size <= 0) return 0;",
        "size >= 8 ? ~UINT64_C(0)",
        "if (count == 0 || size <= 0) return f;",
        "am = a & m",
        "(count - 1u) < 63u ? (count - 1u) : 63u",
        "(uintptr_t)address",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"x86_sem.h missing Carbon UB/cast guards: {missing}"
    return True, "x86_sem.h enforces shift/mask UB guards and uintptr_t pointer casts"


def _check_interp_delegation(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/interp.c")
    needed = (
        "bb_x86_szp_flags(",
        "bb_x86_carry_flags(",
        "bb_x86_shift_flags(",
        "bb_x86_atomic_cas(",
        "(unsigned)(bits - 1)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"interp.c missing bb_x86_* delegation or sign-compare fix: {missing}"
    if "static uint64_t carry_flags(" in text or "static uint64_t shift_flags(" in text:
        return False, "interp.c still defines duplicate local carry_flags or shift_flags"
    return True, "interp.c delegates flag/atomic semantics to x86_sem.h cleanly"


def _check_interp_vec_delegation(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/interp_vec.c")
    needed = (
        "bb_x86_comis_flags(",
        "bb_x86_f2i32(",
        "bb_x86_f2i64(",
        "bb_x86_round_mode(",
        "bb_x86_fcompare(",
        "bb_x86_sat16(",
        "bb_x86_usat16(",
        "bb_x86_sat8(",
        "bb_x86_usat8(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"interp_vec.c missing bb_x86_* delegation: {missing}"
    if "switch (predicate & 7)" in text or "2147483648.0" in text:
        return False, "interp_vec.c still embeds duplicate fcompare predicate table or f2i32 bounds"
    return True, "interp_vec.c delegates FP/SIMD conversion, compare, and saturation helpers to x86_sem.h"


def _check_rc_header_delegation(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/recomp/rc.h")
    needed = (
        '#include "../cpu/x86_sem.h"',
        "bb_x86_mask(",
        "bb_x86_sign(",
        "bb_x86_szp_flags(",
        "bb_x86_carry_flags(",
        "bb_x86_shift_flags(",
        "bb_x86_comis_flags(",
        "bb_x86_atomic_cas(",
        "bb_x86_f2i32(",
        "bb_x86_f2i64(",
        "bb_x86_round_mode(",
        "bb_x86_fcompare(",
        "bb_x86_sat16(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"rc.h missing x86_sem.h wrapper delegation: {missing}"
    return True, "rc.h routes rc_* helpers directly through x86_sem.h"


def _check_bbcpu_config_gates(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/bbcpu_config.h")
    needed = (
        "#ifndef BBCPU_HOOKED_MAX",
        "#define BBCPU_HOOKED_MAX 64",
        "#ifndef BB_ENABLE_RECOMP_ANNOTATIONS",
        "#define BB_ENABLE_RECOMP_ANNOTATIONS 0",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbcpu_config.h missing hook/annotation macros: {missing}"
    return True, "bbcpu_config.h defines BBCPU_HOOKED_MAX and BB_ENABLE_RECOMP_ANNOTATIONS defaults"


def _check_recomp_hook_gating(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/recomp.c")
    if "#if BBCPU_HOOKED_MAX > 0" not in text:
        return False, "recomp.c missing #if BBCPU_HOOKED_MAX > 0 compile-out guard"
    if "Sickroom lamp" in text:
        return False, "recomp.c still contains Bloodborne-specific 'Sickroom lamp' comment"
    return True, "recomp.c gates static hooked trampolines on BBCPU_HOOKED_MAX > 0"


def _check_bbrecomp_annotations_gating(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c")
    if "#if defined(BB_ENABLE_RECOMP_ANNOTATIONS) && BB_ENABLE_RECOMP_ANNOTATIONS" not in text:
        return False, "bbrecomp.c missing BB_ENABLE_RECOMP_ANNOTATIONS compile-out guard"
    return True, "bbrecomp.c gates annotations/functions.tsv loader on BB_ENABLE_RECOMP_ANNOTATIONS"


def _check_vendor_manifests_and_tests(root: Path) -> tuple[bool, str]:
    bbcpu_vendor = _read(root, "apple/vendor/bbcpu/VENDOR.txt")
    bbrecomp_vendor = _read(root, "apple/vendor/bloodborne-recomp/VENDOR.txt")
    c_test = _read(root, "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c")
    if "BBCPU_HOOKED_MAX" not in bbcpu_vendor or "x86_sem.h" not in bbcpu_vendor:
        return False, "apple/vendor/bbcpu/VENDOR.txt missing Wave 102-103 provenance entry"
    if "BB_ENABLE_RECOMP_ANNOTATIONS" not in bbrecomp_vendor:
        return False, "apple/vendor/bloodborne-recomp/VENDOR.txt missing BB_ENABLE_RECOMP_ANNOTATIONS entry"
    if "test_x86_sem_parity" not in c_test or "0xff80u" not in c_test:
        return False, "test_wave17_bbcpu.c missing test_x86_sem_parity or Carbon 8-bit shift edge assertions"
    return True, "VENDOR.txt manifests and test_wave17_bbcpu.c cover Wave 102-103 and Carbon edge cases"


CHECKS: list[tuple[str, Callable[[Path], tuple[bool, str]]]] = [
    ("x86_sem_shared_helpers", _check_x86_sem_helpers),
    ("x86_sem_carbon_ub_guards", _check_x86_sem_carbon_ub_guards),
    ("interp_delegates_to_x86_sem", _check_interp_delegation),
    ("interp_vec_delegates_to_x86_sem", _check_interp_vec_delegation),
    ("rc_header_delegates_to_x86_sem", _check_rc_header_delegation),
    ("bbcpu_config_hook_and_annotation_macros", _check_bbcpu_config_gates),
    ("recomp_hooked_max_compile_out", _check_recomp_hook_gating),
    ("bbrecomp_annotations_compile_out", _check_bbrecomp_annotations_gating),
    ("vendor_manifests_and_c_parity_tests", _check_vendor_manifests_and_tests),
]


def run_audit(root: Path) -> dict[str, object]:
    results = []
    passed = 0
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except OSError as exc:
            ok, detail = False, f"missing/unreadable file: {exc}"
        if ok:
            passed += 1
        results.append({"name": name, "passed": ok, "detail": detail})
    return {
        "suite": "wave102-103",
        "passed": passed,
        "total": len(CHECKS),
        "clean": passed == len(CHECKS),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 102-103 imported bbcpu x86_sem and hook gating.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["clean"] else "FAIL"
        print(f"[wave102-103] {status} ({report['passed']}/{report['total']} checks)")
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  - FAIL {item['name']}: {item['detail']}")

    if args.strict and not report["clean"]:
        return 1
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
