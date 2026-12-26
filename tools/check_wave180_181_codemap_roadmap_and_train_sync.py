# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 180-181 codemap, roadmap, pipeline, wave-trains status, and blueprint sync.
# How it fits: Standalone read-only checker for Train 71 docs; protects legacy/Train 68-69 banner tokens and ROADMAP 6,006-byte block.
# What to read next: docs/wave177-181-native-bom-atomic-runtime-dedup-and-codemap-sync.md and tests/test_wave180_181_codemap_roadmap_and_train_sync.py.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

OPEN_SOURCE_HEADER = b"## Open-source pieces and where they fit"
OPEN_SOURCE_EXPECTED_BYTES = 6006
BLUEPRINT_REL = "docs/wave177-181-native-bom-atomic-runtime-dedup-and-codemap-sync.md"
BLUEPRINT_MAX_BYTES = 4000

LEGACY_CODEMAP_LINE3_TOKENS = (
    "Waves 71–101",
    "#1212",
    "3c44965871ed",
    "#1218",
    "ac48750740df",
    "#1223",
    "1b2f54f64f9d",
    "#1224",
    "7f702c2cb4ee",
    "Train 68",
    "train/wave162-166-imported-code",
    "Train 69",
    "train/wave167-171-native-codemap",
)

TRAIN70_71_CODEMAP_LINE3_TOKENS = (
    "2026-12-26",
    "#1219",
    "#1226",
    "af7094bce18d",
    "Train 70",
    "train/wave172-176-imported-code",
    "Train 71",
    "train/wave177-181-native-codemap",
    "bb_x86_range_contains",
    "bb_x86_snprintf_clamped_len",
    "bb_x86_parse_int_bounded",
    "bbrecomp_parse_hex_bytes_line",
    "bbrecomp_parse_hex_span",
    "bbrecomp_buf_append_advance",
    "BbThreads::ParseEnvU64Bounded",
    "BbThreads::ParseEnvMiBBytes",
    "launch_settings::load_for_launch",
    "tune::parse_probe",
    "playtest::Route::from_json",
    "trophies::write_cache",
    "after_crash::{unfinished,mark_started}",
    "memory::apply_chapter_toggles",
    "savedata::store::{write_param,save_icon}",
    "file::parse_json_string",
    "parse_hex_u32",
)

CODEMAP_BODY_HELPERS = (
    "Waves 172–181 Quick Index:",
    "BbThreads::ParseEnvU64Bounded",
    "BbThreads::ParseEnvMiBBytes",
    "launch_settings::load_for_launch",
    "tune::parse_probe",
    "playtest::Route::from_json",
    "trophies::write_cache",
    "after_crash::{unfinished,mark_started}",
    "memory::apply_chapter_toggles",
    "savedata::store::{write_param,save_icon}",
    "file::parse_json_string",
)

ROADMAP_REQUIRED_TOKENS = (
    "2026-12-26",
    "#1219",
    "#1226",
    "af7094bce18d",
    "check_wave172_173_imported_bbcpu_watch_and_bbrecomp_hex.py",
    "check_wave174_176_gpu_mib_thread_env_and_provenance.py",
    "check_wave177_179_native_bom_atomic_and_runtime_dedup.py",
    "check_wave180_181_codemap_roadmap_and_train_sync.py",
)

PIPELINE_REQUIRED_TOKENS = (
    "2026-12-26",
    "#1219",
    "#1226",
    "af7094bce18d",
    "Train 70",
    "train/wave172-176-imported-code",
    "Train 71",
    "train/wave177-181-native-codemap",
)

TRAINS_STATUS_REQUIRED_TOKENS = (
    "### Trains 70–71",
    "#1219",
    "#1226",
    "af7094bce18d0d65d33e8d21e3dfcb0c023e2d9a",
    "train/wave172-176-imported-code",
    "train/wave177-181-native-codemap",
    "check_wave172_173_imported_bbcpu_watch_and_bbrecomp_hex.py",
    "check_wave174_176_gpu_mib_thread_env_and_provenance.py",
    "check_wave177_179_native_bom_atomic_and_runtime_dedup.py",
    "check_wave180_181_codemap_roadmap_and_train_sync.py",
)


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


def _open_source_section_len(roadmap_bytes: bytes) -> int | None:
    start = roadmap_bytes.find(OPEN_SOURCE_HEADER)
    if start == -1:
        return None
    end = roadmap_bytes.find(b"\n## ", start + len(OPEN_SOURCE_HEADER))
    if end == -1:
        end = len(roadmap_bytes)
    return end - start


def audit_repo(root: Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    codemap = _read_text(root, "docs/code-map.md")
    codemap_lines = codemap.splitlines() if codemap is not None else []
    codemap_line3 = codemap_lines[2] if len(codemap_lines) >= 3 else ""

    _add_check(
        checks,
        "w180.codemap.exists_with_banner",
        len(codemap_lines) >= 3 and codemap_line3.startswith("Updated:"),
        "docs/code-map.md line 3 must start with 'Updated:'",
    )
    missing_legacy = [t for t in LEGACY_CODEMAP_LINE3_TOKENS if t not in codemap_line3]
    _add_check(
        checks,
        "w180.codemap.legacy_line3_tokens",
        not missing_legacy,
        f"missing legacy line-3 tokens: {missing_legacy}" if missing_legacy else "all legacy line-3 tokens preserved",
    )
    missing_new = [t for t in TRAIN70_71_CODEMAP_LINE3_TOKENS if t not in codemap_line3]
    _add_check(
        checks,
        "w180.codemap.train70_71_line3_tokens",
        not missing_new,
        f"missing Train 70-71 line-3 tokens: {missing_new}" if missing_new else "all Train 70-71 line-3 tokens present",
    )
    codemap_body = "\n".join(codemap_lines[3:]) if len(codemap_lines) > 3 else ""
    missing_body = [t for t in CODEMAP_BODY_HELPERS if t not in codemap_body]
    _add_check(
        checks,
        "w180.codemap.body_helpers_indexed",
        not missing_body,
        f"missing body helpers: {missing_body}" if missing_body else "all Wave 172-181 helpers indexed in body",
    )

    roadmap_path = root / "ROADMAP.md"
    roadmap_text = _read_text(root, "ROADMAP.md")
    roadmap_bytes = roadmap_path.read_bytes() if (roadmap_text is not None and roadmap_path.is_file()) else b""
    section_len = _open_source_section_len(roadmap_bytes) if roadmap_bytes else None
    _add_check(
        checks,
        "w180.roadmap.open_source_exact_6006_bytes",
        section_len == OPEN_SOURCE_EXPECTED_BYTES,
        f"Open-source section byte length={section_len} (expected {OPEN_SOURCE_EXPECTED_BYTES})",
    )
    missing_rm = [t for t in ROADMAP_REQUIRED_TOKENS if not roadmap_text or t not in roadmap_text]
    _add_check(
        checks,
        "w180.roadmap.required_tokens",
        not missing_rm,
        f"missing ROADMAP tokens: {missing_rm}" if missing_rm else "all ROADMAP tokens present",
    )

    pipeline = _read_text(root, "PIPELINE.md") or ""
    missing_pl = [t for t in PIPELINE_REQUIRED_TOKENS if t not in pipeline]
    _add_check(
        checks,
        "w180.pipeline.required_tokens",
        not missing_pl,
        f"missing PIPELINE tokens: {missing_pl}" if missing_pl else "all PIPELINE tokens present",
    )

    trains = _read_text(root, "docs/wave-trains-status.md") or ""
    missing_tr = [t for t in TRAINS_STATUS_REQUIRED_TOKENS if t not in trains]
    _add_check(
        checks,
        "w180.wave_trains_status.required_tokens",
        not missing_tr,
        f"missing wave-trains-status tokens: {missing_tr}" if missing_tr else "all wave-trains-status tokens present",
    )

    blueprint_path = root / BLUEPRINT_REL
    blueprint_text = _read_text(root, BLUEPRINT_REL)
    blueprint_bytes = blueprint_path.read_bytes() if (blueprint_text is not None and blueprint_path.is_file()) else b""
    _add_check(
        checks,
        "w181.blueprint.exists_and_size",
        blueprint_text is not None and 0 < len(blueprint_bytes) <= BLUEPRINT_MAX_BYTES,
        f"{BLUEPRINT_REL} bytes={len(blueprint_bytes)} (limit {BLUEPRINT_MAX_BYTES})",
    )
    _add_check(
        checks,
        "w181.blueprint.no_hr_or_br",
        bool(blueprint_text)
        and all(line.strip() != "---" for line in blueprint_text.splitlines())
        and "<br" not in blueprint_text.lower(),
        "blueprint must contain zero standalone '---' rules and zero '<br>' tags",
    )
    _add_check(
        checks,
        "w181.blueprint.no_local_paths",
        bool(blueprint_text) and "/working_dir/" not in blueprint_text and "/tmp/" not in blueprint_text,
        "blueprint must not contain /working_dir/ or /tmp/ paths",
    )

    # Wave 179 runtime invariants
    store_rs = _read_text(root, "crates/runtime/src/savedata/store.rs") or ""
    _add_check(
        checks,
        "w179.savedata_store_atomic",
        store_rs.count("write_atomic_file") >= 2 and "fs::write(" not in store_rs,
        "savedata/store.rs routes write_param and save_icon through write_atomic_file",
    )
    file_rs = _read_text(root, "crates/runtime/src/file.rs") or ""
    _add_check(
        checks,
        "w179.file_rs_parse_hex_u32",
        "uncharted_core::game_download::parse_hex_u32(&hex)?" in file_rs and "from_str_radix" not in file_rs,
        "crates/runtime/src/file.rs delegates \\uXXXX decoding to parse_hex_u32",
    )
    mem_rs = _read_text(root, "crates/runtime/src/memory.rs") or ""
    _add_check(
        checks,
        "w179.memory_rs_atomic_toggle",
        "crate::os::write_atomic_file(" in mem_rs,
        "crates/runtime/src/memory.rs uses write_atomic_file in apply_chapter_toggles",
    )

    passed = sum(1 for item in checks if item["ok"])
    failed = len(checks) - passed
    return {
        "auditor": "wave180_181_codemap_roadmap_and_train_sync",
        "passed": passed,
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Waves 180-181 codemap, roadmap, pipeline, wave-trains status, and blueprint sync."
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
