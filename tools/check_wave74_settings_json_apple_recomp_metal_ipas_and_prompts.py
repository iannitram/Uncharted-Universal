# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 74 Wave 4 invariants for settings.json persistence, Apple AOT recomp, Metal probe, macOS/SideStore IPA packaging, GameController mappings, prompt families, and iOS first-boot downloads.
# How it fits: Runs as a stdlib-only static check against the repository root for issues #921, #396, #408, #409, #410, #441, and #523.
# What to read next: tests/test_wave74_settings_json_apple_recomp_metal_ipas_and_prompts.py and docs/wave74-settings-apple-metal-sidestore-and-android-708-plan.md.
"""Static auditor for Wave 74 Wave 4 (issues #921, #396, #408, #409, #410, #441, #523)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 74
ISSUES = (921, 396, 408, 409, 410, 441, 523)

_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_FORBIDDEN_ADDR = "0x7020000000"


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


def _read_text(root: Path, rel_path: str) -> str | None:
    target = root / rel_path
    if not target.is_file():
        return None
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _require_nonempty(
    root: Path, findings: list[dict[str, Any]], issue: int, rel_path: str
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        _add_finding(findings, issue, "error", rel_path, "missing required file")
        return None
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        _add_finding(findings, issue, "error", rel_path, f"unreadable file: {exc}")
        return None
    if not text.strip():
        _add_finding(findings, issue, "error", rel_path, "file is empty")
        return None
    return text


def _require_tokens(
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
    text: str,
    tokens: tuple[str, ...],
) -> None:
    for token in tokens:
        if token not in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"missing required token: {token}",
            )


def _forbid_tokens(
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
    text: str,
    tokens: tuple[str, ...],
) -> None:
    for token in tokens:
        if token in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"contains forbidden token: {token}",
            )


def _check_921(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 921
    for rel_path in ("app/src/settings_store.rs", "crates/core/src/language.rs"):
        text = _require_nonempty(root, findings, issue, rel_path)
        if text is not None:
            _require_tokens(findings, issue, rel_path, text, ("rename",))
    for rel_path in (
        "crates/core/src/launch_settings.rs",
        "app/src/settings_file.rs",
        "crates/cli/src/commands.rs",
    ):
        _require_nonempty(root, findings, issue, rel_path)


def _check_396(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 396
    lib_path = "crates/recomp/src/lib.rs"
    lib_text = _require_nonempty(root, findings, issue, lib_path)
    if lib_text is not None:
        _require_tokens(findings, issue, lib_path, lib_text, ("ADR 0006",))
        _forbid_tokens(findings, issue, lib_path, lib_text, (_FORBIDDEN_ADDR,))
        if _TITLE_ID_RE.search(lib_text):
            _add_finding(
                findings, issue, "error", lib_path, "contains forbidden raw title ID"
            )

    guard_path = "crates/recomp/src/guard.rs"
    guard_text = _require_nonempty(root, findings, issue, guard_path)
    if guard_text is not None:
        _require_tokens(
            findings, issue, guard_path, guard_text, ("check_output_dir", "recomp-out")
        )
        _forbid_tokens(findings, issue, guard_path, guard_text, (_FORBIDDEN_ADDR,))
        prod_slice = guard_text.split("#[cfg(test)]", 1)[0]
        if _TITLE_ID_RE.search(prod_slice):
            _add_finding(
                findings,
                issue,
                "error",
                guard_path,
                "production code contains forbidden raw title ID",
            )

    _require_nonempty(root, findings, issue, ".github/workflows/apple-recomp.yml")


def _check_408(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 408
    probe_path = "tests/apple_metal/probe.m"
    probe_text = _require_nonempty(root, findings, issue, probe_path)
    if probe_text is not None:
        _require_tokens(
            findings,
            issue,
            probe_path,
            probe_text,
            ("MTLCreateSystemDefaultDevice", "crc"),
        )
        _forbid_tokens(findings, issue, probe_path, probe_text, ("gpu/bbnet20",))
    _require_nonempty(root, findings, issue, "docs/apple/metal-renderer-inventory.md")


def _check_409(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 409
    bundle_path = "packaging/macos/bundle.sh"
    bundle_text = _require_nonempty(root, findings, issue, bundle_path)
    if bundle_text is not None:
        _forbid_tokens(findings, issue, bundle_path, bundle_text, ("1.x",))

    manifest_path = "tools/write_ci_manifest.py"
    manifest_text = _require_nonempty(root, findings, issue, manifest_path)
    if manifest_text is not None:
        _require_tokens(
            findings, issue, manifest_path, manifest_text, ("uncharted-macos.zip",)
        )

    forbidden_entitlements = (
        "increased-memory-limit",
        "extended-virtual-addressing",
    )
    ipa_path = "apple/package_ipa.sh"
    ipa_text = _require_nonempty(root, findings, issue, ipa_path)
    if ipa_text is not None:
        _forbid_tokens(findings, issue, ipa_path, ipa_text, forbidden_entitlements)

    _require_nonempty(root, findings, issue, "apple/check_ios.sh")

    plist_path = "apple/ios/Info.plist.in"
    plist_text = _read_text(root, plist_path)
    if plist_text is not None:
        _forbid_tokens(findings, issue, plist_path, plist_text, forbidden_entitlements)


def _check_410(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 410
    pad_path = "crates/runtime/src/pad/apple.rs"
    pad_text = _require_nonempty(root, findings, issue, pad_path)
    if pad_text is not None:
        _require_tokens(
            findings,
            issue,
            pad_path,
            pad_text,
            (
                "GCXboxGamepad",
                "GCDualShockGamepad",
                "GCDualSenseGamepad",
                "Switch Pro Controller",
            ),
        )


def _check_441(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 441
    pad_path = "crates/runtime/src/pad/apple.rs"
    pad_text = _require_nonempty(root, findings, issue, pad_path)
    if pad_text is not None:
        _require_tokens(
            findings, issue, pad_path, pad_text, ("PromptFamily", "prompt_family")
        )


def _check_523(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 523
    for rel_path in (
        "apple/ios/App/RelayHost.swift",
        "apple/ios/components.lock.json",
        "apple/ios/games.json",
    ):
        _require_nonempty(root, findings, issue, rel_path)


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 74 Wave 4 checks against ``root`` and return a report dict."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []

    _check_921(repo_root, findings)
    _check_396(repo_root, findings)
    _check_408(repo_root, findings)
    _check_409(repo_root, findings)
    _check_410(repo_root, findings)
    _check_441(repo_root, findings)
    _check_523(repo_root, findings)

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


run_audit = audit_repo


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Wave 74 Wave 4 invariants."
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
        help="Emit the audit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any finding (including warnings) exists.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for the Wave 74 Wave 4 auditor."""
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        status = "CLEAN" if report["clean"] else "FAIL"
        print(
            f"Wave {report['wave']} audit {status}: "
            f"{report['error_count']} error(s), {report['warning_count']} warning(s)"
        )
        for item in report["findings"]:
            print(
                f"  [#{item['issue']}] {item['severity'].upper()} "
                f"{item['path']}: {item['message']}"
            )
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
