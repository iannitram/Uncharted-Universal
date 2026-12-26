# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Train 73 (Waves 187-191) BOM-tolerant JSON parsing and atomic-write conversions.
# How it fits: Pure Python 3 stdlib auditor invoked by CI and tests/test_wave187_191_native_bom_atomic_and_codemap_sync.py with --root/--strict/--json.
# What to read next: docs/wave187-191-native-bom-atomic-and-codemap-sync.md and crates/core/src/language.rs.
"""Waves 187-191 strict auditor for 5 strip_utf8_bom sites and 3 write_atomic_bytes sites."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

# 5 BOM-tolerant JSON sites
TUNE_REL = "crates/core/src/tune.rs"
SETUP_REL = "crates/core/src/setup.rs"
MODS_REL = "crates/core/src/mods.rs"
SHADER_PRELOAD_REL = "crates/core/src/shader_preload.rs"
CLI_COMMANDS_REL = "crates/cli/src/commands.rs"

# 3 atomic-write sites
APP_LOAD_REL = "app/src/load.rs"
CHEATS_REL = "crates/core/src/cheats.rs"
PREPARE_REL = "crates/core/src/prepare.rs"


def _read_utf8(root: Path, rel: str, failures: list[dict[str, Any]]) -> str | None:
    path = root / rel
    if not path.is_file():
        failures.append({"check": "file_exists", "path": rel, "message": f"Missing required file: {rel}"})
        return None
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        failures.append({"check": "valid_utf8", "path": rel, "message": str(exc)})
        return None


def audit_repo(root: Path) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    checks: dict[str, bool] = {}

    def record(name: str, ok: bool, path: str, message: str) -> None:
        checks[name] = ok
        if not ok:
            failures.append({"check": name, "path": path, "message": message})

    tune = _read_utf8(root, TUNE_REL, failures)
    setup = _read_utf8(root, SETUP_REL, failures)
    mods = _read_utf8(root, MODS_REL, failures)
    shader_preload = _read_utf8(root, SHADER_PRELOAD_REL, failures)
    cli_commands = _read_utf8(root, CLI_COMMANDS_REL, failures)

    app_load = _read_utf8(root, APP_LOAD_REL, failures)
    cheats = _read_utf8(root, CHEATS_REL, failures)
    prepare = _read_utf8(root, PREPARE_REL, failures)

    if tune is not None:
        record(
            "tune_uses_strip_utf8_bom",
            "strip_utf8_bom(json)" in tune and "serde_json::from_str(json)" not in tune,
            TUNE_REL,
            "tune.rs must route JSON parsing through language::strip_utf8_bom without bare serde_json::from_str(json)",
        )

    if setup is not None:
        record(
            "setup_uses_strip_utf8_bom",
            "strip_utf8_bom(" in setup and "strip_prefix('\\u{feff}')" not in setup,
            SETUP_REL,
            "setup.rs must use language::strip_utf8_bom instead of ad-hoc strip_prefix('\\u{feff}')",
        )

    if mods is not None:
        record(
            "mods_uses_strip_utf8_bom",
            "strip_utf8_bom(" in mods,
            MODS_REL,
            "mods.rs must parse mods.json through language::strip_utf8_bom",
        )

    if shader_preload is not None:
        record(
            "shader_preload_uses_strip_utf8_bom",
            "strip_utf8_bom(" in shader_preload and "serde_json::from_str(text)" not in shader_preload,
            SHADER_PRELOAD_REL,
            "shader_preload.rs must parse JSON through language::strip_utf8_bom without bare serde_json::from_str(text)",
        )

    if cli_commands is not None:
        record(
            "cli_commands_uses_strip_utf8_bom",
            "strip_utf8_bom(" in cli_commands and "serde_json::from_str(&text)" not in cli_commands,
            CLI_COMMANDS_REL,
            "crates/cli/src/commands.rs must parse JSON through uncharted_core::language::strip_utf8_bom",
        )

    if app_load is not None:
        app_load_prod = app_load.split("#[cfg(test)]", 1)[0]
        record(
            "app_load_writes_last_game_atomically",
            "uncharted_core::language::write_atomic_bytes(" in app_load_prod
            and "config.join(LAST_GAME)" in app_load_prod
            and "fs::write(config.join(LAST_GAME)" not in app_load_prod,
            APP_LOAD_REL,
            "app/src/load.rs must write LAST_GAME via uncharted_core::language::write_atomic_bytes",
        )

    if cheats is not None:
        record(
            "cheats_writes_bin_atomically",
            "crate::language::write_atomic_bytes(cheats_bin," in cheats
            and "std::fs::write(cheats_bin," not in cheats,
            CHEATS_REL,
            "crates/core/src/cheats.rs must write cheats_bin via crate::language::write_atomic_bytes",
        )

    if prepare is not None:
        record(
            "prepare_writes_manifest_atomically",
            "crate::language::write_atomic_bytes(" in prepare
            and "install_dir.join(MANIFEST_FILE)" in prepare
            and "fs::write(install_dir.join(MANIFEST_FILE)" not in prepare,
            PREPARE_REL,
            "crates/core/src/prepare.rs must write MANIFEST_FILE via crate::language::write_atomic_bytes",
        )

    return {
        "ok": len(failures) == 0,
        "waves": [187, 188, 189, 190, 191],
        "checks": checks,
        "failure_count": len(failures),
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = audit_repo(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[wave187-191] {status} ({len(report['checks']) - report['failure_count']}/{len(report['checks'])} checks)")
        for item in report["failures"]:
            print(f"  - {item['check']} ({item['path']}): {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
