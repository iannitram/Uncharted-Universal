# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 92-93 imported bbcpu jit_arm64.c x86_sem/BB_NO_JIT gating (#928) and bloodborne-recomp scan.c ELF64 bounds/leak hardening (#929).
# How it fits: Pure Python 3 stdlib auditor invoked by CI and tests/test_wave92_93_imported_bbcpu_jit_and_bbrecomp_scan.py with --root/--strict/--json.
# What to read next: apple/vendor/bbcpu/src/cpu/jit_arm64.c and apple/vendor/bloodborne-recomp/tools/recomp/scan.c.
"""Waves 92-93 strict auditor for imported bbcpu and bloodborne-recomp implementations (#928, #929)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

JIT_REL = "apple/vendor/bbcpu/src/cpu/jit_arm64.c"
SEM_REL = "apple/vendor/bbcpu/src/cpu/x86_sem.h"
SCAN_REL = "apple/vendor/bloodborne-recomp/tools/recomp/scan.c"
ELF_REL = "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
SCAN_TEST_REL = "apple/vendor/bloodborne-recomp/tests/test_wave17_scan.c"

_DUP_CC_ARRAY_RE = re.compile(r"static\s+const\s+int\s+(?:jcc|setcc|cmovcc)\s*\[\s*16\s*\]")


def _read_utf8(root: Path, rel: str, failures: list[dict[str, Any]]) -> str | None:
    path = root / rel
    if not path.is_file():
        failures.append({"check": "file_exists", "path": rel, "message": f"Missing required file: {rel}"})
        return None
    try:
        raw = path.read_bytes()
    except OSError as exc:
        failures.append({"check": "file_readable", "path": rel, "message": str(exc)})
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        failures.append({"check": "valid_utf8", "path": rel, "message": f"Invalid UTF-8: {exc}"})
        return None


def audit_repo(root: Path) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    checks: dict[str, bool] = {}

    def record(name: str, ok: bool, path: str, message: str) -> None:
        checks[name] = ok
        if not ok:
            failures.append({"check": name, "path": path, "message": message})

    sem_txt = _read_utf8(root, SEM_REL, failures)
    jit_txt = _read_utf8(root, JIT_REL, failures)
    elf_txt = _read_utf8(root, ELF_REL, failures)
    scan_txt = _read_utf8(root, SCAN_REL, failures)
    scan_test_txt = _read_utf8(root, SCAN_TEST_REL, failures)

    if sem_txt is not None:
        record(
            "x86_sem_exports_cc_of",
            "bb_x86_cc_of(" in sem_txt and "jit_arm64.c" in sem_txt,
            SEM_REL,
            "x86_sem.h must export bb_x86_cc_of and document jit_arm64.c sharing",
        )

    if jit_txt is not None:
        record(
            "jit_includes_x86_sem",
            '#include "x86_sem.h"' in jit_txt and "bb_x86_cc_of(" in jit_txt,
            JIT_REL,
            "jit_arm64.c must include x86_sem.h and populate init_cc via bb_x86_cc_of",
        )
        record(
            "jit_no_duplicate_cc_tables",
            not _DUP_CC_ARRAY_RE.search(jit_txt),
            JIT_REL,
            "jit_arm64.c must not carry duplicate 16-entry jcc/setcc/cmovcc tables",
        )
        record(
            "jit_ios_bb_no_jit_gate",
            "#ifndef BB_NO_JIT" in jit_txt
            and "TARGET_OS_IPHONE" in jit_txt
            and "#if !BB_NO_JIT" in jit_txt
            and "#ifdef BB_HAVE_BBCPU" in jit_txt,
            JIT_REL,
            "jit_arm64.c must gate the arm64 translator under #ifndef BB_NO_JIT / #if !BB_NO_JIT and guard #else fault stubs under BB_HAVE_BBCPU",
        )

    if elf_txt is not None:
        record(
            "elf64_header_validator",
            "bbrecomp_elf64_valid_phdrs(" in elf_txt and "PT_GNU_EH_FRAME" in elf_txt,
            ELF_REL,
            "bbrecomp_elf64.h must define bbrecomp_elf64_valid_phdrs and PT_GNU_EH_FRAME",
        )

    if scan_txt is not None:
        record(
            "scan_uses_shared_elf64_validator",
            '#include "../../include/bbrecomp_elf64.h"' in scan_txt
            and "bbrecomp_elf64_valid_phdrs(&eh, (size_t)file_size)" in scan_txt
            and "eh.e_phentsize < sizeof(Elf64_Phdr)" not in scan_txt,
            SCAN_REL,
            "scan.c must validate ELF64 headers via bbrecomp_elf64_valid_phdrs without duplicate inline e_phentsize checks",
        )
        record(
            "scan_eh_frame_filesz_bounds",
            "ph.p_type == PT_GNU_EH_FRAME &&" in scan_txt
            and "ph.p_filesz <= file_size - ph.p_offset" in scan_txt
            and "eh_avail" in scan_txt,
            SCAN_REL,
            "scan.c must bounds-check PT_GNU_EH_FRAME p_offset/p_filesz and eh_avail table capacity",
        )
        record(
            "scan_free_scan_data_cleanup",
            "static void free_scan_data(void)" in scan_txt
            and scan_txt.count("free_scan_data();") >= 7
            and "data = NULL;" in scan_txt,
            SCAN_REL,
            "scan.c must reset and free scan buffer via free_scan_data() across all exit paths",
        )

    if scan_test_txt is not None:
        record(
            "scan_wave17_tests_cover_magic_and_eh_bounds",
            "CHECK(data == NULL);" in scan_test_txt
            and "ph_eh.p_filesz = 4096;" in scan_test_txt,
            SCAN_TEST_REL,
            "test_wave17_scan.c must verify bad ELF magic, PT_GNU_EH_FRAME p_filesz bounds, and data == NULL cleanup",
        )

    return {
        "ok": len(failures) == 0,
        "waves": [92, 93],
        "issues": [928, 929],
        "checks": checks,
        "failure_count": len(failures),
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any check failure")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report")
    args = parser.parse_args(argv)

    report = audit_repo(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[wave92-93] {status} ({len(report['checks']) - report['failure_count']}/{len(report['checks'])} checks)")
        for item in report["failures"]:
            print(f"  - {item['check']} ({item['path']}): {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
