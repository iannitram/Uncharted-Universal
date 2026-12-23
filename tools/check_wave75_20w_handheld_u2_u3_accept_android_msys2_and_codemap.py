# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 75 Wave 10 handheld, Android, MSYS2, and code-map invariants.
# How it fits: Verifies issues #160, #77, #78, #250, #851, #930, and #823 with stdlib-only repo checks.
# What to read next: tests/test_wave75_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

WAVE = 75
ISSUES = (160, 77, 78, 250, 851, 930, 823)


def _finding(issue: int, severity: str, path: str, message: str) -> dict[str, Any]:
    return {"issue": issue, "severity": severity, "path": path, "message": message}


def _read_text(root: Path, rel_path: str, issue: int, findings: list[dict[str, Any]]) -> str | None:
    target = root / rel_path
    if not target.is_file():
        findings.append(_finding(issue, "error", rel_path, f"Missing required file: {rel_path}"))
        return None
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        findings.append(_finding(issue, "error", rel_path, f"Unable to read file: {exc}"))
        return None


def _require_tokens(
    root: Path,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    text = _read_text(root, rel_path, issue, findings)
    if text is None:
        return
    for token in tokens:
        if token not in text:
            findings.append(
                _finding(issue, "error", rel_path, f"Missing required token {token!r} in {rel_path}")
            )


def _require_nonempty(root: Path, rel_path: str, issue: int, findings: list[dict[str, Any]]) -> None:
    text = _read_text(root, rel_path, issue, findings)
    if text is None:
        return
    if not text.strip():
        findings.append(_finding(issue, "error", rel_path, f"Required file is empty: {rel_path}"))


def _forbid_path(root: Path, rel_path: str, issue: int, findings: list[dict[str, Any]]) -> None:
    if (root / rel_path).exists():
        findings.append(
            _finding(issue, "error", rel_path, f"Retired path must not exist: {rel_path}")
        )


def _check_issue_160(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        160,
        ("DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        160,
        ("MergeAddressRanges", "FindAddressRangeIndex"),
        findings,
    )


def _check_issue_77(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_nonempty(root, "ROADMAP.md", 77, findings)
    _require_tokens(root, "crates/core/src/games.rs", 77, ("pub enum Game",), findings)
    _require_nonempty(root, "crates/runtime/src/benchmark.rs", 77, findings)


def _check_issue_78(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_nonempty(root, "ROADMAP.md", 78, findings)
    _require_nonempty(root, "crates/core/src/saves.rs", 78, findings)
    _require_tokens(
        root,
        "crates/core/src/run_env.rs",
        78,
        ("BB_TINY_READBACK", "BB_TOGGLE2"),
        findings,
    )


def _check_issue_250(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(root, "android/apk/src/save_relay.rs", 250, ("SAVE_SLOT_MIN",), findings)
    _require_tokens(
        root,
        "android/apk/java/org/uncharted/universal/Relay.java",
        250,
        ("package org.uncharted.universal;",),
        findings,
    )
    _require_tokens(root, "android/components.lock.json", 250, ('"arm64-v8a"',), findings)
    _require_tokens(
        root,
        "android/apk/AndroidManifest.xml.in",
        250,
        (
            "@PACKAGE_NAME@",
            "@APP_LABEL@",
            "@GAME_ID@",
            "uncharted-@GAME_ID@",
            "@PACKAGE_NAME@.saverelay.token",
        ),
        findings,
    )


def _check_issue_851(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel_path in (
        "android/README.md",
        "android/LICENSES.md",
        "android/apk/README.md",
        "android/scripts/build_apks.sh",
    ):
        _require_nonempty(root, rel_path, 851, findings)
    for retired in (
        "android/apk/AndroidManifest.xml",
        "android/apk/manifests/u2/AndroidManifest.xml",
        "android/apk/manifests/u3/AndroidManifest.xml",
    ):
        _forbid_path(root, retired, 851, findings)


def _check_issue_930(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(root, "msys2-env.sh", 930, ("MSYS2_ROOT",), findings)
    for rel_path in (
        ".github/workflows/build.yml",
        ".github/workflows/check.yml",
        "packaging/windows/README.md",
    ):
        _require_tokens(root, rel_path, 930, ("mingw-w64-clang-x86_64-",), findings)
    _require_tokens(root, "packaging/windows/build_ffmpeg.sh", 930, ("LGPL-2.1",), findings)


def _check_issue_823(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "docs/code-map.md",
        823,
        ("hub_bundle.rs", "hub_discover.rs", "hub_service.rs"),
        findings,
    )
    _require_nonempty(root, "crates/core/src/launch.rs", 823, findings)
    _require_nonempty(root, "crates/cli/src/main.rs", 823, findings)
    _forbid_path(root, "docs/maps/overview.md", 823, findings)


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 75 Wave 10 invariant checks against the given repository root."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_issue_160(repo_root, findings)
    _check_issue_77(repo_root, findings)
    _check_issue_78(repo_root, findings)
    _check_issue_250(repo_root, findings)
    _check_issue_851(repo_root, findings)
    _check_issue_930(repo_root, findings)
    _check_issue_823(repo_root, findings)

    by_issue = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
        if item["severity"] == "error":
            error_count += 1
        elif item["severity"] == "warning":
            warning_count += 1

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
        description="Audit Wave 75 Wave 10 handheld, U2/U3 acceptance, Android, MSYS2, and code-map invariants."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path("."),
        help="Path to repository root directory.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any finding (error or warning) is present.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "CLEAN" if report["clean"] else ("OK_WITH_WARNINGS" if report["ok"] else "FAILED")
        print(
            f"Wave {report['wave']} audit [{status}]: "
            f"{report['error_count']} error(s), {report['warning_count']} warning(s)"
        )
        for item in report["findings"]:
            print(f"  [#{item['issue']}][{item['severity']}] {item['path']}: {item['message']}")
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
