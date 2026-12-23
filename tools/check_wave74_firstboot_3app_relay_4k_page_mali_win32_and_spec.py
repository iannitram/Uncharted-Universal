# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 74 Wave 5 invariants for macOS save-relay, 3-app relay isolation, Android Stage 7.06/7.08 Vulkan 1.3, Windows gnullvm/package.sh, and SPEC/PIPELINE/trophies drift.
# How it fits: Runs as a stdlib-only static check against the repository root for issues #252, #1148, #853, #536, #626, #628, and #850.
# What to read next: tests/test_wave74_firstboot_3app_relay_4k_page_mali_win32_and_spec.py and docs/wave74-settings-apple-metal-sidestore-and-android-708-plan.md.
"""Static auditor for Wave 74 Wave 5 (issues #252, #1148, #853, #536, #626, #628, #850)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 74
ISSUES = (252, 1148, 853, 536, 626, 628, 850)

_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_RELAY_TAG = "v1.0.0-rc.3"
_RELAY_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
_DRIVER_TOKENS = (
    "0x13B5",
    "0x5143",
    "dynamic_rendering",
    "synchronization2",
    "timeline_semaphore",
    "buffer_device_address",
    "VK_KHR_swapchain",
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


def _check_252(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 252
    _require_nonempty(root, findings, issue, "packaging/macos/bundle.sh")
    lock_path = "packaging/macos/components.lock.json"
    lock_text = _require_nonempty(root, findings, issue, lock_path)
    if lock_text is not None:
        _require_tokens(findings, issue, lock_path, lock_text, (_RELAY_TAG,))


def _check_1148(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 1148
    up_path = "packaging/save-relay/upstream.json"
    up_text = _require_nonempty(root, findings, issue, up_path)
    if up_text is not None:
        _require_tokens(
            findings, issue, up_path, up_text, (_RELAY_TAG, _RELAY_COMMIT)
        )
    for idx in (1, 2, 3):
        cfg_path = f"packaging/save-relay/uncharted-{idx}.json"
        cfg_text = _require_nonempty(root, findings, issue, cfg_path)
        if cfg_text is not None:
            _require_tokens(
                findings, issue, cfg_path, cfg_text, (f"SAVEDATA0{idx}*/**",)
            )


def _check_853(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 853
    for rel_path in (
        "android/apk/src/entry.rs",
        "android/apk/src/display.rs",
        "android/apk/native/android_bridge.cpp",
    ):
        _require_nonempty(root, findings, issue, rel_path)


def _check_536(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 536
    drv_path = "android/apk/src/driver.rs"
    drv_text = _require_nonempty(root, findings, issue, drv_path)
    if drv_text is not None:
        _require_tokens(findings, issue, drv_path, drv_text, _DRIVER_TOKENS)

    ent_path = "android/apk/src/entry.rs"
    ent_text = _require_nonempty(root, findings, issue, ent_path)
    if ent_text is not None:
        _require_tokens(findings, issue, ent_path, ent_text, ("0x13B5",))


def _check_626(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 626
    yml_path = ".github/workflows/check.yml"
    yml_text = _require_nonempty(root, findings, issue, yml_path)
    if yml_text is not None:
        _require_tokens(
            findings,
            issue,
            yml_path,
            yml_text,
            ("x86_64-pc-windows-gnullvm", "CARGO_BUILD_JOBS="),
        )


def _check_628(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 628
    pkg_path = "packaging/windows/package.sh"
    pkg_text = _require_nonempty(root, findings, issue, pkg_path)
    if pkg_text is not None:
        _require_tokens(
            findings,
            issue,
            pkg_path,
            pkg_text,
            ("rust_faces.sh", "bundle_relay.py"),
        )


def _check_850(root: Path, findings: list[dict[str, Any]]) -> None:
    issue = 850
    spec_path = "SPEC.md"
    spec_text = _require_nonempty(root, findings, issue, spec_path)
    if spec_text is not None:
        _require_tokens(findings, issue, spec_path, spec_text, ("crates/runtime",))
        if _TITLE_ID_RE.search(spec_text):
            _add_finding(
                findings, issue, "error", spec_path, "contains forbidden raw title ID"
            )

    pipe_path = "PIPELINE.md"
    pipe_text = _require_nonempty(root, findings, issue, pipe_path)
    if pipe_text is not None:
        _require_tokens(findings, issue, pipe_path, pipe_text, ("Rust",))

    _require_nonempty(root, findings, issue, "crates/core/src/trophies.rs")


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 74 Wave 5 checks against ``root`` and return a report dict."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []

    _check_252(repo_root, findings)
    _check_1148(repo_root, findings)
    _check_853(repo_root, findings)
    _check_536(repo_root, findings)
    _check_626(repo_root, findings)
    _check_628(repo_root, findings)
    _check_850(repo_root, findings)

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
        description="Audit Wave 74 Wave 5 invariants."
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
    """CLI entry point for the Wave 74 Wave 5 auditor."""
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
