#!/usr/bin/env python3
"""Read-only auditor for Windows runtime packaging (#639) and target triples (#641)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TARGET_TRIPLE = "x86_64-pc-windows-gnullvm"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _strip_shell_comments(text: str) -> str:
    """Strip unquoted `# ...` shell comments while preserving newlines."""
    out: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_single:
            out.append(ch)
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            out.append(ch)
            out.append(text[i + 1])
            i += 2
            continue
        if ch == "'":
            in_single = True
            out.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            out.append(ch)
            i += 1
            continue
        if ch == "#":
            prev = text[i - 1] if i > 0 else "\n"
            if prev in (" ", "\t", "\n", ";", "&", "|", "("):
                while i < n and text[i] != "\n":
                    i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_rust_comments(text: str) -> str:
    """Strip Rust `//` and nested `/* ... */` comments while preserving strings, raw strings, char literals, and lifetimes."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        # Line comment
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue

        # Block comment (supports nesting)
        if ch == "/" and nxt == "*":
            depth = 1
            i += 2
            while i < n and depth > 0:
                if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
                    depth += 1
                    i += 2
                elif text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    if text[i] == "\n":
                        out.append("\n")
                    i += 1
            continue

        # Raw string literal: r"..." / r#"..."# / br"..." / br#"..."#
        if ch == "r" or (ch == "b" and nxt == "r"):
            prev = text[i - 1] if i > 0 else ""
            if not (prev.isalnum() or prev == "_"):
                start = i
                j = i + (2 if ch == "b" else 1)
                hashes = 0
                while j < n and text[j] == "#":
                    hashes += 1
                    j += 1
                if j < n and text[j] == '"':
                    end_delim = '"' + ("#" * hashes)
                    close = text.find(end_delim, j + 1)
                    if close == -1:
                        out.append(text[start:])
                        break
                    end_pos = close + len(end_delim)
                    out.append(text[start:end_pos])
                    i = end_pos
                    continue

        # Regular or byte string literal
        if ch == '"' or (ch == "b" and nxt == '"'):
            if ch == "b":
                prev = text[i - 1] if i > 0 else ""
                if prev.isalnum() or prev == "_":
                    out.append(ch)
                    i += 1
                    continue
                out.append(ch)
                i += 1
            out.append('"')
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                i += 1
            continue

        # Char literal vs lifetime
        if ch == "'":
            if i + 2 < n and text[i + 1] != "\\" and text[i + 2] == "'":
                out.append(text[i : i + 3])
                i += 3
                continue
            if i + 3 < n and text[i + 1] == "\\" and text[i + 2] != "x" and text[i + 2] != "u" and text[i + 3] == "'":
                out.append(text[i : i + 4])
                i += 4
                continue
            if i + 1 < n and text[i + 1] == "\\":
                end_q = text.find("'", i + 2)
                if end_q != -1 and end_q - i <= 12 and "\n" not in text[i : end_q + 1]:
                    out.append(text[i : end_q + 1])
                    i = end_q + 1
                    continue
            # Lifetime token (e.g. 'a, 'static) — emit single quote only
            out.append(ch)
            i += 1
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _join_shell_continuations(text: str) -> list[tuple[int, str]]:
    """Return `(start_line_no, logical_line)` pairs joining `\\\n` continuations."""
    raw_lines = text.split("\n")
    logical: list[tuple[int, str]] = []
    idx = 0
    while idx < len(raw_lines):
        start_line = idx + 1
        parts = [raw_lines[idx]]
        while parts[-1].endswith("\\") and idx + 1 < len(raw_lines):
            parts[-1] = parts[-1][:-1] + " "
            idx += 1
            parts.append(raw_lines[idx])
        logical.append((start_line, "".join(parts)))
        idx += 1
    return logical


def _extract_fn_body(rust_code: str, fn_name: str) -> tuple[str, int]:
    """Extract body of `fn <fn_name>(...) { ... }` and its start offset, or fallback to full file."""
    match = re.search(rf"\bfn\s+{re.escape(fn_name)}\b", rust_code)
    if not match:
        return ("", -1)
    brace_open = rust_code.find("{", match.end())
    if brace_open == -1:
        return (rust_code[match.start() :], match.start())
    depth = 0
    i = brace_open
    n = len(rust_code)
    while i < n:
        ch = rust_code[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return (rust_code[brace_open : i + 1], brace_open)
        i += 1
    return (rust_code[brace_open:], brace_open)


def _offset_to_line(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _add_finding(
    findings: list[dict[str, Any]],
    rule: str,
    file_rel: str,
    message: str,
    issue: str,
    line: int | None = None,
) -> None:
    item: dict[str, Any] = {
        "rule": rule,
        "issue": issue,
        "file": file_rel,
        "message": message,
    }
    if line is not None:
        item["line"] = line
    findings.append(item)


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    package_rel = "packaging/windows/package.sh"
    package_path = repo_root / package_rel
    if not package_path.is_file():
        missing_files.append(package_rel)
    else:
        raw_package = _read_text(package_path)
        clean_package = _strip_shell_comments(raw_package)
        logical_lines = _join_shell_continuations(clean_package)

        # Rule 1: package_ships_cargo_face_not_clang64_runtime (#639)
        cargo_copy_re = re.compile(r"target/(?:.*/)?uncharted-run\.exe\b")
        clang64_copy_re = re.compile(r"\b(?:cp|install|llvm-strip)\b[^\n]*out/uncharted-run\.exe\b")
        ldd_cmd_re = re.compile(r"(?:^|[;&|(\s])ldd\s+")

        cargo_copy_line: int | None = None
        has_clang64_copy = False
        ldd_lines: list[tuple[int, str]] = []

        for line_no, line in logical_lines:
            if cargo_copy_line is None and cargo_copy_re.search(line):
                cargo_copy_line = line_no
            if clang64_copy_re.search(line):
                has_clang64_copy = True
            if ldd_cmd_re.search(line):
                ldd_lines.append((line_no, line))

        if cargo_copy_line is not None and not has_clang64_copy:
            _add_finding(
                findings,
                "package_ships_cargo_face_not_clang64_runtime",
                package_rel,
                "Copies cargo face target/*/uncharted-run.exe without copying CLANG64 out/uncharted-run.exe.",
                "#639",
                line=cargo_copy_line,
            )
        elif ldd_lines and not any("uncharted-run.exe" in line for _, line in ldd_lines):
            _add_finding(
                findings,
                "package_ships_cargo_face_not_clang64_runtime",
                package_rel,
                "Runs ldd to collect bundled DLLs without scanning uncharted-run.exe.",
                "#639",
                line=ldd_lines[0][0],
            )

        # Rule 3: windows_faces_use_host_msvc_target (#641)
        msvc_flag_match = re.search(r"CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS", clean_package)
        rust_host_match = re.search(r"rust_host\s*=[^\n]*rustc\s+-vV", clean_package)
        has_gnullvm = TARGET_TRIPLE in clean_package

        if msvc_flag_match:
            _add_finding(
                findings,
                "windows_faces_use_host_msvc_target",
                package_rel,
                f"Sets CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS instead of targeting {TARGET_TRIPLE}.",
                "#641",
                line=_offset_to_line(clean_package, msvc_flag_match.start()),
            )
        elif rust_host_match and not has_gnullvm:
            _add_finding(
                findings,
                "windows_faces_use_host_msvc_target",
                package_rel,
                f"Queries rust_host via `rustc -vV` without referencing {TARGET_TRIPLE}.",
                "#641",
                line=_offset_to_line(clean_package, rust_host_match.start()),
            )

    # Rule 2: resolve_runtime_prefers_bb_probe (#639)
    commands_rel = "crates/cli/src/commands.rs"
    commands_path = repo_root / commands_rel
    if not commands_path.is_file():
        missing_files.append(commands_rel)
    else:
        raw_commands = _read_text(commands_path)
        clean_commands = _strip_rust_comments(raw_commands)
        body, body_start = _extract_fn_body(clean_commands, "resolve_runtime")
        if body_start != -1:
            probe_match = re.search(r'"bb-probe(?:\.exe)?"', body)
            run_match = re.search(r'"uncharted-run(?:\.exe)?"', body)
            if probe_match is not None and (run_match is None or probe_match.start() < run_match.start()):
                _add_finding(
                    findings,
                    "resolve_runtime_prefers_bb_probe",
                    commands_rel,
                    'resolve_runtime checks "bb-probe" / "bb-probe.exe" before "uncharted-run" / "uncharted-run.exe".',
                    "#639",
                    line=_offset_to_line(clean_commands, body_start + probe_match.start()),
                )

    # Rule 4: rust_faces_omits_windows_target (#641)
    rust_faces_rel = "packaging/rust_faces.sh"
    rust_faces_path = repo_root / rust_faces_rel
    if not rust_faces_path.is_file():
        missing_files.append(rust_faces_rel)
    else:
        raw_faces = _read_text(rust_faces_path)
        clean_faces = _strip_shell_comments(raw_faces)
        if TARGET_TRIPLE not in clean_faces:
            _add_finding(
                findings,
                "rust_faces_omits_windows_target",
                rust_faces_rel,
                f"Does not specify target {TARGET_TRIPLE}.",
                "#641",
            )

    by_rule: dict[str, int] = {}
    for finding in findings:
        rule_id = str(finding["rule"])
        by_rule[rule_id] = by_rule.get(rule_id, 0) + 1

    return {
        "findings": findings,
        "missing_files": missing_files,
        "summary": {
            "total": len(findings),
            "by_rule": by_rule,
        },
        "total_findings": len(findings),
    }


def _format_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    findings = report["findings"]
    if not findings:
        lines.append("OK: 0 Windows packaging findings.")
    else:
        lines.append(f"Found {report['total_findings']} Windows packaging finding(s):")
        for item in findings:
            loc = item["file"]
            if "line" in item:
                loc = f"{loc}:{item['line']}"
            lines.append(f"  - [{item['rule']}] ({item['issue']}) {loc}: {item['message']}")
    if report["missing_files"]:
        lines.append(f"Missing optional files ({len(report['missing_files'])}): {', '.join(report['missing_files'])}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only auditor for Windows runtime packaging (#639) and target triples (#641)."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        default=".",
        help="Path to repository root (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if total_findings > 0.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root).resolve()
    if not repo_root.exists() or not repo_root.is_dir():
        print(f"error: invalid --repo-root: {args.repo_root}", file=sys.stderr)
        return 2

    report = audit_repo(repo_root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text(report))

    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
