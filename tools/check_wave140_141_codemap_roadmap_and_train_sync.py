# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 140-141 codemap, roadmap, pipeline, wave-trains status, and blueprint sync.
# How it fits: Standalone read-only checker for Train 63 docs; protects legacy banner tokens and ROADMAP 6,006-byte block.
# What to read next: docs/wave137-141-native-hex-tree-self-dedup-and-codemap-sync.md and tests/test_wave140_141_codemap_roadmap_and_train_sync.py.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

OPEN_SOURCE_HEADER = b"## Open-source pieces and where they fit"
OPEN_SOURCE_EXPECTED_BYTES = 6006
BLUEPRINT_REL = "docs/wave137-141-native-hex-tree-self-dedup-and-codemap-sync.md"
BLUEPRINT_MAX_BYTES = 4400

LEGACY_CODEMAP_LINE3_TOKENS = (
    "Waves 71–101",
    "#1212",
    "3c44965871ed",
    "#1213",
    "eb28ed5ab32c",
    "#1214",
    "d6dab534068c",
    "#1215",
    "cb8227e83ad6",
    "Train 60",
    "train/wave122-126-imported-code",
    "Train 61",
    "train/wave127-131-native-codemap",
)

TRAIN62_63_CODEMAP_LINE3_TOKENS = (
    "2026-12-24",
    "8408954a63bd",
    "963704c4b67d",
    "Train 62",
    "train/wave132-136-imported-code",
    "Train 63",
    "train/wave137-141-native-codemap",
    "bb_x86_f32_to_f16",
    "bbrecomp_valid_rip_window",
    "ComputeMovieFitRect",
    "AlignEvenExtent",
    "game_download::is_sha256_hex",
    "game_download::encode_hex_lower",
    "game_download::decode_hex_bytes",
    "bundle::verify_regular_file_in_tree",
    "prepare::PS4_SELF_MAGIC",
    "prepare::self_entry_is_plain",
    "render_size::ParseMode::MovieBounds",
)

PIPELINE_REQUIRED_TOKENS = (
    "2026-12-24",
    "eb28ed5ab32c",
    "#1214",
    "8408954a63bd",
    "#1215",
    "963704c4b67d",
    "Train 60",
    "train/wave122-126-imported-code",
    "Train 61",
    "train/wave127-131-native-codemap",
    "Train 62",
    "train/wave132-136-imported-code",
    "Train 63",
    "train/wave137-141-native-codemap",
    "setup::read_patch_selection",
    "launch::resolve_runtime_program",
    "saves::resolve_user_dir_with_override",
)

ROADMAP_REQUIRED_TOKENS = (
    "2026-12-24",
    "8408954a63bd",
    "963704c4b67d",
    "check_wave122_123_imported_rc_sem_and_ehframe.py",
    "check_wave124_126_shadps4_sidewindow_and_movie_parse.py",
    "check_wave127_129_native_patches_runtime_and_userdir_dedup.py",
    "check_wave130_131_codemap_roadmap_and_train_sync.py",
    "check_wave132_133_imported_bbcpu_f16c_and_bbrecomp_rip.py",
    "check_wave134_136_movie_fit_videodec_and_peers.py",
    "check_wave137_139_native_hex_tree_and_self_dedup.py",
    "check_wave140_141_codemap_roadmap_and_train_sync.py",
)

TRAINS_STATUS_REQUIRED_TOKENS = (
    "### Trains 62–63",
    "8408954a63bd",
    "963704c4b67d",
    "train/wave132-136-imported-code",
    "train/wave137-141-native-codemap",
    "check_wave132_133_imported_bbcpu_f16c_and_bbrecomp_rip.py",
    "check_wave134_136_movie_fit_videodec_and_peers.py",
    "check_wave137_139_native_hex_tree_and_self_dedup.py",
    "check_wave140_141_codemap_roadmap_and_train_sync.py",
)

CODEMAP_BODY_HELPERS = (
    "is_sha256_hex",
    "encode_hex_lower",
    "decode_hex_bytes",
    "verify_regular_file_in_tree",
    "PS4_SELF_MAGIC",
    "SELF_ENTRY_SEGMENT",
    "self_entry_is_plain",
    "MovieBounds",
    "ComputeMovieFitRect",
    "AlignEvenExtent",
    "bb_x86_f32_to_f16",
    "bbrecomp_valid_rip_window",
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


def _blueprint_max_table_cols(text: str) -> int:
    max_cols = 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cols = len(stripped.split("|")) - 2
            max_cols = max(max_cols, cols)
    return max_cols


def audit_repo(root: Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    codemap = _read_text(root, "docs/code-map.md")
    codemap_lines = codemap.splitlines() if codemap is not None else []
    codemap_line3 = codemap_lines[2] if len(codemap_lines) >= 3 else ""

    _add_check(
        checks,
        "w140.codemap.exists_with_banner",
        len(codemap_lines) >= 3 and codemap_line3.startswith("Updated:"),
        "docs/code-map.md line 3 must start with 'Updated:'",
    )
    missing_legacy = [t for t in LEGACY_CODEMAP_LINE3_TOKENS if t not in codemap_line3]
    _add_check(
        checks,
        "w140.codemap.legacy_line3_tokens",
        not missing_legacy,
        f"missing legacy line-3 tokens: {missing_legacy}" if missing_legacy else "all legacy line-3 tokens preserved",
    )
    missing_new = [t for t in TRAIN62_63_CODEMAP_LINE3_TOKENS if t not in codemap_line3]
    _add_check(
        checks,
        "w140.codemap.train62_63_line3_tokens",
        not missing_new,
        f"missing Train 62-63 line-3 tokens: {missing_new}" if missing_new else "all Train 62-63 line-3 tokens present",
    )
    codemap_body = "\n".join(codemap_lines[3:]) if len(codemap_lines) > 3 else ""
    missing_body = [t for t in CODEMAP_BODY_HELPERS if t not in codemap_body]
    _add_check(
        checks,
        "w140.codemap.body_helpers_indexed",
        not missing_body,
        f"missing body helpers: {missing_body}" if missing_body else "all Wave 132-139 helpers indexed in body",
    )

    roadmap_path = root / "ROADMAP.md"
    roadmap_text = _read_text(root, "ROADMAP.md")
    roadmap_bytes = roadmap_path.read_bytes() if (roadmap_text is not None and roadmap_path.is_file()) else b""
    section_len = _open_source_section_len(roadmap_bytes) if roadmap_bytes else None
    _add_check(
        checks,
        "w140.roadmap.open_source_exact_6006_bytes",
        section_len == OPEN_SOURCE_EXPECTED_BYTES,
        f"Open-source section byte length={section_len} (expected {OPEN_SOURCE_EXPECTED_BYTES})",
    )
    missing_rm = [t for t in ROADMAP_REQUIRED_TOKENS if not roadmap_text or t not in roadmap_text]
    _add_check(
        checks,
        "w140.roadmap.required_tokens",
        not missing_rm,
        f"missing ROADMAP tokens: {missing_rm}" if missing_rm else "all ROADMAP tokens present",
    )

    pipeline = _read_text(root, "PIPELINE.md") or ""
    missing_pl = [t for t in PIPELINE_REQUIRED_TOKENS if t not in pipeline]
    _add_check(
        checks,
        "w140.pipeline.required_tokens",
        not missing_pl,
        f"missing PIPELINE tokens: {missing_pl}" if missing_pl else "all PIPELINE tokens present",
    )

    trains = _read_text(root, "docs/wave-trains-status.md") or ""
    missing_tr = [t for t in TRAINS_STATUS_REQUIRED_TOKENS if t not in trains]
    _add_check(
        checks,
        "w140.wave_trains_status.required_tokens",
        not missing_tr,
        f"missing wave-trains-status tokens: {missing_tr}" if missing_tr else "all wave-trains-status tokens present",
    )

    blueprint_path = root / BLUEPRINT_REL
    blueprint_text = _read_text(root, BLUEPRINT_REL)
    blueprint_bytes = blueprint_path.read_bytes() if (blueprint_text is not None and blueprint_path.is_file()) else b""
    _add_check(
        checks,
        "w141.blueprint.exists_and_size",
        blueprint_text is not None and 0 < len(blueprint_bytes) <= BLUEPRINT_MAX_BYTES,
        f"{BLUEPRINT_REL} bytes={len(blueprint_bytes)} (limit {BLUEPRINT_MAX_BYTES})",
    )
    _add_check(
        checks,
        "w141.blueprint.no_hr_or_br",
        bool(blueprint_text)
        and all(line.strip() != "---" for line in blueprint_text.splitlines())
        and "<br" not in blueprint_text.lower(),
        "blueprint must contain zero standalone '---' rules and zero '<br>' tags",
    )
    max_cols = _blueprint_max_table_cols(blueprint_text or "")
    _add_check(
        checks,
        "w141.blueprint.table_cols_le_5",
        bool(blueprint_text) and max_cols <= 5,
        f"blueprint max Markdown table columns={max_cols} (limit 5)",
    )
    _add_check(
        checks,
        "w141.blueprint.no_local_paths",
        bool(blueprint_text) and "/working_dir/" not in blueprint_text and "/tmp/" not in blueprint_text,
        "blueprint must not contain /working_dir/ or /tmp/ paths",
    )

    passed = sum(1 for item in checks if item["ok"])
    failed = len(checks) - passed
    return {
        "auditor": "wave140_141_codemap_roadmap_and_train_sync",
        "passed": passed,
        "failed": failed,
        "ok": failed == 0,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 140-141 codemap, roadmap, pipeline, wave-trains status, and blueprint sync."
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
