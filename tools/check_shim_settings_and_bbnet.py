#!/usr/bin/env python3
"""Audit bbport_settings drift and bbnet/loader/atrac9 build-graph divergence.

Wave Train 13, Wave 3 (Refs #1000, #963).
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_DEAD_BLOODBORNE_SETTINGS: tuple[str, ...] = (
    "cheat_no_death",
    "cheat_rally_no_decay",
    "tweak_no_rally",
    "tweak_ragdoll",
)

_OUTPUT_WIDTHS_RE = re.compile(r"\bOutputWidths\b[^{};]*\{([^}]*)\}")
_RESOLUTIONS_BLOCK_RE = re.compile(r"\bRESOLUTIONS\b[^=]*=\s*(?:&\s*)?\[([^\]]*)\]", re.DOTALL)
_WXH_STR_RE = re.compile(r'"(\d{3,5})\s*x\s*(\d{3,5})"')
_INT_LITERAL_RE = re.compile(r"\b(\d[\d']*)\b")
_LEGACY_VBLANK_OR_ANAGLYPH_RE = re.compile(r"\bvblank_hz\s*==\s*45\b|\bStereoAnaglyph\b")
_CMAKE_TARGET_LINK_BBGPU_RE = re.compile(
    r"\btarget_link_libraries\s*\(\s*bbgpu\b([^)]*)\)", re.IGNORECASE | re.DOTALL
)
_CMAKE_BBNET_GUARD_RE = re.compile(r"\b(?:BB_ONLINE|ENABLE_BBNET)\b")
_SHIM_BBNET_REGISTER_RE = re.compile(r"\bbbnet_register\s*\(")
_SHIM_BB_ONLINE_GUARD_RE = re.compile(
    r"^\s*#\s*if(?:def)?\b.*\bBB_ONLINE\b", re.MULTILINE
)
_CMAKE_ADD_BB_PROBE_RE = re.compile(
    r"\badd_executable\s*\(\s*bb-probe\b", re.IGNORECASE
)
_CMAKE_ADD_UNCHARTED_RUN_RE = re.compile(
    r"\badd_executable\s*\(\s*uncharted-run\b", re.IGNORECASE
)
_ATRAC9_COMPILE_RE = re.compile(
    r"(?:LibAtrac9|atrac9)[^\n]*\.c\b|\bLibAtrac9\b", re.IGNORECASE
)


def _read_text(path: Path) -> str:
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _strip_hash_comments(source: str) -> str:
    """Strip # line comments outside double-quoted strings (CMake / shell)."""
    out: list[str] = []
    n = len(source)
    i = 0
    in_string = False

    while i < n:
        ch = source[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                out.append(ch)
                out.append(source[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            out.append(ch)
            i += 1
            continue

        if ch == '"':
            in_string = True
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


def _parse_header_widths(code_with_strings: str) -> set[int]:
    widths: set[int] = set()
    m = _OUTPUT_WIDTHS_RE.search(code_with_strings)
    if m:
        for num in _INT_LITERAL_RE.findall(m.group(1)):
            cleaned = num.replace("'", "")
            if cleaned.isdigit():
                widths.add(int(cleaned))
    if not widths:
        for w_str, _h_str in _WXH_STR_RE.findall(code_with_strings):
            widths.add(int(w_str))
    return widths


def _parse_rs_resolution_widths(code_with_strings: str) -> set[int]:
    widths: set[int] = set()
    m = _RESOLUTIONS_BLOCK_RE.search(code_with_strings)
    if not m:
        return widths
    for w_str, _h_str in _WXH_STR_RE.findall(m.group(1)):
        widths.add(int(w_str))
    return widths


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run bbport_settings and bbnet/build-graph divergence checks."""
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    settings_h = repo_root / "gpu" / "shim" / "bbport_settings.h"
    settings_cpp = repo_root / "gpu" / "shim" / "bbport_settings.cpp"
    vm_settings_rs = repo_root / "app" / "src" / "vm" / "settings.rs"
    cmake_file = repo_root / "gpu" / "CMakeLists.txt"
    bbgpu_cpp = repo_root / "gpu" / "shim" / "bbgpu.cpp"
    runtime_build_rs = repo_root / "crates" / "runtime" / "build.rs"
    build_sh = repo_root / "build.sh"

    settings_h_code_with_strings = ""
    settings_h_code_no_strings = ""
    if settings_h.is_file():
        raw_h = _read_text(settings_h)
        settings_h_code_with_strings = _strip_comments_and_strings(raw_h, keep_strings=True)
        settings_h_code_no_strings = _strip_comments_and_strings(raw_h, keep_strings=False)
    else:
        missing_files.append("gpu/shim/bbport_settings.h")

    settings_cpp_code_no_strings = ""
    if settings_cpp.is_file():
        raw_cpp = _read_text(settings_cpp)
        settings_cpp_code_no_strings = _strip_comments_and_strings(raw_cpp, keep_strings=False)
    else:
        missing_files.append("gpu/shim/bbport_settings.cpp")

    rs_code_with_strings = ""
    if vm_settings_rs.is_file():
        raw_rs = _read_text(vm_settings_rs)
        rs_code_with_strings = _strip_comments_and_strings(raw_rs, keep_strings=True)
    else:
        missing_files.append("app/src/vm/settings.rs")

    # 1a. shim_resolution_table_drift
    if settings_h.is_file() and vm_settings_rs.is_file():
        h_widths = _parse_header_widths(settings_h_code_with_strings)
        rs_widths = _parse_rs_resolution_widths(rs_code_with_strings)
        missing_widths = sorted(rs_widths - h_widths)
        if missing_widths:
            _add_finding(
                findings,
                finding_id="shim_resolution_table_drift",
                category="shim_settings",
                file_path="gpu/shim/bbport_settings.h",
                message=(
                    "OutputWidths in gpu/shim/bbport_settings.h is missing widths from "
                    "app/src/vm/settings.rs RESOLUTIONS: "
                    + ", ".join(str(w) for w in missing_widths)
                ),
                symbols=[str(w) for w in missing_widths],
            )

    # 1b. shim_legacy_vblank_or_anaglyph
    legacy_hits: list[str] = []
    if settings_h.is_file() and _LEGACY_VBLANK_OR_ANAGLYPH_RE.search(
        settings_h_code_no_strings
    ):
        legacy_hits.append("gpu/shim/bbport_settings.h")
    if settings_cpp.is_file() and _LEGACY_VBLANK_OR_ANAGLYPH_RE.search(
        settings_cpp_code_no_strings
    ):
        legacy_hits.append("gpu/shim/bbport_settings.cpp")
    if legacy_hits:
        _add_finding(
            findings,
            finding_id="shim_legacy_vblank_or_anaglyph",
            category="shim_settings",
            file_path=legacy_hits[0],
            message=(
                "Legacy vblank_hz == 45 or StereoAnaglyph found in: "
                + ", ".join(legacy_hits)
            ),
            symbols=legacy_hits,
        )

    # 2. dead_bloodborne_settings
    combined_settings_code = settings_h_code_no_strings + "\n" + settings_cpp_code_no_strings
    dead_found = [
        sym
        for sym in _DEAD_BLOODBORNE_SETTINGS
        if re.search(rf"\b{re.escape(sym)}\b", combined_settings_code)
    ]
    if dead_found:
        file_ref = (
            "gpu/shim/bbport_settings.h"
            if settings_h.is_file()
            else "gpu/shim/bbport_settings.cpp"
        )
        _add_finding(
            findings,
            finding_id="dead_bloodborne_settings",
            category="shim_settings",
            file_path=file_ref,
            message=(
                "Dead legacy Bloodborne cheat/tweak symbols remain: "
                + ", ".join(dead_found)
            ),
            symbols=dead_found,
        )

    # 3a. cmake_unconditional_bbnet_link and 4a. cmake_dual_windows_loaders
    cmake_stripped = ""
    if cmake_file.is_file():
        cmake_stripped = _strip_hash_comments(_read_text(cmake_file))
        links_bbnet = any(
            re.search(r"\bbbnet\b", m.group(1))
            for m in _CMAKE_TARGET_LINK_BBGPU_RE.finditer(cmake_stripped)
        )
        has_bbnet_guard = bool(_CMAKE_BBNET_GUARD_RE.search(cmake_stripped))
        if links_bbnet and not has_bbnet_guard:
            _add_finding(
                findings,
                finding_id="cmake_unconditional_bbnet_link",
                category="build_graph",
                file_path="gpu/CMakeLists.txt",
                message=(
                    "target_link_libraries(bbgpu ...) links bbnet without a "
                    "BB_ONLINE / ENABLE_BBNET guard"
                ),
            )

        if _CMAKE_ADD_BB_PROBE_RE.search(
            cmake_stripped
        ) and _CMAKE_ADD_UNCHARTED_RUN_RE.search(cmake_stripped):
            _add_finding(
                findings,
                finding_id="cmake_dual_windows_loaders",
                category="build_graph",
                file_path="gpu/CMakeLists.txt",
                message=(
                    "gpu/CMakeLists.txt defines both add_executable(bb-probe ...) "
                    "and add_executable(uncharted-run ...)"
                ),
            )
    else:
        missing_files.append("gpu/CMakeLists.txt")

    # 3b. shim_unguarded_bbnet_register
    if bbgpu_cpp.is_file():
        bbgpu_stripped = _strip_comments_and_strings(
            _read_text(bbgpu_cpp), keep_strings=False
        )
        if _SHIM_BBNET_REGISTER_RE.search(
            bbgpu_stripped
        ) and not _SHIM_BB_ONLINE_GUARD_RE.search(bbgpu_stripped):
            _add_finding(
                findings,
                finding_id="shim_unguarded_bbnet_register",
                category="build_graph",
                file_path="gpu/shim/bbgpu.cpp",
                message=(
                    "gpu/shim/bbgpu.cpp calls bbnet_register() without an "
                    "#if / BB_ONLINE guard"
                ),
            )
    else:
        missing_files.append("gpu/shim/bbgpu.cpp")

    # 4b. duplicate_atrac9_build_defs
    atrac9_files: list[str] = []
    if cmake_file.is_file() and _ATRAC9_COMPILE_RE.search(cmake_stripped):
        atrac9_files.append("gpu/CMakeLists.txt")

    if runtime_build_rs.is_file():
        build_rs_stripped = _strip_comments_and_strings(
            _read_text(runtime_build_rs), keep_strings=True
        )
        if _ATRAC9_COMPILE_RE.search(build_rs_stripped):
            atrac9_files.append("crates/runtime/build.rs")
    else:
        missing_files.append("crates/runtime/build.rs")

    if build_sh.is_file():
        build_sh_stripped = _strip_hash_comments(_read_text(build_sh))
        if _ATRAC9_COMPILE_RE.search(build_sh_stripped):
            atrac9_files.append("build.sh")
    else:
        missing_files.append("build.sh")

    if len(atrac9_files) >= 2:
        _add_finding(
            findings,
            finding_id="duplicate_atrac9_build_defs",
            category="build_graph",
            file_path=atrac9_files[0],
            message=(
                "LibAtrac9/atrac9 C sources are compiled directly in multiple build files: "
                + ", ".join(atrac9_files)
            ),
            symbols=atrac9_files,
        )

    counts = {
        "shim_settings": sum(1 for f in findings if f["category"] == "shim_settings"),
        "build_graph": sum(1 for f in findings if f["category"] == "build_graph"),
    }

    return {
        "findings": findings,
        "missing_files": missing_files,
        "counts": counts,
        "total_findings": len(findings),
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Total findings: {report['total_findings']}",
        (
            "Counts: "
            f"shim_settings={report['counts']['shim_settings']}, "
            f"build_graph={report['counts']['build_graph']}"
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
        description="Audit bbport_settings drift and bbnet/loader/atrac9 build-graph divergence."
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
