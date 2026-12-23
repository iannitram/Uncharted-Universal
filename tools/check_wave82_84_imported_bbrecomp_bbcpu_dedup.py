#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Deterministic AST/source auditor for Waves 82-84 imported bbrecomp.c and bbcpu interp.c deduplication (#928, #929).
# How it fits: Verifies shared x86_sem.h, bbrecomp_elf64.h, weak runtime_low_map/bb_image_base reuse, and map_image PT_LOAD bounds checks.
# What to read next: docs/wave82-86-imported-vendor-and-shadps4-implementation.md and tools/check_apple_vendor_recomp.py.

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

BBRECOMP_C = "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c"
BBRECOMP_ELF64_H = "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
BBCPU_INTERP_C = "apple/vendor/bbcpu/src/cpu/interp.c"
BBCPU_CPU_C = "apple/vendor/bbcpu/src/cpu/cpu.c"
BBCPU_X86_SEM_H = "apple/vendor/bbcpu/src/cpu/x86_sem.h"
WAVE_DOC = "docs/wave82-86-imported-vendor-and-shadps4-implementation.md"

REQUIRED_FILES: tuple[str, ...] = (
    BBRECOMP_C,
    BBRECOMP_ELF64_H,
    BBCPU_INTERP_C,
    BBCPU_CPU_C,
    BBCPU_X86_SEM_H,
    WAVE_DOC,
)

_FORBIDDEN_LICENSE_RE = re.compile(r"\b(?:GPL-3|LGPL-3|AGPL-3|Apache-2\.0|bbnet20)\b")
_RAW_TITLE_ID_RE = re.compile(r"\b" + "CU" + "SA" + r"\d{5}\b")


def _strip_c_comments(source: str) -> str:
    out: list[str] = []
    i = 0
    n = len(source)
    in_str = False
    in_chr = False
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_str:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == '"':
                in_str = False
            out.append(" " if ch != "\n" else "\n")
            i += 1
            continue
        if in_chr:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == "'":
                in_chr = False
            out.append(" " if ch != "\n" else "\n")
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n and not (source[i] == "*" and (i + 1 < n and source[i + 1] == "/")):
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i + 1 < n:
                out.append("  ")
                i += 2
            continue
        if ch == '"':
            in_str = True
            out.append(" ")
            i += 1
            continue
        if ch == "'":
            in_chr = True
            out.append(" ")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _finding(rule: str, file: str, message: str, issue: str) -> dict[str, Any]:
    return {"rule": rule, "file": file, "issue": issue, "message": message}


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []
    raw: dict[str, str] = {}
    clean: dict[str, str] = {}

    for rel in REQUIRED_FILES:
        path = repo_root / rel
        if not path.is_file():
            missing_files.append(rel)
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        raw[rel] = text
        clean[rel] = _strip_c_comments(text)
        if _FORBIDDEN_LICENSE_RE.search(text):
            findings.append(
                _finding("forbidden_license_token", rel, "Forbidden licence/upstream token detected.", "#929")
            )
        if _RAW_TITLE_ID_RE.search(text):
            findings.append(
                _finding("raw_title_id_token", rel, "Raw five-digit title identifier detected.", "#929")
            )

    if BBRECOMP_C in raw:
        bbr_raw = raw[BBRECOMP_C]
        bbr_clean = clean[BBRECOMP_C]
        if '#include "cpu/x86_sem.h"' not in bbr_raw:
            findings.append(
                _finding("bbrecomp_missing_x86_sem_include", BBRECOMP_C, "bbrecomp.c must include cpu/x86_sem.h.", "#928")
            )
        if '#include "../../include/bbrecomp_elf64.h"' not in bbr_raw:
            findings.append(
                _finding(
                    "bbrecomp_missing_elf64_include",
                    BBRECOMP_C,
                    "bbrecomp.c must include ../../include/bbrecomp_elf64.h.",
                    "#929",
                )
            )
        if re.search(r"\bruntime_low_map\s*\([^)]*\)\s*\{", bbr_clean):
            findings.append(
                _finding(
                    "bbrecomp_duplicate_runtime_low_map",
                    BBRECOMP_C,
                    "bbrecomp.c still defines a duplicate runtime_low_map stub.",
                    "#929",
                )
            )
        for m in re.finditer(r"\buint64_t\s+bb_image_base\b", bbr_clean):
            prefix = bbr_clean[max(0, m.start() - 24) : m.start()]
            if not re.search(r"\bextern\s+$", prefix):
                findings.append(
                    _finding(
                        "bbrecomp_duplicate_bb_image_base",
                        BBRECOMP_C,
                        "bbrecomp.c still defines non-extern uint64_t bb_image_base.",
                        "#929",
                    )
                )
        if re.search(r"\btypedef\s+struct\b[^{]*\{[^}]*\}\s*Elf64_(?:Ehdr|Phdr)\s*;", bbr_clean, re.DOTALL):
            findings.append(
                _finding(
                    "bbrecomp_inline_elf64_struct",
                    BBRECOMP_C,
                    "bbrecomp.c still carries inline Elf64_Ehdr/Elf64_Phdr typedefs.",
                    "#929",
                )
            )
        if "bbrecomp_elf64_valid_phdrs(" not in bbr_clean:
            findings.append(
                _finding(
                    "bbrecomp_missing_phdr_validation",
                    BBRECOMP_C,
                    "map_image must validate ELF64 headers via bbrecomp_elf64_valid_phdrs.",
                    "#929",
                )
            )
        if "UINT64_MAX - ph->p_memsz" not in bbr_clean or "ph->p_filesz > ph->p_memsz" not in bbr_clean:
            findings.append(
                _finding(
                    "bbrecomp_missing_segment_bounds",
                    BBRECOMP_C,
                    "map_image must guard PT_LOAD file/virtual bounds and overflow.",
                    "#929",
                )
            )
        if "bb_x86_cc_of(" not in bbr_clean or re.search(r"\bstatic\s+const\s+int\s+jcc\s*\[\s*16\s*\]", bbr_clean):
            findings.append(
                _finding(
                    "bbrecomp_duplicate_cc_table",
                    BBRECOMP_C,
                    "bbrecomp.c must delegate condition-code lookup to bb_x86_cc_of without local jcc[16] tables.",
                    "#928",
                )
            )

    if BBCPU_INTERP_C in raw:
        interp_raw = raw[BBCPU_INTERP_C]
        interp_clean = clean[BBCPU_INTERP_C]
        if '#include "x86_sem.h"' not in interp_raw:
            findings.append(
                _finding("interp_missing_x86_sem_include", BBCPU_INTERP_C, "interp.c must include x86_sem.h.", "#928")
            )
        for helper in (
            "bb_x86_cc_eval(",
            "bb_x86_cc_of(",
            "bb_x86_string_width(",
            "bb_x86_is_string_mnemonic(",
        ):
            if helper not in interp_clean:
                findings.append(
                    _finding(
                        "interp_missing_shared_x86_helper",
                        BBCPU_INTERP_C,
                        f"interp.c must delegate to shared helper {helper[:-1]}.",
                        "#928",
                    )
                )
        if re.search(r"\bstatic\s+const\s+int\s+jcc\s*\[\s*16\s*\]", interp_clean):
            findings.append(
                _finding(
                    "interp_duplicate_cc_table",
                    BBCPU_INTERP_C,
                    "interp.c still carries duplicate jcc[16]/setcc[16]/cmovcc[16] tables.",
                    "#928",
                )
            )

    if BBCPU_CPU_C in clean:
        cpu_clean = clean[BBCPU_CPU_C]
        if "__attribute__((weak))" not in cpu_clean or "runtime_low_map" not in cpu_clean:
            findings.append(
                _finding("cpu_missing_weak_runtime_low_map", BBCPU_CPU_C, "cpu.c must provide weak runtime_low_map.", "#929")
            )

    status = "ok" if not findings and not missing_files else "findings"
    return {
        "tool": "check_wave82_84_imported_bbrecomp_bbcpu_dedup",
        "waves": [82, 83, 84],
        "issues": ["#928", "#929"],
        "status": status,
        "missing_files": missing_files,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 82-84 imported bbrecomp and bbcpu deduplication.")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"{report['tool']}: status={report['status']} findings={report['finding_count']}")
        for item in report["findings"]:
            print(f"  - [{item['rule']}] {item['file']}: {item['message']}")
    if args.strict and report["status"] != "ok":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
