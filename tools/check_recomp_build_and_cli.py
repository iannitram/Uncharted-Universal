#!/usr/bin/env python3
"""Read-only auditor for crates/recomp build, CLI reuse, and iOS BB_NO_JIT coverage.

Refs: #944, #946, #860.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _read_text(path: Path) -> str:
    """Read UTF-8 text normalized to LF line endings."""
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _posix_rel(path: Path, root: Path) -> str:
    """Return a POSIX-normalized relative path string."""
    return path.relative_to(root).as_posix()


def _strip_hash_comments(text: str) -> str:
    """Strip `#` comments while respecting single- and double-quoted strings."""
    out_lines: list[str] = []
    for line in text.split("\n"):
        buf: list[str] = []
        in_single = False
        in_double = False
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "\\" and in_double and i + 1 < n:
                buf.append(ch)
                buf.append(line[i + 1])
                i += 2
                continue
            if ch == "'" and not in_double:
                in_single = not in_single
                buf.append(ch)
                i += 1
                continue
            if ch == '"' and not in_single:
                in_double = not in_double
                buf.append(ch)
                i += 1
                continue
            if ch == "#" and not in_single and not in_double:
                break
            buf.append(ch)
            i += 1
        out_lines.append("".join(buf))
    return "\n".join(out_lines)


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _match_char_literal_end(text: str, quote_pos: int) -> int | None:
    """If text[quote_pos] starts a Rust char/byte-char literal, return index after closing quote.

    Returns None when the quote begins a lifetime (e.g. `'a`, `'static`).
    """
    n = len(text)
    if quote_pos + 1 >= n:
        return None
    nxt = text[quote_pos + 1]
    if nxt == "\n" or nxt == "'":
        return None
    if nxt == "\\":
        i = quote_pos + 2
        if i >= n:
            return None
        esc = text[i]
        if esc in ("n", "r", "t", "\\", "'", '"', "0"):
            end = i + 1
        elif esc == "x":
            if i + 2 < n:
                end = i + 3
            else:
                return None
        elif esc == "u" and i + 1 < n and text[i + 1] == "{":
            close_brace = text.find("}", i + 2)
            if close_brace == -1 or close_brace - (i + 2) > 6:
                return None
            end = close_brace + 1
        else:
            return None
        if end < n and text[end] == "'":
            return end + 1
        return None
    if quote_pos + 2 < n and text[quote_pos + 2] == "'":
        return quote_pos + 3
    return None


def _strip_rust(
    text: str,
    *,
    strip_comments: bool = True,
    strip_strings: bool = True,
) -> str:
    """Strip Rust comments and optionally string/char literals safely.

    Handles:
    - Line comments `// ...`
    - Nested block comments `/* ... /* ... */ ... */`
    - Raw and byte-raw strings `r"..."`, `r#"..."#`, `br"..."`, `br#"..."#`
    - Normal and byte strings `"..."`, `b"..."`
    - Char and byte-char literals `'x'`, `'\\n'`, `b'x'` without misparsing lifetimes
    """
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]

        # Line comment
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                if not strip_comments:
                    out.append(text[i])
                i += 1
            if i < n and text[i] == "\n":
                out.append("\n")
                i += 1
            continue

        # Nested block comment
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            depth = 1
            i += 2
            if not strip_comments:
                out.append("/*")
            while i < n and depth > 0:
                if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
                    depth += 1
                    if not strip_comments:
                        out.append("/*")
                    i += 2
                elif text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    depth -= 1
                    if not strip_comments:
                        out.append("*/")
                    i += 2
                else:
                    if text[i] == "\n":
                        out.append("\n")
                    elif not strip_comments:
                        out.append(text[i])
                    else:
                        out.append(" ")
                    i += 1
            continue

        # Raw string r"..." / r#"..."# and byte-raw string br"..." / br#"..."#
        prev_is_ident = i > 0 and _is_ident_char(text[i - 1])
        if not prev_is_ident:
            prefix_len = 0
            if ch == "r":
                prefix_len = 1
            elif ch == "b" and i + 1 < n and text[i + 1] == "r":
                prefix_len = 2
            if prefix_len > 0:
                j = i + prefix_len
                hashes = 0
                while j < n and text[j] == "#":
                    hashes += 1
                    j += 1
                if j < n and text[j] == '"':
                    end_delim = '"' + ("#" * hashes)
                    if not strip_strings:
                        out.append(text[i : j + 1])
                    else:
                        out.append(" ")
                    j += 1
                    while j < n:
                        if text.startswith(end_delim, j):
                            if not strip_strings:
                                out.append(end_delim)
                            else:
                                out.append(" ")
                            j += len(end_delim)
                            break
                        if text[j] == "\n":
                            out.append("\n")
                        elif not strip_strings:
                            out.append(text[j])
                        else:
                            out.append(" ")
                        j += 1
                    i = j
                    continue

            # Byte string b"..."
            if ch == "b" and i + 1 < n and text[i + 1] == '"':
                if not strip_strings:
                    out.append('b"')
                else:
                    out.append(" ")
                i += 2
                while i < n:
                    c = text[i]
                    if c == "\\" and i + 1 < n:
                        if not strip_strings:
                            out.append(c)
                            out.append(text[i + 1])
                        elif text[i + 1] == "\n":
                            out.append("\n")
                        else:
                            out.append(" ")
                        i += 2
                        continue
                    if c == '"':
                        if not strip_strings:
                            out.append(c)
                        else:
                            out.append(" ")
                        i += 1
                        break
                    if c == "\n":
                        out.append("\n")
                    elif not strip_strings:
                        out.append(c)
                    else:
                        out.append(" ")
                    i += 1
                continue

            # Byte-char literal b'x'
            if ch == "b" and i + 1 < n and text[i + 1] == "'":
                end_pos = _match_char_literal_end(text, i + 1)
                if end_pos is not None:
                    if not strip_strings:
                        out.append(text[i:end_pos])
                    else:
                        out.append(" ")
                    i = end_pos
                    continue

        # Normal string "..."
        if ch == '"':
            if not strip_strings:
                out.append(ch)
            else:
                out.append(" ")
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    if not strip_strings:
                        out.append(c)
                        out.append(text[i + 1])
                    elif text[i + 1] == "\n":
                        out.append("\n")
                    else:
                        out.append(" ")
                    i += 2
                    continue
                if c == '"':
                    if not strip_strings:
                        out.append(c)
                    else:
                        out.append(" ")
                    i += 1
                    break
                if c == "\n":
                    out.append("\n")
                elif not strip_strings:
                    out.append(c)
                else:
                    out.append(" ")
                i += 1
            continue

        # Char literal (do not misparse lifetimes)
        if ch == "'":
            end_pos = _match_char_literal_end(text, i)
            if end_pos is not None:
                if not strip_strings:
                    out.append(text[i:end_pos])
                else:
                    out.append(" ")
                i = end_pos
                continue

        out.append(ch)
        i += 1
    return "".join(out)


def _extract_const_int(cleaned_rust: str, const_name: str) -> int | None:
    pattern = re.compile(
        rf"\bconst\s+{re.escape(const_name)}\b[^=;]*=\s*(0x[0-9a-fA-F_]+|[0-9][0-9_]*)\b"
    )
    match = pattern.search(cleaned_rust)
    if not match:
        return None
    raw = match.group(1).replace("_", "")
    try:
        return int(raw, 0)
    except ValueError:
        return None


def _check_recomp_build(
    root: Path,
    findings: list[dict[str, Any]],
    missing_files: list[str],
) -> None:
    cargo_path = root / "crates" / "recomp" / "Cargo.toml"
    build_rs_path = root / "crates" / "recomp" / "build.rs"
    lib_rs_path = root / "crates" / "recomp" / "src" / "lib.rs"
    src_dir = root / "crates" / "recomp" / "src"

    # 1a. Unconditional `cc` in [build-dependencies]
    if cargo_path.is_file():
        cargo_clean = _strip_hash_comments(_read_text(cargo_path))
        section = ""
        for line in cargo_clean.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            header_match = re.match(r"^\[(.+)\]$", stripped)
            if header_match:
                section = header_match.group(1).strip()
                continue
            if section == "build-dependencies" and re.match(r"^cc(?:\s*=|\.)", stripped):
                findings.append(
                    {
                        "id": "recomp_unconditional_cc_build_dep",
                        "category": "recomp_build",
                        "severity": "warning",
                        "file": "crates/recomp/Cargo.toml",
                        "message": (
                            "`cc` is declared under an unconditional [build-dependencies] "
                            "table instead of a target-gated [target.<cfg>.build-dependencies] table."
                        ),
                    }
                )
                break
    else:
        missing_files.append("crates/recomp/Cargo.toml")

    # 1b. Dead cargo:rustc-env=UU_RECOMP_LIB_DIR=
    build_rs_text: str | None = None
    if build_rs_path.is_file():
        build_rs_text = _read_text(build_rs_path)
        build_rs_no_comments = _strip_rust(
            build_rs_text, strip_comments=True, strip_strings=False
        )
        if "cargo:rustc-env=UU_RECOMP_LIB_DIR=" in build_rs_no_comments:
            referenced = False
            if src_dir.is_dir():
                for rs_file in sorted(src_dir.rglob("*.rs")):
                    rs_no_comments = _strip_rust(
                        _read_text(rs_file), strip_comments=True, strip_strings=False
                    )
                    if '"UU_RECOMP_LIB_DIR"' in rs_no_comments:
                        referenced = True
                        break
            if not referenced:
                findings.append(
                    {
                        "id": "recomp_dead_rustc_env_lib_dir",
                        "category": "recomp_build",
                        "severity": "warning",
                        "file": "crates/recomp/build.rs",
                        "message": (
                            "build.rs emits cargo:rustc-env=UU_RECOMP_LIB_DIR= but no .rs file "
                            'under crates/recomp/src/ references "UU_RECOMP_LIB_DIR".'
                        ),
                    }
                )
    else:
        missing_files.append("crates/recomp/build.rs")

    # 1c. API_VERSION / EXPECTED_API_VERSION mismatch or duplication
    if lib_rs_path.is_file():
        if build_rs_text is not None:
            build_clean = _strip_rust(
                build_rs_text, strip_comments=True, strip_strings=True
            )
            lib_clean = _strip_rust(
                _read_text(lib_rs_path), strip_comments=True, strip_strings=True
            )
            expected_ver = _extract_const_int(build_clean, "EXPECTED_API_VERSION")
            api_ver = _extract_const_int(lib_clean, "API_VERSION")
            if expected_ver is not None and api_ver is not None:
                if expected_ver != api_ver:
                    findings.append(
                        {
                            "id": "recomp_api_version_mismatch",
                            "category": "recomp_build",
                            "severity": "error",
                            "file": "crates/recomp/build.rs",
                            "expected_api_version": expected_ver,
                            "api_version": api_ver,
                            "message": (
                                f"EXPECTED_API_VERSION ({expected_ver}) in build.rs does not match "
                                f"API_VERSION ({api_ver}) in src/lib.rs."
                            ),
                        }
                    )
                else:
                    findings.append(
                        {
                            "id": "recomp_duplicated_api_version_const",
                            "category": "recomp_build",
                            "severity": "warning",
                            "file": "crates/recomp/build.rs",
                            "expected_api_version": expected_ver,
                            "api_version": api_ver,
                            "message": (
                                f"EXPECTED_API_VERSION and API_VERSION both hardcode {api_ver} "
                                "instead of sharing a single source of truth."
                            ),
                        }
                    )
    else:
        missing_files.append("crates/recomp/src/lib.rs")


def _check_recomp_cli(
    root: Path,
    findings: list[dict[str, Any]],
    missing_files: list[str],
) -> None:
    main_rs_path = root / "crates" / "recomp" / "src" / "main.rs"
    src_dir = root / "crates" / "recomp" / "src"

    if main_rs_path.is_file():
        main_clean = _strip_rust(
            _read_text(main_rs_path), strip_comments=True, strip_strings=True
        )
        if re.search(r"\bconst\s+DEFAULT_GAME_DIR\b", main_clean):
            findings.append(
                {
                    "id": "recomp_hardcoded_default_game_dir",
                    "category": "recomp_cli",
                    "severity": "warning",
                    "file": "crates/recomp/src/main.rs",
                    "message": (
                        "main.rs defines `const DEFAULT_GAME_DIR` instead of reusing core game "
                        "discovery (dump_folder / BB_GAME_DIR)."
                    ),
                }
            )
        has_load_image = bool(re.search(r"\bload_image\s*\(", main_clean))
        has_recomp_inputs = bool(re.search(r"\brecomp_inputs\s*\(", main_clean))
        has_from_image = bool(re.search(r"\brecomp_inputs_from_image\s*\(", main_clean))
        if has_load_image and has_recomp_inputs and not has_from_image:
            findings.append(
                {
                    "id": "recomp_triple_image_parse",
                    "category": "recomp_cli",
                    "severity": "warning",
                    "file": "crates/recomp/src/main.rs",
                    "message": (
                        "main.rs calls both load_image() and recomp_inputs() without reusing "
                        "recomp_inputs_from_image()."
                    ),
                }
            )
    else:
        missing_files.append("crates/recomp/src/main.rs")

    expand_home_files: list[str] = []
    if src_dir.is_dir():
        for rs_file in sorted(src_dir.rglob("*.rs")):
            cleaned = _strip_rust(
                _read_text(rs_file), strip_comments=True, strip_strings=True
            )
            if re.search(r"\bfn\s+expand_home\b", cleaned):
                expand_home_files.append(_posix_rel(rs_file, root))
    if expand_home_files:
        findings.append(
            {
                "id": "recomp_duplicate_expand_home",
                "category": "recomp_cli",
                "severity": "warning",
                "file": expand_home_files[0],
                "files": expand_home_files,
                "message": (
                    "Duplicate `fn expand_home` defined in crates/recomp/src/: "
                    + ", ".join(expand_home_files)
                ),
            }
        )


def _check_ios_nojit(
    root: Path,
    findings: list[dict[str, Any]],
    missing_files: list[str],
) -> None:
    workflow_rel = ".github/workflows/apple-recomp.yml"
    workflow_path = root / workflow_rel
    if workflow_path.is_file():
        wf_clean = _strip_hash_comments(_read_text(workflow_path))
        has_nojit = "BB_NO_JIT" in wf_clean
        has_sim = bool(
            re.search(r"\biphonesimulator\b", wf_clean, re.IGNORECASE)
            or re.search(r"\bsimctl\b", wf_clean, re.IGNORECASE)
        )
        if not (has_nojit and has_sim):
            missing_parts: list[str] = []
            if not has_nojit:
                missing_parts.append("BB_NO_JIT")
            if not has_sim:
                missing_parts.append("iphonesimulator/simctl")
            findings.append(
                {
                    "id": "workflow_missing_ios_simulator_nojit",
                    "category": "ios_nojit",
                    "severity": "warning",
                    "file": workflow_rel,
                    "missing": missing_parts,
                    "message": (
                        f"{workflow_rel} is missing required iOS simulator no-JIT coverage: "
                        + ", ".join(missing_parts)
                    ),
                }
            )
    else:
        missing_files.append(workflow_rel)

    e2e_candidates = (
        "crates/recomp/tests/e2e.rs",
        "tests/recomp/fixture.rs",
        "tests/recomp/host.c",
    )
    combined_chunks: list[str] = []
    present_rel: list[str] = []
    for rel in e2e_candidates:
        candidate = root / rel
        if candidate.is_file():
            present_rel.append(rel)
            raw = _read_text(candidate)
            combined_chunks.append(
                _strip_rust(raw, strip_comments=True, strip_strings=False)
            )
        else:
            missing_files.append(rel)

    if present_rel:
        combined = "\n".join(combined_chunks)
        missing_categories: list[str] = []
        if not re.search(r"\bfs\s*:|\bgs\s*:|\btls\b", combined, re.IGNORECASE):
            missing_categories.append("tls")
        if not re.search(r"\bbbcpu_call\b", combined):
            missing_categories.append("nested_callback")
        if not re.search(r"\b(?:setjmp|longjmp)\b", combined):
            missing_categories.append("unwind")
        if missing_categories:
            findings.append(
                {
                    "id": "recomp_e2e_missing_edge_cases",
                    "category": "ios_nojit",
                    "severity": "warning",
                    "file": present_rel[0],
                    "files": present_rel,
                    "missing_categories": missing_categories,
                    "message": (
                        "Recomp e2e/fixture files are missing edge-case coverage categories: "
                        + ", ".join(missing_categories)
                    ),
                }
            )


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 4 checks against repo_root."""
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    _check_recomp_build(repo_root, findings, missing_files)
    _check_recomp_cli(repo_root, findings, missing_files)
    _check_ios_nojit(repo_root, findings, missing_files)

    counts = {
        "recomp_build": sum(1 for f in findings if f["category"] == "recomp_build"),
        "recomp_cli": sum(1 for f in findings if f["category"] == "recomp_cli"),
        "ios_nojit": sum(1 for f in findings if f["category"] == "ios_nojit"),
    }
    return {
        "findings": findings,
        "missing_files": sorted(set(missing_files)),
        "counts": counts,
        "total_findings": len(findings),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit crates/recomp build, CLI reuse, and iOS BB_NO_JIT coverage."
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
        dest="as_json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when total_findings > 0.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root)
    if not repo_root.exists() or not repo_root.is_dir():
        print(f"error: invalid --repo-root: {repo_root}", file=sys.stderr)
        return 2

    report = audit_repo(repo_root)
    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(
            f"recomp build/cli/ios-nojit audit: {report['total_findings']} finding(s) "
            f"(recomp_build={report['counts']['recomp_build']}, "
            f"recomp_cli={report['counts']['recomp_cli']}, "
            f"ios_nojit={report['counts']['ios_nojit']})"
        )
        for finding in report["findings"]:
            print(f"- [{finding['severity']}] {finding['id']} ({finding['file']}): {finding['message']}")

    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
