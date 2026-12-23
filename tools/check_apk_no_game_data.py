#!/usr/bin/env python3
"""Scan one or more Android .apk archives for forbidden game data or unsafe paths.

Standalone cross-platform companion to tools/check_no_game_data.sh (Refs #854).
Uses only the Python standard library so it runs on Linux, macOS, and Windows.

Checks performed on every archive entry:
  1. Zip-slip / path traversal (absolute paths, Windows drive letters, '..' segments).
  2. Forbidden game-data paths/extensions (case-insensitive):
     eboot.bin, sce_module/, sce_sys/, param.sfo, *.pkg, *.psarc, *.self.
  3. Forbidden magic headers at entry start:
     - PS4 SELF magic (b"\\x4f\\x15\\x3d\\x1d") anywhere in the archive.
     - ELF magic (b"\\x7fELF") outside allowed lib/<abi>/*.so paths
       (or anywhere when --strict-no-elf is set).

Exit codes:
  0  All scanned archives are clean.
  1  At least one policy violation was found.
  2  Missing/invalid archive, unreadable zip, or bad CLI arguments.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

ELF_MAGIC = b"\x7fELF"
PS4_SELF_MAGIC = b"\x4f\x15\x3d\x1d"

FORBIDDEN_FILENAMES = frozenset({"eboot.bin", "param.sfo"})
FORBIDDEN_DIR_SEGMENTS = frozenset({"sce_module", "sce_sys"})
FORBIDDEN_EXTENSIONS = frozenset({".pkg", ".psarc", ".self"})


def _is_windows_drive_or_unc(raw_name: str) -> bool:
    if raw_name.startswith("\\\\"):
        return True
    if len(raw_name) >= 2 and raw_name[1] == ":" and raw_name[0].isalpha():
        return True
    return False


def _is_zip_slip(raw_name: str) -> bool:
    if raw_name.startswith("/") or raw_name.startswith("\\"):
        return True
    if _is_windows_drive_or_unc(raw_name):
        return True
    normalized = raw_name.replace("\\", "/")
    parts = normalized.split("/")
    return any(part == ".." for part in parts)


def _normalize_parts(raw_name: str) -> list[str]:
    normalized = raw_name.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    return parts


def _is_allowed_native_lib(parts: list[str]) -> bool:
    if len(parts) != 3:
        return False
    top, abi, filename = parts
    return (
        top.lower() == "lib"
        and bool(abi)
        and abi != ".."
        and filename.lower().endswith(".so")
        and filename.lower() != ".so"
    )


def scan_apk(
    apk_path: Path,
    *,
    allow_native_libs: bool = True,
    strict_no_elf: bool = False,
) -> tuple[list[dict[str, str]], str | None]:
    """Scan a single .apk archive.

    Returns (violations, error_message). If error_message is not None, the
    archive could not be opened or parsed as a valid zip file.
    """
    if not apk_path.exists():
        return [], f"archive not found: {apk_path}"
    if not apk_path.is_file():
        return [], f"path is not a regular file: {apk_path}"

    violations: list[dict[str, str]] = []
    effective_allow_native = allow_native_libs and not strict_no_elf

    try:
        with zipfile.ZipFile(apk_path, mode="r") as zf:
            for info in zf.infolist():
                raw_name = info.filename

                if _is_zip_slip(raw_name):
                    violations.append(
                        {
                            "archive": str(apk_path),
                            "entry": raw_name,
                            "rule": "zip_slip",
                            "detail": "entry uses absolute path or '..' traversal",
                        }
                    )

                parts = _normalize_parts(raw_name)
                lower_parts = [p.lower() for p in parts]

                for seg in lower_parts:
                    if seg in FORBIDDEN_DIR_SEGMENTS:
                        violations.append(
                            {
                                "archive": str(apk_path),
                                "entry": raw_name,
                                "rule": "forbidden_path",
                                "detail": f"entry contains forbidden directory segment '{seg}/'",
                            }
                        )
                        break

                if parts and not info.is_dir():
                    basename_lower = lower_parts[-1]
                    if basename_lower in FORBIDDEN_FILENAMES:
                        violations.append(
                            {
                                "archive": str(apk_path),
                                "entry": raw_name,
                                "rule": "forbidden_filename",
                                "detail": f"entry matches forbidden filename '{basename_lower}'",
                            }
                        )

                    for ext in FORBIDDEN_EXTENSIONS:
                        if basename_lower.endswith(ext):
                            violations.append(
                                {
                                    "archive": str(apk_path),
                                    "entry": raw_name,
                                    "rule": "forbidden_extension",
                                    "detail": f"entry uses forbidden extension '{ext}'",
                                }
                            )
                            break

                    try:
                        with zf.open(info, mode="r") as member:
                            header = member.read(4)
                    except (zipfile.BadZipFile, RuntimeError, OSError, ValueError) as exc:
                        return violations, f"failed to read entry '{raw_name}' in {apk_path}: {exc}"

                    if header == PS4_SELF_MAGIC:
                        violations.append(
                            {
                                "archive": str(apk_path),
                                "entry": raw_name,
                                "rule": "forbidden_magic_self",
                                "detail": "entry starts with PS4 SELF magic header (4f 15 3d 1d)",
                            }
                        )
                    elif header == ELF_MAGIC:
                        if not (effective_allow_native and _is_allowed_native_lib(parts)):
                            reason = (
                                "ELF magic forbidden by --strict-no-elf"
                                if strict_no_elf
                                else "ELF magic found outside allowed lib/<abi>/*.so path"
                            )
                            violations.append(
                                {
                                    "archive": str(apk_path),
                                    "entry": raw_name,
                                    "rule": "forbidden_magic_elf",
                                    "detail": reason,
                                }
                            )
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError) as exc:
        return [], f"invalid or unreadable archive {apk_path}: {exc}"

    return violations, None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scan Android .apk archives for forbidden PS4 game data, unexpected ELF/SELF "
            "binaries, and zip-slip path traversal entries."
        )
    )
    parser.add_argument(
        "apks",
        nargs="+",
        metavar="APK",
        help="Path(s) to .apk archive(s) to scan.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict-no-elf",
        action="store_true",
        help="Reject all ELF headers, including native libraries under lib/<abi>/*.so.",
    )
    parser.add_argument(
        "--allow-native-libs",
        action="store_true",
        default=True,
        help="Allow ELF headers only under lib/<abi>/*.so (default: enabled unless --strict-no-elf).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    all_violations: list[dict[str, str]] = []
    all_errors: list[str] = []
    scanned: list[str] = []

    for raw_path in args.apks:
        apk_path = Path(raw_path)
        scanned.append(str(apk_path))
        violations, err = scan_apk(
            apk_path,
            allow_native_libs=args.allow_native_libs,
            strict_no_elf=args.strict_no_elf,
        )
        all_violations.extend(violations)
        if err is not None:
            all_errors.append(err)

    ok = not all_errors and not all_violations

    if args.json:
        payload: dict[str, Any] = {
            "ok": ok,
            "strict_no_elf": args.strict_no_elf,
            "scanned": scanned,
            "violations": all_violations,
            "errors": all_errors,
        }
        print(json.dumps(payload, indent=2))
    else:
        for err in all_errors:
            print(f"[ERROR] {err}", file=sys.stderr)
        for v in all_violations:
            print(
                f"[VIOLATION] {v['archive']} :: {v['entry']} [{v['rule']}] {v['detail']}",
                file=sys.stderr,
            )
        if ok:
            print(f"[ok] scanned {len(scanned)} APK(s); no forbidden game data or unsafe paths found.")

    if all_errors:
        return 2
    if all_violations:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
