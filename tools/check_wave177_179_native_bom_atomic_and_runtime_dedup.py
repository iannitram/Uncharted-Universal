# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 177-179 BOM-tolerant JSON, atomic writes, and runtime helper deduplication.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: crates/core/src/language.rs, app/src/vm/after_crash.rs, and crates/runtime/src/memory.rs.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE177_178_FILES = (
    "crates/core/src/launch_settings.rs",
    "crates/core/src/tune.rs",
    "crates/core/src/playtest.rs",
    "crates/core/src/trophies.rs",
    "app/src/vm/after_crash.rs",
)

WAVE179_FILES = (
    "crates/runtime/src/memory.rs",
    "crates/runtime/src/savedata/store.rs",
    "crates/runtime/src/file.rs",
)

OWNED_FILES = WAVE177_178_FILES + WAVE179_FILES

FORBIDDEN_TR_TOKENS = (
    "@" + 'tr("',
    "." + 'tr("',
    "." + 'tr1("',
)


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def _extract_fn_body(source: str, sig_marker: str) -> str:
    idx = source.find(sig_marker)
    if idx < 0:
        return ""
    brace = source.find("{", idx)
    if brace < 0:
        return ""
    depth = 0
    for pos in range(brace, len(source)):
        ch = source[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace : pos + 1]
    return source[brace:]


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    texts = {rel: _read_text(root / rel) for rel in OWNED_FILES}

    # Wave 177: BOM-tolerant JSON launch/probe/playtest loading
    launch_settings = texts["crates/core/src/launch_settings.rs"]
    _check(checks, "launch_settings_exists", launch_settings is not None, "launch_settings.rs present")
    if launch_settings is not None:
        lfl = _extract_fn_body(launch_settings, "pub fn load_for_launch(")
        _check(
            checks,
            "launch_settings_bom_object",
            "crate::language::read_existing_json_object(settings_file)" in lfl
            and "serde_json::from_str" not in lfl,
            "load_for_launch uses read_existing_json_object",
        )
        _check(
            checks,
            "launch_settings_bom_test",
            "fn load_for_launch_accepts_utf8_bom_settings_json" in launch_settings,
            "launch_settings.rs has BOM unit test",
        )

    tune = texts["crates/core/src/tune.rs"]
    _check(checks, "tune_exists", tune is not None, "tune.rs present")
    if tune is not None:
        pp = _extract_fn_body(tune, "pub fn parse_probe(")
        _check(
            checks,
            "tune_parse_probe_bom",
            "crate::language::strip_utf8_bom(json)" in pp,
            "parse_probe strips UTF-8 BOM before JSON parse",
        )
        _check(
            checks,
            "tune_parse_probe_bom_test",
            "fn parse_probe_accepts_utf8_bom" in tune,
            "tune.rs has BOM unit test",
        )

    playtest = texts["crates/core/src/playtest.rs"]
    _check(checks, "playtest_exists", playtest is not None, "playtest.rs present")
    if playtest is not None:
        route_from_json = _extract_fn_body(playtest, "pub fn from_json(text: &str)")
        _check(
            checks,
            "playtest_route_from_json_bom",
            "crate::language::strip_utf8_bom(text)" in route_from_json,
            "Route::from_json strips UTF-8 BOM before JSON parse",
        )
        _check(
            checks,
            "playtest_all_from_json_bom",
            playtest.count("serde_json::from_str(crate::language::strip_utf8_bom(text))") >= 2,
            "Route::from_json and BuildReport::from_json strip UTF-8 BOM",
        )
        _check(
            checks,
            "playtest_bom_test",
            "fn from_json_accepts_utf8_bom" in playtest,
            "playtest.rs has BOM unit test",
        )

    # Wave 178: atomic writes for trophy cache and after_crash last_run.json
    trophies = texts["crates/core/src/trophies.rs"]
    _check(checks, "trophies_exists", trophies is not None, "trophies.rs present")
    if trophies is not None:
        wc = _extract_fn_body(trophies, "pub fn write_cache(")
        _check(
            checks,
            "trophies_write_cache_atomic",
            "crate::language::write_atomic_bytes(&out.join(name), blob)" in wc
            and "crate::language::write_atomic_bytes(&out.join(CACHE_FILE), text.as_bytes())" in wc
            and "std::fs::write(" not in wc,
            "write_cache writes icons and CACHE_FILE atomically",
        )
        _check(
            checks,
            "trophies_atomic_test",
            "fn write_cache_writes_atomically_without_tmp_residue" in trophies,
            "trophies.rs has atomic write_cache test",
        )

    after_crash = texts["app/src/vm/after_crash.rs"]
    _check(checks, "after_crash_exists", after_crash is not None, "after_crash.rs present")
    if after_crash is not None:
        unf = _extract_fn_body(after_crash, "pub fn unfinished(")
        wm = _extract_fn_body(after_crash, "fn write_mark(")
        _check(
            checks,
            "after_crash_unfinished_bom",
            "uncharted_core::language::read_existing_json_object(&logs.join(RUN_MARK))" in unf
            and "fs::read_to_string" not in unf,
            "unfinished reads last_run.json via read_existing_json_object",
        )
        _check(
            checks,
            "after_crash_write_mark_atomic",
            "uncharted_core::language::write_atomic_bytes(&logs.join(RUN_MARK)" in wm
            and "fs::write(" not in wm,
            "write_mark writes last_run.json via write_atomic_bytes",
        )
        tr_hits = [tok for tok in FORBIDDEN_TR_TOKENS if tok in unf or tok in wm]
        _check(
            checks,
            "after_crash_zero_tr",
            len(tr_hits) == 0,
            "after_crash.rs unfinished/write_mark have zero @tr/.tr/.tr1 substrings"
            if not tr_hits
            else f"hits: {tr_hits}",
        )

    # Wave 179 (shared contract with Helium): runtime atomic writes & parse_hex_u32 dedup
    memory_rs = texts["crates/runtime/src/memory.rs"]
    _check(checks, "runtime_memory_exists", memory_rs is not None, "memory.rs present")
    if memory_rs is not None:
        act = _extract_fn_body(memory_rs, "fn apply_chapter_toggles(")
        _check(
            checks,
            "runtime_memory_apply_chapter_toggles_atomic",
            "write_atomic_file" in act and "std::fs::write" not in act,
            "apply_chapter_toggles uses write_atomic_file without std::fs::write",
        )

    store_rs = texts["crates/runtime/src/savedata/store.rs"]
    _check(checks, "runtime_store_exists", store_rs is not None, "savedata/store.rs present")
    if store_rs is not None:
        _check(
            checks,
            "runtime_store_atomic_writes",
            store_rs.count("write_atomic_file") >= 2 and "fs::write(" not in store_rs,
            "savedata/store.rs routes write_param and save_icon through write_atomic_file with zero fs::write(",
        )

    file_rs = texts["crates/runtime/src/file.rs"]
    _check(checks, "runtime_file_exists", file_rs is not None, "file.rs present")
    if file_rs is not None:
        _check(
            checks,
            "runtime_file_parse_hex_u32",
            "parse_hex_u32" in file_rs
            and "is_ascii_hexdigit" in file_rs
            and "from_str_radix" not in file_rs,
            "file.rs guards is_ascii_hexdigit and uses parse_hex_u32 with zero from_str_radix",
        )

    failed = [c for c in checks if not c["ok"]]
    return {
        "ok": len(failed) == 0,
        "strict": strict,
        "total": len(checks),
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 177-179 BOM, atomic I/O, and runtime dedup.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = audit(args.root, strict=args.strict)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            tag = "PASS" if item["ok"] else "FAIL"
            print(f"[{tag}] {item['id']}: {item['detail']}")
        print(f"Summary: {report['passed']}/{report['total']} checks passed")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
