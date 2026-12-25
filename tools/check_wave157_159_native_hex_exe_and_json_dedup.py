# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 157-159 native Rust hex, sibling-exe, and JSON cache deduplication.
# How it fits: Standalone read-only checker for Train 67 (crates/core, crates/recomp, crates/cli, crates/runtime, app); accepts --root/--repo-root, --strict, --json.
# What to read next: docs/wave157-161-native-hex-exe-json-dedup-and-codemap-sync.md and tests/test_wave157_159_native_hex_exe_and_json_dedup.py.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read_text(root: Path, rel_path: str) -> str | None:
    target = root / rel_path
    if not target.is_file():
        return None
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _add_check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def audit_repo(root: Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    game_dl = _read_text(root, "crates/core/src/game_download.rs")
    cheats = _read_text(root, "crates/core/src/cheats.rs")
    pipeline = _read_text(root, "crates/recomp/src/pipeline.rs")
    launch = _read_text(root, "crates/core/src/launch.rs")
    cli_setup = _read_text(root, "crates/cli/src/setup.rs")
    pages_io = _read_text(root, "app/src/pages_io.rs")
    benchmark = _read_text(root, "crates/runtime/src/benchmark.rs")
    thread = _read_text(root, "crates/runtime/src/thread.rs")

    _add_check(
        checks,
        "w157.game_download.parse_hex_u64_and_u32_exported",
        bool(
            game_dl
            and "pub fn parse_hex_u64(value: &str) -> Option<u64>" in game_dl
            and "pub fn parse_hex_u32(value: &str) -> Option<u32>" in game_dl
            and "fn parse_hex_digits_u64(digits: &str) -> Option<u64>" in game_dl
            and '"0x0x10eb"' in game_dl
            and '"+10eb"' in game_dl
        ),
        "game_download.rs must export sign- and double-prefix-rejecting parse_hex_u64 and parse_hex_u32",
    )
    _add_check(
        checks,
        "w157.cheats.delegates_prefixed_hex_offset",
        bool(
            cheats
            and '.starts_with("0x")' in cheats
            and "crate::game_download::parse_prefixed_hex_u64(offset)" in cheats
            and "u64::from_str_radix" not in cheats
            and "0x+10" in cheats
        ),
        "cheats.rs::parse must delegate 0x-prefixed offset parsing to crate::game_download::parse_prefixed_hex_u64",
    )
    _add_check(
        checks,
        "w157.recomp_pipeline.delegates_hex",
        bool(
            pipeline
            and "uncharted_core::game_download::parse_hex_u64(text.trim())" in pipeline
            and 'trim_start_matches("0x")' not in pipeline
            and "u64::from_str_radix" not in pipeline
        ),
        "crates/recomp/src/pipeline.rs::hex must delegate to uncharted_core::game_download::parse_hex_u64",
    )

    _add_check(
        checks,
        "w158.launch.beside_exe_for_os_exported",
        bool(
            launch
            and "pub fn beside_exe(exe: &Path, name: &str) -> PathBuf" in launch
            and "pub fn beside_exe_for_os(exe: &Path, name: &str, os: Os) -> PathBuf" in launch
            and "fn beside_exe_for_os_appends_exe_only_for_windows_and_handles_bare_exe" in launch
        ),
        "launch.rs must export beside_exe_for_os while preserving host beside_exe",
    )
    _add_check(
        checks,
        "w158.cli_setup.app_exe_delegates",
        bool(
            cli_setup
            and 'uncharted_core::launch::beside_exe_for_os(exe, "uncharted-app", os)' in cli_setup
            and "fn app_exe_uses_target_os_suffix_and_parent_dir" in cli_setup
        ),
        "crates/cli/src/setup.rs::app_exe must delegate to uncharted_core::launch::beside_exe_for_os",
    )
    _add_check(
        checks,
        "w158.pages_io.json_helpers_and_no_tr",
        bool(
            pages_io
            and 'uncharted_core::language::read_existing_json_object(&folder.join("benchmark.json"))' in pages_io
            and "uncharted_core::language::read_existing_json_object(&config.join(TUNE_CACHE))" in pages_io
            and "uncharted_core::language::write_json_object(&config.join(TUNE_CACHE), &map)" in pages_io
            and "tune.json.tmp" not in pages_io
            and all(tok not in pages_io for tok in ("@tr(", ".tr(", ".tr1("))
        ),
        "app/src/pages_io.rs must route benchmark/tune JSON I/O through uncharted_core::language with zero @tr/.tr/.tr1",
    )

    _add_check(
        checks,
        "w159.runtime_benchmark.normalize_mask_delegates",
        bool(
            benchmark
            and "uncharted_core::game_download::parse_prefixed_hex_u64(value)" in benchmark
            and "u64::from_str_radix" not in benchmark
            and '"+32"' in benchmark
            and '"0x+20"' in benchmark
        ),
        "crates/runtime/src/benchmark.rs::normalize_mask must delegate 0x/0X hex and reject leading '+'",
    )
    _add_check(
        checks,
        "w159.runtime_thread.parse_guest_mxcsr_delegates",
        bool(
            thread
            and "uncharted_core::game_download::parse_hex_u32(raw.trim()).unwrap_or(0)" in thread
            and "u32::from_str_radix" not in thread
            and '"0x+9fc0"' in thread
            and '"0x0x1f80"' in thread
        ),
        "crates/runtime/src/thread.rs::parse_guest_mxcsr must delegate to uncharted_core::game_download::parse_hex_u32",
    )

    passed = sum(1 for item in checks if item["ok"])
    failed = len(checks) - passed
    return {
        "auditor": "wave157_159_native_hex_exe_and_json_dedup",
        "passed": passed,
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Waves 157-159 native Rust hex, sibling-exe, and JSON cache deduplication."
    )
    root_group = parser.add_mutually_exclusive_group()
    root_group.add_argument("--root", type=Path, default=None, help="Repository root directory")
    root_group.add_argument("--repo-root", type=Path, default=None, help="Repository root directory (alias)")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any check fails")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    root = args.root or args.repo_root or Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"error: invalid root: {root}", file=sys.stderr)
        return 2
    report = audit_repo(root)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"[{status}] {item['id']}: {item['detail']}")
        print(f"Summary: {report['passed']} passed, {report['failed']} failed")

    return 1 if (args.strict and not report["ok"]) else 0


if __name__ == "__main__":
    sys.exit(main())
