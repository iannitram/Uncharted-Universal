#!/usr/bin/env python3
"""Check cross-platform Game metadata parity and iOS payload staging gaps.

Wave 5 roadmap parity check (Refs #858, #938, #942).
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

GAME_KEYS: tuple[str, ...] = ("u1", "u2", "u3")

_GAME_KEY_RE = re.compile(
    r'\b(?:Game|Self)::(U[123])\b|"(u[123])"|\b(U[123])\b\s*=>',
    re.IGNORECASE,
)
_EXE_LITERAL_RE = re.compile(r'"([A-Za-z0-9._-]+\.(?:bin|elf))"', re.IGNORECASE)
_SAVE_RELAY_DECL_RE = re.compile(r"\bsave_relay_[A-Za-z0-9_]+\s*\(")
_SAVE_RELAY_DOWNLOAD_RE = re.compile(
    r"\bsave_relay_[A-Za-z0-9_]*download[A-Za-z0-9_]*\s*\(",
    re.IGNORECASE,
)
_WINDOW_LINES = 12


def _strip_c_like_comments(source: str) -> str:
    """Strip // and /* ... */ comments while preserving newlines and string literals."""
    out: list[str] = []
    n = len(source)
    i = 0
    in_string = False
    in_block = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if in_block:
            if ch == "*" and nxt == "/":
                in_block = False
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
            in_block = True
            out.append("  ")
            i += 2
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _extract_game_key(match: re.Match[str]) -> str:
    for group in match.groups():
        if group:
            return group.lower()
    return ""


def extract_games_metadata(path: Path) -> dict[str, list[str]]:
    """Extract mapping of game keys (u1, u2, u3) to sorted PS4 executable names."""
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    cleaned = _strip_c_like_comments(raw)
    lines = cleaned.split("\n")

    found: dict[str, set[str]] = {}
    current_key: str | None = None
    lines_since_key = 0

    for line in lines:
        key_matches = list(_GAME_KEY_RE.finditer(line))
        if key_matches:
            # Handle lines that may contain multiple game entries inline
            if len(key_matches) == 1:
                key = _extract_game_key(key_matches[0])
                if key in GAME_KEYS:
                    found.setdefault(key, set())
                    current_key = key
                    lines_since_key = 0
                    for exe in _EXE_LITERAL_RE.findall(line):
                        found[key].add(exe)
            else:
                for idx, km in enumerate(key_matches):
                    key = _extract_game_key(km)
                    if key not in GAME_KEYS:
                        continue
                    found.setdefault(key, set())
                    seg_start = km.start()
                    seg_end = (
                        key_matches[idx + 1].start()
                        if idx + 1 < len(key_matches)
                        else len(line)
                    )
                    for exe in _EXE_LITERAL_RE.findall(line[seg_start:seg_end]):
                        found[key].add(exe)
                    current_key = key
                    lines_since_key = 0
        elif current_key is not None:
            lines_since_key += 1
            if lines_since_key > _WINDOW_LINES:
                current_key = None
            else:
                for exe in _EXE_LITERAL_RE.findall(line):
                    found[current_key].add(exe)

    return {k: sorted(v) for k, v in sorted(found.items())}


def _compare_game_maps(
    core_games: dict[str, list[str]],
    android_games: dict[str, list[str]],
) -> list[str]:
    """Compare core vs android game metadata mappings."""
    mismatches: list[str] = []
    all_keys = sorted(set(core_games.keys()) | set(android_games.keys()))
    for key in all_keys:
        if key not in core_games:
            mismatches.append(f"Game '{key}' present in android but missing from core")
        elif key not in android_games:
            mismatches.append(f"Game '{key}' present in core but missing from android")
        elif core_games[key] != android_games[key]:
            mismatches.append(
                f"Executable mismatch for '{key}': "
                f"core={core_games[key]} android={android_games[key]}"
            )
    return mismatches


def audit_game_metadata_parity(root: Path) -> dict[str, Any]:
    """Run metadata parity and iOS staging gap checks under root."""
    core_path = root / "crates" / "core" / "src" / "games.rs"
    android_path = root / "android" / "apk" / "src" / "game.rs"
    save_relay_path = root / "android" / "apk" / "native" / "save_relay.h"
    info_plist_path = root / "apple" / "ios" / "Info.plist.in"

    core_exists = core_path.is_file()
    android_exists = android_path.is_file()

    core_games = extract_games_metadata(core_path) if core_exists else {}
    android_games = extract_games_metadata(android_path) if android_exists else {}

    games_mismatch: list[str] = []
    if core_exists and android_exists:
        games_mismatch = _compare_game_maps(core_games, android_games)

    findings: list[str] = list(games_mismatch)

    save_relay_download_ffi_present: bool | None = None
    save_relay_decl_count: int | None = None
    if save_relay_path.is_file():
        header_raw = save_relay_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        header_clean = _strip_c_like_comments(header_raw)
        save_relay_decl_count = len(_SAVE_RELAY_DECL_RE.findall(header_clean))
        save_relay_download_ffi_present = bool(
            _SAVE_RELAY_DOWNLOAD_RE.search(header_clean)
        )
        if not save_relay_download_ffi_present:
            findings.append(
                "android/apk/native/save_relay.h is missing a save_relay_download* C FFI declaration"
            )

    info_plist_url_scheme_present: bool | None = None
    if info_plist_path.is_file():
        plist_raw = info_plist_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        info_plist_url_scheme_present = "CFBundleURLTypes" in plist_raw
        if not info_plist_url_scheme_present:
            findings.append(
                "apple/ios/Info.plist.in is missing CFBundleURLTypes for OAuth PKCE redirect"
            )

    result: dict[str, Any] = {
        "core_games": core_games,
        "android_games": android_games,
        "games_mismatch": games_mismatch,
        "save_relay_download_ffi_present": save_relay_download_ffi_present,
        "info_plist_url_scheme_present": info_plist_url_scheme_present,
        "findings": findings,
    }
    return result


def _count_save_relay_decls(root: Path) -> int | None:
    """Count save_relay_* declarations in save_relay.h for human-readable output."""
    save_relay_path = root / "android" / "apk" / "native" / "save_relay.h"
    if not save_relay_path.is_file():
        return None
    header_raw = save_relay_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    header_clean = _strip_c_like_comments(header_raw)
    return len(_SAVE_RELAY_DECL_RE.findall(header_clean))


def _format_report(result: dict[str, Any], decl_count: int | None) -> str:
    """Format a structured human-readable parity report."""
    lines: list[str] = [
        "Game Metadata Parity & iOS Staging Check (Refs #858, #938, #942)",
        f"  Core games extracted:            {result['core_games']}",
        f"  Android games extracted:         {result['android_games']}",
        f"  Metadata mismatches:             {len(result['games_mismatch'])}",
        f"  save_relay_* declarations:       {decl_count}",
        f"  save_relay download FFI present: {result['save_relay_download_ffi_present']}",
        f"  Info.plist CFBundleURLTypes:     {result['info_plist_url_scheme_present']}",
        f"  Total findings:                  {len(result['findings'])}",
    ]
    for finding in result["findings"]:
        lines.append(f"  - {finding}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Game metadata parity and iOS staging gaps across platforms."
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
        help="Emit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 only if games_mismatch is non-empty.",
    )
    parser.add_argument(
        "--strict-gaps",
        action="store_true",
        help="Exit 1 if games_mismatch is non-empty OR iOS staging gaps are present.",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    result = audit_game_metadata_parity(root)

    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(_format_report(result, _count_save_relay_decls(root)))

    has_mismatch = len(result["games_mismatch"]) > 0
    has_gap = (
        result["save_relay_download_ffi_present"] is False
        or result["info_plist_url_scheme_present"] is False
    )

    if args.strict_gaps and (has_mismatch or has_gap):
        return 1
    if args.strict and has_mismatch:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
