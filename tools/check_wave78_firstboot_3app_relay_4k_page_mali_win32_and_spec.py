# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 78 Wave 5 static contracts for macOS first-boot, 3-app save relay, Android 4K/Mali bridge, Windows CI/packaging, and top-level specs.
# How it fits: Runs standalone from CI or local dev shells under --strict --json without mutating the repository or spawning external commands.
# What to read next: tests/test_wave78_firstboot_3app_relay_4k_page_mali_win32_and_spec.py and docs/wave78-settings-apple-metal-sidestore-and-android-708-plan.md.
"""Wave 78 Wave 5 auditor: first-boot, 3-app relay, Android 708/Mali, Win32, and spec."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

WAVE = 78
ISSUES: tuple[int, ...] = (252, 1148, 853, 536, 626, 628, 850)

_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_RELAY_VERSION = "v1.0.0-rc.3"
_RELAY_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
_DRIVER_TOKENS: tuple[str, ...] = (
    "0x13B5",
    "0x5143",
    "dynamic_rendering",
    "synchronization2",
    "timeline_semaphore",
    "buffer_device_address",
    "VK_KHR_swapchain",
)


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


def _read_json_object(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
) -> str | None:
    text = _read_nonempty(root, rel_path, issue, findings)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        findings.append(_finding(issue, "error", rel_path, f"Invalid JSON in {rel_path}: {exc}"))
        return None
    if not isinstance(data, dict):
        findings.append(_finding(issue, "error", rel_path, f"Expected JSON object in {rel_path}"))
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


def _check_252(root: Path, findings: list[dict[str, Any]]) -> None:
    _read_nonempty(root, "packaging/macos/bundle.sh", 252, findings)

    lock_path = "packaging/macos/components.lock.json"
    lock_text = _read_json_object(root, lock_path, 252, findings)
    if lock_text is not None:
        _require_tokens(lock_text, lock_path, 252, (_RELAY_VERSION,), findings)


def _check_1148(root: Path, findings: list[dict[str, Any]]) -> None:
    upstream_path = "packaging/save-relay/upstream.json"
    upstream_text = _read_json_object(root, upstream_path, 1148, findings)
    if upstream_text is not None:
        _require_tokens(upstream_text, upstream_path, 1148, (_RELAY_VERSION, _RELAY_COMMIT), findings)

    for idx in (1, 2, 3):
        rel_path = f"packaging/save-relay/uncharted-{idx}.json"
        text = _read_json_object(root, rel_path, 1148, findings)
        if text is None:
            continue
        _require_tokens(text, rel_path, 1148, (f"SAVEDATA0{idx}*/**",), findings)
        siblings = tuple(f"SAVEDATA0{other}" for other in (1, 2, 3) if other != idx)
        _forbid_tokens(text, rel_path, 1148, siblings, findings)


def _check_853(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel_path in (
        "android/apk/src/entry.rs",
        "android/apk/src/display.rs",
        "android/apk/native/android_bridge.cpp",
    ):
        _read_nonempty(root, rel_path, 853, findings)


def _check_536(root: Path, findings: list[dict[str, Any]]) -> None:
    driver_path = "android/apk/src/driver.rs"
    driver_text = _read_nonempty(root, driver_path, 536, findings)
    if driver_text is not None:
        _require_tokens(driver_text, driver_path, 536, _DRIVER_TOKENS, findings)

    entry_path = "android/apk/src/entry.rs"
    entry_text = _read_nonempty(root, entry_path, 536, findings)
    if entry_text is not None:
        _require_tokens(entry_text, entry_path, 536, ("0x13B5",), findings)


def _check_626(root: Path, findings: list[dict[str, Any]]) -> None:
    workflow_path = ".github/workflows/check.yml"
    workflow_text = _read_nonempty(root, workflow_path, 626, findings)
    if workflow_text is not None:
        _require_tokens(
            workflow_text,
            workflow_path,
            626,
            ("x86_64-pc-windows-gnullvm", "CARGO_BUILD_JOBS="),
            findings,
        )


def _check_628(root: Path, findings: list[dict[str, Any]]) -> None:
    pkg_path = "packaging/windows/package.sh"
    pkg_text = _read_nonempty(root, pkg_path, 628, findings)
    if pkg_text is not None:
        _require_tokens(pkg_text, pkg_path, 628, ("rust_faces.sh", "bundle_relay.py"), findings)


def _check_850(root: Path, findings: list[dict[str, Any]]) -> None:
    spec_path = "SPEC.md"
    spec_text = _read_nonempty(root, spec_path, 850, findings)
    if spec_text is not None:
        _require_tokens(spec_text, spec_path, 850, ("crates/runtime",), findings)
        if _TITLE_ID_RE.search(spec_text):
            findings.append(
                _finding(
                    850,
                    "error",
                    spec_path,
                    f"Raw title ID matching CUSA+5 digits found in {spec_path}",
                )
            )

    pipeline_path = "PIPELINE.md"
    pipeline_text = _read_nonempty(root, pipeline_path, 850, findings)
    if pipeline_text is not None:
        _require_tokens(pipeline_text, pipeline_path, 850, ("Rust",), findings)

    _read_nonempty(root, "crates/core/src/trophies.rs", 850, findings)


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
    """Audit Wave 78 Wave 5 invariants against the repository at *root*."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_252(repo_root, findings)
    _check_1148(repo_root, findings)
    _check_853(repo_root, findings)
    _check_536(repo_root, findings)
    _check_626(repo_root, findings)
    _check_628(repo_root, findings)
    _check_850(repo_root, findings)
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
        description="Audit Wave 78 Wave 5 contracts (first-boot, 3-app relay, Android 708/Mali, Win32, spec)."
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
