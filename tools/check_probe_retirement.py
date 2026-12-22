#!/usr/bin/env python3
"""Audit src/probe.c retirement gaps, duplication, and legacy runtime hygiene.

Wave Train 13, Wave 2 (Refs #1014).
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_DUPLICATE_PROBE_SYMBOLS: tuple[str, ...] = (
    "sfo_value",
    "apply_patches",
    "movbe_decode",
    "runtime_fault_recover",
)

_PATTERN_SCANNER_SYMBOLS: tuple[str, ...] = (
    "find_masked",
    "find_pattern",
    "find_unique_pattern",
)

_DELETED_C_FILES: tuple[str, ...] = (
    "runtime_fault.c",
    "runtime_thread.c",
    "runtime_fiber.c",
)

_PATTERN_SCANNER_DEF_RE = re.compile(
    r"\b(" + "|".join(_PATTERN_SCANNER_SYMBOLS) + r")\s*\([^;{}]*\)\s*\{"
)
_INSTALL_GUEST_HOOKS_RE = re.compile(r"\binstall_guest_hooks\s*\([^;{}]*\)\s*\{")
_VIRTUAL_ALLOC_RE = re.compile(r"\bVirtualAlloc\s*\(")
_RUN_SH_RESTART_ENUM_RE = re.compile(r"\bRestartPlan\s*::\s*RunSh\b")
_RUN_SH_OR_BB_PROBE_STR_RE = re.compile(
    r'"(?:[^"\\\n]|\\.)*(?:\brun\.sh\b|\bbb-probe\b)(?:[^"\\\n]|\\.)*"'
)
_BLOODBORNE_STR_RE = re.compile(
    r'"(?:[^"\\\n]|\\.)*\bBloodborne\b(?:[^"\\\n]|\\.)*"'
)
_ALLOW_UNUSED_VARS_RE = re.compile(
    r"#\s*!\s*\[\s*allow\s*\(\s*unused_variables\s*\)\s*\]"
)


def _read_text(path: Path) -> str:
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _rel_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _strip_comments_and_strings(source: str, *, keep_strings: bool) -> str:
    """Strip // and nested /* ... */ comments (and optionally string interiors).

    Preserves exact string length and newlines so line/offset correspondence holds.
    Handles C++ digit separators (1'000'000), Rust raw/byte-raw strings
    (r"...", r#"..."#, br"...", br#"..."#), and char literals ('x', '\\x')
    without misparsing Rust lifetimes ('a, 'static).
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
            if i > 0 and source[i - 1].isdigit():
                out.append(ch)
                i += 1
                continue
            # Match char literals like 'a', '"', '\'', '{', '}' without
            # consuming Rust lifetimes such as 'a or 'static.
            if i + 2 < n and source[i + 1] != "\\" and source[i + 2] == "'":
                out.append(" " if source[i + 1] != "\n" else "\n")
                out.append(" ")
                out.append(" ")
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


_PP_COND_RE = re.compile(r"[ \t]*#[ \t]*(ifdef|ifndef|if|elif|else|endif)\b")


def _extract_brace_body(code: str, open_brace_idx: int) -> str:
    """Return the balanced { ... } body starting at open_brace_idx (stripped code).

    Tracks C/C++ preprocessor conditional branches (#if/#ifdef/#ifndef/#elif/#else/#endif)
    so split-brace conditionals do not desynchronize brace depth.
    """
    depth = 0
    pp_stack: list[tuple[int, list[int]]] = []
    n = len(code)
    idx = open_brace_idx
    line_start = idx == 0 or code[idx - 1] == "\n"
    while idx < n:
        if line_start:
            line_end = code.find("\n", idx)
            if line_end == -1:
                line_end = n
            directive_match = _PP_COND_RE.match(code, idx, line_end)
            if directive_match:
                kind = directive_match.group(1)
                if kind in ("if", "ifdef", "ifndef"):
                    pp_stack.append((depth, []))
                elif kind in ("elif", "else") and pp_stack:
                    base_depth, branch_depths = pp_stack[-1]
                    branch_depths.append(depth)
                    depth = base_depth
                elif kind == "endif" and pp_stack:
                    _base_depth, branch_depths = pp_stack.pop()
                    branch_depths.append(depth)
                    depth = max(branch_depths)
                idx = line_end + 1 if line_end < n else n
                line_start = True
                continue
        ch = code[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return code[open_brace_idx : idx + 1]
        line_start = ch == "\n"
        idx += 1
    return code[open_brace_idx:]


def _add_finding(
    findings: list[dict[str, Any]],
    *,
    finding_id: str,
    category: str,
    file_path: str,
    message: str,
    symbols: list[str] | None = None,
) -> None:
    entry: dict[str, Any] = {
        "id": finding_id,
        "category": category,
        "file": file_path,
        "message": message,
    }
    if symbols is not None:
        entry["symbols"] = symbols
    findings.append(entry)


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all src/probe.c retirement and legacy hygiene checks."""
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    probe_path = repo_root / "src" / "probe.c"
    probe_c_present = probe_path.is_file()
    probe_raw = ""
    probe_code_no_strings = ""
    probe_code_with_strings = ""

    if probe_c_present:
        probe_raw = _read_text(probe_path)
        probe_code_no_strings = _strip_comments_and_strings(probe_raw, keep_strings=False)
        probe_code_with_strings = _strip_comments_and_strings(probe_raw, keep_strings=True)

        # 1. probe_duplicate_logic
        dup_found = [
            sym
            for sym in _DUPLICATE_PROBE_SYMBOLS
            if re.search(rf"\b{re.escape(sym)}\b", probe_code_no_strings)
        ]
        if dup_found:
            _add_finding(
                findings,
                finding_id="probe_duplicate_logic",
                category="probe_duplication",
                file_path="src/probe.c",
                message=(
                    "src/probe.c still contains duplicated C helpers: "
                    + ", ".join(dup_found)
                ),
                symbols=dup_found,
            )

        # 2a. probe_multiple_pattern_scanners
        scanners_found = sorted(
            {m.group(1) for m in _PATTERN_SCANNER_DEF_RE.finditer(probe_code_no_strings)}
        )
        if len(scanners_found) >= 2:
            _add_finding(
                findings,
                finding_id="probe_multiple_pattern_scanners",
                category="probe_hooks",
                file_path="src/probe.c",
                message=(
                    "src/probe.c defines multiple hex-wildcard pattern scanners: "
                    + ", ".join(scanners_found)
                ),
                symbols=scanners_found,
            )

        # 2b. probe_inline_virtual_alloc_thunk
        for m in _INSTALL_GUEST_HOOKS_RE.finditer(probe_code_no_strings):
            brace_idx = m.end() - 1
            body = _extract_brace_body(probe_code_no_strings, brace_idx)
            if _VIRTUAL_ALLOC_RE.search(body):
                _add_finding(
                    findings,
                    finding_id="probe_inline_virtual_alloc_thunk",
                    category="probe_hooks",
                    file_path="src/probe.c",
                    message=(
                        "install_guest_hooks calls VirtualAlloc() inline instead of "
                        "using hooks::near_image_memory"
                    ),
                )
                break
    else:
        missing_files.append("src/probe.c")

    # 3. stale_legacy_refs_and_bloodborne
    runtime_src_dir = repo_root / "crates" / "runtime" / "src"
    runtime_rs_files: list[Path] = []
    if runtime_src_dir.is_dir():
        runtime_rs_files = sorted(p for p in runtime_src_dir.rglob("*.rs") if p.is_file())
    else:
        missing_files.append("crates/runtime/src")

    # 3a. stale_run_sh_restart across crates/runtime/src/**/*.rs and src/probe.c
    run_sh_hits: list[str] = []
    if probe_c_present:
        if _RUN_SH_RESTART_ENUM_RE.search(
            probe_code_no_strings
        ) or _RUN_SH_OR_BB_PROBE_STR_RE.search(probe_code_with_strings):
            run_sh_hits.append("src/probe.c")

    for rs_path in runtime_rs_files:
        raw = _read_text(rs_path)
        code_no_strings = _strip_comments_and_strings(raw, keep_strings=False)
        code_with_strings = _strip_comments_and_strings(raw, keep_strings=True)
        if _RUN_SH_RESTART_ENUM_RE.search(
            code_no_strings
        ) or _RUN_SH_OR_BB_PROBE_STR_RE.search(code_with_strings):
            run_sh_hits.append(_rel_posix(rs_path, repo_root))

    if run_sh_hits:
        _add_finding(
            findings,
            finding_id="stale_run_sh_restart",
            category="legacy_hygiene",
            file_path=run_sh_hits[0],
            message=(
                "Stale RestartPlan::RunSh, \"run.sh\", or \"bb-probe\" reference found in: "
                + ", ".join(run_sh_hits)
            ),
            symbols=run_sh_hits,
        )

    # 3b. stale_deleted_c_refs in crates/runtime/src/loader/ and src/probe.c
    deleted_c_files_found: list[str] = []
    deleted_c_locations: list[str] = []
    loader_dir = repo_root / "crates" / "runtime" / "src" / "loader"
    loader_scan_targets: list[tuple[str, str]] = []
    if probe_c_present:
        loader_scan_targets.append(("src/probe.c", probe_raw))
    if loader_dir.is_dir():
        for rs_path in sorted(p for p in loader_dir.rglob("*.rs") if p.is_file()):
            loader_scan_targets.append((_rel_posix(rs_path, repo_root), _read_text(rs_path)))

    for rel, raw_text in loader_scan_targets:
        matched_in_file = [
            name
            for name in _DELETED_C_FILES
            if re.search(rf"\b{re.escape(name)}\b", raw_text)
        ]
        if matched_in_file:
            deleted_c_locations.append(rel)
            for name in matched_in_file:
                if name not in deleted_c_files_found:
                    deleted_c_files_found.append(name)

    if deleted_c_files_found:
        _add_finding(
            findings,
            finding_id="stale_deleted_c_refs",
            category="legacy_hygiene",
            file_path=deleted_c_locations[0],
            message=(
                "References to deleted C files ("
                + ", ".join(sorted(deleted_c_files_found))
                + ") remain in: "
                + ", ".join(deleted_c_locations)
            ),
            symbols=sorted(deleted_c_files_found),
        )

    # 3c. stale_bloodborne_fallback in crates/runtime/src/loader/entry.rs and src/probe.c
    bb_hits: list[str] = []
    if probe_c_present and _BLOODBORNE_STR_RE.search(probe_code_with_strings):
        bb_hits.append("src/probe.c")

    entry_rs = repo_root / "crates" / "runtime" / "src" / "loader" / "entry.rs"
    if entry_rs.is_file():
        entry_code_with_strings = _strip_comments_and_strings(
            _read_text(entry_rs), keep_strings=True
        )
        if _BLOODBORNE_STR_RE.search(entry_code_with_strings):
            bb_hits.append("crates/runtime/src/loader/entry.rs")
    else:
        missing_files.append("crates/runtime/src/loader/entry.rs")

    if bb_hits:
        _add_finding(
            findings,
            finding_id="stale_bloodborne_fallback",
            category="legacy_hygiene",
            file_path=bb_hits[0],
            message=(
                "Hardcoded \"Bloodborne\" string literal fallback remains in: "
                + ", ".join(bb_hits)
            ),
            symbols=bb_hits,
        )

    # 3d. crate_wide_allow_unused_variables in crates/runtime/src/lib.rs
    lib_rs = repo_root / "crates" / "runtime" / "src" / "lib.rs"
    if lib_rs.is_file():
        lib_code_no_strings = _strip_comments_and_strings(
            _read_text(lib_rs), keep_strings=False
        )
        if _ALLOW_UNUSED_VARS_RE.search(lib_code_no_strings):
            _add_finding(
                findings,
                finding_id="crate_wide_allow_unused_variables",
                category="legacy_hygiene",
                file_path="crates/runtime/src/lib.rs",
                message=(
                    "crates/runtime/src/lib.rs contains crate-wide "
                    "#![allow(unused_variables)]"
                ),
            )
    else:
        missing_files.append("crates/runtime/src/lib.rs")

    counts = {
        "probe_duplication": sum(
            1 for f in findings if f["category"] == "probe_duplication"
        ),
        "probe_hooks": sum(1 for f in findings if f["category"] == "probe_hooks"),
        "legacy_hygiene": sum(
            1 for f in findings if f["category"] == "legacy_hygiene"
        ),
    }

    return {
        "probe_c_present": probe_c_present,
        "findings": findings,
        "missing_files": missing_files,
        "counts": counts,
        "total_findings": len(findings),
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"src/probe.c present: {report['probe_c_present']}",
        f"Total findings: {report['total_findings']}",
        (
            "Counts: "
            f"probe_duplication={report['counts']['probe_duplication']}, "
            f"probe_hooks={report['counts']['probe_hooks']}, "
            f"legacy_hygiene={report['counts']['legacy_hygiene']}"
        ),
    ]
    if report["missing_files"]:
        lines.append("Missing files: " + ", ".join(report["missing_files"]))
    for finding in report["findings"]:
        lines.append(
            f"- [{finding['category']}] {finding['id']} ({finding['file']}): "
            f"{finding['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit src/probe.c retirement gaps, duplication, and legacy runtime hygiene."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to the repository root (default: parent of tools/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if any findings are reported.",
    )
    args = parser.parse_args(argv)

    repo_root: Path = args.repo_root
    if not repo_root.exists() or not repo_root.is_dir():
        print(
            f"error: repository root does not exist or is not a directory: {repo_root}",
            file=sys.stderr,
        )
        return 2

    report = audit_repo(repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))

    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
