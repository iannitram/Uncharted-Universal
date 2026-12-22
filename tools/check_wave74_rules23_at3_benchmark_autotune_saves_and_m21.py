# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 74 Wave 3 invariants across rules #23, AT3 benchmark, Auto-Tune presets, crash logs, save slots, and M21 aspect/resize headers.
# How it fits: Pairs with the Wave 2 Apple/Android auditor as a read-only stdlib checker invoked by CI or developers with --root, --json, and --strict.
# What to read next: tools/check_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py and tests/test_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 74
ISSUES = (23, 173, 166, 165, 1022, 433, 436)

_REQUIRED_SPDX = "# SPDX-License-Identifier: GPL-2.0-only"
_FORBIDDEN_SPDX_RE = re.compile(r"SPDX-License-Identifier:\s*(?:MIT|Apache|AGPL|" + "GPL" + r"-3)")
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")


def _add_finding(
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


def _read_text(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        _add_finding(findings, issue, "error", rel_path, f"Missing required file: {rel_path}")
        return None
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        _add_finding(findings, issue, "error", rel_path, f"Unreadable file {rel_path}: {exc}")
        return None


def _require_tokens(
    text: str,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    for token in tokens:
        if token not in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"Missing required token '{token}' in {rel_path}",
            )


def _check_23(root: Path, findings: list[dict[str, Any]]) -> None:
    roadmap_path = "ROADMAP.md"
    roadmap_text = _read_text(root, roadmap_path, 23, findings)
    if roadmap_text is not None:
        _require_tokens(roadmap_text, roadmap_path, 23, ("GPL-2.0", "20 W"), findings)

    license_path = "LICENSE"
    license_text = _read_text(root, license_path, 23, findings)
    if license_text is not None and not license_text.strip():
        _add_finding(findings, 23, "error", license_path, f"File must be non-empty: {license_path}")

    tools_dir = root / "tools"
    if tools_dir.is_dir():
        for py_file in sorted(tools_dir.glob("check_wave74_*.py")):
            if not py_file.is_file():
                continue
            rel_path = f"tools/{py_file.name}"
            try:
                content = py_file.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                _add_finding(findings, 23, "error", rel_path, f"Unreadable file {rel_path}: {exc}")
                continue
            first_line = content.splitlines()[0] if content else ""
            if first_line != _REQUIRED_SPDX:
                _add_finding(
                    findings,
                    23,
                    "error",
                    rel_path,
                    f"First line must be '{_REQUIRED_SPDX}' in {rel_path}",
                )
            if _FORBIDDEN_SPDX_RE.search(content):
                _add_finding(
                    findings,
                    23,
                    "error",
                    rel_path,
                    f"Forbidden SPDX license identifier found in {rel_path}",
                )
            if _TITLE_ID_RE.search(content):
                _add_finding(
                    findings,
                    23,
                    "error",
                    rel_path,
                    f"Raw 5-digit title ID found in {rel_path}",
                )


def _check_173(root: Path, findings: list[dict[str, Any]]) -> None:
    pad_path = "crates/runtime/src/pad.rs"
    pad_text = _read_text(root, pad_path, 173, findings)
    if pad_text is not None:
        _require_tokens(pad_text, pad_path, 173, ("BB_BENCHMARK",), findings)

    bench_path = "crates/runtime/src/benchmark.rs"
    bench_text = _read_text(root, bench_path, 173, findings)
    if bench_text is not None:
        _require_tokens(bench_text, bench_path, 173, ("benchmark.json", "avg_fps"), findings)

    run_path = "crates/runtime/src/benchmark_run.rs"
    run_text = _read_text(root, run_path, 173, findings)
    if run_text is not None and not run_text.strip():
        _add_finding(findings, 173, "error", run_path, f"File must be non-empty: {run_path}")


def _check_166(root: Path, findings: list[dict[str, Any]]) -> None:
    tune_path = "crates/core/src/tune.rs"
    tune_text = _read_text(root, tune_path, 166, findings)
    if tune_text is None:
        return
    _require_tokens(
        tune_text,
        tune_path,
        166,
        ("Handheld 30", "Balanced 60", "Max quality"),
        findings,
    )
    if "6144" not in tune_text and "6_144" not in tune_text:
        _add_finding(
            findings,
            166,
            "error",
            tune_path,
            f"Missing VRAM gate token ('6144' or '6_144') in {tune_path}",
        )


def _check_165(root: Path, findings: list[dict[str, Any]]) -> None:
    logs_path = "crates/core/src/logs.rs"
    logs_text = _read_text(root, logs_path, 165, findings)
    if logs_text is not None:
        _require_tokens(
            logs_text,
            logs_path,
            165,
            ("where.json", "Crash:", "KnownIssue", "playthrough.jsonl"),
            findings,
        )


def _check_1022(root: Path, findings: list[dict[str, Any]]) -> None:
    saves_path = "crates/core/src/saves.rs"
    saves_text = _read_text(root, saves_path, 1022, findings)
    if saves_text is not None:
        _require_tokens(saves_text, saves_path, 1022, ("SAVEDATA0", "slot"), findings)


def _check_433(root: Path, findings: list[dict[str, Any]]) -> None:
    aspect_path = "crates/core/src/aspect.rs"
    aspect_text = _read_text(root, aspect_path, 433, findings)
    if aspect_text is not None:
        _require_tokens(aspect_text, aspect_path, 433, ("safe_area", "16:9"), findings)


def _check_436(root: Path, findings: list[dict[str, Any]]) -> None:
    resize_path = "gpu/shim/bbport_resize.h"
    resize_text = _read_text(root, resize_path, 436, findings)
    if resize_text is not None and "resize" not in resize_text.lower():
        _add_finding(
            findings,
            436,
            "error",
            resize_path,
            f"Missing required token 'resize' (case-insensitive) in {resize_path}",
        )


def audit_repo(root: Path) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []

    _check_23(repo_root, findings)
    _check_173(repo_root, findings)
    _check_166(repo_root, findings)
    _check_165(repo_root, findings)
    _check_1022(repo_root, findings)
    _check_433(repo_root, findings)
    _check_436(repo_root, findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    by_issue = {str(issue): 0 for issue in ISSUES}
    for item in findings:
        key = str(item["issue"])
        by_issue[key] = by_issue.get(key, 0) + 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "ok": error_count == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Wave 74 Wave 3 invariants (rules #23, AT3, auto-tune, logs, saves, M21)."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path("."),
        help="Path to the repository root to audit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero if any finding (including warnings) is present.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "CLEAN" if report["clean"] else "FINDINGS"
        print(
            f"Wave {report['wave']} audit ({status}): "
            f"{report['error_count']} errors, {report['warning_count']} warnings"
        )
        for item in report["findings"]:
            print(f"  [#{item['issue']}][{item['severity']}] {item['path']}: {item['message']}")
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
