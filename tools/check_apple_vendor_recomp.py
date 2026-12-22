#!/usr/bin/env python3
"""Audit Apple vendored bbcpu and bloodborne-recomp duplication and iOS gates.

Wave Train 14, Wave 3 (Refs #929, #928).
Standard library only, strictly read-only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

STUB_FILES: tuple[str, ...] = (
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
    "tests/recomp/host.c",
    "tests/apple_nojit/backend_bbcpu.c",
)

ELF64_FILES: tuple[str, ...] = (
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
    "tests/recomp/host.c",
)

CORE_PREPARE_RS = "crates/core/src/prepare.rs"

CC_TABLE_FILES: tuple[str, ...] = (
    "apple/vendor/bbcpu/src/cpu/interp.c",
    "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
    "apple/vendor/bbcpu/src/cpu/record.c",
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
)

RECOMP_BUILD_RS = "crates/recomp/build.rs"

BB_LEFTOVER_FILES: tuple[str, ...] = (
    "apple/vendor/bbcpu/src/cpu/recomp.c",
    "apple/vendor/bbcpu/src/cpu/bbcpu_config.h",
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
)

_RUNTIME_LOW_MAP_CALL_RE = re.compile(r"\bruntime_low_map\s*\(")
_BB_IMAGE_BASE_RE = re.compile(r"\buint64_t\s+bb_image_base\b")
_EXTERN_PREFIX_RE = re.compile(r"\bextern\s+$")
_ELF64_DEF_RE = re.compile(
    r"\btypedef\s+struct[^{;]*\{[^}]*\}\s*Elf64_[EP]hdr\b|\bstruct\s+Elf64_[EP]hdr\s*\{",
    re.DOTALL,
)
_FN_LOAD_IMAGE_RE = re.compile(r"\bfn\s+load_image\b")
_CC_TABLE_RE = re.compile(r"\bcc_of\s*\(|\bjcc\s*\[\s*16\s*\]|\beval_cc\s*\(")
_JIT_ARM64_C_RE = re.compile(r'"jit_arm64\.c"')
_IOS_JIT_GATE_RE = re.compile(r"\b(?:CARGO_CFG_TARGET_OS|BB_NO_JIT|ios)\b")
_BB_LEFTOVER_RE = re.compile(r"\bhooked_\w+|\bBB_RECOMP_ANNOTATIONS\b|\bSickroom\b")


def _read_text(path: Path) -> str:
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _strip_comments_and_strings(source: str, *, keep_strings: bool = False) -> str:
    """Strip C/Rust // and nested /* ... */ comments (and optionally strings).

    Preserves exact string length and newlines so line numbers and offsets match
    the original source. Handles C++ digit separators (1'000'000), Rust raw and
    byte-raw strings (r"...", r#"..."#, br"...", br#"..."#), and char literals
    ('x', '\\x') without misparsing Rust lifetimes ('a, 'static).
    """
    out: list[str] = []
    n = len(source)
    i = 0
    block_depth = 0

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if block_depth > 0:
            if ch == "/" and nxt == "*":
                block_depth += 1
                out.append("  ")
                i += 2
            elif ch == "*" and nxt == "/":
                block_depth -= 1
                out.append("  ")
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
            continue

        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue

        if ch == "/" and nxt == "*":
            block_depth = 1
            out.append("  ")
            i += 2
            continue

        if ch == "'":
            if i > 0 and source[i - 1].isalnum():
                out.append(ch)
                i += 1
                continue
            if i + 2 < n and source[i + 1] != "\\" and source[i + 2] == "'":
                out.append(" " if source[i + 1] != "\n" else "\n")
                out.append("  ")
                i += 3
                continue
            if i + 3 < n and source[i + 1] == "\\" and source[i + 3] == "'":
                out.append("    ")
                i += 4
                continue
            out.append(ch)
            i += 1
            continue

        # Rust raw string literals: r"...", r#"..."#, br"...", br#"..."#.
        prev_is_ident = i > 0 and (source[i - 1].isalnum() or source[i - 1] == "_")
        raw_prefix = 0
        if not prev_is_ident:
            if ch == "r":
                raw_prefix = 1
            elif ch == "b" and nxt == "r":
                raw_prefix = 2
        if raw_prefix > 0:
            j = i + raw_prefix
            while j < n and source[j] == "#":
                j += 1
            if j < n and source[j] == '"':
                hashes = j - (i + raw_prefix)
                close_seq = '"' + ("#" * hashes)
                out.append(source[i : j + 1] if keep_strings else " " * (j + 1 - i))
                i = j + 1
                while i < n:
                    if source.startswith(close_seq, i):
                        out.append(close_seq if keep_strings else " " * len(close_seq))
                        i += len(close_seq)
                        break
                    c = source[i]
                    out.append(c if (keep_strings or c == "\n") else " ")
                    i += 1
                continue

        if ch == '"':
            out.append('"' if keep_strings else " ")
            i += 1
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n:
                    nxt_c = source[i + 1]
                    if keep_strings:
                        out.append(c)
                        out.append(nxt_c)
                    else:
                        out.append(" ")
                        out.append("\n" if nxt_c == "\n" else " ")
                    i += 2
                    continue
                if c == '"':
                    out.append('"' if keep_strings else " ")
                    i += 1
                    break
                out.append(c if (keep_strings or c == "\n") else " ")
                i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _find_matching_paren(text: str, open_idx: int) -> int:
    depth = 0
    for idx in range(open_idx, len(text)):
        ch = text[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return idx
    return -1


def _has_runtime_low_map_def(cleaned: str) -> int | None:
    """Return offset of a runtime_low_map(...) definition with a '{' body, or None."""
    n = len(cleaned)
    for m in _RUNTIME_LOW_MAP_CALL_RE.finditer(cleaned):
        close_paren = _find_matching_paren(cleaned, m.end() - 1)
        if close_paren == -1:
            continue
        k = close_paren + 1
        while k < n and cleaned[k].isspace():
            k += 1
        if k < n and cleaned[k] == "{":
            return m.start()
    return None


def _has_bb_image_base_def(cleaned: str) -> int | None:
    """Return offset of a non-extern uint64_t bb_image_base definition, or None."""
    for m in _BB_IMAGE_BASE_RE.finditer(cleaned):
        prefix_start = max(0, m.start() - 32)
        prefix = cleaned[prefix_start : m.start()]
        if _EXTERN_PREFIX_RE.search(prefix):
            continue
        return m.start()
    return None


def _make_finding(
    rule: str,
    rel_path: str,
    line: int,
    message: str,
    issue: str,
) -> dict[str, Any]:
    return {
        "rule": rule,
        "file": rel_path,
        "line": line,
        "issue": issue,
        "message": message,
    }


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []
    seen_missing: set[str] = set()
    raw_cache: dict[str, str] = {}
    code_cache: dict[str, str] = {}
    code_with_strings_cache: dict[str, str] = {}

    def _load(rel: str) -> bool:
        if rel in raw_cache:
            return True
        path = repo_root / rel
        if not path.is_file():
            if rel not in seen_missing:
                seen_missing.add(rel)
                missing_files.append(rel)
            return False
        raw = _read_text(path)
        raw_cache[rel] = raw
        code_cache[rel] = _strip_comments_and_strings(raw, keep_strings=False)
        code_with_strings_cache[rel] = _strip_comments_and_strings(raw, keep_strings=True)
        return True

    # 1. duplicate_runtime_low_map_stubs (#929 Finding 1)
    low_map_defs: list[tuple[str, int]] = []
    image_base_defs: list[tuple[str, int]] = []
    for rel in STUB_FILES:
        if not _load(rel):
            continue
        cleaned = code_cache[rel]
        lm_off = _has_runtime_low_map_def(cleaned)
        if lm_off is not None:
            low_map_defs.append((rel, _line_number(cleaned, lm_off)))
        ib_off = _has_bb_image_base_def(cleaned)
        if ib_off is not None:
            image_base_defs.append((rel, _line_number(cleaned, ib_off)))

    if len(low_map_defs) >= 2:
        files_str = ", ".join(p for p, _ in low_map_defs)
        findings.append(
            _make_finding(
                rule="duplicate_runtime_low_map_stubs",
                rel_path=low_map_defs[0][0],
                line=low_map_defs[0][1],
                issue="#929",
                message=(
                    f"runtime_low_map defined in {len(low_map_defs)} files: {files_str}."
                ),
            )
        )
    elif len(image_base_defs) >= 2:
        files_str = ", ".join(p for p, _ in image_base_defs)
        findings.append(
            _make_finding(
                rule="duplicate_runtime_low_map_stubs",
                rel_path=image_base_defs[0][0],
                line=image_base_defs[0][1],
                issue="#929",
                message=(
                    f"Non-extern uint64_t bb_image_base defined in {len(image_base_defs)} "
                    f"files: {files_str}."
                ),
            )
        )

    # 2. duplicate_elf64_parsers (#929 Finding 2)
    elf_defs: list[tuple[str, int]] = []
    for rel in ELF64_FILES:
        if not _load(rel):
            continue
        cleaned = code_cache[rel]
        m = _ELF64_DEF_RE.search(cleaned)
        if m is not None:
            elf_defs.append((rel, _line_number(cleaned, m.start())))

    has_rust_load_image = False
    if _load(CORE_PREPARE_RS):
        if _FN_LOAD_IMAGE_RE.search(code_cache[CORE_PREPARE_RS]):
            has_rust_load_image = True

    if len(elf_defs) >= 2 or (len(elf_defs) >= 1 and has_rust_load_image):
        files_str = ", ".join(p for p, _ in elf_defs)
        detail = (
            f"Local Elf64_Ehdr/Elf64_Phdr definitions in {len(elf_defs)} C files ({files_str})"
        )
        if has_rust_load_image:
            detail += f" alongside {CORE_PREPARE_RS} fn load_image"
        findings.append(
            _make_finding(
                rule="duplicate_elf64_parsers",
                rel_path=elf_defs[0][0],
                line=elf_defs[0][1],
                issue="#929",
                message=f"{detail}.",
            )
        )

    # 3. duplicate_x86_cc_tables (#928 Finding 1)
    cc_defs: list[tuple[str, int]] = []
    for rel in CC_TABLE_FILES:
        if not _load(rel):
            continue
        cleaned = code_cache[rel]
        m = _CC_TABLE_RE.search(cleaned)
        if m is not None:
            cc_defs.append((rel, _line_number(cleaned, m.start())))

    if len(cc_defs) >= 2:
        files_str = ", ".join(p for p, _ in cc_defs)
        findings.append(
            _make_finding(
                rule="duplicate_x86_cc_tables",
                rel_path=cc_defs[0][0],
                line=cc_defs[0][1],
                issue="#928",
                message=(
                    f"x86 condition-code helper/table defined in {len(cc_defs)} files: "
                    f"{files_str}."
                ),
            )
        )

    # 4. ios_unconditional_jit_and_bb_hooks (#928 Finding 2)
    ios_hook_reasons: list[tuple[str, int, str]] = []
    if _load(RECOMP_BUILD_RS):
        build_rs_text = code_with_strings_cache[RECOMP_BUILD_RS]
        m_jit = _JIT_ARM64_C_RE.search(build_rs_text)
        if m_jit is not None and _IOS_JIT_GATE_RE.search(build_rs_text) is None:
            ios_hook_reasons.append(
                (
                    RECOMP_BUILD_RS,
                    _line_number(build_rs_text, m_jit.start()),
                    '"jit_arm64.c" compiled without iOS/CARGO_CFG_TARGET_OS/BB_NO_JIT gate',
                )
            )

    for rel in BB_LEFTOVER_FILES:
        if not _load(rel):
            continue
        text_ws = code_with_strings_cache[rel]
        m_bb = _BB_LEFTOVER_RE.search(text_ws)
        if m_bb is not None:
            ios_hook_reasons.append(
                (
                    rel,
                    _line_number(text_ws, m_bb.start()),
                    f"Bloodborne-specific leftover '{m_bb.group(0)}'",
                )
            )

    if ios_hook_reasons:
        first_file, first_line, _ = ios_hook_reasons[0]
        summary_msg = "; ".join(f"{f}:{ln} ({reason})" for f, ln, reason in ios_hook_reasons)
        findings.append(
            _make_finding(
                rule="ios_unconditional_jit_and_bb_hooks",
                rel_path=first_file,
                line=first_line,
                issue="#928",
                message=summary_msg,
            )
        )

    by_rule: dict[str, int] = {}
    for item in findings:
        rule = str(item["rule"])
        by_rule[rule] = by_rule.get(rule, 0) + 1

    total = len(findings)
    return {
        "findings": findings,
        "missing_files": missing_files,
        "summary": {
            "total": total,
            "by_rule": by_rule,
        },
        "total_findings": total,
    }


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Apple vendored bbcpu and bloodborne-recomp duplication and iOS gates."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        default=".",
        help="Path to the repository root (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 if any findings are reported.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    repo_root = Path(args.repo_root)
    if not repo_root.exists() or not repo_root.is_dir():
        print(
            f"error: repo root does not exist or is not a directory: {args.repo_root}",
            file=sys.stderr,
        )
        return 2

    report = audit_repo(repo_root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Total findings: {report['total_findings']}")
        for item in report["findings"]:
            print(
                f"[{item['rule']}] {item['file']}:{item['line']} "
                f"({item['issue']}): {item['message']}"
            )
        if report["missing_files"]:
            print(f"Missing optional files: {', '.join(report['missing_files'])}")

    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
