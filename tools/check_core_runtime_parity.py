#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Static cross-crate parity checker for core <-> runtime invariants (#937, #941).

Checks:
  --check-pad-tokens  Verify crates/core/src/playtest.rs::PAD_BUTTON_TOKENS matches
                      crates/runtime/src/pad/read.rs::NAMES + touchpad_left/right (#937).
  --check-saves       Audit saves::is_synced definition/callers across saves.rs,
                      backup.rs, update.rs, and optional app/src/pages_io.rs (#941).

When neither check flag is specified, both checks are executed.

Exit codes:
  0  All requested checks passed.
  1  Parity or contract drift detected.
  2  Missing required file or parse error.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent

PAD_BUTTON_TOKENS_RE = re.compile(
    r"const\s+PAD_BUTTON_TOKENS\s*:\s*&\s*\[\s*&str\s*\]\s*=\s*&\[(.*?)\];",
    re.DOTALL,
)
QUOTED_TOKEN_RE = re.compile(r'"([a-z0-9_]+)"')
RUNTIME_NAMES_RE = re.compile(
    r"const\s+NAMES\s*:\s*\[\s*\(&str,\s*u32\)\s*;\s*16\s*\]\s*=\s*\[(.*?)\];",
    re.DOTALL,
)
RUNTIME_NAME_ENTRY_RE = re.compile(r'\(\s*"([a-z0-9_]+)"\s*,')
TOUCHPAD_TOKEN_RE = re.compile(r'\btoken\s*==\s*"(touchpad_(?:left|right))"')
SPECIAL_TOKEN_RE = re.compile(r'\btoken\s*==\s*"(replay)"')
EXPECTED_TOUCHPAD_TOKENS = {"touchpad_left", "touchpad_right"}
EXPECTED_NAMES_COUNT = 16

IS_SYNCED_DEF_RE = re.compile(r"\bpub\s+fn\s+is_synced\s*\(")
IS_SYNCED_CALL_RE = re.compile(r"(?:\bsaves::)?is_synced\s*\(")
SPLIT_SAVES_RE = re.compile(r"\bsplit_saves\b")
SAVE_LAYOUT_RE = re.compile(r"\bSaveLayout\b")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def check_pad_tokens(repo_root: Path) -> dict[str, object]:
    """Check #937 parity between playtest::PAD_BUTTON_TOKENS and pad/read.rs."""
    playtest_rel = "crates/core/src/playtest.rs"
    pad_read_rel = "crates/runtime/src/pad/read.rs"
    playtest_path = repo_root / playtest_rel
    pad_read_path = repo_root / pad_read_rel

    missing: list[str] = []
    if not playtest_path.is_file():
        missing.append(playtest_rel)
    if not pad_read_path.is_file():
        missing.append(pad_read_rel)
    if missing:
        return {
            "check": "pad_tokens",
            "issue": "#937",
            "ok": False,
            "exit_code": 2,
            "error": f"Missing required file(s): {', '.join(missing)}",
            "missing_files": missing,
        }

    playtest_src = _read_text(playtest_path)
    pad_read_src = _read_text(pad_read_path)

    core_block = PAD_BUTTON_TOKENS_RE.search(playtest_src)
    if core_block is None:
        return {
            "check": "pad_tokens",
            "issue": "#937",
            "ok": False,
            "exit_code": 2,
            "error": f"Missing PAD_BUTTON_TOKENS in {playtest_rel}",
        }
    core_tokens = QUOTED_TOKEN_RE.findall(core_block.group(1))
    if not core_tokens:
        return {
            "check": "pad_tokens",
            "issue": "#937",
            "ok": False,
            "exit_code": 2,
            "error": f"PAD_BUTTON_TOKENS parsed empty in {playtest_rel}",
        }

    names_block = RUNTIME_NAMES_RE.search(pad_read_src)
    if names_block is None:
        return {
            "check": "pad_tokens",
            "issue": "#937",
            "ok": False,
            "exit_code": 2,
            "error": f"Missing NAMES table in {pad_read_rel}",
        }
    runtime_names = RUNTIME_NAME_ENTRY_RE.findall(names_block.group(1))
    if not runtime_names:
        return {
            "check": "pad_tokens",
            "issue": "#937",
            "ok": False,
            "exit_code": 2,
            "error": f"NAMES table parsed empty in {pad_read_rel}",
        }

    extra_tokens = set(TOUCHPAD_TOKEN_RE.findall(pad_read_src))
    special_tokens = set(SPECIAL_TOKEN_RE.findall(pad_read_src))

    core_duplicates = sorted(
        {token for token in core_tokens if core_tokens.count(token) > 1}
    )
    runtime_duplicates = sorted(
        {token for token in runtime_names if runtime_names.count(token) > 1}
    )
    core_set = set(core_tokens)
    runtime_set = set(runtime_names) | extra_tokens | special_tokens

    core_only = sorted(core_set - runtime_set)
    runtime_only = sorted(runtime_set - core_set)
    missing_touchpad = sorted(EXPECTED_TOUCHPAD_TOKENS - extra_tokens)
    names_count_ok = len(runtime_names) == EXPECTED_NAMES_COUNT

    ok = (
        not core_only
        and not runtime_only
        and not core_duplicates
        and not runtime_duplicates
        and not missing_touchpad
        and names_count_ok
    )

    return {
        "check": "pad_tokens",
        "issue": "#937",
        "ok": ok,
        "exit_code": 0 if ok else 1,
        "core_file": playtest_rel,
        "runtime_file": pad_read_rel,
        "core_count": len(core_tokens),
        "runtime_names_count": len(runtime_names),
        "expected_runtime_names_count": EXPECTED_NAMES_COUNT,
        "touchpad_tokens": sorted(extra_tokens),
        "missing_touchpad_tokens": missing_touchpad,
        "core_duplicates": core_duplicates,
        "runtime_duplicates": runtime_duplicates,
        "core_only": core_only,
        "runtime_only": runtime_only,
    }


def check_saves(repo_root: Path) -> dict[str, object]:
    """Audit #941 saves::is_synced contract and informational save layout metadata."""
    saves_rel = "crates/core/src/saves.rs"
    backup_rel = "crates/core/src/backup.rs"
    update_rel = "crates/core/src/update.rs"
    pages_io_rel = "app/src/pages_io.rs"

    required = [saves_rel, backup_rel, update_rel]
    missing = [rel for rel in required if not (repo_root / rel).is_file()]
    if missing:
        return {
            "check": "saves",
            "issue": "#941",
            "ok": False,
            "exit_code": 2,
            "error": f"Missing required file(s): {', '.join(missing)}",
            "missing_files": missing,
        }

    saves_src = _read_text(repo_root / saves_rel)
    backup_src = _read_text(repo_root / backup_rel)
    update_src = _read_text(repo_root / update_rel)

    saves_defines_is_synced = bool(IS_SYNCED_DEF_RE.search(saves_src))
    backup_calls_is_synced = bool(IS_SYNCED_CALL_RE.search(backup_src))
    update_calls_is_synced = bool(IS_SYNCED_CALL_RE.search(update_src))

    pages_io_path = repo_root / pages_io_rel
    pages_io_present = pages_io_path.is_file()
    pages_io_src = _read_text(pages_io_path) if pages_io_present else ""
    pages_io_calls_is_synced = (
        bool(IS_SYNCED_CALL_RE.search(pages_io_src)) if pages_io_present else None
    )

    info_sources: dict[str, str] = {
        saves_rel: saves_src,
        backup_rel: backup_src,
        update_rel: update_src,
    }
    if pages_io_present:
        info_sources[pages_io_rel] = pages_io_src

    split_saves_files = sorted(
        rel for rel, src in info_sources.items() if SPLIT_SAVES_RE.search(src)
    )
    save_layout_files = sorted(
        rel for rel, src in info_sources.items() if SAVE_LAYOUT_RE.search(src)
    )

    contract_errors: list[str] = []
    if not saves_defines_is_synced:
        contract_errors.append(f"{saves_rel} does not define `pub fn is_synced(`")
    if not backup_calls_is_synced:
        contract_errors.append(f"{backup_rel} does not reference `is_synced(`")
    if not update_calls_is_synced:
        contract_errors.append(f"{update_rel} does not reference `is_synced(`")

    ok = not contract_errors

    return {
        "check": "saves",
        "issue": "#941",
        "ok": ok,
        "exit_code": 0 if ok else 1,
        "saves_defines_is_synced": saves_defines_is_synced,
        "backup_calls_is_synced": backup_calls_is_synced,
        "update_calls_is_synced": update_calls_is_synced,
        "pages_io_present": pages_io_present,
        "pages_io_calls_is_synced": pages_io_calls_is_synced,
        "contract_errors": contract_errors,
        "info": {
            "split_saves_present": bool(split_saves_files),
            "split_saves_files": split_saves_files,
            "save_layout_present": bool(save_layout_files),
            "save_layout_files": save_layout_files,
        },
    }


def _format_human(result: dict[str, object]) -> str:
    lines: list[str] = []
    checks = result["checks"]
    assert isinstance(checks, dict)

    if "pad_tokens" in checks:
        pad = checks["pad_tokens"]
        assert isinstance(pad, dict)
        status = "PASS" if pad["ok"] else "FAIL"
        lines.append(f"[{status}] pad_tokens ({pad['issue']})")
        if "error" in pad:
            lines.append(f"  error: {pad['error']}")
        else:
            lines.append(
                f"  core={pad['core_count']} runtime_names={pad['runtime_names_count']}"
                f" touchpad={pad['touchpad_tokens']}"
            )
            if pad["core_only"]:
                lines.append(f"  core_only: {pad['core_only']}")
            if pad["runtime_only"]:
                lines.append(f"  runtime_only: {pad['runtime_only']}")
            if pad["core_duplicates"]:
                lines.append(f"  core_duplicates: {pad['core_duplicates']}")
            if pad["runtime_duplicates"]:
                lines.append(f"  runtime_duplicates: {pad['runtime_duplicates']}")
            if pad["missing_touchpad_tokens"]:
                lines.append(f"  missing_touchpad_tokens: {pad['missing_touchpad_tokens']}")
            if pad["runtime_names_count"] != pad["expected_runtime_names_count"]:
                lines.append(
                    f"  expected {pad['expected_runtime_names_count']} NAMES entries,"
                    f" got {pad['runtime_names_count']}"
                )

    if "saves" in checks:
        saves = checks["saves"]
        assert isinstance(saves, dict)
        status = "PASS" if saves["ok"] else "FAIL"
        lines.append(f"[{status}] saves ({saves['issue']})")
        if "error" in saves:
            lines.append(f"  error: {saves['error']}")
        else:
            lines.append(
                f"  is_synced: saves_def={saves['saves_defines_is_synced']}"
                f" backup_call={saves['backup_calls_is_synced']}"
                f" update_call={saves['update_calls_is_synced']}"
                f" pages_io_present={saves['pages_io_present']}"
                f" pages_io_call={saves['pages_io_calls_is_synced']}"
            )
            info = saves["info"]
            assert isinstance(info, dict)
            lines.append(
                f"  info: split_saves={info['split_saves_present']}"
                f" ({info['split_saves_files']})"
                f" SaveLayout={info['save_layout_present']}"
                f" ({info['save_layout_files']})"
            )
            for err in saves["contract_errors"]:
                lines.append(f"  drift: {err}")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Check static cross-crate parity invariants between crates/core and "
            "crates/runtime (#937 pad tokens, #941 saves::is_synced contract)."
        )
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="Path to repository root (default: two levels up from tools/).",
    )
    parser.add_argument(
        "--check-pad-tokens",
        action="store_true",
        help="Verify PAD_BUTTON_TOKENS matches pad/read.rs NAMES + touchpad tokens (#937).",
    )
    parser.add_argument(
        "--check-saves",
        action="store_true",
        help="Audit saves::is_synced contract and SaveLayout/split_saves metadata (#941).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    run_pad = bool(args.check_pad_tokens)
    run_saves = bool(args.check_saves)
    if not run_pad and not run_saves:
        run_pad = True
        run_saves = True

    repo_root = args.repo_root.resolve()
    checks: dict[str, object] = {}
    exit_code = 0

    if run_pad:
        pad_result = check_pad_tokens(repo_root)
        checks["pad_tokens"] = pad_result
        exit_code = max(exit_code, int(pad_result["exit_code"]))

    if run_saves:
        saves_result = check_saves(repo_root)
        checks["saves"] = saves_result
        exit_code = max(exit_code, int(saves_result["exit_code"]))

    output = {
        "repo_root": str(repo_root),
        "ok": exit_code == 0,
        "exit_code": exit_code,
        "checks": checks,
    }

    if args.as_json:
        print(json.dumps(output, indent=2, sort_keys=True))
    else:
        print(_format_human(output))

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
