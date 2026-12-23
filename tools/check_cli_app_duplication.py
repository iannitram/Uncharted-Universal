#!/usr/bin/env python3
"""Audit CLI/app duplication for RuntimeRunner, patches.json, and Steam/Relay helpers.

Checks (Refs #931, #925):
  1. ``cli_runtime_runner_wrapper``: ``crates/cli/src/commands.rs`` defines
     ``struct RuntimeRunner`` while ``crates/core/src/launch.rs`` defines
     ``struct ChildRunner``.
  2. ``duplicate_patch_selection_reader``: both ``crates/cli/src/commands.rs``
     and ``crates/core/src/prepare.rs`` define ``fn read_selection`` or both
     reference ``"BB_PATCHES_CONFIG"``.
  3. ``case_sensitive_xml_extension_check``: ``crates/cli/src/commands.rs`` or
     ``crates/core/src/prepare.rs`` uses ``.ends_with(".xml")`` without
     case-insensitive extension matching.
  4. ``cli_setup_custom_cx_struct``: ``crates/cli/src/setup.rs`` defines
     ``struct Cx``.
  5. ``duplicate_close_steam_fn``: ``fn close_steam`` is defined in more than
     one file across ``crates/cli/src/**/*.rs`` and ``app/src/**/*.rs``.
  6. ``duplicate_sibling_binary_lookup``: 2 or more distinct files under
     ``app/src/**/*.rs`` define sibling binary helpers (``fn cli_path``,
     ``fn probe_path``, ``fn desktop_relay``).
  7. ``duplicate_app_temp_test_struct``: ``struct Temp`` or ``struct TempDir``
     is defined in more than one file under ``app/src/**/*.rs``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

STRUCT_RUNTIME_RUNNER_RE = re.compile(r"\bstruct\s+RuntimeRunner\b")
STRUCT_CHILD_RUNNER_RE = re.compile(r"\bstruct\s+ChildRunner\b")
FN_READ_SELECTION_RE = re.compile(r"\bfn\s+read_selection\b")
STRUCT_CX_RE = re.compile(r"\bstruct\s+Cx\b")
FN_CLOSE_STEAM_RE = re.compile(r"\bfn\s+close_steam\b")
FN_SIBLING_HELPER_RE = re.compile(r"\bfn\s+(?:cli_path|probe_path|desktop_relay)\b")
STRUCT_TEMP_RE = re.compile(r"\bstruct\s+(?:Temp|TempDir)\b")
CASE_INSENSITIVE_XML_RE = re.compile(
    r'eq_ignore_ascii_case\s*\(\s*"xml"\s*\)|to_ascii_lowercase\s*\(\s*\)'
)

BB_PATCHES_CONFIG_LITERAL = '"BB_PATCHES_CONFIG"'
ENDS_WITH_XML_LITERAL = '.ends_with(".xml")'


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _lex_rust_views(source: str) -> tuple[str, str]:
    """Return ``(code_only, comments_stripped)`` with identical length and newlines.

    Handles line comments (``//``), nested block comments (``/* ... */``),
    raw strings (``r"..."``, ``r#"..."#``, ``br"..."``, ``br#"..."#``),
    normal/byte strings with escapes, and char/byte-char literals without
    misparsing Rust lifetimes (``'a``, ``'static``).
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

        code_chars.append(ch)
        nocomment_chars.append(ch)
        i += 1

    return "".join(code_chars), "".join(nocomment_chars)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")


def _iter_rs_files(base_dir: Path, repo_root: Path) -> list[tuple[Path, str]]:
    if not base_dir.is_dir():
        return []
    items: list[tuple[Path, str]] = []
    for path in sorted(base_dir.rglob("*.rs")):
        if not path.is_file():
            continue
        items.append((path, path.relative_to(repo_root).as_posix()))
    return items


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 5 CLI/app duplication checks against ``repo_root``."""
    root = repo_root.resolve()
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    def load_optional_rust(rel_posix: str) -> tuple[str, str] | None:
        path = root / rel_posix
        if not path.is_file():
            missing_files.append(rel_posix)
            return None
        return _lex_rust_views(_read_text(path))

    commands_rel = "crates/cli/src/commands.rs"
    launch_rel = "crates/core/src/launch.rs"
    prepare_rel = "crates/core/src/prepare.rs"
    setup_rel = "crates/cli/src/setup.rs"

    commands_views = load_optional_rust(commands_rel)
    launch_views = load_optional_rust(launch_rel)
    prepare_views = load_optional_rust(prepare_rel)
    setup_views = load_optional_rust(setup_rel)

    # 1. RuntimeRunner wrapper duplication (#931 Finding 1)
    if (
        commands_views is not None
        and launch_views is not None
        and STRUCT_RUNTIME_RUNNER_RE.search(commands_views[0])
        and STRUCT_CHILD_RUNNER_RE.search(launch_views[0])
    ):
        findings.append(
            {
                "id": "cli_runtime_runner_wrapper",
                "category": "cli_runner_and_patches",
                "files": [commands_rel, launch_rel],
                "detail": (
                    "crates/cli/src/commands.rs defines struct RuntimeRunner while "
                    "crates/core/src/launch.rs already defines struct ChildRunner."
                ),
            }
        )

    # 2a. Patch selection reader duplication (#931 Finding 2)
    if commands_views is not None and prepare_views is not None:
        both_read_selection = bool(
            FN_READ_SELECTION_RE.search(commands_views[0])
            and FN_READ_SELECTION_RE.search(prepare_views[0])
        )
        both_bb_patches_env = (
            BB_PATCHES_CONFIG_LITERAL in commands_views[1]
            and BB_PATCHES_CONFIG_LITERAL in prepare_views[1]
        )
        if both_read_selection or both_bb_patches_env:
            reasons: list[str] = []
            if both_read_selection:
                reasons.append("both define fn read_selection")
            if both_bb_patches_env:
                reasons.append('both reference "BB_PATCHES_CONFIG"')
            findings.append(
                {
                    "id": "duplicate_patch_selection_reader",
                    "category": "cli_runner_and_patches",
                    "files": [commands_rel, prepare_rel],
                    "detail": (
                        "Duplicate patch selection logic between commands.rs and "
                        f"prepare.rs ({'; '.join(reasons)})."
                    ),
                }
            )

    # 2b. Case-sensitive .xml extension check (#931 Finding 2)
    xml_case_sensitive_files: list[str] = []
    for rel_posix, views in (
        (commands_rel, commands_views),
        (prepare_rel, prepare_views),
    ):
        if views is None:
            continue
        _code_only, nocomment = views
        if ENDS_WITH_XML_LITERAL in nocomment and not CASE_INSENSITIVE_XML_RE.search(
            nocomment
        ):
            xml_case_sensitive_files.append(rel_posix)

    if xml_case_sensitive_files:
        findings.append(
            {
                "id": "case_sensitive_xml_extension_check",
                "category": "cli_runner_and_patches",
                "files": xml_case_sensitive_files,
                "detail": (
                    'Uses case-sensitive .ends_with(".xml") without '
                    'eq_ignore_ascii_case("xml") or to_ascii_lowercase().'
                ),
            }
        )

    # 3a. CLI setup.rs custom Cx harness (#925 Finding 1)
    if setup_views is not None and STRUCT_CX_RE.search(setup_views[0]):
        findings.append(
            {
                "id": "cli_setup_custom_cx_struct",
                "category": "app_cli_helpers",
                "files": [setup_rel],
                "detail": "crates/cli/src/setup.rs defines custom struct Cx.",
            }
        )

    cli_files = _iter_rs_files(root / "crates" / "cli" / "src", root)
    app_files = _iter_rs_files(root / "app" / "src", root)

    # 3b. Duplicate fn close_steam across crates/cli/src and app/src (#925 Finding 1)
    close_steam_files: list[str] = []
    for rs_path, rel_posix in cli_files + app_files:
        code_only, _ = _lex_rust_views(_read_text(rs_path))
        if FN_CLOSE_STEAM_RE.search(code_only):
            close_steam_files.append(rel_posix)
    if len(close_steam_files) > 1:
        findings.append(
            {
                "id": "duplicate_close_steam_fn",
                "category": "app_cli_helpers",
                "files": close_steam_files,
                "detail": (
                    "fn close_steam is defined in multiple files across "
                    "crates/cli/src and app/src."
                ),
            }
        )

    # 3c. Duplicate sibling binary lookup helpers under app/src (#925 Finding 1)
    sibling_helper_files: list[str] = []
    temp_struct_files: list[str] = []
    for rs_path, rel_posix in app_files:
        code_only, _ = _lex_rust_views(_read_text(rs_path))
        if FN_SIBLING_HELPER_RE.search(code_only):
            sibling_helper_files.append(rel_posix)
        if STRUCT_TEMP_RE.search(code_only):
            temp_struct_files.append(rel_posix)

    if len(sibling_helper_files) >= 2:
        findings.append(
            {
                "id": "duplicate_sibling_binary_lookup",
                "category": "app_cli_helpers",
                "files": sibling_helper_files,
                "detail": (
                    "Sibling binary lookup helpers (cli_path / probe_path / "
                    "desktop_relay) are defined in 2 or more files under app/src."
                ),
            }
        )

    # 4. Duplicate test Temp / TempDir structs under app/src (#925 Finding 2)
    if len(temp_struct_files) > 1:
        findings.append(
            {
                "id": "duplicate_app_temp_test_struct",
                "category": "app_cli_helpers",
                "files": temp_struct_files,
                "detail": (
                    "struct Temp or struct TempDir is defined in multiple files "
                    "under app/src."
                ),
            }
        )

    counts = {
        "cli_runner_and_patches": sum(
            1 for f in findings if f["category"] == "cli_runner_and_patches"
        ),
        "app_cli_helpers": sum(
            1 for f in findings if f["category"] == "app_cli_helpers"
        ),
    }

    return {
        "findings": findings,
        "missing_files": missing_files,
        "counts": counts,
        "total_findings": len(findings),
    }


def _format_text_report(result: dict[str, Any]) -> str:
    lines: list[str] = [
        "CLI / App Duplication Audit",
        "===========================",
        f"cli_runner_and_patches: {result['counts']['cli_runner_and_patches']}",
        f"app_cli_helpers: {result['counts']['app_cli_helpers']}",
    ]
    if result["missing_files"]:
        lines.append("Missing optional files:")
        for rel in result["missing_files"]:
            lines.append(f"  - {rel}")

    lines.append(f"Findings ({result['total_findings']}):")
    for finding in result["findings"]:
        files_str = ", ".join(finding["files"])
        lines.append(
            f"  - [{finding['id']}] ({finding['category']}) {finding['detail']} "
            f"[{files_str}]"
        )

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Audit CLI RuntimeRunner, patches.json, and Steam/Relay helper duplication."
        )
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
