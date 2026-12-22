#!/usr/bin/env python3
"""M10 localization coverage checker (Refs #882).

Checks:
  1. app/ui/app.slint: finds quoted string literals in `text:` and `label:`
     property assignments (including ternaries and concatenations) that are not
     wrapped in `@tr(...)`, ignoring comments and pure punctuation/whitespace/
     empty strings.
  2. app/lang/{de,es,fr,it,ja,pt,zh-CN}/: reports which locale directories are
     present or missing and counts empty `msgstr ""` entries for non-empty
     `msgid` entries across any `.po` files inside each locale directory.
  3. app/src/main.rs: inspects `apply_settings`, `apply_first`, `apply_saves`,
     `apply_trophies`, and `show_fleet` for missing `&Texts` parameters or
     `_ => choice.label.clone()` wildcard fallbacks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

EXPECTED_LOCALES: tuple[str, ...] = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")
RUST_HANDLERS: tuple[str, ...] = (
    "apply_settings",
    "apply_first",
    "apply_saves",
    "apply_trophies",
    "show_fleet",
)

_SLINT_PROP_RE = re.compile(r"\b(?:text|label)\s*:(?!:)")
_TEXTS_PARAM_RE = re.compile(r"&\s*(?:'[A-Za-z_][A-Za-z0-9_]*\s+)?Texts\b")
_WILDCARD_FALLBACK_RE = re.compile(r"_\s*=>\s*choice\.label\.clone\(\s*\)")


def _read_text_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _strip_comments_preserve_lines(source: str, *, handle_char_literals: bool = False) -> str:
    """Replace // and /* ... */ comments with spaces while keeping newlines and strings."""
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
            out.append("  ")
            i += 2
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            continue

        if handle_char_literals and ch == "'":
            # Avoid treating Rust char literals like '"', '\'', '{', '}', or ';' as delimiters.
            # Lifetimes such as 'a or 'static do not have a closing quote at i+2/i+3.
            if i + 2 < n and source[i + 1] != "\\" and source[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            if i + 3 < n and source[i + 1] == "\\" and source[i + 3] == "'":
                out.append("    ")
                i += 4
                continue

        if ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                c = source[i]
                out.append(c)
                i += 1
                if c == "\\" and i < n:
                    out.append(source[i])
                    i += 1
                    continue
                if c == '"':
                    break
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _unescape_quoted(inner: str) -> str:
    """Lightweight unescape for Slint/PO quoted string contents."""
    return (
        inner.replace(r"\\", "\\")
        .replace(r"\"", '"')
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
        .replace(r"\r", "\r")
    )


def _is_ignorable_literal(raw_inner: str) -> bool:
    """Ignore empty, whitespace-only, or pure punctuation strings."""
    text = _unescape_quoted(raw_inner).strip()
    if not text:
        return True
    return not any(ch.isalnum() for ch in text)


def _extract_slint_rhs_end(text: str, start: int) -> int:
    """Return index of the ';' ending a Slint property assignment (or len(text))."""
    paren = 0
    brace = 0
    bracket = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif ch == "{":
            brace += 1
        elif ch == "}":
            if brace == 0 and paren == 0 and bracket == 0:
                return i
            brace = max(0, brace - 1)
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
        elif ch == ";" and paren == 0 and brace == 0 and bracket == 0:
            return i
        i += 1
    return n


def check_slint_file(root: Path) -> list[dict[str, Any]]:
    """Scan app/ui/app.slint for untranslated text:/label: string literals."""
    slint_path = root / "app" / "ui" / "app.slint"
    if not slint_path.is_file():
        return []

    raw = _read_text_utf8(slint_path)
    orig_lines = raw.split("\n")
    stripped = _strip_comments_preserve_lines(raw)
    rel_file = "app/ui/app.slint"
    findings: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()

    for match in _SLINT_PROP_RE.finditer(stripped):
        rhs_start = match.end()
        rhs_end = _extract_slint_rhs_end(stripped, rhs_start)
        i = rhs_start
        # Stack of paren depths that were opened by `@tr(`.
        tr_paren_stack: list[int] = []
        paren_depth = 0

        while i < rhs_end:
            if stripped.startswith("@tr", i):
                # Ensure identifier boundary after `@tr`.
                j = i + 3
                if j >= rhs_end or not (stripped[j].isalnum() or stripped[j] == "_"):
                    while j < rhs_end and stripped[j].isspace():
                        j += 1
                    if j < rhs_end and stripped[j] == "(":
                        paren_depth += 1
                        tr_paren_stack.append(paren_depth)
                        i = j + 1
                        continue

            ch = stripped[i]
            if ch == "(":
                paren_depth += 1
                i += 1
                continue
            if ch == ")":
                if tr_paren_stack and tr_paren_stack[-1] == paren_depth:
                    tr_paren_stack.pop()
                paren_depth = max(0, paren_depth - 1)
                i += 1
                continue

            if ch == '"':
                lit_start = i
                i += 1
                while i < rhs_end:
                    if stripped[i] == "\\":
                        i += 2
                        continue
                    if stripped[i] == '"':
                        break
                    i += 1
                lit_end = i
                inner = stripped[lit_start + 1 : lit_end]
                i = lit_end + 1

                if tr_paren_stack:
                    continue
                if _is_ignorable_literal(inner):
                    continue

                line_num = stripped.count("\n", 0, lit_start) + 1
                key = (line_num, lit_start)
                if key in seen:
                    continue
                seen.add(key)
                snippet = orig_lines[line_num - 1].strip() if 1 <= line_num <= len(orig_lines) else ""
                findings.append(
                    {
                        "file": rel_file,
                        "line": line_num,
                        "snippet": snippet,
                    }
                )
                continue

            i += 1

    return findings


def _parse_po_quoted(value: str) -> str | None:
    s = value.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return _unescape_quoted(s[1:-1])
    return None


def _count_empty_msgstr_in_po(po_path: Path) -> int:
    """Count PO entries with non-empty msgid (excluding header) and empty msgstr."""
    text = _read_text_utf8(po_path)
    lines = text.split("\n")

    empty_count = 0
    in_msgid = False
    in_msgstr = False
    has_msgid = False
    has_msgstr = False
    msgid_parts: list[str] = []
    msgstr_parts: list[str] = []

    def flush() -> None:
        nonlocal empty_count, has_msgid, has_msgstr, msgid_parts, msgstr_parts
        if has_msgid and has_msgstr:
            msgid = "".join(msgid_parts)
            msgstr = "".join(msgstr_parts)
            if msgid != "" and msgstr == "":
                empty_count += 1
        has_msgid = False
        has_msgstr = False
        msgid_parts = []
        msgstr_parts = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush()
            in_msgid = False
            in_msgstr = False
            continue
        if line.startswith("#"):
            continue
        if line.startswith("msgid "):
            if has_msgstr:
                flush()
            parsed = _parse_po_quoted(line[len("msgid ") :])
            if parsed is not None:
                has_msgid = True
                in_msgid = True
                in_msgstr = False
                msgid_parts = [parsed]
            continue
        if line.startswith("msgid_plural "):
            in_msgid = False
            in_msgstr = False
            continue
        if line.startswith("msgstr "):
            parsed = _parse_po_quoted(line[len("msgstr ") :])
            if parsed is not None:
                has_msgstr = True
                in_msgid = False
                in_msgstr = True
                msgstr_parts = [parsed]
            continue
        if line.startswith("msgstr["):
            # Skip plural forms unless empty single-line check is needed later.
            in_msgid = False
            in_msgstr = False
            continue
        if line.startswith('"'):
            parsed = _parse_po_quoted(line)
            if parsed is not None:
                if in_msgid:
                    msgid_parts.append(parsed)
                elif in_msgstr:
                    msgstr_parts.append(parsed)

    flush()
    return empty_count


def check_locales(root: Path) -> tuple[list[str], list[str], dict[str, int]]:
    """Inspect app/lang/{de,es,fr,it,ja,pt,zh-CN}/ directories and .po files."""
    lang_root = root / "app" / "lang"
    locales_found: list[str] = []
    locales_missing: list[str] = []
    empty_msgstr_counts: dict[str, int] = {}

    for locale in EXPECTED_LOCALES:
        loc_dir = lang_root / locale
        if not loc_dir.is_dir():
            locales_missing.append(locale)
            continue
        locales_found.append(locale)
        po_files = sorted(loc_dir.rglob("*.po"))
        if po_files:
            empty_total = sum(_count_empty_msgstr_in_po(p) for p in po_files)
            empty_msgstr_counts[locale] = empty_total

    return locales_found, locales_missing, empty_msgstr_counts


def _extract_rust_function(stripped: str, fn_start: int) -> tuple[str, str] | None:
    """Return (signature, body) for a Rust function starting at fn_start."""
    n = len(stripped)
    i = fn_start
    brace_open = -1
    while i < n:
        ch = stripped[i]
        if ch == '"':
            i += 1
            while i < n:
                if stripped[i] == "\\":
                    i += 2
                    continue
                if stripped[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == ";":
            return None
        if ch == "{":
            brace_open = i
            break
        i += 1
    if brace_open < 0:
        return None

    signature = stripped[fn_start:brace_open]
    depth = 1
    j = brace_open + 1
    while j < n and depth > 0:
        ch = stripped[j]
        if ch == '"':
            j += 1
            while j < n:
                if stripped[j] == "\\":
                    j += 2
                    continue
                if stripped[j] == '"':
                    j += 1
                    break
                j += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        j += 1

    body = stripped[brace_open + 1 : max(brace_open + 1, j - 1)]
    return signature, body


def check_rust_handlers(root: Path) -> list[dict[str, str]]:
    """Check app/src/main.rs localization handler signatures and fallbacks."""
    main_rs = root / "app" / "src" / "main.rs"
    if not main_rs.is_file():
        return []

    raw = _read_text_utf8(main_rs)
    stripped = _strip_comments_preserve_lines(raw, handle_char_literals=True)
    rel_file = "app/src/main.rs"
    gaps: list[dict[str, str]] = []

    for symbol in RUST_HANDLERS:
        pattern = re.compile(rf"\bfn\s+{re.escape(symbol)}\b")
        for match in pattern.finditer(stripped):
            extracted = _extract_rust_function(stripped, match.start())
            if extracted is None:
                continue
            signature, body = extracted
            if not _TEXTS_PARAM_RE.search(signature):
                gaps.append(
                    {
                        "file": rel_file,
                        "symbol": symbol,
                        "detail": "missing &Texts parameter in signature",
                    }
                )
            if _WILDCARD_FALLBACK_RE.search(body):
                gaps.append(
                    {
                        "file": rel_file,
                        "symbol": symbol,
                        "detail": "wildcard fallback `_ => choice.label.clone()` present",
                    }
                )

    return gaps


def run_check(root: Path) -> dict[str, Any]:
    slint_untranslated = check_slint_file(root)
    locales_found, locales_missing, empty_msgstr_counts = check_locales(root)
    rust_gaps = check_rust_handlers(root)
    total_findings = (
        len(slint_untranslated)
        + len(locales_missing)
        + sum(empty_msgstr_counts.values())
        + len(rust_gaps)
    )
    return {
        "slint_untranslated": slint_untranslated,
        "locales_found": locales_found,
        "locales_missing": locales_missing,
        "empty_msgstr_counts": empty_msgstr_counts,
        "rust_gaps": rust_gaps,
        "total_findings": total_findings,
    }


def _format_report(report: dict[str, Any]) -> str:
    lines = ["=== M10 Localization Coverage Report (Refs #882) ==="]
    lines.append(f"Slint untranslated literals: {len(report['slint_untranslated'])}")
    for item in report["slint_untranslated"]:
        lines.append(f"  - {item['file']}:{item['line']}: {item['snippet']}")

    found = ", ".join(report["locales_found"]) or "(none)"
    missing = ", ".join(report["locales_missing"]) or "(none)"
    lines.append(f"Locales found ({len(report['locales_found'])}/7): {found}")
    lines.append(f"Locales missing ({len(report['locales_missing'])}/7): {missing}")

    if report["empty_msgstr_counts"]:
        empty_total = sum(report["empty_msgstr_counts"].values())
        lines.append(f"Empty PO msgstr entries: {empty_total}")
        for locale, count in sorted(report["empty_msgstr_counts"].items()):
            lines.append(f"  - {locale}: {count}")
    else:
        lines.append("Empty PO msgstr entries: 0 (no .po files found)")

    lines.append(f"Rust handler gaps: {len(report['rust_gaps'])}")
    for gap in report["rust_gaps"]:
        lines.append(f"  - {gap['file']}::{gap['symbol']}: {gap['detail']}")

    lines.append(f"Total findings: {report['total_findings']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check M10 localization coverage across Slint UI, PO locales, and Rust handlers."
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
        help="Exit with status 1 if total_findings > 0.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    report = run_check(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_report(report))
    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
