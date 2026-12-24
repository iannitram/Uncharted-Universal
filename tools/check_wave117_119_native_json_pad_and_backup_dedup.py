# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 117-119 native Rust JSON, pad token, and backup deduplication invariants.
# How it fits: Complements Cargo tests in Train 59 by verifying shared helper delegation without spawning external tools.
# What to read next: tests/test_wave117_119_native_json_pad_and_backup_dedup.py and docs/wave117-121-native-json-pad-backup-dedup-and-codemap-sync.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_language_read_existing_json_object(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/language.rs")
    needed = (
        "pub fn read_existing_json_object(",
        "strip_prefix('\\u{feff}')",
        "serde_json::Value::Object(map) => Some(map)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"language.rs missing read_existing_json_object invariants: {missing}"
    return True, "language.rs exports BOM-safe read_existing_json_object"


def _check_language_write_json_object_atomic(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/language.rs")
    needed = (
        "pub fn write_json_object(",
        "OpenOptions::new().write(true).create_new(true)",
        "file.sync_all()?",
        "std::fs::rename(&tmp, path)",
        "std::fs::remove_file(&tmp)",
        "JSON path has no file name",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"language.rs missing crash-safe write_json_object invariants: {missing}"
    return True, "language.rs write_json_object uses create_new, sync_all, rename, and cleanup"


def _check_settings_file_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "app/src/settings_file.rs")
    if "uncharted_core::language::read_existing_json_object(path)" not in text:
        return False, "settings_file.rs does not delegate reads to language::read_existing_json_object"
    if "uncharted_core::language::write_json_object(path, &root)" not in text:
        return False, "settings_file.rs does not delegate writes to language::write_json_object"
    if "NEXT_TMP" in text or "OpenOptions" in text:
        return False, "settings_file.rs still duplicates NEXT_TMP or OpenOptions temp-file logic"
    if "io::ErrorKind::InvalidInput" not in text:
        return False, "settings_file.rs missing InvalidInput guard for empty file_name()"
    return True, "settings_file.rs delegates JSON read/write cleanly without NEXT_TMP/OpenOptions"


def _check_playtest_exports_pad_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/playtest.rs")
    needed = (
        "pub const PAD_BUTTON_TOKENS:",
        "pub const PAD_AXIS_PREFIXES:",
        "pub const PAD_MOUSE_PREFIXES:",
        "pub fn is_pad_button_token(",
        "pub fn parse_pad_axis_token(",
        "pub fn parse_pad_mouse_token(",
        "parsed.is_finite().then_some((prefix, parsed))",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"playtest.rs missing exported pad helpers: {missing}"
    return True, "playtest.rs exports pad button/axis/mouse token helpers"


def _check_pad_read_delegates_and_parity(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/runtime/src/pad/read.rs")
    needed = (
        "uncharted_core::playtest::parse_pad_axis_token(token)",
        "uncharted_core::playtest::PAD_AXIS_PREFIXES",
        "uncharted_core::playtest::parse_pad_mouse_token(token)",
        "fn pad_file_button_names_match_core_playtest_tokens()",
        "PAD_FILE_BUTTON_NAMES",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"pad/read.rs missing delegation or parity test: {missing}"
    if "atoi(value).clamp(0, 255)" in text or "atof(value) as f32" in text:
        return False, "pad/read.rs still uses ad-hoc atoi/atof parsing for BB_PAD_FILE"
    return True, "pad/read.rs delegates axis/mouse parsing and checks button token parity"


def _check_pad_safety_invariants(root: Path) -> tuple[bool, str]:
    hooks = _read(root, "crates/runtime/src/pad/hooks.rs")
    sniper = _read(root, "crates/runtime/src/pad/u2sniper.rs")
    if "// SAFETY:" not in hooks:
        return False, "pad/hooks.rs missing // SAFETY: invariant comments"
    if "// SAFETY:" not in sniper:
        return False, "pad/u2sniper.rs missing // SAFETY: invariant comments"
    return True, "pad/hooks.rs and pad/u2sniper.rs document // SAFETY: invariants"


def _check_backup_shared_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/backup.rs")
    needed = (
        "pub fn game_backups_dir(backups_root: &Path, game: Game) -> PathBuf",
        "pub fn unique_stamp(backups_dir: &Path, base: &str) -> String",
        "pub fn unique_update_stamp(backups_dir: &Path, unix_secs: u64) -> String",
        "symlink_metadata().is_err()",
        "fn unique_stamp_skips_broken_symlink()",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"backup.rs missing shared helpers or symlink guard: {missing}"
    return True, "backup.rs defines shared helpers with broken-symlink protection"


def _check_pages_io_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "app/src/pages_io.rs")
    if "backup::game_backups_dir(backups, game)" not in text:
        return False, "pages_io.rs does not delegate backups_dir to backup::game_backups_dir"
    if "backup::unique_stamp(&dir," not in text:
        return False, "pages_io.rs does not delegate stamp generation to backup::unique_stamp"
    if "fn unique_stamp(" in text:
        return False, "pages_io.rs still defines a private duplicate unique_stamp"
    return True, "pages_io.rs delegates backup dir and unique stamp to uncharted_core::backup"


def _check_cli_commands_delegate_backup(root: Path) -> tuple[bool, str]:
    commands = _read(root, "crates/cli/src/commands.rs")
    hub = _read(root, "crates/cli/src/commands/hub.rs")
    if "uncharted_core::backup::unique_update_stamp(backups, secs)" not in commands:
        return False, "commands.rs does not delegate update_stamp to backup::unique_update_stamp"
    if "uncharted_core::backup::game_backups_dir(&dirs.backups(), game)" not in commands:
        return False, "commands.rs does not delegate backups dir to backup::game_backups_dir"
    if "uncharted_core::backup::game_backups_dir(&dirs.backups(), game)" not in hub:
        return False, "commands/hub.rs does not delegate backups dir to backup::game_backups_dir"
    if 'dirs.data.join("backups").join(game.key())' in commands or 'dirs.data.join("backups").join(game.key())' in hub:
        return False, "CLI commands still inline dirs.data.join(\"backups\").join(game.key())"
    return True, "commands.rs and commands/hub.rs delegate backup dir and update stamp to core"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("language_read_existing_json_object", _check_language_read_existing_json_object),
    ("language_write_json_object_atomic", _check_language_write_json_object_atomic),
    ("settings_file_delegates", _check_settings_file_delegates),
    ("playtest_exports_pad_helpers", _check_playtest_exports_pad_helpers),
    ("pad_read_delegates_and_parity", _check_pad_read_delegates_and_parity),
    ("pad_safety_invariants", _check_pad_safety_invariants),
    ("backup_shared_helpers", _check_backup_shared_helpers),
    ("pages_io_delegates", _check_pages_io_delegates),
    ("cli_commands_delegate_backup", _check_cli_commands_delegate_backup),
)


def audit(root: Path) -> dict[str, object]:
    results = []
    ok = True
    for name, fn in CHECKS:
        passed, message = fn(root)
        results.append({"name": name, "passed": passed, "message": message})
        if not passed:
            ok = False
    return {"ok": ok, "checks": results, "check_count": len(results)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 117-119 native Rust deduplication.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        print(f"error: root directory not found: {args.root}", file=sys.stderr)
        return 2
    report = audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            tag = "PASS" if item["passed"] else "FAIL"
            print(f"[{tag}] {item['name']}: {item['message']}")
    return 0 if report["ok"] or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
