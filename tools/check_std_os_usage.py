#!/usr/bin/env python3
"""std::os::* portability rule auditor (Refs #827).

Scans Rust source trees:
  - crates/core/src/**/*.rs
  - crates/runtime/src/**/*.rs
  - app/src/**/*.rs
  - crates/recomp/src/**/*.rs

Strips `//` line comments, `/* ... */` block comments, and double-quoted string
literals while preserving line numbers, then classifies each `std::os::` hit:
  - allowed_core_os: path contains `platform` or `steam` as a segment/stem, OR
    equals `crates/runtime/src/os.rs`, OR starts with `crates/runtime/src/os/`.
  - known_runtime_host_io: `crates/runtime/src/file.rs`,
    `crates/runtime/src/file/tests.rs`, `crates/runtime/src/trophy.rs`,
    `crates/runtime/src/benchmark.rs`.
  - apple_only_exception: `crates/recomp/src/guard.rs`.
  - unexpected_violations: everything else.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCAN_DIRS: tuple[str, ...] = (
    "crates/core/src",
    "crates/runtime/src",
    "app/src",
    "crates/recomp/src",
)

KNOWN_RUNTIME_HOST_IO: frozenset[str] = frozenset(
    {
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/tests.rs",
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/benchmark.rs",
    }
)

APPLE_ONLY_EXCEPTIONS: frozenset[str] = frozenset(
    {
        "crates/recomp/src/guard.rs",
    }
)

_STD_OS_RE = re.compile(r"\bstd::os::")


def _strip_comments_and_strings(source: str) -> str:
    """Replace comments and double-quoted string literals with spaces, preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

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
            while i < n and block_depth > 0:
                c = source[i]
                c_next = source[i + 1] if i + 1 < n else ""
                if c == "/" and c_next == "*":
                    block_depth += 1
                    out.append("  ")
                    i += 2
                    continue
                if c == "*" and c_next == "/":
                    block_depth -= 1
                    out.append("  ")
                    i += 2
                    continue
                out.append("\n" if c == "\n" else " ")
                i += 1
            continue

        # Handle Rust char literals such as '"' or '\'' so they do not open strings.
        # Lifetimes such as 'a or 'static do not have a closing quote at i+2/i+3.
        if ch == "'":
            if i + 2 < n and source[i + 1] != "\\" and source[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            if i + 3 < n and source[i + 1] == "\\" and source[i + 3] == "'":
                out.append("    ")
                i += 4
                continue

        # Handle Rust raw string literals: r"...", r#"..."#, r##"..."## (and br/cr prefixes).
        if ch == "r" and (i == 0 or not (source[i - 1].isalnum() or source[i - 1] == "_")):
            j = i + 1
            while j < n and source[j] == "#":
                j += 1
            if j < n and source[j] == '"':
                hashes = j - (i + 1)
                close_seq = '"' + ("#" * hashes)
                out.append(" " * (j - i + 1))
                i = j + 1
                while i < n:
                    if source.startswith(close_seq, i):
                        out.append(" " * len(close_seq))
                        i += len(close_seq)
                        break
                    out.append("\n" if source[i] == "\n" else " ")
                    i += 1
                continue

        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n:
                    out.append(" ")
                    out.append("\n" if source[i + 1] == "\n" else " ")
                    i += 2
                    continue
                if c == '"':
                    out.append(" ")
                    i += 1
                    break
                out.append("\n" if c == "\n" else " ")
                i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _normalize_rel_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix().replace("\\", "/")


def _classify_path(rel_path: str) -> str:
    parts = rel_path.split("/")
    stem = Path(rel_path).stem
    if (
        "platform" in parts
        or "steam" in parts
        or stem in {"platform", "steam"}
        or rel_path == "crates/runtime/src/os.rs"
        or rel_path.startswith("crates/runtime/src/os/")
    ):
        return "allowed_core_os"
    if rel_path in KNOWN_RUNTIME_HOST_IO:
        return "known_runtime_host_io"
    if rel_path in APPLE_ONLY_EXCEPTIONS:
        return "apple_only_exception"
    return "unexpected_violations"


def scan_repo(root: Path) -> dict[str, Any]:
    allowed_count = 0
    known_host_io: list[dict[str, Any]] = []
    apple_only_exception: list[dict[str, Any]] = []
    unexpected_violations: list[dict[str, Any]] = []

    for rel_dir in SCAN_DIRS:
        scan_dir = root / rel_dir
        if not scan_dir.is_dir():
            continue
        for rs_file in sorted(scan_dir.rglob("*.rs")):
            if not rs_file.is_file():
                continue
            rel_path = _normalize_rel_path(rs_file, root)
            raw = rs_file.read_text(encoding="utf-8").replace("\r\n", "\n")
            orig_lines = raw.split("\n")
            stripped = _strip_comments_and_strings(raw)
            bucket = _classify_path(rel_path)

            for match in _STD_OS_RE.finditer(stripped):
                line_num = stripped.count("\n", 0, match.start()) + 1
                snippet = orig_lines[line_num - 1].strip() if 1 <= line_num <= len(orig_lines) else ""
                entry = {"file": rel_path, "line": line_num, "snippet": snippet}
                if bucket == "allowed_core_os":
                    allowed_count += 1
                elif bucket == "known_runtime_host_io":
                    known_host_io.append(entry)
                elif bucket == "apple_only_exception":
                    apple_only_exception.append(entry)
                else:
                    unexpected_violations.append(entry)

    total_findings = len(known_host_io) + len(apple_only_exception) + len(unexpected_violations)
    return {
        "allowed_count": allowed_count,
        "known_host_io": known_host_io,
        "apple_only_exception": apple_only_exception,
        "unexpected_violations": unexpected_violations,
        "total_findings": total_findings,
    }


def _format_report(report: dict[str, Any]) -> str:
    lines = ["=== std::os::* Portability Audit (Refs #827) ==="]
    lines.append(f"Allowed core/os references: {report['allowed_count']}")
    lines.append(f"Known runtime host-I/O sites: {len(report['known_host_io'])}")
    for item in report["known_host_io"]:
        lines.append(f"  - {item['file']}:{item['line']}: {item['snippet']}")
    lines.append(f"Apple-only exceptions: {len(report['apple_only_exception'])}")
    for item in report["apple_only_exception"]:
        lines.append(f"  - {item['file']}:{item['line']}: {item['snippet']}")
    lines.append(f"Unexpected violations: {len(report['unexpected_violations'])}")
    for item in report["unexpected_violations"]:
        lines.append(f"  - {item['file']}:{item['line']}: {item['snippet']}")
    lines.append(f"Total findings: {report['total_findings']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit std::os::* usage across core, runtime, app, and recomp crates."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (defaults to parent of tools/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 if unexpected violations are found.",
    )
    parser.add_argument(
        "--include-known",
        action="store_true",
        help="With --strict, also fail if known runtime host-I/O references exist.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    report = scan_repo(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_report(report))

    if args.strict:
        if report["unexpected_violations"]:
            return 1
        if args.include_known and report["known_host_io"]:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
