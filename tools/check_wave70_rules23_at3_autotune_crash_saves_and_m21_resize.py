# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 70 Wave 3 invariants for rules #23, AT3 benchmarks, Auto-Tune, crash help, saves, and M21 resize.
# How it fits: Complements Wave 70 Wave 2 checks under the repo #23 JSON auditor contract without external dependencies.
# What to read next: tests/test_wave70_rules23_at3_autotune_crash_saves_and_m21_resize.py and docs/wave70-apple-ci-android-apk-rules23-at3-and-m21-plan.md.
"""Static auditor for Wave 70 Wave 3 (#23, #173, #166, #165, #1022, #433, #436)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 70
ISSUES = (23, 173, 166, 165, 1022, 433, 436)

_FORBIDDEN_SPDX = re.compile(r"SPDX-License-Identifier:\s*(?:MIT|Apache|AGPL|" + "GPL" + r"-3)")
_FORBIDDEN_TITLE_ID = re.compile("CUSA" + r"\d{5}")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _first_existing(root: Path, rel_candidates: tuple[str, ...]) -> Path | None:
    for rel in rel_candidates:
        candidate = root / rel
        if candidate.is_file():
            return candidate
    return None


def _rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _add(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    path: str,
    message: str,
) -> None:
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": path,
            "message": message,
        }
    )


def check_23_rules_and_hygiene(root: Path, findings: list[dict[str, Any]]) -> None:
    roadmap_path = root / "ROADMAP.md"
    if not roadmap_path.is_file():
        _add(findings, 23, "error", "ROADMAP.md", "Missing ROADMAP.md.")
    else:
        roadmap_text = _read_text(roadmap_path)
        for token in ("GPL-2.0", "20 W"):
            if token not in roadmap_text:
                _add(
                    findings,
                    23,
                    "error",
                    "ROADMAP.md",
                    f"ROADMAP.md missing required #23 token: {token}.",
                )

    if not (root / "LICENSE").is_file():
        _add(findings, 23, "warning", "LICENSE", "Top-level LICENSE file is missing.")

    tools_dir = root / "tools"
    if tools_dir.is_dir():
        for script in sorted(tools_dir.glob("check_wave70_*.py")):
            text = _read_text(script)
            rel = _rel(root, script)
            if _FORBIDDEN_SPDX.search(text):
                _add(
                    findings,
                    23,
                    "error",
                    rel,
                    "Wave 70 tool script contains forbidden SPDX license identifier.",
                )
            if _FORBIDDEN_TITLE_ID.search(text):
                _add(
                    findings,
                    23,
                    "error",
                    rel,
                    "Wave 70 tool script contains forbidden raw 5-digit title identifier.",
                )


def check_173_at3_benchmark(root: Path, findings: list[dict[str, Any]]) -> None:
    pad_path = root / "crates/runtime/src/pad.rs"
    bench_path = root / "crates/runtime/src/benchmark.rs"
    bench_run_path = root / "crates/runtime/src/benchmark_run.rs"

    if not pad_path.is_file():
        _add(findings, 173, "error", "crates/runtime/src/pad.rs", "Missing pad.rs.")
    elif "BB_BENCHMARK" not in _read_text(pad_path):
        _add(
            findings,
            173,
            "error",
            "crates/runtime/src/pad.rs",
            "pad.rs missing BB_BENCHMARK harness integration.",
        )

    if not bench_path.is_file():
        _add(findings, 173, "error", "crates/runtime/src/benchmark.rs", "Missing benchmark.rs.")
    else:
        bench_text = _read_text(bench_path)
        for token in ("benchmark.json", "avg_fps"):
            if token not in bench_text:
                _add(
                    findings,
                    173,
                    "error",
                    "crates/runtime/src/benchmark.rs",
                    f"benchmark.rs missing required metric/output token: {token}.",
                )

    if not bench_run_path.is_file():
        _add(
            findings,
            173,
            "warning",
            "crates/runtime/src/benchmark_run.rs",
            "Optional benchmark_run.rs harness runner is not yet present.",
        )


def check_166_autotune_profiles(root: Path, findings: list[dict[str, Any]]) -> None:
    tune_path = root / "crates/core/src/tune.rs"
    if not tune_path.is_file():
        _add(findings, 166, "error", "crates/core/src/tune.rs", "Missing tune.rs.")
        return

    text = _read_text(tune_path)
    for card in ("Handheld 30", "Balanced 60", "Max quality"):
        if card not in text:
            _add(
                findings,
                166,
                "error",
                "crates/core/src/tune.rs",
                f"tune.rs missing required Auto-Tune profile card: {card}.",
            )
    if "6144" not in text and "6_144" not in text:
        _add(
            findings,
            166,
            "warning",
            "crates/core/src/tune.rs",
            "tune.rs does not specify the 6144 MB (< 6 GB) VRAM gate.",
        )


def check_165_crash_help(root: Path, findings: list[dict[str, Any]]) -> None:
    logs_path = root / "crates/core/src/logs.rs"
    if not logs_path.is_file():
        _add(findings, 165, "error", "crates/core/src/logs.rs", "Missing logs.rs.")
        return

    text = _read_text(logs_path)
    for token in ("where.json", "Crash:"):
        if token not in text:
            _add(
                findings,
                165,
                "error",
                "crates/core/src/logs.rs",
                f"logs.rs missing required crash diagnostic token: {token}.",
            )
    for token in ("KnownIssue", "playthrough.jsonl"):
        if token not in text:
            _add(
                findings,
                165,
                "warning",
                "crates/core/src/logs.rs",
                f"logs.rs missing recommended crash-help hook: {token}.",
            )


def check_1022_save_folders(root: Path, findings: list[dict[str, Any]]) -> None:
    saves_path = root / "crates/core/src/saves.rs"
    if not saves_path.is_file():
        _add(findings, 1022, "error", "crates/core/src/saves.rs", "Missing saves.rs.")
        return

    text = _read_text(saves_path)
    for token in ("SAVEDATA0", "slot"):
        if token not in text:
            _add(
                findings,
                1022,
                "error",
                "crates/core/src/saves.rs",
                f"saves.rs missing required save-folder token: {token}.",
            )
    if "590d9cdd" not in text and "3e8d574b" not in text:
        _add(
            findings,
            1022,
            "warning",
            "crates/core/src/saves.rs",
            "saves.rs does not yet document save-folder parity hashes (590d9cdd / 3e8d574b).",
        )


def check_433_m21b_safe_area(root: Path, findings: list[dict[str, Any]]) -> None:
    aspect_path = root / "crates/core/src/aspect.rs"
    if not aspect_path.is_file():
        _add(findings, 433, "error", "crates/core/src/aspect.rs", "Missing aspect.rs.")
        return

    text = _read_text(aspect_path)
    if "safe_area" not in text:
        _add(
            findings,
            433,
            "error",
            "crates/core/src/aspect.rs",
            "aspect.rs missing safe_area HUD anchoring support.",
        )
    for ratio in ("6:5", "3:2", "16:9", "16:10"):
        if ratio not in text:
            _add(
                findings,
                433,
                "warning",
                "crates/core/src/aspect.rs",
                f"aspect.rs missing recommended aspect preset: {ratio}.",
            )


def check_436_m21e_resize(root: Path, findings: list[dict[str, Any]]) -> None:
    resize_path = _first_existing(
        root,
        (
            "gpu/shim/bbport_resize.h",
            "gpu/shim/bbport_presenter.cpp",
        ),
    )
    if resize_path is None:
        _add(
            findings,
            436,
            "error",
            "gpu/shim/bbport_resize.h",
            "Missing runtime resize header.",
        )
        return

    text = _read_text(resize_path)
    rel = _rel(root, resize_path)
    if "resize" not in text.lower():
        _add(
            findings,
            436,
            "error",
            rel,
            "Runtime resize header does not declare resize handling.",
        )
    for dims in ("2092x1080", "2208x1840"):
        if dims not in text:
            _add(
                findings,
                436,
                "warning",
                rel,
                f"Runtime resize header does not document Pixel Fold transition {dims}.",
            )


def audit_repo(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    check_23_rules_and_hygiene(root, findings)
    check_173_at3_benchmark(root, findings)
    check_166_autotune_profiles(root, findings)
    check_165_crash_help(root, findings)
    check_1022_save_folders(root, findings)
    check_433_m21b_safe_area(root, findings)
    check_436_m21e_resize(root, findings)

    by_issue = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
        if item["severity"] == "error":
            error_count += 1
        else:
            warning_count += 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 70 Wave 3 static repository auditor.")
    parser.add_argument("--root", default=".", help="Repository root path to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit audit report as JSON.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is reported.")
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit: "
            f"{report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}")

    if args.strict and not report["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
