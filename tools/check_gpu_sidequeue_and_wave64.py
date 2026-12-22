#!/usr/bin/env python3
"""Audit GPU BufferCache SideQueue duplication and Wave64 32-lane assumptions.

Wave Train 14, Wave 2 (Refs #967, #895).
Standard library only, strictly read-only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

BUFFER_CACHE_CPP = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
BUFFER_CACHE_H = "gpu/shadps4/video_core/buffer_cache/buffer_cache.h"
LOWER_WAVE64_CPP = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"

_SIDEQUEUE_SUBMIT_RE = re.compile(r"\bside\.queue\.submit\s*\(")
_DOWNLOAD_ON_SIDEQUEUE_SIG_RE = re.compile(
    r"\bDownloadOnSideQueue\s*\([^)]*\)\s*(?:const\s*)?(?:noexcept\s*)?\{"
)
_DEVICE_LOST_RE = re.compile(r"\b(?:eErrorDeviceLost|DeviceLost)\b")
_DEFER_GUEST_COPY_RE = re.compile(r"\bDeferGuestCopy\s*\(")
_DEFER_UNUSED_PARAM_RE = re.compile(r"\bbool\s+(?:guest_part|gated)\b")
_UPLOAD_COPIES_SIG_RE = re.compile(
    r"\bUploadCopies\s*\([^)]*\)\s*(?:const\s*)?(?:noexcept\s*)?\{"
)
_DEFERRED_UPLOADS_TOGGLE_RE = re.compile(r"\bBbToggle::DeferredUploads\b")

_WAVE64_NUM_THREADS_RE = re.compile(r"\bnum_threads\s*<=\s*32\b")
_WAVE64_IMM32_5_RE = re.compile(r"\bImm32\s*\(\s*5\s*\)")
_WAVE64_SHR_RE = re.compile(r"\bShiftRightLogical\b")
_WAVE64_IMM32_31_RE = re.compile(r"\bImm32\s*\(\s*(?:31|0x1f)\s*\)", re.IGNORECASE)
_WAVE64_BITWISE_AND_RE = re.compile(r"\bBitwiseAnd\b")
_WAVE64_LOAD_SHARED_RE = re.compile(r"\bLoadShared\s*\(\s*64\s*,\s*false\b")


def _read_text(path: Path) -> str:
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _strip_comments_and_strings(source: str, *, keep_strings: bool = False) -> str:
    """Strip C/C++/Rust // and nested /* ... */ comments (and optionally strings).

    Preserves exact string length and newlines so line numbers and byte offsets
    remain aligned with the original source. Handles C++ digit separators
    (1'000'000), C++ raw string literals (R"delim(...)delim"), Rust raw and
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
            # Do not treat C++ digit separators (e.g. 1'000'000) as char literals.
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
            # Otherwise leave alone (e.g. Rust lifetime 'a or 'static).
            out.append(ch)
            i += 1
            continue

        prev_is_ident = i > 0 and (source[i - 1].isalnum() or source[i - 1] == "_")

        # C++ raw string literal: R"delim(...)delim".
        if not prev_is_ident and ch == "R" and nxt == '"':
            paren_pos = source.find("(", i + 2)
            newline_pos = source.find("\n", i + 2)
            if paren_pos != -1 and (newline_pos == -1 or paren_pos < newline_pos):
                delim = source[i + 2 : paren_pos]
                if " " not in delim and "\t" not in delim and "\\" not in delim:
                    close_seq = f"){delim}\""
                    prefix_len = paren_pos + 1 - i
                    out.append(source[i : paren_pos + 1] if keep_strings else " " * prefix_len)
                    i = paren_pos + 1
                    while i < n:
                        if source.startswith(close_seq, i):
                            out.append(close_seq if keep_strings else " " * len(close_seq))
                            i += len(close_seq)
                            break
                        c = source[i]
                        out.append(c if (keep_strings or c == "\n") else " ")
                        i += 1
                    continue

        # Rust raw string literals: r"...", r#"..."#, br"...", br#"..."#.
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


def _find_matching_delim(text: str, open_idx: int, open_ch: str, close_ch: str) -> int:
    """Return index of matching close_ch for open_ch at open_idx, or -1."""
    depth = 0
    n = len(text)
    for idx in range(open_idx, n):
        ch = text[idx]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return idx
    return -1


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


def _check_sidequeue_submit(cleaned: str, rel_path: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    submits = list(_SIDEQUEUE_SUBMIT_RE.finditer(cleaned))
    dup_found = len(submits) >= 2

    download_missing_device_lost = False
    download_line = 0
    for sig in _DOWNLOAD_ON_SIDEQUEUE_SIG_RE.finditer(cleaned):
        brace_idx = cleaned.find("{", sig.start())
        if brace_idx == -1:
            continue
        end_idx = _find_matching_delim(cleaned, brace_idx, "{", "}")
        body = cleaned[brace_idx : end_idx + 1] if end_idx != -1 else cleaned[brace_idx:]
        if _SIDEQUEUE_SUBMIT_RE.search(body) and not _DEVICE_LOST_RE.search(body):
            download_missing_device_lost = True
            download_line = _line_number(cleaned, sig.start())
            break

    if dup_found:
        findings.append(
            _make_finding(
                rule="sidequeue_submit_duplication",
                rel_path=rel_path,
                line=_line_number(cleaned, submits[1].start()),
                issue="#967",
                message=(
                    f"Found {len(submits)} side.queue.submit( call sites; consolidate into a "
                    "single helper with eErrorDeviceLost handling."
                ),
            )
        )
    elif download_missing_device_lost:
        findings.append(
            _make_finding(
                rule="sidequeue_submit_duplication",
                rel_path=rel_path,
                line=download_line,
                issue="#967",
                message=(
                    "DownloadOnSideQueue calls side.queue.submit( without "
                    "eErrorDeviceLost / DeviceLost handling."
                ),
            )
        )
    return findings


def _check_defer_guest_copy(cleaned: str, rel_path: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for m in _DEFER_GUEST_COPY_RE.finditer(cleaned):
        open_paren = m.end() - 1
        close_paren = _find_matching_delim(cleaned, open_paren, "(", ")")
        if close_paren == -1:
            continue
        params = cleaned[open_paren + 1 : close_paren]
        param_match = _DEFER_UNUSED_PARAM_RE.search(params)
        if param_match:
            findings.append(
                _make_finding(
                    rule="defer_guest_copy_unused_params",
                    rel_path=rel_path,
                    line=_line_number(cleaned, m.start()),
                    issue="#967",
                    message=(
                        f"DeferGuestCopy declares unused parameter '{param_match.group(0)}'."
                    ),
                )
            )
            break
    return findings


def _check_redundant_deferred_uploads(cleaned: str, rel_path: str) -> list[dict[str, Any]]:
    search_text = cleaned
    offset = 0
    sig = _UPLOAD_COPIES_SIG_RE.search(cleaned)
    if sig is not None:
        brace_idx = cleaned.find("{", sig.start())
        if brace_idx != -1:
            end_idx = _find_matching_delim(cleaned, brace_idx, "{", "}")
            if end_idx != -1:
                search_text = cleaned[brace_idx : end_idx + 1]
                offset = brace_idx

    lines: list[int] = []
    seen_lines: set[int] = set()
    for m in _DEFERRED_UPLOADS_TOGGLE_RE.finditer(search_text):
        ln = _line_number(cleaned, offset + m.start())
        if ln not in seen_lines:
            seen_lines.add(ln)
            lines.append(ln)

    for idx in range(len(lines) - 1):
        if lines[idx + 1] - lines[idx] <= 25:
            return [
                _make_finding(
                    rule="redundant_deferred_uploads_check",
                    rel_path=rel_path,
                    line=lines[idx + 1],
                    issue="#967",
                    message=(
                        f"BbToggle::DeferredUploads checked on lines {lines[idx]} and "
                        f"{lines[idx + 1]} (within 25 lines)."
                    ),
                )
            ]
    return []


def _check_wave64(cleaned: str, rel_path: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    m_threads = _WAVE64_NUM_THREADS_RE.search(cleaned)
    if m_threads:
        findings.append(
            _make_finding(
                rule="wave64_hardcoded_32_lane",
                rel_path=rel_path,
                line=_line_number(cleaned, m_threads.start()),
                issue="#895",
                message="Hardcoded 32-lane check 'num_threads <= 32' in lower_wave64_pass.cpp.",
            )
        )
        return findings

    m_imm5 = _WAVE64_IMM32_5_RE.search(cleaned)
    if m_imm5 and _WAVE64_SHR_RE.search(cleaned):
        findings.append(
            _make_finding(
                rule="wave64_hardcoded_32_lane",
                rel_path=rel_path,
                line=_line_number(cleaned, m_imm5.start()),
                issue="#895",
                message="Hardcoded log2(32)=5 shift (Imm32(5) + ShiftRightLogical) in wave64 lowering.",
            )
        )
        return findings

    m_imm31 = _WAVE64_IMM32_31_RE.search(cleaned)
    if m_imm31 and _WAVE64_BITWISE_AND_RE.search(cleaned):
        findings.append(
            _make_finding(
                rule="wave64_hardcoded_32_lane",
                rel_path=rel_path,
                line=_line_number(cleaned, m_imm31.start()),
                issue="#895",
                message="Hardcoded 32-lane mask (Imm32(31/0x1f) + BitwiseAnd) in wave64 lowering.",
            )
        )
        return findings

    m_load = _WAVE64_LOAD_SHARED_RE.search(cleaned)
    if m_load:
        findings.append(
            _make_finding(
                rule="wave64_hardcoded_32_lane",
                rel_path=rel_path,
                line=_line_number(cleaned, m_load.start()),
                issue="#895",
                message="Hardcoded 32-lane shared load 'LoadShared(64, false' in wave64 lowering.",
            )
        )
        return findings

    return findings


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    bc_cpp_path = repo_root / BUFFER_CACHE_CPP
    if bc_cpp_path.is_file():
        bc_cpp_cleaned = _strip_comments_and_strings(_read_text(bc_cpp_path), keep_strings=False)
        findings.extend(_check_sidequeue_submit(bc_cpp_cleaned, BUFFER_CACHE_CPP))
        findings.extend(_check_defer_guest_copy(bc_cpp_cleaned, BUFFER_CACHE_CPP))
        findings.extend(_check_redundant_deferred_uploads(bc_cpp_cleaned, BUFFER_CACHE_CPP))
    else:
        missing_files.append(BUFFER_CACHE_CPP)

    bc_h_path = repo_root / BUFFER_CACHE_H
    if bc_h_path.is_file():
        bc_h_cleaned = _strip_comments_and_strings(_read_text(bc_h_path), keep_strings=False)
        findings.extend(_check_defer_guest_copy(bc_h_cleaned, BUFFER_CACHE_H))
    else:
        missing_files.append(BUFFER_CACHE_H)

    w64_path = repo_root / LOWER_WAVE64_CPP
    if w64_path.is_file():
        w64_cleaned = _strip_comments_and_strings(_read_text(w64_path), keep_strings=False)
        findings.extend(_check_wave64(w64_cleaned, LOWER_WAVE64_CPP))
    else:
        missing_files.append(LOWER_WAVE64_CPP)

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
        description="Audit GPU BufferCache SideQueue duplication and Wave64 32-lane assumptions."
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
