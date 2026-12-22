#!/usr/bin/env python3
"""Audit M19 save-preserving updater wiring across app, CLI, core, and packaging.

Checks (Refs #872):
  1. Production ``update::update(`` callers in ``app/src/**/*.rs`` and
     ``crates/cli/src/**/*.rs`` (excluding tests).
  2. Orphaned packaging markers (``LINUX_BUILD``, ``NO_UPDATE_CHECK``) written
     in ``packaging/linux/package.sh`` without Rust readers.
  3. Stale ``install.sh`` repository slug (``spacepepperoni/uncharted_Linux``).
  4. Unguarded ``install_all_pulled(`` overwrite path in
     ``crates/cli/src/commands/hub.rs`` without ``update::update(``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

MARKERS: tuple[str, ...] = ("LINUX_BUILD", "NO_UPDATE_CHECK")
STALE_INSTALL_SLUG: str = "spacepepperoni/uncharted_Linux"

UPDATE_CALL_RE = re.compile(r"\b(?:uncharted_core::)?update::update\s*\(")
INSTALL_ALL_PULLED_RE = re.compile(r"\binstall_all_pulled\s*\(")
CFG_TEST_MOD_RE = re.compile(
    r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]"
    r"(?:\s*#\[[^\]]*\])*"
    r"(?:\s*(?:pub(?:\s*\([^)]*\))?\s+)?)"
    r"(?:mod\s+[A-Za-z_][A-Za-z0-9_]*\s*\{|(?:(?:async|unsafe|const)\s+)*fn\s+[A-Za-z_][A-Za-z0-9_]*\b[^{;]*\{)"
)


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _lex_rust_views(source: str) -> tuple[str, str]:
    """Return ``(code_only, comments_stripped)`` with identical length and newlines.

    Handles:
      - Line comments (``// ...``)
      - Nested block comments (``/* ... /* ... */ ... */``)
      - Raw strings (``r"..."``, ``r#"..."#``, ``br"..."``, ``br#"..."#``)
      - Normal & byte strings (``"..."``, ``b"..."``) with escapes
      - Char & byte-char literals (``'x'``, ``'\\n'``, ``'\\''``, ``b'x'``)
        without misparsing Rust lifetimes (``'a``, ``'static``).
    """
    text = source.replace("\r\n", "\n")
    n = len(text)
    code_chars: list[str] = []
    nocomment_chars: list[str] = []
    i = 0

    def emit_blank(start: int, end: int, into_nocomment: bool) -> None:
        for k in range(start, end):
            ch = text[k]
            rep = "\n" if ch == "\n" else " "
            code_chars.append(rep)
            if into_nocomment:
                nocomment_chars.append(rep)
            else:
                nocomment_chars.append(ch)

    while i < n:
        ch = text[i]

        # Line comment: // ...
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i + 2)
            if end == -1:
                end = n
            emit_blank(i, end, into_nocomment=True)
            i = end
            continue

        # Nested block comment: /* ... */
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if text[j] == "/" and j + 1 < n and text[j + 1] == "*":
                    depth += 1
                    j += 2
                elif text[j] == "*" and j + 1 < n and text[j + 1] == "/":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            emit_blank(i, j, into_nocomment=True)
            i = j
            continue

        # Raw string literal: r"..." / r#"..."# / br"..." / br#"..."#
        prev_is_ident = i > 0 and _is_ident_char(text[i - 1])
        if not prev_is_ident and ch in ("r", "b"):
            prefix_len = 0
            if ch == "r":
                prefix_len = 1
            elif ch == "b" and i + 1 < n and text[i + 1] == "r":
                prefix_len = 2

            if prefix_len > 0:
                k = i + prefix_len
                hashes = 0
                while k < n and text[k] == "#":
                    hashes += 1
                    k += 1
                if k < n and text[k] == '"':
                    end_delim = '"' + ("#" * hashes)
                    end_pos = text.find(end_delim, k + 1)
                    if end_pos == -1:
                        end = n
                    else:
                        end = end_pos + len(end_delim)
                    emit_blank(i, end, into_nocomment=False)
                    i = end
                    continue

        # Byte string literal: b"..."
        if not prev_is_ident and ch == "b" and i + 1 < n and text[i + 1] == '"':
            j = i + 2
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            emit_blank(i, j, into_nocomment=False)
            i = j
            continue

        # Normal string literal: "..."
        if ch == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            emit_blank(i, j, into_nocomment=False)
            i = j
            continue

        # Byte char literal: b'x' / b'\x'
        if not prev_is_ident and ch == "b" and i + 1 < n and text[i + 1] == "'":
            quote_idx = i + 1
            if quote_idx + 1 < n and text[quote_idx + 1] == "\\":
                j = quote_idx + 2
                while j < n and text[j] != "\n":
                    if text[j] == "\\" and j + 1 < n:
                        j += 2
                    elif text[j] == "'":
                        j += 1
                        emit_blank(i, j, into_nocomment=False)
                        i = j
                        break
                    else:
                        j += 1
                else:
                    code_chars.append(ch)
                    nocomment_chars.append(ch)
                    i += 1
                continue
            if (
                quote_idx + 2 < n
                and text[quote_idx + 1] not in ("'", "\n")
                and text[quote_idx + 2] == "'"
            ):
                emit_blank(i, quote_idx + 3, into_nocomment=False)
                i = quote_idx + 3
                continue

        # Char literal vs lifetime: 'x' / '\n' / '\u{...}' vs 'a / 'static
        if ch == "'":
            if i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                closed = False
                while j < n and text[j] != "\n":
                    if text[j] == "\\" and j + 1 < n:
                        j += 2
                    elif text[j] == "'":
                        j += 1
                        closed = True
                        break
                    else:
                        j += 1
                if closed:
                    emit_blank(i, j, into_nocomment=False)
                    i = j
                    continue
            elif (
                i + 2 < n
                and text[i + 1] not in ("'", "\n")
                and text[i + 2] == "'"
            ):
                emit_blank(i, i + 3, into_nocomment=False)
                i = i + 3
                continue
            # Otherwise it's a Rust lifetime token; keep verbatim.

        code_chars.append(ch)
        nocomment_chars.append(ch)
        i += 1

    return "".join(code_chars), "".join(nocomment_chars)


def _blank_span_preserving_newlines(text: str, start: int, end: int) -> str:
    masked = "".join("\n" if ch == "\n" else " " for ch in text[start:end])
    return text[:start] + masked + text[end:]


def strip_cfg_test_blocks(code_only: str, comments_stripped: str) -> tuple[str, str]:
    """Blank out ``#[cfg(test)] mod <name> { ... }`` blocks while preserving newlines."""
    out_code = code_only
    out_nocomment = comments_stripped
    pos = 0
    while True:
        match = CFG_TEST_MOD_RE.search(out_code, pos)
        if not match:
            break
        brace_start = match.end() - 1
        depth = 1
        j = brace_start + 1
        n = len(out_code)
        while j < n and depth > 0:
            if out_code[j] == "{":
                depth += 1
            elif out_code[j] == "}":
                depth -= 1
            j += 1
        span_start = match.start()
        span_end = j
        out_code = _blank_span_preserving_newlines(out_code, span_start, span_end)
        out_nocomment = _blank_span_preserving_newlines(
            out_nocomment, span_start, span_end
        )
        pos = span_end
    return out_code, out_nocomment


def _is_test_rs_file(rel_path: Path) -> bool:
    return "tests" in rel_path.parts[:-1] or rel_path.name == "tests.rs"


def _iter_rs_files(base_dir: Path, repo_root: Path) -> list[tuple[Path, str]]:
    if not base_dir.is_dir():
        return []
    items: list[tuple[Path, str]] = []
    for path in sorted(base_dir.rglob("*.rs")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_root)
        if _is_test_rs_file(rel):
            continue
        items.append((path, rel.as_posix()))
    return items


def _line_number_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")


def _strip_shell_comments(source: str) -> list[tuple[int, str]]:
    """Return non-comment ``(line_no, line_text)`` pairs from a shell script."""
    result: list[tuple[int, str]] = []
    for idx, line in enumerate(source.replace("\r\n", "\n").split("\n"), start=1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        result.append((idx, line))
    return result


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all M19 updater wiring audits against ``repo_root``."""
    root = repo_root.resolve()
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    app_src = root / "app" / "src"
    cli_src = root / "crates" / "cli" / "src"
    core_src = root / "crates" / "core" / "src"

    # 1. Production update::update( callers in app/src and crates/cli/src
    production_update_callers: list[dict[str, Any]] = []
    for src_dir in (app_src, cli_src):
        for rs_path, rel_posix in _iter_rs_files(src_dir, root):
            raw = _read_text(rs_path)
            code_only, nocomment = _lex_rust_views(raw)
            code_only, _ = strip_cfg_test_blocks(code_only, nocomment)
            for match in UPDATE_CALL_RE.finditer(code_only):
                production_update_callers.append(
                    {
                        "file": rel_posix,
                        "line": _line_number_at(code_only, match.start()),
                    }
                )

    if (app_src.is_dir() or cli_src.is_dir()) and not production_update_callers:
        findings.append(
            {
                "id": "missing_production_update_caller",
                "files": ["app/src", "crates/cli/src"],
                "detail": (
                    "No non-test production callers of update::update( found in "
                    "app/src/**/*.rs or crates/cli/src/**/*.rs."
                ),
            }
        )

    # 2. Orphaned package markers (LINUX_BUILD, NO_UPDATE_CHECK)
    package_sh = root / "packaging" / "linux" / "package.sh"
    markers_written: set[str] = set()
    if package_sh.is_file():
        for _line_no, line in _strip_shell_comments(_read_text(package_sh)):
            for marker in MARKERS:
                if marker in line:
                    markers_written.add(marker)
    else:
        missing_files.append("packaging/linux/package.sh")

    marker_readers: dict[str, list[dict[str, Any]]] = {m: [] for m in MARKERS}
    for src_dir in (app_src, core_src, cli_src):
        for rs_path, rel_posix in _iter_rs_files(src_dir, root):
            raw = _read_text(rs_path)
            code_only, nocomment = _lex_rust_views(raw)
            _, nocomment_prod = strip_cfg_test_blocks(code_only, nocomment)
            for marker in MARKERS:
                needle = f'"{marker}"'
                start = 0
                while True:
                    idx = nocomment_prod.find(needle, start)
                    if idx == -1:
                        break
                    marker_readers[marker].append(
                        {
                            "file": rel_posix,
                            "line": _line_number_at(nocomment_prod, idx),
                        }
                    )
                    start = idx + len(needle)

    for marker in MARKERS:
        should_check = marker in markers_written or app_src.is_dir()
        if should_check and not marker_readers[marker]:
            finding_id = f"orphaned_marker_{marker.lower()}"
            rel_list = ["packaging/linux/package.sh"] if package_sh.is_file() else []
            findings.append(
                {
                    "id": finding_id,
                    "files": rel_list,
                    "detail": (
                        f'Marker "{marker}" has no non-test Rust string literal '
                        "reader across app/src, crates/core/src, or crates/cli/src."
                    ),
                }
            )

    # 3. Stale install.sh upstream slug
    install_sh = root / "install.sh"
    if install_sh.is_file():
        stale_lines: list[int] = []
        for line_no, line in _strip_shell_comments(_read_text(install_sh)):
            if STALE_INSTALL_SLUG in line:
                stale_lines.append(line_no)
        if stale_lines:
            lines_str = ", ".join(str(ln) for ln in stale_lines)
            findings.append(
                {
                    "id": "stale_install_sh_repo_slug",
                    "files": ["install.sh"],
                    "detail": (
                        f"Found stale upstream slug {STALE_INSTALL_SLUG} in "
                        f"install.sh (line(s): {lines_str})."
                    ),
                }
            )
    else:
        missing_files.append("install.sh")

    # 4. Unguarded install_all_pulled overwrite path in crates/cli/src/commands/hub.rs
    hub_rs = root / "crates" / "cli" / "src" / "commands" / "hub.rs"
    if hub_rs.is_file():
        hub_code, hub_nocomment = _lex_rust_views(_read_text(hub_rs))
        hub_code_prod, _ = strip_cfg_test_blocks(hub_code, hub_nocomment)
        if INSTALL_ALL_PULLED_RE.search(hub_code_prod) and not UPDATE_CALL_RE.search(
            hub_code_prod
        ):
            findings.append(
                {
                    "id": "hub_pull_unguarded_overwrite",
                    "files": ["crates/cli/src/commands/hub.rs"],
                    "detail": (
                        "crates/cli/src/commands/hub.rs calls install_all_pulled( "
                        "without calling update::update( in the same file."
                    ),
                }
            )
    else:
        missing_files.append("crates/cli/src/commands/hub.rs")

    return {
        "production_update_callers": production_update_callers,
        "marker_readers": marker_readers,
        "findings": findings,
        "missing_files": missing_files,
        "total_findings": len(findings),
    }


def _format_text_report(result: dict[str, Any]) -> str:
    lines: list[str] = [
        "M19 Updater Wiring Audit",
        "========================",
        f"Production update::update( callers: {len(result['production_update_callers'])}",
    ]
    for caller in result["production_update_callers"]:
        lines.append(f"  - {caller['file']}:{caller['line']}")

    lines.append("Marker readers:")
    for marker in MARKERS:
        readers = result["marker_readers"][marker]
        lines.append(f"  - {marker}: {len(readers)}")
        for reader in readers:
            lines.append(f"      * {reader['file']}:{reader['line']}")

    if result["missing_files"]:
        lines.append("Missing optional files:")
        for rel in result["missing_files"]:
            lines.append(f"  - {rel}")

    lines.append(f"Findings ({result['total_findings']}):")
    for finding in result["findings"]:
        lines.append(f"  - [{finding['id']}] {finding['detail']}")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit M19 save-preserving updater wiring across the repository."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to the repository root (default: parent directory of tools/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any findings are reported.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    result = audit_repo(args.repo_root)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(_format_text_report(result))

    if args.strict and result["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
