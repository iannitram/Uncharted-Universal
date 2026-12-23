# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 107-109 native Rust display, core, and CLI deduplication invariants.
# How it fits: Complements Cargo tests in Train 57 by verifying shared helper delegation without spawning external tools.
# What to read next: tests/test_wave107_109_runtime_display_and_core_cli_dedup.py and docs/wave107-111-native-display-core-dedup-and-codemap-sync.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_display_resize_dedup(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/runtime/src/display.rs")
    if "uncharted_core::aspect::resize_needs_restart(startup, current)" not in text:
        return False, "display.rs does not delegate resize_needs_restart to uncharted_core::aspect"
    if "startup.0.abs_diff(current.0) > 16" in text:
        return False, "display.rs still duplicates the >16 px resize threshold"
    return True, "display.rs delegates resize_needs_restart to uncharted_core::aspect"


def _check_display_parse_resolution(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/runtime/src/display.rs")
    if "render_size::parse_resolution(&size, render_size::ParseMode::Extent)" not in text:
        return False, "display.rs does not use render_size::parse_resolution for BB_RESOLUTION"
    if 'size.split_once(\'x\')' in text:
        return False, "display.rs still contains ad-hoc split_once('x') BB_RESOLUTION parsing"
    return True, "display.rs uses render_size::parse_resolution(..., ParseMode::Extent)"


def _check_display_observe_extent(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/runtime/src/display.rs")
    needed = (
        "pub fn from_first_extent(debounce_ms: u64) -> Self",
        "pub fn observe_extent(&mut self, current: (u32, u32), now_ms: u64) -> ResizeState",
        "pub fn startup_size(&self) -> (u32, u32)",
        "now_ms < since_ms || now_ms - since_ms < self.debounce_ms",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"display.rs missing ResizeMonitor extent helpers: {missing}"
    return True, "display.rs defines from_first_extent, observe_extent, startup_size, and monotonic debounce"


def _check_prepare_env_dump_folder(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/prepare.rs")
    if "pub fn env_dump_folder(" not in text:
        return False, "prepare.rs missing pub fn env_dump_folder"
    if "env_dump_folder(game, env)" not in text:
        return False, "prepare::locate does not delegate to env_dump_folder"
    return True, "prepare.rs exposes env_dump_folder and reuses it in locate"


def _check_setup_uses_env_dump_folder(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/setup.rs")
    if "prepare::env_dump_folder(game, env)" not in text:
        return False, "setup.rs does not delegate dump folder lookup to prepare::env_dump_folder"
    if 'format!("BB_GAME_DIR_{}", game.key().to_ascii_uppercase())' in text:
        return False, "setup.rs still duplicates BB_GAME_DIR_<KEY> formatting"
    return True, "setup.rs delegates dump folder lookup to prepare::env_dump_folder"


def _check_launch_build_command(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/launch.rs")
    if "pub fn build_command(" not in text:
        return False, "launch.rs missing ChildRunner::build_command"
    if "Self::build_command(&self.program, args, &child_env, false, &[])" not in text:
        return False, "ChildRunner::run does not reuse Self::build_command"
    if "if !host.is_empty()" not in text or "crate::host_env::apply_to_command(&mut command, host);" not in text:
        return False, "ChildRunner::build_command does not guard host_env::apply_to_command"
    return True, "launch.rs defines ChildRunner::build_command and reuses it in ChildRunner::run"


def _check_cli_reuses_core_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/cli/src/commands.rs")
    needed = (
        "pub const COLLECTION_TITLE: &str = uncharted_core::setup::SHORTCUT_NAME;",
        "pub const FLEET_FILE: &str = uncharted_core::setup::FLEET_FILE;",
        "ChildRunner::build_command(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"crates/cli/src/commands.rs missing core helper reuse: {missing}"
    if "use std::process::{Command, Stdio};" in text:
        return False, "crates/cli/src/commands.rs still imports unused Stdio"
    return True, "crates/cli/src/commands.rs reuses SHORTCUT_NAME, FLEET_FILE, and ChildRunner::build_command"


def _check_sha256_bytes_hex_dedup(root: Path) -> tuple[bool, str]:
    gd_text = _read(root, "crates/core/src/game_download.rs")
    bundle_text = _read(root, "crates/core/src/bundle.rs")
    if "pub(crate) fn sha256_bytes_hex(bytes: &[u8]) -> String" not in gd_text:
        return False, "game_download.rs missing pub(crate) fn sha256_bytes_hex"
    if "crate::game_download::sha256_bytes_hex(bytes)" not in bundle_text:
        return False, "bundle.rs does not delegate sha256_hex to game_download::sha256_bytes_hex"
    if "const K: [u32; 64]" in bundle_text:
        return False, "bundle.rs still contains duplicated SHA-256 round constants"
    return True, "bundle::sha256_hex delegates to game_download::sha256_bytes_hex"


def _check_encode_bbpatch2_dedup(root: Path) -> tuple[bool, str]:
    patches_text = _read(root, "crates/core/src/patches.rs")
    cheats_text = _read(root, "crates/core/src/cheats.rs")
    render_text = _read(root, "crates/core/src/render_size.rs")
    if "pub fn encode_bbpatch2(base: u64, writes: &[ByteWrite]) -> Vec<u8>" not in patches_text:
        return False, "patches.rs missing pub fn encode_bbpatch2"
    if "encode_bbpatch2(EBOOT_BASE, writes)" not in patches_text:
        return False, "patches::to_patches_bin does not delegate to encode_bbpatch2"
    if "encode_bbpatch2(0, writes)" not in cheats_text:
        return False, "cheats::to_cheats_bin does not delegate to encode_bbpatch2"
    if "PATCHES_MAGIC" in cheats_text:
        return False, "cheats.rs still references PATCHES_MAGIC directly"
    if "crate::patches::encode_bbpatch2(0, &writes)" not in render_text:
        return False, "render_size::to_deck_720p_bin does not call patches::encode_bbpatch2"
    return True, "patches, cheats, and render_size share patches::encode_bbpatch2"


CHECKS: list[tuple[str, Callable[[Path], tuple[bool, str]]]] = [
    ("display_resize_needs_restart_dedup", _check_display_resize_dedup),
    ("display_parse_resolution_dedup", _check_display_parse_resolution),
    ("display_observe_extent_helpers", _check_display_observe_extent),
    ("prepare_env_dump_folder", _check_prepare_env_dump_folder),
    ("setup_uses_env_dump_folder", _check_setup_uses_env_dump_folder),
    ("launch_child_runner_build_command", _check_launch_build_command),
    ("cli_reuses_core_constants_and_build_command", _check_cli_reuses_core_helpers),
    ("sha256_bytes_hex_dedup", _check_sha256_bytes_hex_dedup),
    ("encode_bbpatch2_dedup", _check_encode_bbpatch2_dedup),
]


def run_audit(root: Path) -> dict[str, object]:
    results = []
    passed = 0
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except OSError as exc:
            ok, detail = False, f"missing/unreadable file: {exc}"
        if ok:
            passed += 1
        results.append({"name": name, "passed": ok, "detail": detail})
    return {
        "suite": "wave107-109",
        "passed": passed,
        "total": len(CHECKS),
        "clean": passed == len(CHECKS),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 107-109 native display/core/CLI deduplication.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["clean"] else "FAIL"
        print(f"[wave107-109] {status} ({report['passed']}/{report['total']} checks)")
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  - FAIL {item['name']}: {item['detail']}")

    if args.strict and not report["clean"]:
        return 1
    return 0 if report["clean"] else 1 if not args.strict else 1


if __name__ == "__main__":
    sys.exit(main())
