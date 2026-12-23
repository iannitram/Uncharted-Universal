# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 97-99 native Rust deduplication across crates/runtime (#959), crates/core, and crates/cli (#942, #941).
# How it fits: Pure Python 3 stdlib auditor invoked by CI and tests/test_wave97_99_native_runtime_core_and_cli_dedup.py with --root/--strict/--json.
# What to read next: crates/runtime/src/benchmark_run.rs, crates/core/src/saves.rs, and crates/cli/src/commands.rs.
"""Waves 97-99 strict auditor for native runtime intra-FFI and core/CLI deduplication (#959, #942, #941)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

BENCH_REL = "crates/runtime/src/benchmark_run.rs"
PAD_HOST_REL = "crates/runtime/src/pad/host.rs"
TROPHY_REL = "crates/runtime/src/trophy.rs"
CORE_HUB_REL = "crates/core/src/hub.rs"
CLI_HUB_REL = "crates/cli/src/commands/hub.rs"
CLI_CMD_REL = "crates/cli/src/commands.rs"
SAVES_REL = "crates/core/src/saves.rs"
BACKUP_REL = "crates/core/src/backup.rs"
UPDATE_REL = "crates/core/src/update.rs"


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

    bench = _read_utf8(root, BENCH_REL, failures)
    pad_host = _read_utf8(root, PAD_HOST_REL, failures)
    trophy = _read_utf8(root, TROPHY_REL, failures)
    core_hub = _read_utf8(root, CORE_HUB_REL, failures)
    cli_hub = _read_utf8(root, CLI_HUB_REL, failures)
    cli_cmd = _read_utf8(root, CLI_CMD_REL, failures)
    saves = _read_utf8(root, SAVES_REL, failures)
    backup = _read_utf8(root, BACKUP_REL, failures)
    update = _read_utf8(root, UPDATE_REL, failures)

    if bench is not None:
        record(
            "benchmark_run_exports_safe_current_pad",
            "pub fn current_pad() -> Option<BenchmarkPad>" in bench
            and "pub unsafe extern \"C\" fn uncharted_benchmark_pad(" in bench
            and "let Some(pad) = current_pad() else {" in bench,
            BENCH_REL,
            "benchmark_run.rs must export safe current_pad() and delegate uncharted_benchmark_pad to it",
        )

    if pad_host is not None:
        record(
            "pad_host_calls_safe_current_pad",
            "crate::benchmark_run::current_pad()" in pad_host
            and "uncharted_benchmark_pad" not in pad_host,
            PAD_HOST_REL,
            "pad/host.rs must call safe crate::benchmark_run::current_pad() without raw-pointer C FFI",
        )

    if trophy is not None:
        record(
            "trophy_bound_reads_file_user_dir_directly",
            "crate::file::user_dir().to_bytes().to_vec()" in trophy
            and "pub extern \"C\" fn runtime_trophy_bind(" in trophy,
            TROPHY_REL,
            "trophy.rs Bound::user_dir must fall back directly to crate::file::user_dir() while keeping runtime_trophy_bind ABI",
        )

    if core_hub is not None:
        record(
            "core_hub_delegates_pairing_code",
            "crate::setup::pairing_code(input)" in core_hub,
            CORE_HUB_REL,
            "crates/core/src/hub.rs::parse_pairing_code must delegate to crate::setup::pairing_code",
        )

    if cli_hub is not None:
        record(
            "cli_hub_unconditional_setup_pairing_code",
            "uncharted_core::setup::pairing_code(typed)" in cli_hub
            and '#[cfg(not(feature = "hub"))]\nfn parse_pairing_code' not in cli_hub,
            CLI_HUB_REL,
            "crates/cli/src/commands/hub.rs must use uncharted_core::setup::pairing_code unconditionally",
        )

    if cli_cmd is not None:
        record(
            "cli_commands_delegate_steam_helpers",
            "uncharted_core::setup::steam_users(userdata)" in cli_cmd
            and "uncharted_core::setup::steam_running()" in cli_cmd
            and 'Command::new("tasklist")' not in cli_cmd,
            CLI_CMD_REL,
            "crates/cli/src/commands.rs must delegate user_dirs and steam_running to uncharted_core::setup",
        )

    if saves is not None:
        record(
            "saves_defines_synced_files_helpers",
            "pub fn synced_files_matching(" in saves and "pub fn synced_files(" in saves,
            SAVES_REL,
            "crates/core/src/saves.rs must define synced_files_matching and synced_files",
        )

    if backup is not None:
        record(
            "backup_uses_shared_synced_files_matching",
            "saves::synced_files_matching(" in backup
            and "saves::is_synced(" in backup
            and "fn copy_synced(" not in backup,
            BACKUP_REL,
            "crates/core/src/backup.rs must use saves::synced_files_matching without local fn copy_synced",
        )

    if update is not None:
        record(
            "update_uses_shared_synced_files_matching",
            "saves::synced_files_matching(" in update
            and "saves::is_synced(" in update
            and "fn count_synced(" not in update,
            UPDATE_REL,
            "crates/core/src/update.rs must use saves::synced_files_matching without local fn count_synced",
        )

    return {
        "ok": len(failures) == 0,
        "waves": [97, 98, 99],
        "issues": [959, 942, 941],
        "checks": checks,
        "failure_count": len(failures),
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = audit_repo(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[wave97-99] {status} ({len(report['checks']) - report['failure_count']}/{len(report['checks'])} checks)")
        for item in report["failures"]:
            print(f"  - {item['check']} ({item['path']}): {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
