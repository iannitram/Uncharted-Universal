# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 90-91 synchronization across docs/code-map.md, ROADMAP.md, PIPELINE.md, and wave-trains-status.md (#823, #824, #830).
# How it fits: Verifies codemap entries, ROADMAP open-source licence table preservation, and Waves 82-91 blueprint integrity without mutating files.
# What to read next: tests/test_wave90_91_codemap_roadmap_and_pipeline_sync.py and docs/wave87-91-runtime-recomp-autotune-and-codemap-sync.md.
"""Waves 90-91 codemap, roadmap, and pipeline synchronization auditor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

WAVE = 91
ISSUES: tuple[int, ...] = (823, 824, 830, 928, 929, 967, 946)

CODEMAP_TOKENS: tuple[str, ...] = (
    "crates/recomp/src/api_version.rs",
    "crates/runtime/src/errno.rs",
    "x86_sem.h",
    "bbrecomp_elf64.h",
    "SideQueue::SubmitCopy",
    "hub_discover.rs",
    "parse_bench_summary",
    "Wave 71–91 verification suites",
)

ROADMAP_LICENCE_ROWS: tuple[str, ...] = (
    "## Open-source pieces and where they fit",
    "| shadPS4 |",
    "| Wozzardman/shadp2p |",
    "| iannitram/totk-native |",
    "| iannitram/save-relay |",
    "| slint-ui/slint |",
    "| cbindgen |",
    "| symphonia (",
)

ROADMAP_STATUS_TOKENS: tuple[str, ...] = (
    "2026-12-16",
    "#1207",
)

PIPELINE_TOKENS: tuple[str, ...] = (
    "2026-12-16",
    "2026-12-22",
    "91",
)

STATUS_LEDGER_TOKENS: tuple[str, ...] = (
    "#1207",
    "54936347f26e",
    "91",
)

BLUEPRINT_REL = "docs/wave87-91-runtime-recomp-autotune-and-codemap-sync.md"
BLUEPRINT_TOKENS: tuple[str, ...] = (
    "Wave 87",
    "Wave 88",
    "Wave 89",
    "Wave 90",
    "Wave 91",
)


def _add(
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
    code: str,
    message: str,
) -> None:
    findings.append(
        {
            "issue": issue,
            "severity": "error",
            "path": rel_path,
            "code": code,
            "message": message,
        }
    )


def _read_utf8(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        _add(findings, issue, rel_path, "missing_file", f"missing required file: {rel_path}")
        return None
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, rel_path, "unreadable_file", f"cannot read {rel_path}: {exc}")
        return None
    if not text.strip():
        _add(findings, issue, rel_path, "empty_file", f"file is empty: {rel_path}")
        return None
    return text.replace("\r\n", "\n")


def _check_tokens(
    root: Path,
    rel_path: str,
    issue: int,
    tokens: Sequence[str],
    code_prefix: str,
    findings: list[dict[str, Any]],
) -> None:
    text = _read_utf8(root, rel_path, issue, findings)
    if text is None:
        return
    for token in tokens:
        if token not in text:
            _add(
                findings,
                issue,
                rel_path,
                f"{code_prefix}_missing_token",
                f"{rel_path} missing required token: {token}",
            )


def _check_blueprint(root: Path, findings: list[dict[str, Any]]) -> None:
    target = root / BLUEPRINT_REL
    if not target.is_file():
        _add(findings, 830, BLUEPRINT_REL, "missing_file", f"missing {BLUEPRINT_REL}")
        return
    try:
        raw = target.read_bytes()
    except OSError as exc:
        _add(findings, 830, BLUEPRINT_REL, "unreadable_file", str(exc))
        return
    if len(raw) > 4500:
        _add(
            findings,
            830,
            BLUEPRINT_REL,
            "blueprint_too_large",
            f"{BLUEPRINT_REL} exceeds 4500 bytes ({len(raw)})",
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        _add(findings, 830, BLUEPRINT_REL, "unreadable_file", str(exc))
        return
    if not text.strip():
        _add(findings, 830, BLUEPRINT_REL, "empty_file", f"{BLUEPRINT_REL} is empty")
        return
    for token in BLUEPRINT_TOKENS:
        if token not in text:
            _add(
                findings,
                830,
                BLUEPRINT_REL,
                "blueprint_missing_wave",
                f"{BLUEPRINT_REL} missing section marker: {token}",
            )


def audit_repo(root: Path | str) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []

    _check_tokens(repo_root, "docs/code-map.md", 823, CODEMAP_TOKENS, "codemap", findings)
    _check_tokens(repo_root, "ROADMAP.md", 830, ROADMAP_LICENCE_ROWS, "roadmap_licence", findings)
    _check_tokens(repo_root, "ROADMAP.md", 830, ROADMAP_STATUS_TOKENS, "roadmap_status", findings)
    _check_tokens(repo_root, "PIPELINE.md", 824, PIPELINE_TOKENS, "pipeline", findings)
    _check_tokens(
        repo_root,
        "docs/wave-trains-status.md",
        830,
        STATUS_LEDGER_TOKENS,
        "wave_status",
        findings,
    )
    _check_blueprint(repo_root, findings)

    if (repo_root / "docs/maps/overview.md").exists():
        _add(
            findings,
            823,
            "docs/maps/overview.md",
            "retired_overview_map_present",
            "retired docs/maps/overview.md must not exist",
        )

    by_issue = {str(i): 0 for i in ISSUES}
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": len(findings),
        "warning_count": 0,
        "ok": len(findings) == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


run_audit = audit_repo


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Waves 90-91 codemap, roadmap, and pipeline synchronization."
    )
    parser.add_argument("pos_root", nargs="?", default=None)
    parser.add_argument("--root", "--repo-root", dest="opt_root", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    ns = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    default_root = Path(__file__).resolve().parents[1]
    target_root = Path(ns.opt_root or ns.pos_root or default_root)
    report = audit_repo(target_root)
    if ns.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"Wave {report['wave']} audit: total={report['total_findings']} clean={report['clean']}"
        )
        for item in report["findings"]:
            print(f"[error] #{item['issue']} {item['path']} ({item['code']}): {item['message']}")
    if ns.strict and not report["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
