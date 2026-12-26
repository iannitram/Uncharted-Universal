# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 152-153 bbcpu recomp/x87 semantic helpers and bloodborne-recomp scan.c safety contracts.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave152-156-imported-bbcpu-recomp-bbrecomp-scan-and-shader-env.md.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    x86_sem = _read_text(root / "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    _check(checks, "x86_sem_exists", x86_sem is not None, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    if x86_sem is not None:
        _check(
            checks,
            "x86_sem_fnv1a64",
            "#define BB_X86_FNV1A64_INIT UINT64_C(0xcbf29ce484222325)" in x86_sem
            and "static inline uint64_t bb_x86_fnv1a64_byte(uint64_t h, uint8_t byte)" in x86_sem,
            "BB_X86_FNV1A64_INIT and bb_x86_fnv1a64_byte",
        )
        _check(
            checks,
            "x86_sem_csv_contains_substr",
            "static inline int bb_x86_csv_contains_substr(const char *list, const char *name)" in x86_sem
            and "if (!list || !name) return 0;" in x86_sem,
            "reentrant truncation-free bb_x86_csv_contains_substr",
        )
        _check(
            checks,
            "x86_sem_pow2_table_bits",
            "static inline int bb_x86_pow2_table_bits(size_t count, int min_bits, int max_bits)" in x86_sem
            and "max_bits >= 63" in x86_sem
            and "(UINT64_C(1) << (max_bits - 1))" in x86_sem,
            "overflow-safe bb_x86_pow2_table_bits",
        )
        _check(
            checks,
            "x86_sem_x87_arith",
            "BB_X86_X87_DIVR = 5" in x86_sem
            and "static inline double bb_x86_x87_arith(int kind, double a, double b)" in x86_sem,
            "BB_X86_X87_* and bb_x86_x87_arith",
        )

    recomp_c = _read_text(root / "apple/vendor/bbcpu/src/cpu/recomp.c")
    _check(checks, "recomp_c_exists", recomp_c is not None, "apple/vendor/bbcpu/src/cpu/recomp.c")
    if recomp_c is not None:
        _check(
            checks,
            "recomp_c_pow2_reserve",
            '#include "x86_sem.h"' in recomp_c
            and "bb_x86_pow2_table_bits(count, 10, 30)" in recomp_c,
            "recomp.c reserve routes through bb_x86_pow2_table_bits",
        )
        _check(
            checks,
            "recomp_c_fnv1a64_and_csv",
            "bb_x86_fnv1a64_byte(" in recomp_c
            and recomp_c.count("BB_X86_FNV1A64_INIT") >= 2
            and "return bb_x86_csv_contains_substr(list, name);" in recomp_c
            and "strtok(" not in recomp_c,
            "recomp.c uses bb_x86_fnv1a64_byte, BB_X86_FNV1A64_INIT, and bb_x86_csv_contains_substr without strtok",
        )
        _check(
            checks,
            "recomp_c_frame_and_offset_guards",
            "if (frame_capacity > UINT32_MAX / 2u) abort();" in recomp_c
            and "if (size < 0) { fclose(f); return set; }" in recomp_c,
            "recomp.c guards frame_capacity overflow and negative ftell",
        )

    interp_x87 = _read_text(root / "apple/vendor/bbcpu/src/cpu/interp_x87.c")
    _check(checks, "interp_x87_exists", interp_x87 is not None, "apple/vendor/bbcpu/src/cpu/interp_x87.c")
    if interp_x87 is not None:
        _check(
            checks,
            "interp_x87_delegates_arith",
            "return bb_x86_x87_arith(kind, a, b);" in interp_x87
            and "BB_X86_X87_ADD" in interp_x87
            and "BB_X86_X87_DIVR" in interp_x87,
            "interp_x87.c delegates arith and arith_kind to x86_sem.h",
        )

    bbcpu_vendor = _read_text(root / "apple/vendor/bbcpu/VENDOR.txt")
    _check(
        checks,
        "bbcpu_vendor_wave152",
        bbcpu_vendor is not None and "Wave 152 (#928)" in bbcpu_vendor,
        "apple/vendor/bbcpu/VENDOR.txt records Wave 152 (#928)",
    )

    test_bbcpu = _read_text(root / "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c")
    _check(
        checks,
        "test_bbcpu_wave152",
        test_bbcpu is not None
        and "bb_x86_csv_contains_substr(" in test_bbcpu
        and "bb_x86_pow2_table_bits(" in test_bbcpu
        and "test_wave17_bbcpu_wave152:" in test_bbcpu
        and "test_wave17_bbcpu: %d/8 passed" in test_bbcpu,
        "test_wave17_bbcpu.c covers Wave 152 helpers and preserves 8 passed summary",
    )

    elf64 = _read_text(root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    _check(checks, "elf64_exists", elf64 is not None, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    if elf64 is not None:
        _check(
            checks,
            "elf64_join_dir_file",
            "static inline int bbrecomp_join_dir_file(" in elf64
            and "file_len >= out_cap - dir_len - sep_len" in elf64,
            "truncation-safe bbrecomp_join_dir_file",
        )
        _check(
            checks,
            "elf64_parse_pointer_line",
            "static inline int bbrecomp_parse_pointer_line(" in elf64
            and "bbrecomp_parse_u64_token(p, base, &val, &after)" in elf64,
            "overflow/sign-rejecting bbrecomp_parse_pointer_line",
        )

    scan_c = _read_text(root / "apple/vendor/bloodborne-recomp/tools/recomp/scan.c")
    _check(checks, "scan_c_exists", scan_c is not None, "apple/vendor/bloodborne-recomp/tools/recomp/scan.c")
    if scan_c is not None:
        _check(
            checks,
            "scan_c_single_segment_c_string",
            "const unsigned char *p = at(va + (uint64_t)n, 1);" in scan_c
            and "at(va, (uint64_t)n + 1)" in scan_c
            and "const unsigned char *str_bytes = n ? at(target, (uint64_t)n) : NULL;" in scan_c,
            "scan.c c_string and caller enforce single-segment bounds before write_string",
        )
        _check(
            checks,
            "scan_c_end_of_code_and_pointers",
            "code_hi - pc >= 16 && pc - end < 0x10000" in scan_c
            and "bbrecomp_parse_pointer_line(line, &t)" in scan_c
            and "!strchr(line, '\\n') && !feof(f)" in scan_c,
            "scan.c end_of_code subtraction bounds and overlong pointer flushing",
        )
        _check(
            checks,
            "scan_c_open_uses_join_dir_file",
            "bbrecomp_join_dir_file(argv[2], name, path, sizeof(path))" in scan_c,
            "scan.c OPEN macro uses bbrecomp_join_dir_file",
        )

    bbrecomp_vendor = _read_text(root / "apple/vendor/bloodborne-recomp/VENDOR.txt")
    _check(
        checks,
        "bbrecomp_vendor_wave153",
        bbrecomp_vendor is not None and "Wave 153 (#929)" in bbrecomp_vendor,
        "apple/vendor/bloodborne-recomp/VENDOR.txt records Wave 153 (#929)",
    )

    test_scan = _read_text(root / "apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c")
    _check(
        checks,
        "test_scan_wave153",
        test_scan is not None
        and "bbrecomp_join_dir_file(" in test_scan
        and "bbrecomp_parse_pointer_line(" in test_scan
        and "test_wave17_scan_wave153:" in test_scan
        and "test_wave17_scan: %d/4 passed" in test_scan,
        "test_wave17_scan.c covers Wave 153 helpers and preserves 4 passed summary",
    )

    failed = [c for c in checks if not c["ok"]]
    return {
        "ok": len(failed) == 0,
        "strict": strict,
        "total": len(checks),
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 152-153 bbcpu and bloodborne-recomp scan contracts.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    result = audit(args.root, strict=args.strict)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in result["checks"]:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"[{status}] {item['id']}: {item['detail']}")
        print(f"Summary: {result['passed']}/{result['total']} checks passed")
    return 0 if (result["ok"] or not args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
