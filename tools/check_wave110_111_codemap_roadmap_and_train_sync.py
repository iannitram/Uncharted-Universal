# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 110-111 code-map, roadmap, pipeline, and train status synchronization.
# How it fits: Verifies docs and licences stay aligned across Trains 56-57 without external commands or repo mutation.
# What to read next: tests/test_wave110_111_codemap_roadmap_and_train_sync.py and docs/wave107-111-native-display-core-dedup-and-codemap-sync.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_codemap_banner(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/code-map.md")
    banner = text.splitlines()[2] if len(text.splitlines()) >= 3 else ""
    needed = (
        "#1209",
        "e889b8b9c7f4",
        "#1210",
        "36d66cabd176",
        "#1211",
        "64e79dc6c440",
        "Waves 102–111",
        "train/wave102-106-imported-code",
        "train/wave107-111-native-codemap",
    )
    missing = [s for s in needed if s not in banner]
    if missing:
        return False, f"docs/code-map.md banner missing: {missing}"
    return True, "docs/code-map.md banner records #1209-#1211 and Trains 56-57"


def _check_codemap_body_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/code-map.md")
    body = "\n".join(text.splitlines()[5:])
    needed = (
        "bb_x86_f2i32",
        "bb_x86_fcompare",
        "bb_x86_carry_flags",
        "BBCPU_HOOKED_MAX",
        "BB_ENABLE_RECOMP_ANNOTATIONS",
        "option(BB_ONLINE ... OFF)",
        "bbnet_configure",
        "ResizeMonitor::observe_extent",
        "env_dump_folder",
        "ChildRunner::build_command",
        "sha256_bytes_hex",
        "encode_bbpatch2",
    )
    missing = [s for s in needed if s not in body]
    if missing:
        return False, f"docs/code-map.md body missing helper entries: {missing}"
    return True, "docs/code-map.md body documents all Wave 102-109 helpers"


def _check_roadmap_trains_and_prs(root: Path) -> tuple[bool, str]:
    text = _read(root, "ROADMAP.md")
    needed = (
        "#1209",
        "e889b8b9c7f4",
        "#1210",
        "36d66cabd176",
        "#1211",
        "64e79dc6c440",
        "Waves 102–111",
        "train/wave102-106-imported-code",
        "train/wave107-111-native-codemap",
        "sha256_bytes_hex",
        "encode_bbpatch2",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"ROADMAP.md missing train/PR markers: {missing}"
    return True, "ROADMAP.md records #1209-#1211 and Waves 102-111"


def _check_roadmap_licence_table(root: Path) -> tuple[bool, str]:
    text = _read(root, "ROADMAP.md")
    marker = "## Open-source pieces and where they fit"
    if marker not in text:
        return False, "ROADMAP.md missing '## Open-source pieces and where they fit' section"
    after = text.split(marker, 1)[1].split("\n## ", 1)[0]
    table_rows = [ln for ln in after.splitlines() if ln.strip().startswith("|") and "---" not in ln]
    if len(table_rows) < 5:
        return False, f"ROADMAP.md licence table too small ({len(table_rows)} rows)"
    return True, f"ROADMAP.md licence table intact ({len(table_rows)} rows)"


def _check_pipeline_sync(root: Path) -> tuple[bool, str]:
    text = _read(root, "PIPELINE.md")
    needed = (
        "Waves 102–111",
        "#1209",
        "#1210",
        "#1211",
        "train/wave102-106-imported-code",
        "train/wave107-111-native-codemap",
        "prepare::env_dump_folder",
        "patches::encode_bbpatch2",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"PIPELINE.md missing sync markers: {missing}"
    return True, "PIPELINE.md records #1209-#1211 and Trains 56-57"


def _check_wave_trains_status(root: Path) -> tuple[bool, str]:
    text = _read(root, "docs/wave-trains-status.md")
    needed = (
        "### Trains 56–57",
        "#1209",
        "#1210",
        "#1211",
        "train/wave102-106-imported-code",
        "train/wave107-111-native-codemap",
        "check_wave107_109_*",
        "check_wave110_111_*",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"docs/wave-trains-status.md missing: {missing}"
    return True, "docs/wave-trains-status.md records Trains 56-57"


def _check_wave107_111_blueprint(root: Path) -> tuple[bool, str]:
    rel = "docs/wave107-111-native-display-core-dedup-and-codemap-sync.md"
    path = root / rel
    if not path.is_file():
        return False, f"missing {rel}"
    raw = path.read_bytes()
    if len(raw) > 4500:
        return False, f"{rel} exceeds 4500 bytes ({len(raw)})"
    text = raw.decode("utf-8")
    if "<br>" in text or "\n---\n" in text:
        return False, f"{rel} contains forbidden <br> tag or horizontal rule"
    for line in text.splitlines():
        if line.strip().startswith("|") and line.count("|") - 1 > 5:
            return False, f"{rel} contains a table row with >5 columns"
    if "Catch 1" not in text:
        return False, f"{rel} does not document Carbon Wave 111 catches"
    return True, f"{rel} valid ({len(raw)} bytes)"


CHECKS: list[tuple[str, Callable[[Path], tuple[bool, str]]]] = [
    ("codemap_banner_sync", _check_codemap_banner),
    ("codemap_body_helpers_sync", _check_codemap_body_helpers),
    ("roadmap_trains_and_prs", _check_roadmap_trains_and_prs),
    ("roadmap_licence_table_intact", _check_roadmap_licence_table),
    ("pipeline_sync", _check_pipeline_sync),
    ("wave_trains_status_sync", _check_wave_trains_status),
    ("wave107_111_blueprint_valid", _check_wave107_111_blueprint),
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
        "suite": "wave110-111",
        "passed": passed,
        "total": len(CHECKS),
        "clean": passed == len(CHECKS),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 110-111 codemap, roadmap, and train status sync.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["clean"] else "FAIL"
        print(f"[wave110-111] {status} ({report['passed']}/{report['total']} checks)")
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  - FAIL {item['name']}: {item['detail']}")

    if args.strict and not report["clean"]:
        return 1
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
