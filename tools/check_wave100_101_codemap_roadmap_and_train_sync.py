# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 100-101 synchronization across docs/code-map.md, ROADMAP.md, PIPELINE.md, and docs/wave-trains-status.md (#823, #824, #830).
# How it fits: Pure Python 3 stdlib auditor invoked by CI and tests/test_wave100_101_codemap_roadmap_and_train_sync.py with --root/--strict/--json.
# What to read next: docs/wave97-101-native-runtime-core-dedup-and-codemap-sync.md and docs/code-map.md.
"""Waves 100-101 strict auditor for codemap, roadmap, pipeline, and wave-train ledger synchronization."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

CODEMAP_REL = "docs/code-map.md"
ROADMAP_REL = "ROADMAP.md"
PIPELINE_REL = "PIPELINE.md"
STATUS_REL = "docs/wave-trains-status.md"
DOC_REL = "docs/wave97-101-native-runtime-core-dedup-and-codemap-sync.md"

CODEMAP_REQUIRED = (
    "Waves 71–101",
    "current_pad()",
    "AppendCoalescedSideCopy",
    "free_scan_data",
    "Wave 71–91 verification suites",
    "test_wave100_101_",
)

ROADMAP_LICENCE_REQUIRED = (
    "## Open-source pieces and where they fit",
    "| shadPS4 |",
    "| Wozzardman/shadp2p |",
    "| iannitram/totk-native |",
    "| iannitram/save-relay |",
    "| slint-ui/slint |",
    "| cbindgen |",
)

ROADMAP_STATUS_REQUIRED = (
    "2026-12-16",
    "#1208",
    "#1209",
    "Waves 92–101",
    "synced_files_matching",
)

PIPELINE_REQUIRED = (
    "2026-12-16",
    "2026-12-22",
    "2026-12-23",
    "91",
    "Waves 92–101",
)

STATUS_REQUIRED = (
    "#1207",
    "54936347f26e",
    "#1208",
    "#1209",
    "train/wave92-96-imported-code",
    "train/wave97-101-native-codemap",
)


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

    cm = _read_utf8(root, CODEMAP_REL, failures)
    rm = _read_utf8(root, ROADMAP_REL, failures)
    pipe = _read_utf8(root, PIPELINE_REL, failures)
    st = _read_utf8(root, STATUS_REL, failures)
    doc = _read_utf8(root, DOC_REL, failures)

    if cm is not None:
        missing = [t for t in CODEMAP_REQUIRED if t not in cm]
        record("codemap_waves_92_101_synced", len(missing) == 0, CODEMAP_REL, f"Missing codemap tokens: {missing}")

    if rm is not None:
        miss_lic = [t for t in ROADMAP_LICENCE_REQUIRED if t not in rm]
        record("roadmap_licence_table_preserved", len(miss_lic) == 0, ROADMAP_REL, f"Missing licence rows: {miss_lic}")
        miss_st = [t for t in ROADMAP_STATUS_REQUIRED if t not in rm]
        record("roadmap_waves_92_101_synced", len(miss_st) == 0, ROADMAP_REL, f"Missing roadmap tokens: {miss_st}")

    if pipe is not None:
        miss_pipe = [t for t in PIPELINE_REQUIRED if t not in pipe]
        record("pipeline_waves_92_101_synced", len(miss_pipe) == 0, PIPELINE_REL, f"Missing pipeline tokens: {miss_pipe}")

    if st is not None:
        miss_led = [t for t in STATUS_REQUIRED if t not in st]
        record("wave_trains_status_synced", len(miss_led) == 0, STATUS_REL, f"Missing ledger tokens: {miss_led}")

    if doc is not None:
        record(
            "wave97_101_blueprint_complete",
            len(doc.encode("utf-8")) <= 4500
            and all(tok in doc for tok in ("97", "98", "99", "100", "101", "#959", "#942", "#941")),
            DOC_REL,
            "Wave 97-101 blueprint must stay <= 4500 bytes and cover Waves 97-101",
        )

    return {
        "ok": len(failures) == 0,
        "waves": [100, 101],
        "issues": [823, 824, 830],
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
        print(f"[wave100-101] {status} ({len(report['checks']) - report['failure_count']}/{len(report['checks'])} checks)")
        for item in report["failures"]:
            print(f"  - {item['check']} ({item['path']}): {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
