#!/usr/bin/env python3
"""Audit M21 display/ResizeMonitor duplication and Android aspect/gamepad/driver drift.

Wave 2 roadmap parity audit (Refs #940, #915).
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

EXPECTED_PROMPT_TOKENS: tuple[str, ...] = (
    "xbox",
    "x-box",
    "xinput",
    "sixaxis",
    "ps3 controller",
    "pro controller",
)

_CPP_DISPLAY_SYMBOLS: tuple[str, ...] = (
    "bbgpu_fov_scale",
    "bbgpu_movie_fit_rect",
    "bbgpu_safe_area",
    "bbgpu_notify_resize",
    "BbResizeTracker",
)

_ANDROID_DISPLAY_FN_RE = re.compile(
    r"\bfn\s+(fit_rect|safe_area|movie_fit_rect|resize_needs_restart|uncharted_android_\w+)\b"
)
_WORKSPACE_HEADER_RE = re.compile(r"^\s*\[workspace\]\s*$", re.MULTILINE)
_STICK_X_HELD_BOOL_RE = re.compile(r"\bstick_x_held\s*:\s*bool\b")
_SAMSUNG_VENDOR_RE = re.compile(r"\b(?:VENDOR_ID_SAMSUNG|0x144d)\b", re.IGNORECASE)
_STRING_LITERAL_RE = re.compile(r'"((?:\\.|[^"\\])*)"')


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")


def _strip_comments_and_strings(source: str, *, keep_strings: bool) -> str:
    """Strip // and nested /* ... */ comments (and optionally string interiors).

    Preserves exact string length and newlines so line/offset correspondence holds.
    Handles Rust raw strings (r"...", r#"..."#) and char literals ('x', '\\x')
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
            # Do not treat C++ digit separators (e.g. 1'000'000 or 1'0'0) as char literals.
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


def _strip_toml_comments(source: str) -> str:
    """Strip # comments in TOML while respecting quoted strings."""
    out: list[str] = []
    n = len(source)
    i = 0
    in_quote: str | None = None
    while i < n:
        ch = source[i]
        if in_quote is not None:
            out.append(ch)
            if in_quote == '"' and ch == "\\" and i + 1 < n:
                out.append(source[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "#":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_brace_body(code: str, start_pos: int) -> str | None:
    """Extract content inside the first { ... } starting at or after start_pos.

    Returns None if ';' appears at paren depth 0 before '{' (prototype only).
    """
    n = len(code)
    i = start_pos
    paren_depth = 0
    while i < n:
        ch = code[i]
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
    brace_depth = 1
    i = body_start
    while i < n and brace_depth > 0:
        ch = code[i]
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth -= 1
        i += 1
    return code[body_start : i - 1]


def _extract_fn_body(code: str, fn_name: str) -> str | None:
    match = re.search(rf"\bfn\s+{re.escape(fn_name)}\b", code)
    if not match:
        return None
    return _extract_brace_body(code, match.end())


def _extract_raw_and_quoted_strings(source_no_comments: str) -> list[str]:
    """Extract string literal contents (standard and Rust raw strings)."""
    literals: list[str] = []
    n = len(source_no_comments)
    i = 0
    while i < n:
        ch = source_no_comments[i]
        prev_is_ident = i > 0 and (
            source_no_comments[i - 1].isalnum() or source_no_comments[i - 1] == "_"
        )
        raw_prefix = 0
        if not prev_is_ident:
            if ch == "r":
                raw_prefix = 1
            elif ch == "b" and i + 1 < n and source_no_comments[i + 1] == "r":
                raw_prefix = 2
        if raw_prefix > 0:
            j = i + raw_prefix
            while j < n and source_no_comments[j] == "#":
                j += 1
            if j < n and source_no_comments[j] == '"':
                hashes = j - (i + raw_prefix)
                close_seq = '"' + ("#" * hashes)
                start = j + 1
                end = source_no_comments.find(close_seq, start)
                if end == -1:
                    literals.append(source_no_comments[start:])
                    break
                literals.append(source_no_comments[start:end])
                i = end + len(close_seq)
                continue
        if ch == '"':
            m = _STRING_LITERAL_RE.match(source_no_comments, i)
            if m:
                literals.append(m.group(1))
                i = m.end()
                continue
        i += 1
    return literals


def _finding(finding_id: str, category: str, rel_file: str, detail: str) -> dict[str, str]:
    return {
        "id": finding_id,
        "category": category,
        "file": rel_file.replace("\\", "/"),
        "detail": detail,
    }


def _check_render_size(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    rel = "crates/core/src/render_size.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    code = _strip_comments_and_strings(_read_text(path), keep_strings=False)
    has_parse = re.search(r"\bfn\s+parse_size\b", code) is not None
    game_res_body = _extract_fn_body(code, "game_res_env")
    if has_parse and game_res_body is not None and not re.search(r"\bparse_size\s*\(", game_res_body):
        findings.append(
            _finding(
                "dual_wxh_parsers",
                "m21_display",
                rel,
                "Both fn parse_size and fn game_res_env exist, but game_res_env does not delegate to parse_size(.",
            )
        )


def _check_runtime_display(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    rel = "crates/runtime/src/display.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    code = _strip_comments_and_strings(_read_text(path), keep_strings=False)
    delegates_re = re.compile(r"\b(?:uncharted_core::)?aspect::resize_needs_restart\b")
    for fn_name in ("uncharted_runtime_resize_needs_restart", "resize_needs_restart"):
        body = _extract_fn_body(code, fn_name)
        if body is not None and not delegates_re.search(body):
            findings.append(
                _finding(
                    "runtime_resize_not_delegating_to_core",
                    "m21_display",
                    rel,
                    f"fn {fn_name} does not delegate to aspect::resize_needs_restart.",
                )
            )
            return


def _check_cpp_shims(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    for rel in ("gpu/shim/bbgpu.cpp", "gpu/shim/bbport_resize.h"):
        path = repo_root / rel
        if not path.is_file():
            missing.append(rel)
            continue
        code = _strip_comments_and_strings(_read_text(path), keep_strings=False)
        offending: list[str] = []
        for sym in _CPP_DISPLAY_SYMBOLS:
            if sym == "BbResizeTracker":
                m = re.search(r"\b(?:class|struct)\s+BbResizeTracker\b", code)
                if not m:
                    continue
                body = _extract_brace_body(code, m.end())
                if body is not None and "uncharted_runtime_" not in body:
                    offending.append(sym)
            else:
                for m in re.finditer(rf"\b{re.escape(sym)}\s*\(", code):
                    # Verify this looks like a definition (has a { ... } body, not a call/declaration).
                    paren_start = code.find("(", m.start())
                    if paren_start == -1:
                        continue
                    depth = 1
                    idx = paren_start + 1
                    while idx < len(code) and depth > 0:
                        if code[idx] == "(":
                            depth += 1
                        elif code[idx] == ")":
                            depth -= 1
                        idx += 1
                    rest = code[idx:].lstrip()
                    if not rest.startswith("{"):
                        continue
                    body = _extract_brace_body(code, idx)
                    if body is not None and "uncharted_runtime_" not in body:
                        offending.append(sym)
                        break
        if offending:
            findings.append(
                _finding(
                    "cpp_shim_display_duplication",
                    "m21_display",
                    rel,
                    f"C++ shim defines display/resize symbol(s) without delegating to uncharted_runtime_: {', '.join(offending)}.",
                )
            )


def _check_android_display(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    rel = "android/apk/src/display.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    code = _strip_comments_and_strings(_read_text(path), keep_strings=False)
    matches = sorted({m.group(1) for m in _ANDROID_DISPLAY_FN_RE.finditer(code)})
    if matches and "uncharted_core::aspect" not in code:
        findings.append(
            _finding(
                "android_display_duplication",
                "m21_display",
                rel,
                f"Standalone display function(s) found without uncharted_core::aspect: {', '.join(matches)}.",
            )
        )


def _check_android_cargo_toml(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    rel = "android/apk/Cargo.toml"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    stripped = _strip_toml_comments(_read_text(path))
    if _WORKSPACE_HEADER_RE.search(stripped):
        findings.append(
            _finding(
                "android_standalone_workspace",
                "android_drift",
                rel,
                "android/apk/Cargo.toml declares a standalone [workspace] section.",
            )
        )


def _check_android_gamepad(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    rel = "android/apk/src/gamepad.rs"
    path = repo_root / rel
    if not path.is_file():
        missing.append(rel)
        return
    raw = _read_text(path)
    no_comments = _strip_comments_and_strings(raw, keep_strings=True)
    code_only = _strip_comments_and_strings(raw, keep_strings=False)

    scope_match = re.search(r"\bfn\s+from_android_device\b", code_only)
    if scope_match:
        body_start = code_only.find("{", scope_match.end())
        if body_start != -1:
            body_code = _extract_brace_body(code_only, scope_match.end())
            if body_code is not None:
                body_end = body_start + 1 + len(body_code)
                scope_text = no_comments[body_start : body_end]
            else:
                scope_text = no_comments
        else:
            scope_text = no_comments
    else:
        scope_text = no_comments

    literals_lower = [s.lower() for s in _extract_raw_and_quoted_strings(scope_text)]
    missing_tokens = [
        tok for tok in EXPECTED_PROMPT_TOKENS if not any(tok in lit for lit in literals_lower)
    ]
    if missing_tokens:
        findings.append(
            _finding(
                "gamepad_missing_prompt_tokens",
                "android_drift",
                rel,
                f"Missing expected PromptStyle matcher token(s): {', '.join(missing_tokens)}.",
            )
        )

    if _STICK_X_HELD_BOOL_RE.search(code_only):
        findings.append(
            _finding(
                "gamepad_stick_x_held_bool",
                "android_drift",
                rel,
                "stick_x_held is typed as bool instead of Option<Nav>.",
            )
        )


def _check_android_driver_vendor(
    repo_root: Path, findings: list[dict[str, str]], missing: list[str]
) -> None:
    rel_rs = "android/apk/src/driver.rs"
    rel_h = "android/driver_loader.h"
    path_rs = repo_root / rel_rs
    path_h = repo_root / rel_h

    present_rs = path_rs.is_file()
    present_h = path_h.is_file()
    if not present_rs:
        missing.append(rel_rs)
    if not present_h:
        missing.append(rel_h)
    if not (present_rs and present_h):
        return

    code_rs = _strip_comments_and_strings(_read_text(path_rs), keep_strings=False)
    code_h = _strip_comments_and_strings(_read_text(path_h), keep_strings=False)
    has_rs = _SAMSUNG_VENDOR_RE.search(code_rs) is not None
    has_h = _SAMSUNG_VENDOR_RE.search(code_h) is not None
    if has_rs != has_h:
        present_file = rel_rs if has_rs else rel_h
        missing_file = rel_h if has_rs else rel_rs
        findings.append(
            _finding(
                "driver_samsung_vendor_drift",
                "android_drift",
                missing_file,
                f"VENDOR_ID_SAMSUNG / 0x144d is present in {present_file} but missing in {missing_file}.",
            )
        )


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    missing_files: list[str] = []

    _check_render_size(repo_root, findings, missing_files)
    _check_runtime_display(repo_root, findings, missing_files)
    _check_cpp_shims(repo_root, findings, missing_files)
    _check_android_display(repo_root, findings, missing_files)
    _check_android_cargo_toml(repo_root, findings, missing_files)
    _check_android_gamepad(repo_root, findings, missing_files)
    _check_android_driver_vendor(repo_root, findings, missing_files)

    m21_count = sum(1 for f in findings if f["category"] == "m21_display")
    android_count = sum(1 for f in findings if f["category"] == "android_drift")

    return {
        "findings": findings,
        "missing_files": missing_files,
        "counts": {
            "m21_display": m21_count,
            "android_drift": android_count,
        },
        "total_findings": len(findings),
    }


def _format_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(
        f"Display/Resize & Android Parity Audit: {report['total_findings']} finding(s) "
        f"(m21_display={report['counts']['m21_display']}, "
        f"android_drift={report['counts']['android_drift']})"
    )
    for finding in report["findings"]:
        lines.append(
            f"- [{finding['category']}] {finding['id']} ({finding['file']}): {finding['detail']}"
        )
    if report["missing_files"]:
        lines.append(f"Missing optional files ({len(report['missing_files'])}): " + ", ".join(report["missing_files"]))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Audit M21 display/ResizeMonitor duplication and Android aspect/gamepad/driver drift."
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
        help="Exit with status 1 if any drift findings are reported.",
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
