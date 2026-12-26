# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 167-169 native Rust atomic I/O, UTF-8 BOM, and hex/radix deduplication invariants.
# How it fits: Complements Cargo tests in Train 69 by verifying shared helper delegation across core, app, recomp, and runtime.
# What to read next: tests/test_wave167_169_native_atomic_io_and_hex_dedup.py and crates/core/src/language.rs.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _fn_body(text: str, marker: str, next_markers: tuple[str, ...] = ()) -> str:
    idx = text.find(marker)
    if idx == -1:
        return ""
    tail = text[idx:]
    end = len(tail)
    for nm in next_markers:
        pos = tail.find(nm, len(marker))
        if pos != -1 and pos < end:
            end = pos
    return tail[:end]


def _check_language_write_atomic_bytes(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/language.rs")
    body = _fn_body(text, "pub fn write_atomic_bytes(", ("pub fn write_json_object(",))
    needed = (
        "OpenOptions::new()",
        ".write(true)",
        ".create_new(true)",
        "ErrorKind::AlreadyExists",
        "file.sync_all()?",
        "std::fs::rename(&tmp, path)",
        "std::fs::remove_file(&tmp)",
        "target path has no file name",
        'Path::new(".")',
    )
    missing = [s for s in needed if s not in body]
    if missing:
        return False, f"language.rs::write_atomic_bytes missing invariants: {missing}"
    return True, "language.rs::write_atomic_bytes is crash-safe and handles bare filenames"


def _check_language_write_json_object_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/language.rs")
    body = _fn_body(text, "pub fn write_json_object(", ("pub fn update_json_object(",))
    needed = (
        "JSON path has no file name",
        "serde_json::to_string_pretty(map)",
        "text.push('\\n')",
        "write_atomic_bytes(path, text.as_bytes())",
    )
    missing = [s for s in needed if s not in body]
    if missing:
        return False, f"language.rs::write_json_object missing invariants: {missing}"
    if "OpenOptions" in body or "NEXT_TMP" in body:
        return False, "language.rs::write_json_object still duplicates temp-file logic"
    return True, "language.rs::write_json_object delegates to write_atomic_bytes"


def _check_saves_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/saves.rs")
    if "crate::language::read_existing_json_object(&user_dir.join(STATE))" not in text:
        return False, "saves.rs::load does not delegate to language::read_existing_json_object"
    if "crate::language::write_json_object(&user_dir.join(STATE), state)" not in text:
        return False, "saves.rs::store does not delegate to language::write_json_object"
    if "save_slots.tmp" in text:
        return False, "saves.rs still uses fixed save_slots.tmp"
    return True, "saves.rs delegates state load/store to core::language helpers"


def _check_fleet_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/fleet.rs")
    body = _fn_body(text, "pub fn write_records(", ("pub fn upsert_file(",))
    if "crate::language::write_atomic_bytes(path, out.as_bytes())" not in body:
        return False, "fleet.rs::write_records does not delegate to language::write_atomic_bytes"
    if "txt.tmp" in body or "fs::write(" in body or "fs::rename(" in body:
        return False, "fleet.rs::write_records still uses non-crash-safe fixed temp write"
    return True, "fleet.rs::write_records delegates to write_atomic_bytes"


def _check_shader_preload_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/shader_preload.rs")
    body = _fn_body(text, "pub fn write_manifest(", ("pub fn read_manifest(",))
    if "crate::language::write_atomic_bytes(path, json.as_bytes())" not in body:
        return False, "shader_preload.rs::write_manifest does not delegate to language::write_atomic_bytes"
    if "json.tmp" in body or "fs::create_dir_all" in body or "fs::write(" in body:
        return False, "shader_preload.rs::write_manifest still uses fixed temp write or unguarded create_dir_all"
    return True, "shader_preload.rs::write_manifest delegates to write_atomic_bytes"


def _check_mods_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/mods.rs")
    body = _fn_body(text, "fn write_list(", ("#[cfg(test)]",))
    if "crate::language::write_atomic_bytes(out, text.as_bytes())" not in body:
        return False, "mods.rs::write_list does not delegate to language::write_atomic_bytes"
    if 'temp.push(".tmp")' in body or "fs::write(" in body or "fs::rename(" in body:
        return False, "mods.rs::write_list still uses non-crash-safe fixed .tmp write"
    return True, "mods.rs::write_list delegates to write_atomic_bytes"


def _check_patches_parse_u64(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/patches.rs")
    body = _fn_body(text, "fn parse_u64(", ("fn decode_hex(",))
    if "crate::game_download::parse_prefixed_hex_u64(trimmed).ok_or(())" not in body:
        return False, "patches.rs::parse_u64 does not delegate 0x/0X hex to parse_prefixed_hex_u64"
    if "from_str_radix" in body:
        return False, "patches.rs::parse_u64 still calls from_str_radix directly"
    if "is_ascii_digit()" not in body or ".parse::<u64>()" not in body:
        return False, "patches.rs::parse_u64 must guard decimal digits before parse::<u64>()"
    return True, "patches.rs::parse_u64 delegates prefixed hex to game_download"


def _check_hub_hex_delegation(root: Path) -> tuple[bool, str]:
    text = _read(root, "crates/core/src/hub.rs")
    peer_body = _fn_body(text, "fn peer_key(", ("fn pairing_mac(",))
    if "crate::game_download::decode_hex_bytes(&peer.key_hex, false)" not in peer_body:
        return False, "hub.rs::peer_key does not delegate to game_download::decode_hex_bytes"
    if "from_str_radix" in peer_body:
        return False, "hub.rs::peer_key still calls from_str_radix directly"
    if "peer.key_hex.len() != 64" not in peer_body:
        return False, "hub.rs::peer_key must require 64-char hex key"
    hex_body = _fn_body(text, "fn hex(bytes: &[u8])", ("fn prepare_staging_root(",))
    if "crate::game_download::encode_hex_lower(bytes)" not in hex_body:
        return False, "hub.rs::hex does not delegate to game_download::encode_hex_lower"
    return True, "hub.rs::peer_key and hex delegate to core::game_download helpers"


def _check_input_settings_delegates(root: Path) -> tuple[bool, str]:
    text = _read(root, "app/src/input_settings.rs")
    for tok in ('@tr("', '.tr("', '.tr1("'):
        if tok in text:
            return False, f"input_settings.rs contains forbidden translation scan token {tok!r}"
    if "uncharted_core::language::strip_utf8_bom(" not in text:
        return False, "input_settings.rs does not delegate BOM stripping to core::language::strip_utf8_bom"
    if "trim_start_matches('\\u{feff}')" in text:
        return False, "input_settings.rs still strips literal UTF-8 BOM directly"
    if "uncharted_core::language::write_atomic_bytes(&data.join(FILE), output.as_bytes())" not in text:
        return False, "input_settings.rs::save does not delegate to core::language::write_atomic_bytes"
    if "input.ini.tmp" in text:
        return False, "input_settings.rs still uses fixed input.ini.tmp"
    return True, "input_settings.rs delegates BOM stripping and atomic write cleanly"


def _check_recomp_build_and_common(root: Path) -> tuple[bool, str]:
    build_rs = _read(root, "crates/recomp/build.rs")
    common_rs = _read(root, "crates/recomp/tests/common/mod.rs")
    for name, txt in (("build.rs", build_rs), ("tests/common/mod.rs", common_rs)):
        for forbidden in ("GPL-3", "AGPL", "LGPL-3", "Apache-2.0", "bbnet20"):
            if forbidden in txt:
                return False, f"crates/recomp/{name} contains forbidden licence-check string {forbidden!r}"
    parse_body = _fn_body(build_rs, "fn parse_address(", ("fn build_apple(",))
    if 'strip_prefix("0X")' not in parse_body or "is_ascii_hexdigit()" not in parse_body or "is_ascii_digit()" not in parse_body:
        return False, "crates/recomp/build.rs::parse_address missing 0X or sign-rejection digit guards"
    if common_rs.count("uncharted_core::game_download::parse_hex_u64(hex.trim())") < 2:
        return False, "crates/recomp/tests/common/mod.rs must route tcb() and rax() through parse_hex_u64"
    if "from_str_radix" in common_rs:
        return False, "crates/recomp/tests/common/mod.rs still calls from_str_radix directly"
    return True, "crates/recomp build.rs and tests/common/mod.rs hardened and deduplicated"


def _check_runtime_wave169_contract(root: Path) -> tuple[bool, str]:
    os_rs = _read(root, "crates/runtime/src/os.rs")
    savedata_rs = _read(root, "crates/runtime/src/savedata.rs")
    bench_rs = _read(root, "crates/runtime/src/benchmark.rs")
    if "pub(crate) fn write_atomic_file(" not in os_rs:
        return False, "crates/runtime/src/os.rs missing pub(crate) fn write_atomic_file("
    if "crate::os::write_atomic_file(" not in savedata_rs:
        return False, "crates/runtime/src/savedata.rs does not call crate::os::write_atomic_file"
    if "crate::os::write_atomic_file(" not in bench_rs:
        return False, "crates/runtime/src/benchmark.rs does not call crate::os::write_atomic_file"
    return True, "Wave 169 runtime atomic file contract verified"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("language_write_atomic_bytes", _check_language_write_atomic_bytes),
    ("language_write_json_object_delegates", _check_language_write_json_object_delegates),
    ("saves_delegates", _check_saves_delegates),
    ("fleet_delegates", _check_fleet_delegates),
    ("shader_preload_delegates", _check_shader_preload_delegates),
    ("mods_delegates", _check_mods_delegates),
    ("patches_parse_u64", _check_patches_parse_u64),
    ("hub_hex_delegation", _check_hub_hex_delegation),
    ("input_settings_delegates", _check_input_settings_delegates),
    ("recomp_build_and_common", _check_recomp_build_and_common),
    ("runtime_wave169_contract", _check_runtime_wave169_contract),
)


def run_audit(root: Path) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except OSError as exc:
            ok, detail = False, str(exc)
        results.append({"name": name, "ok": ok, "detail": detail})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 167-169 native atomic I/O and hex deduplication.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    results = run_audit(args.root)
    passed = all(bool(item["ok"]) for item in results)
    if args.as_json:
        print(json.dumps({"ok": passed, "checks": results}, indent=2))
    else:
        for item in results:
            tag = "PASS" if item["ok"] else "FAIL"
            print(f"[{tag}] {item['name']}: {item['detail']}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
