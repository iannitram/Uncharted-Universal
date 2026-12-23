# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 78 Wave 3 invariants for Rules #23 hygiene, runtime benchmark hooks, autotune profiles, structured logs, save slots, safe-area aspect, and GPU resize header.
# How it fits: Complements the Wave 2 auditor using the identical pure-stdlib report and CLI contract so Wave Train 48 CI can gate all 14 issues uniformly.
# What to read next: tests/test_wave78_rules23_at3_benchmark_autotune_saves_and_m21.py and docs/wave78-apple-ci-android-709-rules23-at3-and-m21-plan.md.
"""Wave 78 (Wave 3) auditor for Rules #23, AT3, benchmark, autotune, saves, and M21."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 78
ISSUES: tuple[int, ...] = (23, 173, 166, 165, 1022, 433, 436)

_BAD_SPDX_RE = re.compile(r"SPDX-License-Identifier:\s*(?:MIT|Apache|AGPL|" + "GPL" + r"-3)")
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_SUBPROC_TOKEN = "sub" + "process"

_EXPECTED_HEADERS: tuple[tuple[int, str], ...] = (
    (0, "# SPDX-License-Identifier: GPL-2.0-only"),
    (1, "# Teaching guide — What it does:"),
    (2, "# How it fits:"),
    (3, "# What to read next:"),
)


def _add_finding(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    rel_path: str,
    message: str,
) -> None:
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": rel_path,
            "message": message,
        }
    )


def _read_non_empty(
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
        text = target.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError) as exc:
        _add_finding(findings, issue, "error", rel_path, f"Unable to read {rel_path}: {exc}")
        return None
    if not text.strip():
        _add_finding(findings, issue, "error", rel_path, f"Required file is empty: {rel_path}")
        return None
    return text


def _require_tokens(
    text: str,
    tokens: tuple[str, ...],
    rel_path: str,
    issue: int,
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


def _iter_wave78_python_files(root: Path) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    scan_specs = (
        ("tools", "check_wave78_"),
        ("tests", "test_wave78_"),
    )
    for subdir, prefix in scan_specs:
        base = root / subdir
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir(), key=lambda p: p.name):
            if entry.is_file() and entry.name.startswith(prefix) and entry.name.endswith(".py"):
                found.append((f"{subdir}/{entry.name}", entry))
    return found


def _check_23(root: Path, findings: list[dict[str, Any]]) -> None:
    roadmap_path = "ROADMAP.md"
    roadmap_text = _read_non_empty(root, roadmap_path, 23, findings)
    if roadmap_text is not None:
        _require_tokens(roadmap_text, ("GPL-2.0", "20 W"), roadmap_path, 23, findings)

    _read_non_empty(root, "LICENSE", 23, findings)

    for rel_path, py_file in _iter_wave78_python_files(root):
        try:
            text = py_file.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeDecodeError) as exc:
            _add_finding(findings, 23, "error", rel_path, f"Unable to read {rel_path}: {exc}")
            continue
        lines = text.splitlines()
        for idx, prefix in _EXPECTED_HEADERS:
            if len(lines) <= idx:
                _add_finding(
                    findings,
                    23,
                    "error",
                    rel_path,
                    f"Missing required header line {idx + 1} in {rel_path}",
                )
            elif idx == 0 and lines[0] != prefix:
                _add_finding(
                    findings,
                    23,
                    "error",
                    rel_path,
                    f"Line 1 must equal '{prefix}' in {rel_path}",
                )
            elif idx > 0 and not lines[idx].startswith(prefix):
                _add_finding(
                    findings,
                    23,
                    "error",
                    rel_path,
                    f"Line {idx + 1} must start with '{prefix}' in {rel_path}",
                )
        if _BAD_SPDX_RE.search(text):
            _add_finding(
                findings,
                23,
                "error",
                rel_path,
                f"Disallowed SPDX license identifier found in {rel_path}",
            )
        if _TITLE_ID_RE.search(text):
            _add_finding(
                findings,
                23,
                "error",
                rel_path,
                f"Disallowed raw title ID found in {rel_path}",
            )
        if _SUBPROC_TOKEN in text:
            _add_finding(
                findings,
                23,
                "error",
                rel_path,
                f"Disallowed '{_SUBPROC_TOKEN}' reference found in {rel_path}",
            )


def _check_173(root: Path, findings: list[dict[str, Any]]) -> None:
    pad_path = "crates/runtime/src/pad.rs"
    pad_text = _read_non_empty(root, pad_path, 173, findings)
    if pad_text is not None:
        _require_tokens(pad_text, ("BB_BENCHMARK",), pad_path, 173, findings)

    bench_path = "crates/runtime/src/benchmark.rs"
    bench_text = _read_non_empty(root, bench_path, 173, findings)
    if bench_text is not None:
        _require_tokens(bench_text, ("benchmark.json", "avg_fps"), bench_path, 173, findings)

    _read_non_empty(root, "crates/runtime/src/benchmark_run.rs", 173, findings)


def _check_166(root: Path, findings: list[dict[str, Any]]) -> None:
    tune_path = "crates/core/src/tune.rs"
    tune_text = _read_non_empty(root, tune_path, 166, findings)
    if tune_text is None:
        return
    _require_tokens(
        tune_text,
        ("Handheld 30", "Balanced 60", "Max quality"),
        tune_path,
        166,
        findings,
    )
    if "6144" not in tune_text and "6_144" not in tune_text:
        _add_finding(
            findings,
            166,
            "error",
            tune_path,
            f"Missing required token '6144' or '6_144' in {tune_path}",
        )


def _check_165(root: Path, findings: list[dict[str, Any]]) -> None:
    logs_path = "crates/core/src/logs.rs"
    logs_text = _read_non_empty(root, logs_path, 165, findings)
    if logs_text is not None:
        _require_tokens(
            logs_text,
            ("where.json", "Crash:", "KnownIssue", "playthrough.jsonl"),
            logs_path,
            165,
            findings,
        )


def _check_1022(root: Path, findings: list[dict[str, Any]]) -> None:
    saves_path = "crates/core/src/saves.rs"
    saves_text = _read_non_empty(root, saves_path, 1022, findings)
    if saves_text is not None:
        _require_tokens(saves_text, ("SAVEDATA0", "slot"), saves_path, 1022, findings)


def _check_433(root: Path, findings: list[dict[str, Any]]) -> None:
    aspect_path = "crates/core/src/aspect.rs"
    aspect_text = _read_non_empty(root, aspect_path, 433, findings)
    if aspect_text is not None:
        _require_tokens(aspect_text, ("safe_area", "16:9"), aspect_path, 433, findings)


def _check_436(root: Path, findings: list[dict[str, Any]]) -> None:
    resize_path = "gpu/shim/bbport_resize.h"
    resize_text = _read_non_empty(root, resize_path, 436, findings)
    if resize_text is not None and "resize" not in resize_text.lower():
        _add_finding(
            findings,
            436,
            "error",
            resize_path,
            f"Missing required token 'resize' (case-insensitive) in {resize_path}",
        )


def audit_repo(root: Path) -> dict[str, Any]:
    """Audit Wave 78 Wave 3 invariants under ``root`` and return a structured report."""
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
    by_issue = {str(issue): sum(1 for item in findings if item["issue"] == issue) for issue in ISSUES}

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


run_audit = audit_repo


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Wave 78 Wave 3 invariants (Rules #23, AT3, benchmark, autotune, saves, M21).",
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
        help="Emit the audit report as formatted JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any finding (error or warning) is present.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for Wave 78 Wave 3 auditor."""
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "CLEAN" if report["clean"] else "FAIL"
        print(
            f"Wave {report['wave']} audit [{status}]: "
            f"{report['error_count']} error(s), {report['warning_count']} warning(s)"
        )
        for item in report["findings"]:
            print(f"  [#{item['issue']}] {item['severity']}: {item['path']} — {item['message']}")

    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
