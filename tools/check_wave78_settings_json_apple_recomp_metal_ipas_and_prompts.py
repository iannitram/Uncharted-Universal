# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 78 Wave 4 static contracts for settings JSON, Apple recomp, Metal probe, IPAs, GameController, prompts, and iOS relay metadata.
# How it fits: Runs standalone from CI or local dev shells under --strict --json without mutating the repository or spawning external commands.
# What to read next: tests/test_wave78_settings_json_apple_recomp_metal_ipas_and_prompts.py and docs/wave78-settings-apple-metal-sidestore-and-android-708-plan.md.
"""Wave 78 Wave 4 auditor: settings JSON, Apple recomp, Metal, IPAs, prompts, and iOS relay."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

WAVE = 78
ISSUES: tuple[int, ...] = (921, 396, 408, 409, 410, 441, 523)

_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")


def _finding(issue: int, severity: str, path: str, message: str) -> dict[str, Any]:
    return {
        "issue": issue,
        "severity": severity,
        "path": path,
        "message": message,
    }


def _read_nonempty(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        findings.append(_finding(issue, "error", rel_path, f"Missing required file: {rel_path}"))
        return None
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        findings.append(_finding(issue, "error", rel_path, f"Unreadable file {rel_path}: {exc}"))
        return None
    if not text.strip():
        findings.append(_finding(issue, "error", rel_path, f"Required file is empty: {rel_path}"))
        return None
    return text


def _require_tokens(
    text: str,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    for token in tokens:
        if token not in text:
            findings.append(
                _finding(
                    issue,
                    "error",
                    rel_path,
                    f"Missing required token '{token}' in {rel_path}",
                )
            )


def _forbid_tokens(
    text: str,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    for token in tokens:
        if token in text:
            findings.append(
                _finding(
                    issue,
                    "error",
                    rel_path,
                    f"Forbidden token '{token}' found in {rel_path}",
                )
            )


def _forbid_title_id(
    text: str,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
    scope_label: str = "file",
) -> None:
    if _TITLE_ID_RE.search(text):
        findings.append(
            _finding(
                issue,
                "error",
                rel_path,
                f"Raw title ID matching CUSA+5 digits found in {scope_label}: {rel_path}",
            )
        )


def _check_921(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel_path in ("app/src/settings_store.rs", "crates/core/src/language.rs"):
        text = _read_nonempty(root, rel_path, 921, findings)
        if text is not None:
            _require_tokens(text, rel_path, 921, ("rename",), findings)

    for rel_path in (
        "crates/core/src/launch_settings.rs",
        "app/src/settings_file.rs",
        "crates/cli/src/commands.rs",
    ):
        _read_nonempty(root, rel_path, 921, findings)


def _check_396(root: Path, findings: list[dict[str, Any]]) -> None:
    lib_path = "crates/recomp/src/lib.rs"
    lib_text = _read_nonempty(root, lib_path, 396, findings)
    if lib_text is not None:
        _require_tokens(lib_text, lib_path, 396, ("ADR 0006",), findings)
        _forbid_tokens(lib_text, lib_path, 396, ("0x7020000000",), findings)
        _forbid_title_id(lib_text, lib_path, 396, findings)

    guard_path = "crates/recomp/src/guard.rs"
    guard_text = _read_nonempty(root, guard_path, 396, findings)
    if guard_text is not None:
        _require_tokens(guard_text, guard_path, 396, ("check_output_dir", "recomp-out"), findings)
        _forbid_tokens(guard_text, guard_path, 396, ("0x7020000000",), findings)
        prod_slice = guard_text.split("#[cfg(test)]", 1)[0]
        _forbid_title_id(prod_slice, guard_path, 396, findings, scope_label="production slice")

    _read_nonempty(root, ".github/workflows/apple-recomp.yml", 396, findings)


def _check_408(root: Path, findings: list[dict[str, Any]]) -> None:
    probe_path = "tests/apple_metal/probe.m"
    probe_text = _read_nonempty(root, probe_path, 408, findings)
    if probe_text is not None:
        _require_tokens(probe_text, probe_path, 408, ("MTLCreateSystemDefaultDevice", "crc"), findings)
        _forbid_tokens(probe_text, probe_path, 408, ("gpu/bbnet20",), findings)

    _read_nonempty(root, "docs/apple/metal-renderer-inventory.md", 408, findings)


def _check_409(root: Path, findings: list[dict[str, Any]]) -> None:
    entitlement_tokens = ("increased-memory-limit", "extended-virtual-addressing")

    bundle_path = "packaging/macos/bundle.sh"
    bundle_text = _read_nonempty(root, bundle_path, 409, findings)
    if bundle_text is not None:
        _forbid_tokens(bundle_text, bundle_path, 409, ("1.x",), findings)

    manifest_path = "tools/write_ci_manifest.py"
    manifest_text = _read_nonempty(root, manifest_path, 409, findings)
    if manifest_text is not None:
        _require_tokens(manifest_text, manifest_path, 409, ("uncharted-macos.zip",), findings)

    ipa_path = "apple/package_ipa.sh"
    ipa_text = _read_nonempty(root, ipa_path, 409, findings)
    if ipa_text is not None:
        _forbid_tokens(ipa_text, ipa_path, 409, entitlement_tokens, findings)

    _read_nonempty(root, "apple/check_ios.sh", 409, findings)

    plist_rel = "apple/ios/Info.plist.in"
    plist_file = root / plist_rel
    if plist_file.is_file():
        try:
            plist_text = plist_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(_finding(409, "error", plist_rel, f"Unreadable file {plist_rel}: {exc}"))
        else:
            _forbid_tokens(plist_text, plist_rel, 409, entitlement_tokens, findings)


def _check_410_and_441(root: Path, findings: list[dict[str, Any]]) -> None:
    pad_path = "crates/runtime/src/pad/apple.rs"
    pad_text = _read_nonempty(root, pad_path, 410, findings)
    if pad_text is None:
        findings.append(
            _finding(441, "error", pad_path, f"Missing or unreadable pad module for prompt check: {pad_path}")
        )
        return

    _require_tokens(
        pad_text,
        pad_path,
        410,
        (
            "GCXboxGamepad",
            "GCDualShockGamepad",
            "GCDualSenseGamepad",
            "Switch Pro Controller",
        ),
        findings,
    )
    _require_tokens(pad_text, pad_path, 441, ("PromptFamily", "prompt_family"), findings)


def _check_523(root: Path, findings: list[dict[str, Any]]) -> None:
    _read_nonempty(root, "apple/ios/App/RelayHost.swift", 523, findings)

    for rel_path in ("apple/ios/components.lock.json", "apple/ios/games.json"):
        text = _read_nonempty(root, rel_path, 523, findings)
        if text is None:
            continue
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            findings.append(
                _finding(523, "error", rel_path, f"Invalid JSON in {rel_path}: {exc}")
            )


def _build_report(findings: list[dict[str, Any]]) -> dict[str, Any]:
    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    by_issue = {str(issue): 0 for issue in ISSUES}
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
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


def audit_repo(root: Path) -> dict[str, Any]:
    """Audit Wave 78 Wave 4 invariants against the repository at *root*."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_921(repo_root, findings)
    _check_396(repo_root, findings)
    _check_408(repo_root, findings)
    _check_409(repo_root, findings)
    _check_410_and_441(repo_root, findings)
    _check_523(repo_root, findings)
    return _build_report(findings)


run_audit = audit_repo


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        (
            f"Wave {report['wave']} audit: "
            f"errors={report['error_count']} warnings={report['warning_count']} "
            f"clean={report['clean']}"
        )
    ]
    for item in report["findings"]:
        lines.append(
            f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Wave 78 Wave 4 contracts (settings JSON, Apple recomp, Metal, IPAs, prompts, relay)."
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
        help="Emit report as formatted JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 on any finding (errors or warnings).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 on pass and 1 on failure."""
    args = _parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(_format_text(report) + "\n")
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
