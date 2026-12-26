# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 137-139 native Rust hex, tree-walk, SELF, and MovieBounds deduplication.
# How it fits: Standalone read-only checker for Train 63 (crates/core); accepts --root/--repo-root, --strict, --json.
# What to read next: docs/wave137-141-native-hex-tree-self-dedup-and-codemap-sync.md and tests/test_wave137_139_native_hex_tree_and_self_dedup.py.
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
    bundle = _read_text(root, "crates/core/src/bundle.rs")
    cheats = _read_text(root, "crates/core/src/cheats.rs")
    hub_android = _read_text(root, "crates/core/src/hub_android.rs")
    patches = _read_text(root, "crates/core/src/patches.rs")
    prepare = _read_text(root, "crates/core/src/prepare.rs")
    hub = _read_text(root, "crates/core/src/hub.rs")
    dump = _read_text(root, "crates/core/src/dump.rs")
    render_size = _read_text(root, "crates/core/src/render_size.rs")

    _add_check(
        checks,
        "w137.game_download.is_sha256_hex_pub",
        bool(game_dl and "pub fn is_sha256_hex(value: &str) -> bool" in game_dl),
        "game_download.rs must export pub fn is_sha256_hex",
    )
    _add_check(
        checks,
        "w137.game_download.encode_hex_lower_pub",
        bool(game_dl and "pub fn encode_hex_lower(bytes: &[u8]) -> String" in game_dl),
        "game_download.rs must export pub fn encode_hex_lower",
    )
    _add_check(
        checks,
        "w137.game_download.decode_hex_bytes_pub",
        bool(
            game_dl
            and "pub fn decode_hex_bytes(" in game_dl
            and "skip_ascii_whitespace: bool" in game_dl
            and ".chars()" in game_dl
        ),
        "game_download.rs must export char-counted pub fn decode_hex_bytes",
    )
    _add_check(
        checks,
        "w137.bundle.is_sha256_hex_delegated",
        bool(bundle and "crate::game_download::is_sha256_hex(value)" in bundle),
        "bundle.rs::is_sha256_hex must delegate to crate::game_download",
    )
    _add_check(
        checks,
        "w137.cheats.hex_delegated",
        bool(
            cheats
            and "crate::game_download::is_sha256_hex(value)" in cheats
            and "crate::game_download::decode_hex_bytes(value, false).ok()" in cheats
        ),
        "cheats.rs must delegate is_sha256_hex and decode_hex(false)",
    )
    _add_check(
        checks,
        "w137.hub_android.is_sha256_hex_delegated",
        bool(hub_android and "crate::game_download::is_sha256_hex(value)" in hub_android),
        "hub_android.rs::is_sha256_hex must delegate to crate::game_download",
    )
    _add_check(
        checks,
        "w137.patches.decode_hex_delegated",
        bool(
            patches
            and "crate::game_download::decode_hex_bytes(value, true).map_err(str::to_owned)" in patches
        ),
        "patches.rs::decode_hex must delegate with skip_ascii_whitespace=true",
    )
    _add_check(
        checks,
        "w137.prepare.hex_delegated",
        bool(prepare and "crate::game_download::encode_hex_lower(bytes)" in prepare),
        "prepare.rs::hex must delegate to encode_hex_lower",
    )
    _add_check(
        checks,
        "w137.hub.hex_delegated",
        bool(hub and "crate::game_download::encode_hex_lower(bytes)" in hub),
        "hub.rs::hex must delegate to encode_hex_lower",
    )
    _add_check(
        checks,
        "w137.game_download.unit_tests",
        bool(
            game_dl
            and "fn hex_helpers_accept_valid_and_preserve_char_error_precedence" in game_dl
            and '"0é"' in game_dl
        ),
        "game_download.rs must test hex helpers including non-ASCII char precedence",
    )

    _add_check(
        checks,
        "w138.bundle.verify_regular_file_in_tree_pub_crate",
        bool(
            bundle
            and "pub(crate) fn verify_regular_file_in_tree(root: &Path, rel_path: &str) -> std::io::Result<()>" in bundle
            and "std::fs::symlink_metadata" in bundle
            and "!file_type.is_symlink()" in bundle
        ),
        "bundle.rs must export pub(crate) verify_regular_file_in_tree with symlink check",
    )
    _add_check(
        checks,
        "w138.bundle.rejects_traversal_and_nul",
        bool(
            bundle
            and '".."' in bundle
            and r"contains('\\')" in bundle
            and r"part.contains(':')" in bundle
            and r"contains('\0')" in bundle
        ),
        "bundle::verify_regular_file_in_tree must reject traversal, backslash, colon, and NUL",
    )
    _add_check(
        checks,
        "w138.hub.delegates_tree_walk",
        bool(
            hub
            and "safe_transfer_path(relative)" in hub
            and "crate::bundle::verify_regular_file_in_tree(root, relative)" in hub
        ),
        "hub.rs::regular_file_in_tree must keep safe_transfer_path and delegate walk",
    )
    _add_check(
        checks,
        "w138.hub_android.delegates_tree_walk",
        bool(hub_android and "bundle::verify_regular_file_in_tree(root, rel_path)" in hub_android),
        "hub_android.rs::regular_file_in_tree must delegate to bundle::verify_regular_file_in_tree",
    )
    _add_check(
        checks,
        "w138.bundle.tree_walk_unit_tests",
        bool(bundle and "fn verify_regular_file_in_tree_rejects_traversal_and_symlinks" in bundle),
        "bundle.rs must include unit tests for verify_regular_file_in_tree",
    )

    _add_check(
        checks,
        "w139.prepare.self_constants_exported",
        bool(
            prepare
            and "pub const PS4_SELF_MAGIC: [u8; 4] = [0x4f, 0x15, 0x3d, 0x1d];" in prepare
            and "pub const SELF_ENTRY_SEGMENT: u64 = 0x800;" in prepare
            and "pub const SELF_ENTRY_ENCRYPTED_OR_COMPRESSED: u64 = 0x2 | 0x8;" in prepare
            and "pub const fn self_entry_is_plain(flags: u64) -> bool" in prepare
        ),
        "prepare.rs must export PS4_SELF_MAGIC, SELF_ENTRY_* constants, and self_entry_is_plain",
    )
    _add_check(
        checks,
        "w139.prepare.load_image_uses_helpers",
        bool(
            prepare
            and "if flags & SELF_ENTRY_SEGMENT == 0" in prepare
            and "if !self_entry_is_plain(flags)" in prepare
            and "if flags & 0x800 == 0" not in prepare
            and "if flags & 10 != 0" not in prepare
        ),
        "prepare.rs::load_image must use SELF_ENTRY_SEGMENT and self_entry_is_plain",
    )
    _add_check(
        checks,
        "w139.dump.uses_prepare_self_helpers",
        bool(
            dump
            and (
                "use crate::prepare::{PS4_SELF_MAGIC, self_entry_is_plain};" in dump
                or "use crate::prepare::{self_entry_is_plain, PS4_SELF_MAGIC};" in dump
            )
            and "self_entry_is_plain(flags)" in dump
            and "checked_mul(32)" in dump
            and "const PS4_SELF_MAGIC:" not in dump
            and "const SELF_ENTRY_SEGMENT:" not in dump
            and "const SELF_ENTRY_ENCRYPTED_OR_COMPRESSED:" not in dump
        ),
        "dump.rs must import PS4_SELF_MAGIC and self_entry_is_plain with checked_mul(32)",
    )
    _add_check(
        checks,
        "w139.render_size.movie_bounds_variant",
        bool(
            render_size
            and "pub const MIN_MOVIE_SIZE: (u32, u32) = (64, 64);" in render_size
            and "MovieBounds," in render_size
            and "ParseMode::MovieBounds =>" in render_size
        ),
        "render_size.rs must export MIN_MOVIE_SIZE and ParseMode::MovieBounds",
    )
    _add_check(
        checks,
        "w139.render_size.movie_bounds_unit_tests",
        bool(render_size and "fn parse_resolution_movie_bounds" in render_size),
        "render_size.rs must include unit tests for ParseMode::MovieBounds",
    )

    passed = sum(1 for item in checks if item["ok"])
    failed = len(checks) - passed
    return {
        "auditor": "wave137_139_native_hex_tree_and_self_dedup",
        "passed": passed,
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 137-139 native Rust hex, tree-walk, SELF, and MovieBounds deduplication."
    )
    root_group = parser.add_mutually_exclusive_group()
    root_group.add_argument("--root", type=Path, default=None, help="Repository root directory")
    root_group.add_argument("--repo-root", type=Path, default=None, help="Repository root directory (alias)")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any check fails")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    root = args.root or args.repo_root or Path(__file__).resolve().parent.parent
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
