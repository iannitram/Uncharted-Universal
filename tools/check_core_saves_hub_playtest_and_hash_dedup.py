# Teaching guide — What it does: Audits core saves/backup traversal, hub pairing/Steam helpers, playtest pad-token parity, and SHA-256/bbpatch2 deduplication (#941, #942, #937, #933).
# How it fits: Implements Wave Train 20 (Wave 50, Wave 3) read-only checks using pure Python 3 stdlib only.
# What to read next: tests/test_wave50_core_saves_hub_playtest_and_hash_dedup.py.
"""Auditor for core saves, hub helpers, playtest pad tokens, and hash deduplication."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 50
ISSUES = [941, 942, 937, 933]


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def compare_pad_token_sets(
    core_tokens: list[str], runtime_tokens: list[str]
) -> dict[str, Any]:
    """Compare pad button token lists from core and runtime."""
    core_set = set(core_tokens)
    runtime_set = set(runtime_tokens)
    only_in_core = sorted(core_set - runtime_set)
    only_in_runtime = sorted(runtime_set - core_set)
    return {
        "only_in_core": only_in_core,
        "only_in_runtime": only_in_runtime,
        "in_sync": not only_in_core and not only_in_runtime,
    }


def _extract_const_tokens(text: str, const_name: str) -> list[str]:
    """Extract quoted [A-Z0-9_]+ tokens from a Rust const array declaration."""
    match = re.search(rf"\bconst\s+{re.escape(const_name)}\b[^=]*=\s*&?\[(.*?)\];", text, re.S)
    if not match:
        return []
    return re.findall(r'"([A-Z0-9_]+)"', match.group(1))


def _check_saves_layout_and_synced_traversal_dedup_941(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    saves_rs = root / "crates/core/src/saves.rs"
    backup_rs = root / "crates/core/src/backup.rs"
    update_rs = root / "crates/core/src/update.rs"
    pages_io_rs = root / "app/src/pages_io.rs"

    missing = [
        str(p.relative_to(root))
        for p in (saves_rs, backup_rs, update_rs, pages_io_rs)
        if not p.is_file()
    ]
    if missing:
        findings.append(
            {
                "code": "missing_saves_backup_targets_941",
                "message": "Missing saves/backup files: " + ", ".join(missing),
            }
        )
        return {
            "id": "saves_layout_and_synced_traversal_dedup_941",
            "issues": [941],
            "ok": False,
            "findings": findings,
        }

    saves_text = _read_text(saves_rs)
    backup_text = _read_text(backup_rs)
    update_text = _read_text(update_rs)
    pages_io_text = _read_text(pages_io_rs)

    if "pub fn split_saves(" in saves_text or "pub enum SaveLayout" in saves_text:
        findings.append(
            {
                "code": "unused_split_saves_or_save_layout_941",
                "message": (
                    "crates/core/src/saves.rs still defines pub fn split_saves( "
                    "or pub enum SaveLayout."
                ),
            }
        )

    if (
        "fn copy_synced(" in backup_text
        and "fn count_synced(" in update_text
        and "synced_files" not in saves_text
        and "synced_files" not in backup_text
    ):
        findings.append(
            {
                "code": "duplicated_synced_walk_backup_update_941",
                "message": (
                    "backup.rs defines fn copy_synced( and update.rs defines "
                    "fn count_synced( without shared synced_files helper."
                ),
            }
        )

    if re.search(r"^\s*fn\s+copy_tree\(", pages_io_text, flags=re.MULTILINE):
        findings.append(
            {
                "code": "duplicated_private_copy_tree_in_app_941",
                "message": "app/src/pages_io.rs defines a private fn copy_tree(.",
            }
        )

    return {
        "id": "saves_layout_and_synced_traversal_dedup_941",
        "issues": [941],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_pairing_code_and_steam_device_helpers_dedup_942(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    setup_rs = root / "crates/core/src/setup.rs"
    hub_core_rs = root / "crates/core/src/hub.rs"
    hub_cli_rs = root / "crates/cli/src/commands/hub.rs"
    cli_commands_rs = root / "crates/cli/src/commands.rs"

    missing = [
        str(p.relative_to(root))
        for p in (setup_rs, hub_core_rs, hub_cli_rs, cli_commands_rs)
        if not p.is_file()
    ]
    if missing:
        findings.append(
            {
                "code": "missing_setup_hub_cli_targets_942",
                "message": "Missing setup/hub/cli files: " + ", ".join(missing),
            }
        )
        return {
            "id": "pairing_code_and_steam_device_helpers_dedup_942",
            "issues": [942],
            "ok": False,
            "findings": findings,
        }

    setup_text = _read_text(setup_rs)
    hub_core_text = _read_text(hub_core_rs)
    hub_cli_text = _read_text(hub_cli_rs)
    cli_commands_text = _read_text(cli_commands_rs)

    if "pub fn pairing_code(" in setup_text and "pub fn parse_pairing_code(" in hub_core_text:
        findings.append(
            {
                "code": "duplicated_pairing_code_parsers_942",
                "message": (
                    "Both setup.rs::pairing_code and hub.rs::parse_pairing_code coexist."
                ),
            }
        )

    if (
        re.search(r"^\s*(?:pub(?:\([^)]*\))?\s+)?fn\s+device_name\(", hub_cli_text, flags=re.MULTILINE)
        and "setup::device_name" not in hub_cli_text
        and "uncharted_core" not in hub_cli_text
    ):
        findings.append(
            {
                "code": "unsanitized_cli_hub_device_name_942",
                "message": (
                    "crates/cli/src/commands/hub.rs defines its own fn device_name( "
                    "without delegating to setup::device_name or uncharted_core."
                ),
            }
        )

    if "pub fn steam_running(" in cli_commands_text or "pub fn user_dirs(" in cli_commands_text:
        findings.append(
            {
                "code": "duplicated_cli_steam_helpers_942",
                "message": (
                    "crates/cli/src/commands.rs defines pub fn steam_running( "
                    "or pub fn user_dirs(."
                ),
            }
        )

    return {
        "id": "pairing_code_and_steam_device_helpers_dedup_942",
        "issues": [942],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_playtest_runner_and_pad_token_parity_937(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    playtest_rs = root / "crates/core/src/playtest.rs"
    pad_read_rs = root / "crates/runtime/src/pad/read.rs"
    cli_commands_rs = root / "crates/cli/src/commands.rs"

    missing = [
        str(p.relative_to(root))
        for p in (playtest_rs, pad_read_rs, cli_commands_rs)
        if not p.is_file()
    ]
    if missing:
        findings.append(
            {
                "code": "missing_playtest_pad_targets_937",
                "message": "Missing playtest/pad files: " + ", ".join(missing),
            }
        )
        return {
            "id": "playtest_runner_and_pad_token_parity_937",
            "issues": [937],
            "ok": False,
            "findings": findings,
        }

    playtest_text = _read_text(playtest_rs)
    pad_read_text = _read_text(pad_read_rs)
    cli_commands_text = _read_text(cli_commands_rs)

    if "pub fn run_route(" in playtest_text and "run_route(" not in cli_commands_text:
        findings.append(
            {
                "code": "unused_playtest_run_route_937",
                "message": (
                    "crates/core/src/playtest.rs defines pub fn run_route( "
                    "but crates/cli/src/commands.rs does not call run_route(."
                ),
            }
        )

    has_core_table = "const PAD_BUTTON_TOKENS" in playtest_text
    has_runtime_table = "const NAMES" in pad_read_text
    shares_core_const = "uncharted_core" in pad_read_text
    if has_core_table and has_runtime_table:
        core_tokens = _extract_const_tokens(playtest_text, "PAD_BUTTON_TOKENS")
        runtime_tokens = _extract_const_tokens(pad_read_text, "NAMES")
        cmp = compare_pad_token_sets(core_tokens, runtime_tokens)
        if not shares_core_const or not cmp["in_sync"]:
            findings.append(
                {
                    "code": "duplicated_pad_button_tokens_table_937",
                    "message": (
                        "playtest.rs PAD_BUTTON_TOKENS and pad/read.rs NAMES define "
                        "separate tables or diverge "
                        f"(only_in_core={cmp['only_in_core']}, "
                        f"only_in_runtime={cmp['only_in_runtime']})."
                    ),
                }
            )

    return {
        "id": "playtest_runner_and_pad_token_parity_937",
        "issues": [937],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_core_sha256_bbpatch2_and_hex_dedup_933(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    rel_paths = (
        "crates/core/src/cheats.rs",
        "crates/core/src/patches.rs",
        "crates/core/src/bundle.rs",
        "crates/core/src/game_download.rs",
        "crates/core/src/hub_android.rs",
    )
    texts: dict[str, str] = {}
    for rel in rel_paths:
        path = root / rel
        if path.is_file():
            texts[rel] = _read_text(path)

    cheats_text = texts.get("crates/core/src/cheats.rs", "")
    patches_text = texts.get("crates/core/src/patches.rs", "")
    if (
        "pub fn to_cheats_bin(" in cheats_text
        and "pub fn to_patches_bin(" in patches_text
        and "to_bin_with_base" not in cheats_text
        and "to_bin_with_base" not in patches_text
    ):
        findings.append(
            {
                "code": "duplicated_bbpatch2_serializer_933",
                "message": (
                    "cheats.rs::to_cheats_bin and patches.rs::to_patches_bin "
                    "coexist without shared to_bin_with_base helper."
                ),
            }
        )

    sha_hex_files = [
        rel for rel, content in texts.items() if "fn is_sha256_hex(" in content
    ]
    if len(sha_hex_files) >= 2:
        findings.append(
            {
                "code": "duplicated_is_sha256_hex_helpers_933",
                "message": (
                    "fn is_sha256_hex( is duplicated across: "
                    + ", ".join(sorted(sha_hex_files))
                ),
            }
        )

    hub_android_text = texts.get("crates/core/src/hub_android.rs", "")
    if hub_android_text:
        sha_fn = re.search(r"\bfn\s+sha256_file\b", hub_android_text)
        if sha_fn:
            body = hub_android_text[sha_fn.start() :]
            next_fn = re.search(r"\n\s*(?:pub(?:\([^)]*\))?\s+)?fn\s+", body[1:])
            if next_fn:
                body = body[: next_fn.start() + 1]
            if "std::fs::read(" in body:
                findings.append(
                    {
                        "code": "non_streaming_fs_read_in_hub_android_933",
                        "message": (
                            "crates/core/src/hub_android.rs calls std::fs::read( "
                            "inside sha256_file instead of streaming."
                        ),
                    }
                )

    return {
        "id": "core_sha256_bbpatch2_and_hex_dedup_933",
        "issues": [933],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def audit(root: Path) -> dict[str, Any]:
    """Run all Wave 50 Wave 3 deduplication and parity checks."""
    checks = [
        _check_saves_layout_and_synced_traversal_dedup_941(root),
        _check_pairing_code_and_steam_device_helpers_dedup_942(root),
        _check_playtest_runner_and_pad_token_parity_937(root),
        _check_core_sha256_bbpatch2_and_hex_dedup_933(root),
    ]
    finding_count = sum(len(check["findings"]) for check in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "root": str(root),
        "checks": checks,
        "finding_count": finding_count,
        "ok": finding_count == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit core saves, hub helpers, playtest pad-token parity, and SHA-256/bbpatch2 dedup."
    )
    parser.add_argument("--root", default=".", help="Repository root to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(
            f"Wave {report['wave']} core saves/hub/playtest/hash dedup audit: "
            f"{report['finding_count']} finding(s), ok={report['ok']}"
        )
        for check in report["checks"]:
            status = "OK" if check["ok"] else "FINDINGS"
            print(f"  [{status}] {check['id']}")
            for finding in check["findings"]:
                print(f"    - {finding['code']}: {finding['message']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
