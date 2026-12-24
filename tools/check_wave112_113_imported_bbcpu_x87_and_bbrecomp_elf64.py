# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 112-113 imported bbcpu x87/image-base and bbrecomp ELF64 helpers.
# How it fits: Verifies vendor C deduplication, Carbon UB/NULL guards, and VENDOR.txt provenance in Train 58 without external tools.
# What to read next: tests/test_wave112_113_imported_bbcpu_x87_and_bbrecomp_elf64.py and docs/wave112-116-imported-bbcpu-x87-bbrecomp-elf64-and-shadps4-hardening.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_x87_sem_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    needed = (
        "BB_X86_FSW_C0",
        "BB_X86_FSW_C2",
        "BB_X86_FSW_C3",
        "BB_X86_FSW_CC",
        "static inline uint16_t bb_x86_fsw_compare(",
        "static inline double bb_x86_round_fcw(",
        "static inline int64_t bb_x86_x87_to_int(",
        "static inline double bb_x86_f80_to_f64(",
        "static inline void bb_x86_f64_to_f80(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"x86_sem.h missing x87/f80 helpers: {missing}"
    return True, "x86_sem.h defines all shared x87 FSW, rounding, conversion, and f80 helpers"


def _check_f64_to_f80_null_guard(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    if "if (!mant_out || !se_out) return;" not in text:
        return False, "bb_x86_f64_to_f80 missing Carbon NULL output pointer guard"
    return True, "bb_x86_f64_to_f80 guards against NULL output pointers"


def _check_interp_x87_delegation(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bbcpu/src/cpu/interp_x87.c")
    needed = (
        '#include "x86_sem.h"',
        "bb_x86_f80_to_f64(",
        "bb_x86_f64_to_f80(",
        "bb_x86_comis_flags(",
        "bb_x86_fsw_compare(",
        "bb_x86_round_fcw(",
        "bb_x86_x87_to_int(",
        "(uintptr_t)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"interp_x87.c missing delegation or uintptr_t casts: {missing}"
    return True, "interp_x87.c delegates x87/f80 logic to x86_sem.h with uintptr_t casts"


def _check_bbcpu_image_base_sharing(root: Path) -> tuple[bool, str]:
    hdr = _read(root, "apple/vendor/bbcpu/src/cpu/cpu_internal.h")
    jit = _read(root, "apple/vendor/bbcpu/src/cpu/jit_arm64.c")
    rec = _read(root, "apple/vendor/bbcpu/src/cpu/record.c")
    if "extern uint64_t bb_image_base __attribute__((weak));" not in hdr:
        return False, "cpu_internal.h missing weak bb_image_base declaration"
    if "static inline uint64_t bbcpu_image_base(void)" not in hdr:
        return False, "cpu_internal.h missing bbcpu_image_base() helper"
    if "bbcpu_image_base()" not in jit or "bbcpu_image_base()" not in rec:
        return False, "jit_arm64.c or record.c does not delegate to bbcpu_image_base()"
    if "extern uint64_t bb_image_base __attribute__((weak));" in jit or "extern uint64_t bb_image_base __attribute__((weak));" in rec:
        return False, "jit_arm64.c or record.c still declares duplicate weak bb_image_base"
    return True, "cpu_internal.h shares bbcpu_image_base() with jit_arm64.c and record.c"


def _check_bbrecomp_elf64_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    needed = (
        "static inline int bbrecomp_elf64_valid_load_segment(",
        "static inline int bbrecomp_elf64_vaddr_to_offset(",
        "static inline int bbrecomp_gpr64_index_range(",
        "if (!elf_bytes || !file_off_out || file_size < sizeof(Elf64_Ehdr)) return 0;",
        "memcpy(&eh, bytes, sizeof(eh));",
        "memcpy(&ph, bytes + eh.e_phoff + (uint64_t)i * (uint64_t)eh.e_phentsize, sizeof(ph));",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbrecomp_elf64.h missing helpers or safe memcpy guards: {missing}"
    return True, "bbrecomp_elf64.h defines overflow-safe ELF64 and GPR64 helpers with memcpy"


def _check_bbrecomp_c_memcpy_and_reuse(root: Path) -> tuple[bool, str]:
    text = _read(root, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c")
    if "bbrecomp_elf64_valid_load_segment(&ph, file_size)" not in text:
        return False, "bbrecomp.c missing bbrecomp_elf64_valid_load_segment(&ph, file_size) reuse"
    if "const Elf64_Phdr *ph = (const Elf64_Phdr *)" in text:
        return False, "bbrecomp.c still contains raw unaligned Elf64_Phdr pointer cast"
    if text.count("memcpy(&ph, data + eh->e_phoff + (uint64_t)i * (uint64_t)eh->e_phentsize, sizeof(ph));") < 2:
        return False, "bbrecomp.c missing aligned memcpy(&ph, ...) in both PT_LOAD loops"
    return True, "bbrecomp.c uses aligned memcpy for Elf64_Phdr and reuses bbrecomp_elf64_valid_load_segment"


def _check_scan_and_fuzz_reuse(root: Path) -> tuple[bool, str]:
    scan = _read(root, "apple/vendor/bloodborne-recomp/tools/recomp/scan.c")
    fuzz = _read(root, "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c")
    if "bbrecomp_elf64_valid_load_segment(&ph, (size_t)file_size)" not in scan:
        return False, "scan.c missing bbrecomp_elf64_valid_load_segment reuse"
    if "bbrecomp_gpr64_index_range(" not in fuzz or "bbrecomp_elf64.h" not in fuzz:
        return False, "fuzz_recomp.c missing bbrecomp_elf64.h include or bbrecomp_gpr64_index_range reuse"
    return True, "scan.c and fuzz_recomp.c reuse bbrecomp_elf64.h helpers"


def _check_vendor_manifests(root: Path) -> tuple[bool, str]:
    bbcpu_v = _read(root, "apple/vendor/bbcpu/VENDOR.txt")
    bbrecomp_v = _read(root, "apple/vendor/bloodborne-recomp/VENDOR.txt")
    if "Wave 112" not in bbcpu_v or "bbcpu_image_base" not in bbcpu_v:
        return False, "apple/vendor/bbcpu/VENDOR.txt missing Wave 112 provenance entry"
    if "Wave 113" not in bbrecomp_v or "bbrecomp_elf64_valid_load_segment" not in bbrecomp_v:
        return False, "apple/vendor/bloodborne-recomp/VENDOR.txt missing Wave 113 provenance entry"
    return True, "VENDOR.txt manifests record Waves 112 and 113 local modifications"


def _check_wave17_c_tests(root: Path) -> tuple[bool, str]:
    t_bbcpu = _read(root, "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c")
    t_bbrecomp = _read(root, "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c")
    if "test_x87_sem_and_image_base_parity" not in t_bbcpu or "bbcpu_image_base()" not in t_bbcpu:
        return False, "test_wave17_bbcpu.c missing Wave 112 x87/image-base test"
    if "test_elf64_load_vaddr_and_gpr64_helpers" not in t_bbrecomp or "eh.e_phoff = 65;" not in t_bbrecomp:
        return False, "test_wave17_bbrecomp.c missing Wave 113 ELF64 helper or unaligned e_phoff=65 test"
    return True, "test_wave17 C tests cover Wave 112 x87 and Wave 113 unaligned ELF64 edge cases"


CHECKS: list[tuple[str, Callable[[Path], tuple[bool, str]]]] = [
    ("x87_sem_helpers", _check_x87_sem_helpers),
    ("f64_to_f80_null_guard", _check_f64_to_f80_null_guard),
    ("interp_x87_delegation", _check_interp_x87_delegation),
    ("bbcpu_image_base_sharing", _check_bbcpu_image_base_sharing),
    ("bbrecomp_elf64_helpers", _check_bbrecomp_elf64_helpers),
    ("bbrecomp_c_memcpy_and_reuse", _check_bbrecomp_c_memcpy_and_reuse),
    ("scan_and_fuzz_reuse", _check_scan_and_fuzz_reuse),
    ("vendor_manifests", _check_vendor_manifests),
    ("wave17_c_tests", _check_wave17_c_tests),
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
        "suite": "wave112-113",
        "passed": passed,
        "total": len(CHECKS),
        "clean": passed == len(CHECKS),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 112-113 imported bbcpu x87 and bbrecomp ELF64 helpers.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["clean"] else "FAIL"
        print(f"[wave112-113] {status} ({report['passed']}/{report['total']} checks)")
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  - FAIL {item['name']}: {item['detail']}")

    if args.strict and not report["clean"]:
        return 1
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
