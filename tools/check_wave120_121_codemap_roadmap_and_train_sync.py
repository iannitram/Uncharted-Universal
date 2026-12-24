# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 120-121 code-map, roadmap, pipeline, train-status, and blueprint synchronization.
# How it fits: Verifies docs and licence table integrity across Trains 58-59 without spawning external tools.
# What to read next: tests/test_wave120_121_codemap_roadmap_and_train_sync.py and docs/wave117-121-native-json-pad-backup-dedup-and-codemap-sync.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

BLUEPRINT_REL = "docs/wave117-121-native-json-pad-backup-dedup-and-codemap-sync.md"
MAX_BLUEPRINT_BYTES = 4400
EXPECTED_LICENCE_BYTES = 6006


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_codemap_banner(root: Path) -> tuple[bool, str]:
    lines = _read(root, "docs/code-map.md").splitlines()
    banner = lines[2] if len(lines) >= 3 else ""
    needed = (
        "#1212",
        "#1213",
        "Waves 112–121",
        "train/wave112-116-imported-code",
        "train/wave117-121-native-codemap",
    )
    missing = [s for s in needed if s not in banner]
    if missing:
        return False, f"docs/code-map.md banner missing: {missing}"
    return True, "docs/code-map.md banner records #1212-#1213 and Trains 58-59"


def _check_codemap_body_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/code-map.md")
    needed = (
        "CheckVkDeviceLost",
        "WaitFenceOrDeviceLost",
        "MacroblockAlignedExtent",
        "ActiveUvSpan",
        "vk_temporal_upscaler.h",
        "read_existing_json_object",
        "write_json_object",
        "PAD_BUTTON_TOKENS",
        "parse_pad_axis_token",
        "parse_pad_mouse_token",
        "game_backups_dir",
        "unique_stamp",
        "unique_update_stamp",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"docs/code-map.md body missing Waves 112-119 helpers: {missing}"
    return True, "docs/code-map.md body indexes all Waves 112-119 helpers"


def _check_roadmap_trains_58_59(root: Path) -> tuple[bool, str]:
    text = _read(root, "ROADMAP.md")
    needed = (
        "Trains 58–59",
        "train/wave112-116-imported-code",
        "train/wave117-121-native-codemap",
        "check_wave112_113_*",
        "check_wave114_116_*",
        "check_wave117_119_*",
        "check_wave120_121_*",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"ROADMAP.md missing Trains 58-59 entries or exact auditor prefixes: {missing}"
    if "check_wave112_116_*" in text or "check_wave117_121_*" in text:
        return False, "ROADMAP.md still contains collapsed auditor wildcard prefix"
    return True, "ROADMAP.md records Trains 58-59 with exact auditor prefixes"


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
        "Waves 112–121",
        "train/wave112-116-imported-code",
        "train/wave117-121-native-codemap",
        "backup::game_backups_dir",
        "language::read_existing_json_object",
        "parse_pad_axis_token",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"PIPELINE.md missing Trains 58-59 sync markers: {missing}"
    return True, "PIPELINE.md records Trains 58-59 and native helper sync"


def _check_wave_trains_status(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/wave-trains-status.md")
    needed = (
        "### Trains 58–59",
        "train/wave112-116-imported-code",
        "train/wave117-121-native-codemap",
        "check_wave112_113_*",
        "check_wave114_116_*",
        "check_wave117_119_*",
        "check_wave120_121_*",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"docs/wave-trains-status.md missing Trains 58-59 details: {missing}"
    if "check_wave112_116_*" in text or "check_wave117_121_*" in text:
        return False, "docs/wave-trains-status.md still contains collapsed auditor wildcard prefix"
    return True, "docs/wave-trains-status.md records Trains 58-59 with exact auditor prefixes"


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
    return True, f"{BLUEPRINT_REL} passes size ({len(raw)} B) and Markdown hygiene checks"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("codemap_banner", _check_codemap_banner),
    ("codemap_body_helpers", _check_codemap_body_helpers),
    ("roadmap_trains_58_59", _check_roadmap_trains_58_59),
    ("roadmap_licence_table", _check_roadmap_licence_table),
    ("pipeline_sync", _check_pipeline_sync),
    ("wave_trains_status", _check_wave_trains_status),
    ("blueprint_hygiene", _check_blueprint_hygiene),
)


def audit(root: Path) -> dict[str, object]:
    results = []
    ok = True
    for name, fn in CHECKS:
        passed, message = fn(root)
        results.append({"name": name, "passed": passed, "message": message})
        if not passed:
            ok = False
    return {"ok": ok, "checks": results, "check_count": len(results)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 120-121 codemap, roadmap, pipeline, and blueprint sync.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        print(f"error: root directory not found: {args.root}", file=sys.stderr)
        return 2
    report = audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            tag = "PASS" if item["passed"] else "FAIL"
            print(f"[{tag}] {item['name']}: {item['message']}")
    return 0 if report["ok"] or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
