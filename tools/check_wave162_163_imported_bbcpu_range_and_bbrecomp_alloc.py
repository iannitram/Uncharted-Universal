# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 162-163 bbcpu offset/range helpers and bloodborne-recomp shared allocator/line/path hardening.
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


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def _raw_realloc_count(source: str) -> int:
    """Count raw `realloc(` calls excluding `bbrecomp_xrealloc_array` definitions/calls."""
    return len(re.findall(r"(?<![A-Za-z0-9_])realloc\s*\(", source))


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    rel_paths = [
        "apple/vendor/bbcpu/src/cpu/x86_sem.h",
        "apple/vendor/bbcpu/src/cpu/recomp.c",
        "apple/vendor/bbcpu/src/cpu/record.c",
        "apple/vendor/bbcpu/src/cpu/cpu.c",
        "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h",
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    ]
    texts = {rel: _read_text(root / rel) for rel in rel_paths}

    # Wave 162: x86_sem.h
    x86_sem = texts["apple/vendor/bbcpu/src/cpu/x86_sem.h"]
    _check(checks, "x86_sem_exists", x86_sem is not None, "x86_sem.h present")
    if x86_sem is not None:
        _check(
            checks,
            "x86_sem_range_valid",
            "static inline int bb_x86_range_valid(uint64_t start, uint64_t size)" in x86_sem
            and "size <= UINT64_MAX - start" in x86_sem,
            "overflow-safe bb_x86_range_valid",
        )
        _check(
            checks,
            "x86_sem_ranges_overlap",
            "static inline int bb_x86_ranges_overlap(" in x86_sem
            and "bb_x86_range_valid(a_start, a_size)" in x86_sem
            and "bb_x86_range_valid(b_start, b_size)" in x86_sem
            and "a_start < b_start + b_size && b_start < a_start + a_size" in x86_sem,
            "overflow-safe bb_x86_ranges_overlap",
        )
        _check(
            checks,
            "x86_sem_parse_u64_token",
            "static inline int bb_x86_parse_u64_token(const char *s, const char **end_out, uint64_t *out)" in x86_sem
            and "errno = 0;" in x86_sem
            and "errno == ERANGE" in x86_sem
            and "strtoull(" in x86_sem,
            "strict bb_x86_parse_u64_token",
        )
        _check(
            checks,
            "x86_sem_parse_offset_size_pair",
            "static inline int bb_x86_parse_offset_size_pair(" in x86_sem
            and "int colon_only" in x86_sem
            and "bb_x86_range_valid(offset, size)" in x86_sem,
            "strict bb_x86_parse_offset_size_pair",
        )

    # Wave 162: recomp.c
    recomp_c = texts["apple/vendor/bbcpu/src/cpu/recomp.c"]
    _check(checks, "recomp_c_exists", recomp_c is not None, "recomp.c present")
    if recomp_c is not None:
        _check(
            checks,
            "recomp_c_offset_set_parse",
            "bb_x86_parse_u64_token(p, &end, &v)" in recomp_c
            and "if (*p == '#')" in recomp_c,
            "recomp.c offset_set uses bb_x86_parse_u64_token and skips # comments",
        )
        _check(
            checks,
            "recomp_c_exclude_overlap",
            "bb_x86_range_valid(address, (uint64_t)size)" in recomp_c
            and "bb_x86_ranges_overlap(excluded[i].start, excluded[i].size, start, size)" in recomp_c,
            "recomp.c exclude/is_excluded use bb_x86_range_valid and bb_x86_ranges_overlap",
        )
        _check(
            checks,
            "recomp_c_load_range_guard",
            "!bb_x86_range_valid(image_base, functions[i].offset)" in recomp_c
            and "!bb_x86_range_valid(image_base + functions[i].offset, functions[i].size)" in recomp_c,
            "recomp.c bbcpu_recomp_load guards image_base + offset + size",
        )

    # Wave 162: record.c
    record_c = texts["apple/vendor/bbcpu/src/cpu/record.c"]
    _check(checks, "record_c_exists", record_c is not None, "record.c present")
    if record_c is not None:
        _check(
            checks,
            "record_c_parse_pairs",
            "bb_x86_parse_offset_size_pair(p, &end, &offset, &size, 0)" in record_c
            and "bb_x86_parse_offset_size_pair(p, &end, &offset, &size, 1)" in record_c
            and "!strchr(line, '\\n') && !feof(f)" in record_c,
            "record.c record_init uses bb_x86_parse_offset_size_pair and flushes overlong lines",
        )
        _check(
            checks,
            "record_c_log_limit_and_path",
            "size > LOG_LIMIT || r->log_size > LOG_LIMIT - size" in record_c
            and "const int path_len = snprintf(path, sizeof(path)," in record_c
            and "(size_t)path_len >= sizeof(path)" in record_c,
            "record.c guards log_bytes addition and checks .rec path truncation",
        )

    # Wave 162: cpu.c
    cpu_c = texts["apple/vendor/bbcpu/src/cpu/cpu.c"]
    _check(checks, "cpu_c_exists", cpu_c is not None, "cpu.c present")
    if cpu_c is not None:
        _check(
            checks,
            "cpu_c_watch_init",
            '#include "x86_sem.h"' in cpu_c
            and "bb_x86_parse_u64_token(env, &end, &target)" in cpu_c
            and "if (*end != '\\0') return;" in cpu_c,
            "cpu.c watch_init validates BB_JIT_WATCH via bb_x86_parse_u64_token",
        )

    # Wave 163: bbrecomp_elf64.h
    elf64 = texts["apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"]
    _check(checks, "elf64_exists", elf64 is not None, "bbrecomp_elf64.h present")
    if elf64 is not None:
        _check(
            checks,
            "elf64_xrealloc_array",
            "static inline void *bbrecomp_xrealloc_array(void *ptr, size_t count, size_t elem_size)" in elf64
            and "elem_size != 0 && count > SIZE_MAX / elem_size" in elf64,
            "shared overflow-checked bbrecomp_xrealloc_array",
        )
        _check(
            checks,
            "elf64_flush_line_tail",
            "static inline void bbrecomp_flush_line_tail(const char *buf, FILE *f)" in elf64
            and "fgetc(f)" in elf64,
            "shared bbrecomp_flush_line_tail",
        )

    # Wave 163: scan.c
    scan_c = texts["apple/vendor/bloodborne-recomp/tools/recomp/scan.c"]
    _check(checks, "scan_c_exists", scan_c is not None, "scan.c present")
    if scan_c is not None:
        _check(
            checks,
            "scan_c_zero_raw_realloc",
            _raw_realloc_count(scan_c) == 0 and "bbrecomp_xrealloc_array(" in scan_c,
            "scan.c has 0 raw realloc( calls and uses bbrecomp_xrealloc_array",
        )
        _check(
            checks,
            "scan_c_flush_line_tail",
            "bbrecomp_flush_line_tail(line, f);" in scan_c,
            "scan.c routes overlong pointer line flushing through bbrecomp_flush_line_tail",
        )

    # Wave 163: bbrecomp.c
    bbrecomp_c = texts["apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"]
    _check(checks, "bbrecomp_c_exists", bbrecomp_c is not None, "bbrecomp.c present")
    if bbrecomp_c is not None:
        _check(
            checks,
            "bbrecomp_c_delegates_shared_xrealloc",
            "bbrecomp_realloc_checked(ptr, count, elem_size)" in bbrecomp_c,
            "bbrecomp.c delegates bbrecomp_xrealloc_array to shared bbrecomp_realloc_checked",
        )
        _check(
            checks,
            "bbrecomp_c_zero_raw_realloc",
            _raw_realloc_count(bbrecomp_c) == 0,
            "bbrecomp.c has 0 raw realloc( calls",
        )
        _check(
            checks,
            "bbrecomp_c_list_parse_and_flush",
            "char line[256];" in bbrecomp_c
            and "bbrecomp_flush_line_tail(line, list);" in bbrecomp_c
            and "bbrecomp_parse_pointer_line(line, &offset)" in bbrecomp_c,
            "bbrecomp.c uses 256-byte buffer, bbrecomp_flush_line_tail, and bbrecomp_parse_pointer_line",
        )
        _check(
            checks,
            "bbrecomp_c_join_dir_file",
            'bbrecomp_join_dir_file(dir, "imports.tsv", path, sizeof(path))' in bbrecomp_c
            and 'bbrecomp_join_dir_file(dir, "calls.tsv", path, sizeof(path))' in bbrecomp_c,
            "bbrecomp.c routes imports.tsv and calls.tsv through bbrecomp_join_dir_file",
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
    parser = argparse.ArgumentParser(description="Audit Waves 162-163 bbcpu and bloodborne-recomp contracts.")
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
