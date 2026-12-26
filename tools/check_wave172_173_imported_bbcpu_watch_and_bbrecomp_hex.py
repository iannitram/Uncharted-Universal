# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 172-173 bbcpu watch/env-int helpers and bloodborne-recomp hex/fuzz hardening.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: apple/vendor/bbcpu/src/cpu/x86_sem.h and apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

FORBIDDEN_TOKENS = (
    "GPL" + "-3",
    "AG" + "PL",
    "LGPL" + "-3",
    "Apache" + "-2.0",
    "bbnet" + "20",
)
FORBIDDEN_LICENCE_RE = re.compile("(" + "|".join(re.escape(tok) for tok in FORBIDDEN_TOKENS) + ")", re.IGNORECASE)

OWNED_FILES = (
    "apple/vendor/bbcpu/src/cpu/x86_sem.h",
    "apple/vendor/bbcpu/src/cpu/cpu.c",
    "apple/vendor/bbcpu/src/cpu/record.c",
    "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c",
    "apple/vendor/bbcpu/VENDOR.txt",
    "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
    "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c",
    "apple/vendor/bloodborne-recomp/VENDOR.txt",
)


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def _extract_fn_body(source: str, sig_marker: str) -> str:
    idx = source.find(sig_marker)
    if idx < 0:
        return ""
    brace = source.find("{", idx)
    if brace < 0:
        return ""
    depth = 0
    for pos in range(brace, len(source)):
        ch = source[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace : pos + 1]
    return source[brace:]


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    texts = {rel: _read_text(root / rel) for rel in OWNED_FILES}

    # Wave 172: bbcpu x86_sem.h
    x86_sem = texts["apple/vendor/bbcpu/src/cpu/x86_sem.h"]
    _check(checks, "x86_sem_exists", x86_sem is not None, "x86_sem.h present")
    if x86_sem is not None:
        _check(
            checks,
            "x86_sem_range_contains",
            "static inline int bb_x86_range_contains(" in x86_sem
            and "bb_x86_range_valid(outer_base, outer_size)" in x86_sem
            and "bb_x86_range_valid(inner_base, inner_size)" in x86_sem
            and "inner_size <= outer_size - (inner_base - outer_base)" in x86_sem,
            "overflow-safe bb_x86_range_contains",
        )
        _check(
            checks,
            "x86_sem_snprintf_clamped_len",
            "static inline size_t bb_x86_snprintf_clamped_len(int ret, size_t cap)" in x86_sem
            and "ret <= 0 || cap == 0" in x86_sem
            and "(size_t)ret >= cap ? cap - 1u : (size_t)ret" in x86_sem,
            "bb_x86_snprintf_clamped_len clamps truncation/errors",
        )
        _check(
            checks,
            "x86_sem_parse_int_bounded",
            "static inline int bb_x86_parse_int_bounded(const char *s, int lo, int hi, int fallback)" in x86_sem
            and "errno = 0;" in x86_sem
            and "errno == ERANGE" in x86_sem
            and "strtol(p, &end, 10)" in x86_sem,
            "strict bounded bb_x86_parse_int_bounded",
        )

    # Wave 172: cpu.c
    cpu_c = texts["apple/vendor/bbcpu/src/cpu/cpu.c"]
    _check(checks, "cpu_c_exists", cpu_c is not None, "cpu.c present")
    if cpu_c is not None:
        _check(
            checks,
            "cpu_c_include_x86_sem",
            '#include "x86_sem.h"' in cpu_c,
            "cpu.c includes x86_sem.h",
        )
        watch_write = _extract_fn_body(cpu_c, "void bbcpu_watch_write(")
        _check(
            checks,
            "cpu_c_watch_write_contains",
            "bb_x86_range_contains((uint64_t)address, (uint64_t)size, target, 8u)" in watch_write,
            "bbcpu_watch_write uses bb_x86_range_contains",
        )
        watch_dump = _extract_fn_body(cpu_c, "void bbcpu_watch_dump(")
        _check(
            checks,
            "cpu_c_watch_dump_clamped",
            "bb_x86_snprintf_clamped_len(len, sizeof(line))" in watch_dump
            and "write(2, line, out_len)" in watch_dump,
            "bbcpu_watch_dump clamps snprintf length before write(2)",
        )

    # Wave 172: record.c
    record_c = texts["apple/vendor/bbcpu/src/cpu/record.c"]
    _check(checks, "record_c_exists", record_c is not None, "record.c present")
    if record_c is not None:
        _check(
            checks,
            "record_c_bounded_env_ints",
            "max_calls = bb_x86_parse_int_bounded(env, 1, INT_MAX, max_calls);" in record_c
            and "every = bb_x86_parse_int_bounded(env, 1, INT_MAX, every);" in record_c
            and not re.search(r"\batoi\s*\(", record_c),
            "record.c parses BB_RECORD_CALLS/EVERY via bb_x86_parse_int_bounded with zero atoi()",
        )

    # Wave 172: test_wave17_bbcpu.c & VENDOR.txt
    bbcpu_test = texts["apple/vendor/bbcpu/tests/test_wave17_bbcpu.c"]
    _check(checks, "bbcpu_test_exists", bbcpu_test is not None, "test_wave17_bbcpu.c present")
    if bbcpu_test is not None:
        _check(
            checks,
            "bbcpu_test_wave172_coverage",
            "bb_x86_range_contains(" in bbcpu_test
            and "bb_x86_snprintf_clamped_len(" in bbcpu_test
            and "bb_x86_parse_int_bounded(" in bbcpu_test
            and "test_wave17_bbcpu_wave172:" in bbcpu_test,
            "test_wave17_bbcpu.c covers all Wave 172 helpers",
        )
    bbcpu_vendor = texts["apple/vendor/bbcpu/VENDOR.txt"]
    _check(
        checks,
        "bbcpu_vendor_wave172",
        bbcpu_vendor is not None and "Wave 172 (#928):" in bbcpu_vendor,
        "bbcpu VENDOR.txt records Wave 172 (#928)",
    )

    # Wave 173: bbrecomp_elf64.h
    elf64 = texts["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"]
    _check(checks, "elf64_exists", elf64 is not None, "bbrecomp_elf64.h present")
    if elf64 is not None:
        _check(
            checks,
            "elf64_hex_nibble",
            "static inline int bbrecomp_hex_nibble(unsigned char c)" in elf64,
            "bbrecomp_hex_nibble present",
        )
        _check(
            checks,
            "elf64_parse_hex_bytes_line",
            "static inline size_t bbrecomp_parse_hex_bytes_line(const char *line, uint8_t *out, size_t max_bytes)" in elf64,
            "bbrecomp_parse_hex_bytes_line present",
        )
        _check(
            checks,
            "elf64_parse_hex_span",
            "static inline int bbrecomp_parse_hex_span(const char *s, size_t len, uint64_t *val_out)" in elf64,
            "bbrecomp_parse_hex_span present",
        )
        _check(
            checks,
            "elf64_parse_int_bounded",
            "static inline int bbrecomp_parse_int_bounded(const char *s, int lo, int hi, int fallback)" in elf64
            and "#include <errno.h>" in elf64
            and "#include <limits.h>" in elf64,
            "bbrecomp_parse_int_bounded present with errno/limits headers",
        )
        _check(
            checks,
            "elf64_buf_append_advance",
            "static inline size_t bbrecomp_buf_append_advance(size_t pos, size_t cap, int snprintf_ret)" in elf64,
            "bbrecomp_buf_append_advance present",
        )

    # Wave 173: bbrecomp.c
    bbrecomp_c = texts["apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"]
    _check(checks, "bbrecomp_c_exists", bbrecomp_c is not None, "bbrecomp.c present")
    if bbrecomp_c is not None:
        _check(
            checks,
            "bbrecomp_c_hex_bytes_line",
            "bbrecomp_parse_hex_bytes_line(line, bytes, 15u)" in bbrecomp_c
            and 'sscanf(p, "%2x"' not in bbrecomp_c,
            "bbrecomp.c snippets() uses bbrecomp_parse_hex_bytes_line without sscanf(%2x)",
        )
        _check(
            checks,
            "bbrecomp_c_goto_hex_span",
            "bbrecomp_parse_hex_span(s + k + 2, end_lbl - (k + 2), &target_off)" in bbrecomp_c
            and "strtoull(s + k + 2, NULL, 16)" not in bbrecomp_c,
            "bbrecomp.c goto L_<hex> uses bounded bbrecomp_parse_hex_span",
        )

    # Wave 173: fuzz_recomp.c
    fuzz_c = texts["apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c"]
    _check(checks, "fuzz_c_exists", fuzz_c is not None, "fuzz_recomp.c present")
    if fuzz_c is not None:
        cmp_body = _extract_fn_body(fuzz_c, "static int compare(")
        _check(
            checks,
            "fuzz_c_compare_safe",
            "bbrecomp_buf_append_advance(" in cmp_body
            and "size > 200 && n < size - 200" in cmp_body
            and "size > 100 && n < size - 100" in cmp_body
            and "int diff = 0;" in cmp_body
            and "return diff;" in cmp_body,
            "fuzz_recomp.c compare() uses overflow-safe append and separate diff flag",
        )
        _check(
            checks,
            "fuzz_c_bounded_args_and_oom",
            "bbrecomp_parse_int_bounded(argv[3], 1, 10000000, 200)" in fuzz_c
            and "bbrecomp_parse_int_bounded(argv[4], 1, 10000000, 50)" in fuzz_c
            and "!rip_jit || !rip_start" in fuzz_c
            and "!ci || !cj || !c0" in fuzz_c
            and not re.search(r"\batoi\s*\(", fuzz_c),
            "fuzz_recomp.c bounds CLI ints and checks rip/calloc allocations",
        )
        _check(
            checks,
            "fuzz_c_hex_bytes_line",
            "bbrecomp_parse_hex_bytes_line(line, bytes, 15u)" in fuzz_c
            and 'sscanf(p, "%2x"' not in fuzz_c,
            "fuzz_recomp.c uses bbrecomp_parse_hex_bytes_line without sscanf(%2x)",
        )

    # Wave 173: test_wave17_bbrecomp.c & VENDOR.txt
    bbrecomp_test = texts["apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c"]
    _check(checks, "bbrecomp_test_exists", bbrecomp_test is not None, "test_wave17_bbrecomp.c present")
    if bbrecomp_test is not None:
        _check(
            checks,
            "bbrecomp_test_wave173_coverage",
            "bbrecomp_parse_hex_bytes_line(" in bbrecomp_test
            and "bbrecomp_parse_hex_span(" in bbrecomp_test
            and "bbrecomp_parse_int_bounded(" in bbrecomp_test
            and "bbrecomp_buf_append_advance(" in bbrecomp_test
            and "test_wave17_bbrecomp_wave173:" in bbrecomp_test,
            "test_wave17_bbrecomp.c covers all Wave 173 helpers",
        )
    bbrecomp_vendor = texts["apple/vendor/bloodborne-recomp/VENDOR.txt"]
    _check(
        checks,
        "bbrecomp_vendor_wave173",
        bbrecomp_vendor is not None and "Wave 173 (#929):" in bbrecomp_vendor,
        "bloodborne-recomp VENDOR.txt records Wave 173 (#929)",
    )

    # Licence hygiene check across owned files
    licence_hits: list[str] = []
    for rel, content in texts.items():
        if content is not None and FORBIDDEN_LICENCE_RE.search(content):
            licence_hits.append(rel)
    _check(
        checks,
        "licence_gate",
        len(licence_hits) == 0,
        "zero forbidden licence/vendor strings" if not licence_hits else f"hits: {licence_hits}",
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
    parser = argparse.ArgumentParser(description="Audit Waves 172-173 bbcpu and bloodborne-recomp hardening.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = audit(args.root, strict=args.strict)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            tag = "PASS" if item["ok"] else "FAIL"
            print(f"[{tag}] {item['id']}: {item['detail']}")
        print(f"Summary: {report['passed']}/{report['total']} checks passed")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
