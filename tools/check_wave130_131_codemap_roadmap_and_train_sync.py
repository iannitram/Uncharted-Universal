# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 130-131 code-map, roadmap, pipeline, train-status, and blueprint synchronization.
# How it fits: Verifies docs and licence table integrity across Trains 60-61 without spawning external tools.
# What to read next: tests/test_wave130_131_codemap_roadmap_and_train_sync.py and docs/wave127-131-native-patches-runtime-userdir-dedup-and-codemap-sync.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

BLUEPRINT_REL = "docs/wave127-131-native-patches-runtime-userdir-dedup-and-codemap-sync.md"
MAX_BLUEPRINT_BYTES = 4400
EXPECTED_LICENCE_BYTES = 6006


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _safe_check(fn: Callable[[Path], tuple[bool, str]], root: Path) -> tuple[bool, str]:
    try:
        return fn(root)
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"read error: {exc}"


def _check_codemap_banner(root: Path) -> tuple[bool, str]:
    lines = _read(root, "docs/code-map.md").splitlines()
    banner = lines[2] if len(lines) >= 3 else ""
    needed = (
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
    missing = [s for s in needed if s not in banner]
    if missing:
        return False, f"docs/code-map.md banner missing: {missing}"
    return True, "docs/code-map.md banner records Waves 71-101, #1212-#1215, and Trains 60-61"


def _check_codemap_body_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/code-map.md")
    needed = (
        "BBCPU_HOOKED_MAX",
        "bb_x86_tsc_scale_factors",
        "bb_x86_tsc_from_timespec",
        "bbrecomp_elf64_valid_eh_frame_segment",
        "bbrecomp_elf64_parse_eh_frame_hdr",
        "bbrecomp_elf64_eh_frame_entry",
        "IsRangeWithinArena",
        "ComputeSideReadbackWindow",
        "CollectPageSideCopies",
        "FlushIfCurrentLandingTick",
        "ParseMode::MovieBounds",
        "bbport_render_size.h",
        "read_patch_selection",
        "beside_exe",
        "resolve_runtime_program",
        "resolve_user_dir_with_override",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"docs/code-map.md body missing Waves 122-129 helpers: {missing}"
    return True, "docs/code-map.md body indexes all Waves 122-129 helpers"


def _check_roadmap_trains_60_61(root: Path) -> tuple[bool, str]:
    text = _read(root, "ROADMAP.md")
    needed = (
        "Trains 60–61",
        "train/wave122-126-imported-code",
        "train/wave127-131-native-codemap",
        "check_wave122_123_imported_rc_sem_and_ehframe.py",
        "check_wave124_126_shadps4_sidewindow_and_movie_parse.py",
        "check_wave127_129_native_patches_runtime_and_userdir_dedup.py",
        "check_wave130_131_codemap_roadmap_and_train_sync.py",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"ROADMAP.md missing Trains 60-61 entries or auditor names: {missing}"
    return True, "ROADMAP.md records Trains 60-61 with exact auditor names"


def _check_roadmap_licence_table(root: Path) -> tuple[bool, str]:
    text = _read(root, "ROADMAP.md")
    marker = "## Open-source pieces and where they fit"
    if marker not in text:
        return False, "ROADMAP.md missing licence table section"
    start = text.index(marker)
    end = text.index("\n## ", start + 1)
    size = len(text[start:end].encode("utf-8"))
    if size != EXPECTED_LICENCE_BYTES:
        return False, f"ROADMAP.md licence table size {size} != {EXPECTED_LICENCE_BYTES}"
    return True, f"ROADMAP.md licence table intact ({size} bytes)"


def _check_pipeline_sync(root: Path) -> tuple[bool, str]:
    text = _read(root, "PIPELINE.md")
    needed = (
        "eb28ed5ab32c",
        "#1214",
        "#1215",
        "Train 60",
        "train/wave122-126-imported-code",
        "Train 61",
        "train/wave127-131-native-codemap",
        "setup::read_patch_selection",
        "launch::resolve_runtime_program",
        "saves::resolve_user_dir_with_override",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"PIPELINE.md missing Trains 60-61 sync markers: {missing}"
    return True, "PIPELINE.md records #1214-#1215 and Trains 60-61 sync"


def _check_wave_trains_status(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/wave-trains-status.md")
    needed = (
        "### Trains 60–61",
        "train/wave122-126-imported-code",
        "train/wave127-131-native-codemap",
        "check_wave122_123_imported_rc_sem_and_ehframe.py",
        "check_wave124_126_shadps4_sidewindow_and_movie_parse.py",
        "check_wave127_129_native_patches_runtime_and_userdir_dedup.py",
        "check_wave130_131_codemap_roadmap_and_train_sync.py",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"docs/wave-trains-status.md missing Trains 60-61 details: {missing}"
    return True, "docs/wave-trains-status.md records Trains 60-61 with exact auditor names"


def _check_blueprint_hygiene(root: Path) -> tuple[bool, str]:
    path = root / BLUEPRINT_REL
    if not path.is_file():
        return False, f"Missing blueprint file: {BLUEPRINT_REL}"
    raw = path.read_bytes()
    if len(raw) > MAX_BLUEPRINT_BYTES:
        return False, f"{BLUEPRINT_REL} exceeds {MAX_BLUEPRINT_BYTES} bytes ({len(raw)})"
    text = raw.decode("utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "---":
            return False, f"{BLUEPRINT_REL} contains forbidden horizontal rule '---'"
        if stripped.startswith("|") and stripped.endswith("|"):
            cols = [c for c in stripped.split("|")[1:-1]]
            if len(cols) > 5:
                return False, f"{BLUEPRINT_REL} has Markdown table with {len(cols)} > 5 columns"
    if "<br>" in text.lower() or "<br/>" in text.lower():
        return False, f"{BLUEPRINT_REL} contains forbidden <br> tag"
    if "/working_dir/" in text or "/tmp/" in text:
        return False, f"{BLUEPRINT_REL} contains forbidden sandbox path"
    return True, f"{BLUEPRINT_REL} passes size ({len(raw)} B) and Markdown hygiene checks"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("codemap_banner", _check_codemap_banner),
    ("codemap_body_helpers", _check_codemap_body_helpers),
    ("roadmap_trains_60_61", _check_roadmap_trains_60_61),
    ("roadmap_licence_table", _check_roadmap_licence_table),
    ("pipeline_sync", _check_pipeline_sync),
    ("wave_trains_status", _check_wave_trains_status),
    ("blueprint_hygiene", _check_blueprint_hygiene),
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
        description="Audit Waves 130-131 codemap, roadmap, pipeline, and blueprint sync."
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
