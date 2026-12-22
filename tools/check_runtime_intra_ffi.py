#!/usr/bin/env python3
"""Audit crates/runtime for intra-crate extern "C" FFI roundtrips and AppContent/ABI boundaries.

Wave 3 roadmap architecture audit (Refs #959).
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_FILE_IO_SYMS: tuple[str, ...] = (
    "runtime_file_open",
    "runtime_file_read",
    "runtime_file_close",
)
_APP_CONTENT_FNS: tuple[str, ...] = (
    "sceAppContentAddcontMount",
    "sceAppContentAddcontEnqueueDownload",
    "sceAppContentDownloadDataGetAvailableSpaceKb",
)
_DUPLICATE_LOADER_FNS: tuple[str, ...] = ("resolve_chain", "report_modules")

_EXTERN_C_BLOCK_RE = re.compile(r'\bextern\s+"C"\s*\{')
_FILE_IO_RE = re.compile(r"\b(?:runtime_file_open|runtime_file_read|runtime_file_close)\b")
_FILE_IO_CALL_RE = re.compile(r"\b(?:runtime_file_open|runtime_file_read|runtime_file_close)\s*\(")
_SAVEDATA_PICK_CALL_RE = re.compile(r"\bruntime_savedata_pick\s*\(")
_TROPHY_INDIRECTION_RE = re.compile(r"\b(?:type\s+UserDirFn|fn\s+runtime_trophy_bind)\b")
_NDGI_SET_RE = re.compile(r"\bruntime_ndgi_set\b")
_EXTERN_C_NDGI_FN_RE = re.compile(r'\bextern\s+"C"\s+(?:unsafe\s+)?fn\s+runtime_ndgi_set\b')
_BENCHMARK_PAD_CALL_RE = re.compile(r"\buncharted_benchmark_pad\s*\(")
_APP_CONTENT_DEF_RE = re.compile(
    r"\bfn\s+(sceAppContentAddcontMount|sceAppContentAddcontEnqueueDownload|sceAppContentDownloadDataGetAvailableSpaceKb)\b"
)
_INVITATION_TERM_RE = re.compile(r"\bfn\s+invitation_term\b")
_DIALOGS_RE = re.compile(r"\bDIALOGS\b")
_DIALOG_TERM_CALL_RE = re.compile(r"\bdialog_term\s*\(")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _strip_rust_preserve_offsets(source: str, *, keep_strings: bool) -> str:
    """Strip Rust // and nested /* ... */ comments, char literals, and optionally string interiors.

    Every stripped character other than '\\n' is replaced with ' ' so character offsets
    and 1-based line numbers remain identical to the original source.
    Lifetimes ('a, 'static) are preserved intact.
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
            # Skip char literals ('x', '\\x') without touching Rust lifetimes ('a, 'static).
            if i + 2 < n and source[i + 1] != "\\" and source[i + 2] == "'":
                out.append("\n" if source[i + 1] == "\n" else " ")
                out.append("  ")
                i += 3
                continue
            if i + 3 < n and source[i + 1] == "\\" and source[i + 3] == "'":
                out.append("    ")
                i += 4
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
                if keep_strings:
                    out.append(source[i : j + 1])
                else:
                    out.append(" " * (j + 1 - i))
                i = j + 1
                while i < n:
                    if source.startswith(close_seq, i):
                        if keep_strings:
                            out.append(close_seq)
                        else:
                            out.append(" " * len(close_seq))
                        i += len(close_seq)
                        break
                    c = source[i]
                    if keep_strings or c == "\n":
                        out.append(c)
                    else:
                        out.append(" ")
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
                if keep_strings or c == "\n":
                    out.append(c)
                else:
                    out.append(" ")
                i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _find_extern_c_blocks(keep_strings: str, code_only: str) -> list[tuple[int, int]]:
    """Return list of (body_start, body_end) spans for extern \"C\" { ... } blocks."""
    blocks: list[tuple[int, int]] = []
    n = len(code_only)
    for match in _EXTERN_C_BLOCK_RE.finditer(keep_strings):
        open_brace = match.end() - 1
        depth = 1
        i = open_brace + 1
        while i < n and depth > 0:
            ch = code_only[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            i += 1
        blocks.append((open_brace + 1, i - 1))
    return blocks


def _extract_brace_span(code_only: str, start_pos: int) -> tuple[int, int] | None:
    n = len(code_only)
    i = start_pos
    paren_depth = 0
    while i < n:
        ch = code_only[i]
        if ch == "(":
            paren_depth += 1
        elif ch == ")" and paren_depth > 0:
            paren_depth -= 1
        elif ch == ";" and paren_depth == 0:
            return None
        elif ch == "{":
            break
        i += 1
    else:
        return None

    body_start = i + 1
    depth = 1
    i = body_start
    while i < n and depth > 0:
        ch = code_only[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return (body_start, i - 1)


def _finding(
    finding_id: str, category: str, rel_file: str, line: int, detail: str
) -> dict[str, Any]:
    return {
        "id": finding_id,
        "category": category,
        "file": rel_file.replace("\\", "/"),
        "line": line,
        "detail": detail,
    }


def _check_services(
    repo_root: Path, findings: list[dict[str, Any]], missing: list[str]
) -> None:
    rel = "crates/runtime/src/services.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    raw = _read_text(path)
    keep_strings = _strip_rust_preserve_offsets(raw, keep_strings=True)
    code_only = _strip_rust_preserve_offsets(raw, keep_strings=False)

    # 1a. services_extern_c_file_io
    blocks = _find_extern_c_blocks(keep_strings, code_only)
    file_io_line: int | None = None
    file_io_syms: set[str] = set()
    for b_start, b_end in blocks:
        for m in _FILE_IO_RE.finditer(code_only, b_start, b_end):
            file_io_syms.add(m.group(0))
            if file_io_line is None:
                file_io_line = _line_number(raw, m.start())
    for m in _FILE_IO_CALL_RE.finditer(code_only):
        sym = m.group(0).split("(", 1)[0].strip()
        if sym in _FILE_IO_SYMS:
            file_io_syms.add(sym)
            if file_io_line is None:
                file_io_line = _line_number(raw, m.start())
    if file_io_line is not None:
        findings.append(
            _finding(
                "services_extern_c_file_io",
                "intra_ffi",
                rel,
                file_io_line,
                f"Intra-crate extern \"C\" file I/O reference(s): {', '.join(sorted(file_io_syms))}.",
            )
        )

    # 1b. services_savedata_c_entry
    pick_match = _SAVEDATA_PICK_CALL_RE.search(code_only)
    if pick_match:
        findings.append(
            _finding(
                "services_savedata_c_entry",
                "intra_ffi",
                rel,
                _line_number(raw, pick_match.start()),
                "Calls C entry runtime_savedata_pick(...) from within runtime services.",
            )
        )

    # 2a. services_split_app_content
    found_ac: list[str] = []
    first_ac_line: int | None = None
    for m in _APP_CONTENT_DEF_RE.finditer(code_only):
        fn_name = m.group(1)
        if fn_name not in found_ac:
            found_ac.append(fn_name)
        if first_ac_line is None:
            first_ac_line = _line_number(raw, m.start())
    if first_ac_line is not None:
        findings.append(
            _finding(
                "services_split_app_content",
                "boundary_duplication",
                rel,
                first_ac_line,
                f"AppContent function(s) defined in services.rs instead of content.rs: {', '.join(found_ac)}.",
            )
        )

    # 2b. services_invitation_term_direct_mutation
    inv_match = _INVITATION_TERM_RE.search(code_only)
    if inv_match:
        span = _extract_brace_span(code_only, inv_match.end())
        if span is not None:
            body_start, body_end = span
            body = code_only[body_start:body_end]
            dlg_match = _DIALOGS_RE.search(body)
            if dlg_match and not _DIALOG_TERM_CALL_RE.search(body):
                line = _line_number(raw, body_start + dlg_match.start())
                findings.append(
                    _finding(
                        "services_invitation_term_direct_mutation",
                        "boundary_duplication",
                        rel,
                        line,
                        "fn invitation_term mutates DIALOGS directly without calling dialog_term(.",
                    )
                )


def _check_trophy(
    repo_root: Path, findings: list[dict[str, Any]], missing: list[str]
) -> None:
    rel = "crates/runtime/src/trophy.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    raw = _read_text(path)
    code_only = _strip_rust_preserve_offsets(raw, keep_strings=False)
    m = _TROPHY_INDIRECTION_RE.search(code_only)
    if m:
        findings.append(
            _finding(
                "trophy_user_dir_fn_indirection",
                "intra_ffi",
                rel,
                _line_number(raw, m.start()),
                f"Found intra-crate callback indirection ({m.group(0).strip()}).",
            )
        )


def _check_pad_hooks(
    repo_root: Path, findings: list[dict[str, Any]], missing: list[str]
) -> None:
    rel = "crates/runtime/src/pad/hooks.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    raw = _read_text(path)
    keep_strings = _strip_rust_preserve_offsets(raw, keep_strings=True)
    code_only = _strip_rust_preserve_offsets(raw, keep_strings=False)

    blocks = _find_extern_c_blocks(keep_strings, code_only)
    for b_start, b_end in blocks:
        m = _NDGI_SET_RE.search(code_only, b_start, b_end)
        if m:
            findings.append(
                _finding(
                    "pad_hooks_extern_c_ndgi",
                    "intra_ffi",
                    rel,
                    _line_number(raw, m.start()),
                    "runtime_ndgi_set declared/used inside extern \"C\" block.",
                )
            )
            return

    direct = _EXTERN_C_NDGI_FN_RE.search(keep_strings)
    if direct:
        findings.append(
            _finding(
                "pad_hooks_extern_c_ndgi",
                "intra_ffi",
                rel,
                _line_number(raw, direct.start()),
                "runtime_ndgi_set exposed via extern \"C\" fn signature.",
            )
        )


def _check_pad_host(
    repo_root: Path, findings: list[dict[str, Any]], missing: list[str]
) -> None:
    rel = "crates/runtime/src/pad/host.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    raw = _read_text(path)
    code_only = _strip_rust_preserve_offsets(raw, keep_strings=False)
    m = _BENCHMARK_PAD_CALL_RE.search(code_only)
    if m:
        findings.append(
            _finding(
                "pad_host_benchmark_c_entry",
                "intra_ffi",
                rel,
                _line_number(raw, m.start()),
                "Calls C entry uncharted_benchmark_pad(...) from pad host module.",
            )
        )


def _check_abi_host(
    repo_root: Path, findings: list[dict[str, Any]], missing: list[str]
) -> None:
    rel = "crates/runtime/src/abi/host.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    raw = _read_text(path)
    code_only = _strip_rust_preserve_offsets(raw, keep_strings=False)

    dups: list[str] = []
    first_dup_line: int | None = None
    for fn_name in _DUPLICATE_LOADER_FNS:
        matches = list(re.finditer(rf"\bfn\s+{re.escape(fn_name)}\b", code_only))
        if len(matches) > 1:
            dups.append(f"{fn_name} ({len(matches)} defs)")
            dup_line = _line_number(raw, matches[1].start())
            if first_dup_line is None or dup_line < first_dup_line:
                first_dup_line = dup_line

    if first_dup_line is not None:
        findings.append(
            _finding(
                "abi_host_duplicate_loader_fns",
                "boundary_duplication",
                rel,
                first_dup_line,
                f"Duplicate loader function definition(s): {', '.join(dups)}.",
            )
        )


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    _check_services(repo_root, findings, missing_files)
    _check_trophy(repo_root, findings, missing_files)
    _check_pad_hooks(repo_root, findings, missing_files)
    _check_pad_host(repo_root, findings, missing_files)
    _check_abi_host(repo_root, findings, missing_files)

    intra_ffi_count = sum(1 for f in findings if f["category"] == "intra_ffi")
    boundary_count = sum(1 for f in findings if f["category"] == "boundary_duplication")

    return {
        "findings": findings,
        "missing_files": missing_files,
        "counts": {
            "intra_ffi": intra_ffi_count,
            "boundary_duplication": boundary_count,
        },
        "total_findings": len(findings),
    }


def _format_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(
        f"Runtime Intra-Crate FFI & Boundary Audit: {report['total_findings']} finding(s) "
        f"(intra_ffi={report['counts']['intra_ffi']}, "
        f"boundary_duplication={report['counts']['boundary_duplication']})"
    )
    for finding in report["findings"]:
        lines.append(
            f"- [{finding['category']}] {finding['id']} ({finding['file']}:{finding['line']}): {finding['detail']}"
        )
    if report["missing_files"]:
        lines.append(
            f"Missing optional files ({len(report['missing_files'])}): "
            + ", ".join(report["missing_files"])
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description='Audit crates/runtime for intra-crate extern "C" FFI roundtrips and AppContent/ABI duplication.'
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        type=Path,
        default=default_root,
        help="Path to repository root (default: parent of tools/).",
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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_report(report))
    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
