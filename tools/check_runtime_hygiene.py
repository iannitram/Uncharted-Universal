#!/usr/bin/env python3
"""Audit crates/runtime/src for stale deleted-file references and split ERRNO TLS.

Wave 4 roadmap hygiene check (Refs #830, #953).
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

STALE_TOKENS: tuple[str, ...] = (
    "scripts/patches.py",
    "scripts/trophies.py",
    "scripts/benchmark.py",
    "runtime_thread.c",
    "compat_win.c",
    "runtime_services.c",
)

_RUNTIME_ERRNO_FN_RE = re.compile(r'\bextern\s+"C"\s+fn\s+runtime_errno\b')
_THREAD_LOCAL_START_RE = re.compile(r"\bthread_local!\s*\{")
_STATIC_ERRNO_RE = re.compile(r"\bstatic\s+ERRNO\b")
_ERROR_BASE_RE = re.compile(r"\b0x8002_?0000\b", re.IGNORECASE)


def _strip_rust_comments(source: str) -> str:
    """Strip Rust // and nested /* ... */ comments while preserving newlines."""
    out: list[str] = []
    n = len(source)
    i = 0
    in_string = False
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

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_string = False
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
            # Avoid treating char literals like '"', '\'', '{', '}' as string delimiters.
            # Lifetimes such as 'a or 'static do not have a closing quote at i+2/i+3.
            if i + 2 < n and source[i + 1] != "\\" and source[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            if i + 3 < n and source[i + 1] == "\\" and source[i + 3] == "'":
                out.append("    ")
                i += 4
                continue

        # Handle Rust raw string literals: r"...", r#"..."#, r##"..."##.
        if ch == "r" and (i == 0 or not (source[i - 1].isalnum() or source[i - 1] == "_")):
            j = i + 1
            while j < n and source[j] == "#":
                j += 1
            if j < n and source[j] == '"':
                hashes = j - (i + 1)
                close_seq = '"' + ("#" * hashes)
                out.append(source[i : j + 1])
                i = j + 1
                while i < n:
                    if source.startswith(close_seq, i):
                        out.append(close_seq)
                        i += len(close_seq)
                        break
                    out.append(source[i])
                    i += 1
                continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _find_matching_brace(text: str, open_idx: int) -> int:
    """Return index of matching '}' for '{' at open_idx, or -1 if unmatched."""
    depth = 0
    n = len(text)
    in_string = False
    i = open_idx
    while i < n:
        ch = text[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "'":
            if i + 2 < n and text[i + 1] != "\\" and text[i + 2] == "'":
                i += 3
                continue
            if i + 3 < n and text[i + 1] == "\\" and text[i + 3] == "'":
                i += 4
                continue
        if ch == "r" and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")):
            j = i + 1
            while j < n and text[j] == "#":
                j += 1
            if j < n and text[j] == '"':
                hashes = j - (i + 1)
                close_seq = '"' + ("#" * hashes)
                i = j + 1
                while i < n:
                    if text.startswith(close_seq, i):
                        i += len(close_seq)
                        break
                    i += 1
                continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _scan_file(
    path: Path,
    root: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan a single Rust source file for stale refs, ERRNO TLS defs, and error base literals."""
    rel = path.relative_to(root).as_posix()
    raw_text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    raw_lines = raw_text.split("\n")

    stale_refs: list[dict[str, Any]] = []
    for line_no, line in enumerate(raw_lines, start=1):
        for token in STALE_TOKENS:
            if token in line:
                stale_refs.append(
                    {
                        "file": rel,
                        "line": line_no,
                        "token": token,
                        "snippet": line.strip(),
                    }
                )

    stripped_text = _strip_rust_comments(raw_text)
    stripped_lines = stripped_text.split("\n")

    errno_tls_defs: list[dict[str, Any]] = []
    error_base_sites: list[dict[str, Any]] = []

    for line_no, stripped_line in enumerate(stripped_lines, start=1):
        raw_snippet = raw_lines[line_no - 1].strip()
        if _RUNTIME_ERRNO_FN_RE.search(stripped_line):
            errno_tls_defs.append(
                {
                    "file": rel,
                    "line": line_no,
                    "kind": "runtime_errno_fn",
                    "snippet": raw_snippet,
                }
            )
        if _ERROR_BASE_RE.search(stripped_line):
            error_base_sites.append(
                {
                    "file": rel,
                    "line": line_no,
                    "snippet": raw_snippet,
                }
            )

    for match in _THREAD_LOCAL_START_RE.finditer(stripped_text):
        open_idx = stripped_text.find("{", match.start())
        if open_idx == -1:
            continue
        close_idx = _find_matching_brace(stripped_text, open_idx)
        body = (
            stripped_text[open_idx : close_idx + 1]
            if close_idx != -1
            else stripped_text[open_idx:]
        )
        if _STATIC_ERRNO_RE.search(body):
            line_no = stripped_text.count("\n", 0, match.start()) + 1
            errno_tls_defs.append(
                {
                    "file": rel,
                    "line": line_no,
                    "kind": "thread_local_errno",
                    "snippet": raw_lines[line_no - 1].strip(),
                }
            )

    return stale_refs, errno_tls_defs, error_base_sites


def audit_runtime_hygiene(root: Path) -> dict[str, Any]:
    """Run all runtime hygiene checks under root/crates/runtime/src."""
    runtime_src = root / "crates" / "runtime" / "src"
    stale_refs: list[dict[str, Any]] = []
    errno_tls_defs: list[dict[str, Any]] = []
    error_base_sites: list[dict[str, Any]] = []

    if runtime_src.is_dir():
        for rs_file in sorted(runtime_src.rglob("*.rs")):
            if not rs_file.is_file():
                continue
            s_refs, e_defs, err_sites = _scan_file(rs_file, root)
            stale_refs.extend(s_refs)
            errno_tls_defs.extend(e_defs)
            error_base_sites.extend(err_sites)

    split_errno_tls = len({d["file"] for d in errno_tls_defs}) > 1
    total_findings = len(stale_refs) + (1 if split_errno_tls else 0)

    return {
        "stale_refs": stale_refs,
        "errno_tls_defs": errno_tls_defs,
        "error_base_sites": error_base_sites,
        "split_errno_tls": split_errno_tls,
        "total_findings": total_findings,
    }


def _format_report(result: dict[str, Any]) -> str:
    """Format a concise human-readable audit summary."""
    lines: list[str] = [
        "Runtime Hygiene Audit (Refs #830, #953)",
        f"  Stale deleted-file references: {len(result['stale_refs'])}",
        f"  ERRNO TLS definitions:         {len(result['errno_tls_defs'])}",
        f"  Split ERRNO TLS across files:  {result['split_errno_tls']}",
        f"  0x8002_0000 error base sites:  {len(result['error_base_sites'])}",
        f"  Total findings:                {result['total_findings']}",
    ]
    for item in result["stale_refs"]:
        lines.append(
            f"  [stale] {item['file']}:{item['line']} ({item['token']}): {item['snippet']}"
        )
    for item in result["errno_tls_defs"]:
        lines.append(
            f"  [errno] {item['file']}:{item['line']} ({item['kind']}): {item['snippet']}"
        )
    for item in result["error_base_sites"]:
        lines.append(
            f"  [error-base] {item['file']}:{item['line']}: {item['snippet']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit crates/runtime/src for stale file references and split ERRNO TLS."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (default: parent of tools/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit findings as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if stale_refs is non-empty or split_errno_tls is True.",
    )
    args = parser.parse_args(argv)

    result = audit_runtime_hygiene(args.root.resolve())

    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(_format_report(result))

    if args.strict and (len(result["stale_refs"]) > 0 or result["split_errno_tls"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
