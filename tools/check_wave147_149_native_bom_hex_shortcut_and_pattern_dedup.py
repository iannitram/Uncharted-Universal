# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 147-149 native Rust BOM, prefixed-hex, shortcut, drift, and byte-pattern deduplication.
# How it fits: Standalone read-only checker for Train 65 (crates/core, crates/cli, crates/runtime, app, android/apk); accepts --root/--repo-root, --strict, --json.
# What to read next: docs/wave147-151-native-bom-hex-shortcut-pattern-dedup-and-codemap-sync.md and tests/test_wave147_149_native_bom_hex_shortcut_and_pattern_dedup.py.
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

    language = _read_text(root, "crates/core/src/language.rs")
    mods = _read_text(root, "crates/core/src/mods.rs")
    trophies = _read_text(root, "crates/core/src/trophies.rs")
    game_dl = _read_text(root, "crates/core/src/game_download.rs")
    shader_preload = _read_text(root, "crates/core/src/shader_preload.rs")
    core_setup = _read_text(root, "crates/core/src/setup.rs")
    fleet = _read_text(root, "crates/core/src/fleet.rs")
    cli_commands = _read_text(root, "crates/cli/src/commands.rs")
    cli_cmd_tests = _read_text(root, "crates/cli/src/commands/tests.rs")
    cli_setup = _read_text(root, "crates/cli/src/setup.rs")
    app_work = _read_text(root, "app/src/work.rs")
    loader = _read_text(root, "crates/runtime/src/loader.rs")
    game_patches = _read_text(root, "crates/runtime/src/loader/game_patches.rs")
    sync = _read_text(root, "crates/runtime/src/sync.rs")
    sync_mutex = _read_text(root, "crates/runtime/src/sync/mutex.rs")
    sync_rwlock = _read_text(root, "crates/runtime/src/sync/rwlock.rs")
    sync_sema = _read_text(root, "crates/runtime/src/sync/sema.rs")
    apk_relay = _read_text(root, "android/apk/src/save_relay.rs")

    _add_check(
        checks,
        "w147.language.strip_utf8_bom_exported",
        bool(
            language
            and "pub fn strip_utf8_bom(text: &str) -> &str" in language
            and "strip_prefix('\\u{feff}')" in language
            and language.count("strip_utf8_bom(&text)") >= 2
        ),
        "language.rs must export strip_utf8_bom and route JSON object readers through it",
    )
    _add_check(
        checks,
        "w147.mods.delegates_strip_utf8_bom",
        bool(
            mods
            and "crate::language::strip_utf8_bom(text)" in mods
            and "strip_prefix('\\u{feff}')" not in mods
        ),
        "mods.rs::ModConfig::parse must delegate BOM stripping to crate::language::strip_utf8_bom",
    )
    _add_check(
        checks,
        "w147.trophies.delegates_bom_and_hex",
        bool(
            trophies
            and "crate::language::strip_utf8_bom(text)" in trophies
            and "crate::game_download::decode_hex_bytes(text, false)" in trophies
            and "the trophy key must be 32 hex digits" in trophies
            and "u8::from_str_radix" not in trophies
        ),
        "trophies.rs must delegate BOM stripping and TrophyKey::from_hex without u8::from_str_radix",
    )
    _add_check(
        checks,
        "w147.game_download.prefixed_hex_helpers",
        bool(
            game_dl
            and "pub fn parse_prefixed_hex_u64(value: &str) -> Option<u64>" in game_dl
            and "pub fn parse_prefixed_hex_u32(value: &str) -> Option<u32>" in game_dl
            and ".is_ascii_hexdigit()" in game_dl
            and '"0x+10eb"' in game_dl
        ),
        "game_download.rs must export sign-rejecting parse_prefixed_hex_u64 and parse_prefixed_hex_u32",
    )
    _add_check(
        checks,
        "w147.shader_preload.delegates_prefixed_hex",
        bool(
            shader_preload
            and "crate::game_download::parse_prefixed_hex_u64(" in shader_preload
            and "crate::game_download::parse_prefixed_hex_u32(" in shader_preload
            and "u64::from_str_radix" not in shader_preload
        ),
        "shader_preload.rs must delegate 0x-prefixed hex parsing to crate::game_download",
    )

    _add_check(
        checks,
        "w148.setup.resolve_shortcut_target_exported",
        bool(
            core_setup
            and "pub fn resolve_shortcut_target(" in core_setup
            and "appimage_env.map(str::trim).filter(|v| !v.is_empty())" in core_setup
            and "fn resolve_shortcut_target_honors_trimmed_linux_appimage_and_fallbacks" in core_setup
        ),
        "crates/core/src/setup.rs must export trimmed resolve_shortcut_target with unit tests",
    )
    _add_check(
        checks,
        "w148.fleet.describe_drift_exported",
        bool(
            fleet
            and "pub fn describe_drift(drift: &Drift) -> String" in fleet
            and '"another build at the same patch level"' in fleet
        ),
        "crates/core/src/fleet.rs must export describe_drift",
    )
    _add_check(
        checks,
        "w148.cli_commands.delegates_shortcut_and_drift",
        bool(
            cli_commands
            and 'uncharted_core::setup::resolve_shortcut_target(ctx.os, ctx.var("APPIMAGE").as_deref(), &ctx.exe)'
            in cli_commands
            and "fleet::describe_drift(drift)" in cli_commands
            and cli_cmd_tests
            and '"   ".into()' in cli_cmd_tests
        ),
        "crates/cli/src/commands.rs must delegate shortcut_target and describe_drift with whitespace APPIMAGE test",
    )
    _add_check(
        checks,
        "w148.cli_setup.delegates_shortcut_target",
        bool(
            cli_setup
            and 'setup::resolve_shortcut_target(cx.os, (cx.env)("APPIMAGE").as_deref(), &cx.app_exe)' in cli_setup
        ),
        "crates/cli/src/setup.rs must delegate steam_shortcut_target to setup::resolve_shortcut_target",
    )
    _add_check(
        checks,
        "w148.app_work.delegates_shortcut_without_tr",
        bool(
            app_work
            and "setup::resolve_shortcut_target(" in app_work
            and all(tok not in app_work for tok in ("@tr(", ".tr(", ".tr1("))
        ),
        "app/src/work.rs must delegate shortcut_target with zero @tr/.tr/.tr1 markers",
    )

    _add_check(
        checks,
        "w149.loader.unified_byte_pattern_scanner",
        bool(
            loader
            and "pub fn parse_byte_pattern(pattern: &str) -> Result<Vec<Option<u8>>, String>" in loader
            and "pub fn find_unique_pattern(haystack: &[u8], pattern: &str) -> Option<usize>" in loader
            and "raw.as_chunks::<2>().0" in loader
            and "find_unique_pattern(bytes, CONVOY_SINK_PATTERN)" in loader
            and "u8::from_str_radix(" not in loader
        ),
        "loader.rs must export as_chunks-based parse_byte_pattern and find_unique_pattern without u8::from_str_radix",
    )
    _add_check(
        checks,
        "w149.game_patches.delegates_to_loader_scanner",
        bool(
            game_patches
            and "use super::find_unique_pattern;" in game_patches
            and "super::super::parse_byte_pattern(s)" in game_patches
            and "fn parse_pattern(" not in game_patches
            and "fn find_unique_pattern(" not in game_patches
        ),
        "loader/game_patches.rs must delegate pattern scanning to super::loader helpers",
    )
    _add_check(
        checks,
        "w149.sync.orbis_u32_shared_across_submodules",
        bool(
            sync
            and "pub(crate) const fn orbis_u32(value: i32) -> u32" in sync
            and sync_mutex
            and "use crate::sync::orbis_u32 as hex;" in sync_mutex
            and "fn hex(value: i32)" not in sync_mutex
            and sync_rwlock
            and "use crate::sync::orbis_u32 as hex;" in sync_rwlock
            and "fn hex(value: i32)" not in sync_rwlock
            and sync_sema
            and "use crate::sync::orbis_u32 as hex;" in sync_sema
            and "fn hex(value: i32)" not in sync_sema
        ),
        "sync.rs must share orbis_u32 across mutex.rs, rwlock.rs, and sema.rs tests",
    )
    _add_check(
        checks,
        "w149.android_apk.aarch64_clippy_clean",
        bool(
            apk_relay
            and "#[allow(clippy::unnecessary_cast)]" in apk_relay
            and "fn c_buf_to_string(buf: &[c_char]) -> String" in apk_relay
        ),
        "android/apk/src/save_relay.rs must guard c_char u8 cast for aarch64 clippy 1.101",
    )

    passed = sum(1 for item in checks if item["ok"])
    failed = len(checks) - passed
    return {
        "auditor": "wave147_149_native_bom_hex_shortcut_and_pattern_dedup",
        "passed": passed,
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Waves 147-149 native Rust BOM, prefixed-hex, shortcut, drift, and byte-pattern deduplication."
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
