# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 127-129 native Rust patch selection, runtime discovery, and BB_USER_DIR deduplication invariants.
# How it fits: Complements Cargo tests in Train 61 by verifying shared helper delegation without spawning external tools.
# What to read next: tests/test_wave127_129_native_patches_runtime_and_userdir_dedup.py and docs/wave127-131-native-patches-runtime-userdir-dedup-and-codemap-sync.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _safe_check(fn: Callable[[Path], tuple[bool, str]], root: Path) -> tuple[bool, str]:
    try:
        return fn(root)
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"read error: {exc}"


def _check_setup_read_patch_selection_single_bom(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/setup.rs")
    if "pub fn read_patch_selection(" not in text:
        return False, "setup.rs missing pub fn read_patch_selection("
    if "strip_prefix('\\u{feff}')" not in text and "strip_utf8_bom(" not in text:
        return (
            False,
            "setup.rs read_patch_selection missing single-BOM strip_utf8_bom/strip_prefix('\\u{feff}')",
        )
    if "trim_start_matches('\\u{feff}')" in text:
        return False, "setup.rs still uses multi-BOM trim_start_matches('\\u{feff}')"
    return True, "setup.rs exports single-BOM read_patch_selection"


def _check_commands_read_selection_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/cli/src/commands.rs")
    marker = "pub fn read_selection(path: &Path) -> Result<Selection>"
    if marker not in text:
        return False, "commands.rs missing pub fn read_selection"
    body = text.split(marker, 1)[1].split("\nfn ", 1)[0]
    if "uncharted_core::setup::read_patch_selection(path)" not in body:
        return False, "commands.rs read_selection does not delegate to uncharted_core::setup::read_patch_selection"
    if "serde_json::from_str" in body:
        return False, "commands.rs read_selection still duplicates serde_json::from_str"
    return True, "commands.rs read_selection delegates cleanly to core"


def _check_launch_exe_resolution_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/launch.rs")
    needed = (
        "pub fn beside_exe(exe: &Path, name: &str) -> PathBuf",
        "pub fn resolve_runtime_program(exe: &Path, os: Os) -> PathBuf",
        '.join("bin")',
        ".is_file()",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"launch.rs missing exe resolution invariants: {missing}"
    return True, "launch.rs exports beside_exe and packaged-bin resolve_runtime_program"


def _check_commands_runtime_and_beside_delegate(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/cli/src/commands.rs")
    needed = (
        "uncharted_core::launch::resolve_runtime_program(exe, os)",
        "uncharted_core::launch::beside_exe(exe, name)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"commands.rs missing launch delegation: {missing}"
    if 'dir.join("bin").join(bin_name)' in text:
        return False, "commands.rs still duplicates packaged bin/ runtime lookup"
    return True, "commands.rs resolve_runtime and beside delegate to uncharted_core::launch"


def _check_pages_io_delegates_and_no_tr(root: Path) -> tuple[bool, str]:
    text = _read(root, "app/src/pages_io.rs")
    needed = (
        "uncharted_core::launch::resolve_runtime_program(",
        'uncharted_core::launch::beside_exe(&exe, "uncharted-universal")',
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"app/src/pages_io.rs missing launch delegation: {missing}"
    for forbidden in ("@tr(", ".tr(", ".tr1("):
        if forbidden in text:
            return False, f"app/src/pages_io.rs contains forbidden translation marker {forbidden}"
    return True, "app/src/pages_io.rs delegates probe_path/cli_path cleanly with zero @tr/.tr/.tr1"


def _check_saves_resolve_user_dir_with_override(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/saves.rs")
    needed = (
        "pub fn resolve_user_dir_with_override<F>(",
        'lookup("BB_USER_DIR")',
        "custom.trim()",
        "!trimmed.is_empty()",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"saves.rs missing resolve_user_dir_with_override invariants: {missing}"
    return True, "saves.rs exports trimmed BB_USER_DIR resolve_user_dir_with_override"


def _check_load_rs_delegates_user_dir_and_no_tr(root: Path) -> tuple[bool, str]:
    text = _read(root, "app/src/load.rs")
    if "saves::resolve_user_dir_with_override(os, vars, install," not in text:
        return False, "app/src/load.rs does not delegate user_dir to saves::resolve_user_dir_with_override"
    if 'std::env::var("BB_USER_DIR")' in text:
        return False, "app/src/load.rs still reads BB_USER_DIR directly"
    for forbidden in ("@tr(", ".tr(", ".tr1("):
        if forbidden in text:
            return False, f"app/src/load.rs contains forbidden translation marker {forbidden}"
    return True, "app/src/load.rs delegates user_dir cleanly with zero @tr/.tr/.tr1"


def _check_cli_delegates_user_dir(root: Path) -> tuple[bool, str]:
    commands = _read(root, "crates/cli/src/commands.rs")
    hub = _read(root, "crates/cli/src/commands/hub.rs")
    count = commands.count("saves::resolve_user_dir_with_override(")
    if count < 2:
        return False, f"commands.rs expected >= 2 resolve_user_dir_with_override calls, found {count}"
    if "uncharted_core::saves::resolve_user_dir_with_override(" not in hub:
        return False, "commands/hub.rs does not delegate to uncharted_core::saves::resolve_user_dir_with_override"
    if '.var("BB_USER_DIR").map(PathBuf::from)' in commands or '.var("BB_USER_DIR").map(PathBuf::from)' in hub:
        return False, "CLI still uses raw .var(\"BB_USER_DIR\").map(PathBuf::from)"
    if '.var("BB_USER_DIR")\n            .map(PathBuf::from)' in commands or '.var("BB_USER_DIR")\n        .map(PathBuf::from)' in commands:
        return False, "commands.rs still uses multiline raw .var(\"BB_USER_DIR\").map(PathBuf::from)"
    return True, "commands.rs (update + play_plan) and hub.rs delegate BB_USER_DIR to core"


def _check_cli_user_dir_unit_tests(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/cli/src/commands/tests.rs")
    needed = (
        "fn play_plan_trims_bb_user_dir_and_falls_back_on_whitespace()",
        "fn hub_install_pulled_preserving_saves_falls_back_on_whitespace_bb_user_dir()",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"commands/tests.rs missing BB_USER_DIR regression tests: {missing}"
    return True, "commands/tests.rs covers trimmed and whitespace-only BB_USER_DIR"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("setup_read_patch_selection_single_bom", _check_setup_read_patch_selection_single_bom),
    ("commands_read_selection_delegates", _check_commands_read_selection_delegates),
    ("launch_exe_resolution_helpers", _check_launch_exe_resolution_helpers),
    ("commands_runtime_and_beside_delegate", _check_commands_runtime_and_beside_delegate),
    ("pages_io_delegates_and_no_tr", _check_pages_io_delegates_and_no_tr),
    ("saves_resolve_user_dir_with_override", _check_saves_resolve_user_dir_with_override),
    ("load_rs_delegates_user_dir_and_no_tr", _check_load_rs_delegates_user_dir_and_no_tr),
    ("cli_delegates_user_dir", _check_cli_delegates_user_dir),
    ("cli_user_dir_unit_tests", _check_cli_user_dir_unit_tests),
)


def audit(root: Path) -> dict[str, object]:
    results = []
    ok = True
    for name, fn in CHECKS:
        passed, message = _safe_check(fn, root)
        results.append({"name": name, "passed": passed, "message": message})
        if not passed:
            ok = False
    return {"ok": ok, "checks": results, "check_count": len(results)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Waves 127-129 native patch selection, runtime discovery, and BB_USER_DIR dedup."
    )
    root_group = parser.add_mutually_exclusive_group()
    root_group.add_argument("--root", type=Path, default=None)
    root_group.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root or args.repo_root or Path(__file__).resolve().parents[1]
    if not root.is_dir():
        print(f"error: root directory not found: {root}", file=sys.stderr)
        return 2
    report = audit(root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            tag = "PASS" if item["passed"] else "FAIL"
            print(f"[{tag}] {item['name']}: {item['message']}")
    return 0 if report["ok"] or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
