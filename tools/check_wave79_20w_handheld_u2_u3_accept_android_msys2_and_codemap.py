# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 79 Wave 10 invariants for 20W handheld copy deferral, U2/U3 acceptance, Android packaging, MSYS2 toolchain, and code-map hygiene.
# How it fits: Runs standalone or under strict CI gates to verify guaranteed repository contracts across issues 160, 77, 78, 250, 851, 930, and 823 without mutating files.
# What to read next: tests/test_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py and docs/wave79-ru-overlay-rdna4-dof-videodec2-fsr31-and-handheld-plan.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 79
ISSUES: tuple[int, ...] = (160, 77, 78, 250, 851, 930, 823)

# Declarative rule table: (issue_id, relative_path, required_substrings)
FILE_RULES: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    # Issue #160: 20W handheld scalar copy deferral and address-range merging
    (
        160,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
    ),
    (
        160,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        ("MergeAddressRanges", "FindAddressRangeIndex"),
    ),
    # Issue #77: U2 acceptance roadmap, games enum, and benchmark harness
    (77, "ROADMAP.md", ()),
    (77, "crates/core/src/games.rs", ("pub enum Game",)),
    (77, "crates/runtime/src/benchmark.rs", ()),
    # Issue #78: U3 acceptance roadmap, saves, and runtime env toggles
    (78, "ROADMAP.md", ()),
    (78, "crates/core/src/saves.rs", ()),
    (78, "crates/core/src/run_env.rs", ("BB_TINY_READBACK", "BB_TOGGLE2")),
    # Issue #250: Android save-relay sources and manifest template
    (250, "android/apk/src/save_relay.rs", ("SAVE_SLOT_MIN",)),
    (
        250,
        "android/apk/java/org/uncharted/universal/Relay.java",
        ("package org.uncharted.universal;",),
    ),
    (
        250,
        "android/apk/AndroidManifest.xml.in",
        (
            "@PACKAGE_NAME@",
            "@APP_LABEL@",
            "@GAME_ID@",
            "uncharted-@GAME_ID@",
            "@PACKAGE_NAME@.saverelay.token",
        ),
    ),
    # Issue #851: Android docs and build script
    (851, "android/README.md", ()),
    (851, "android/LICENSES.md", ()),
    (851, "android/apk/README.md", ()),
    (851, "android/scripts/build_apks.sh", ()),
    # Issue #930: MSYS2 toolchain consistency and Windows FFmpeg LGPL build
    (930, "msys2-env.sh", ("MSYS2_ROOT",)),
    (930, ".github/workflows/build.yml", ("mingw-w64-clang-x86_64-",)),
    (930, ".github/workflows/check.yml", ("mingw-w64-clang-x86_64-",)),
    (930, "packaging/windows/README.md", ("mingw-w64-clang-x86_64-",)),
    (930, "packaging/windows/build_ffmpeg.sh", ("LGPL-2.1",)),
    # Issue #823: Code map entries and core/CLI entry points
    (
        823,
        "docs/code-map.md",
        ("hub_bundle.rs", "hub_discover.rs", "hub_service.rs"),
    ),
    (823, "crates/core/src/launch.rs", ()),
    (823, "crates/cli/src/main.rs", ()),
)

# Retired paths that must not exist: (issue_id, relative_path)
RETIRED_PATHS: tuple[tuple[int, str], ...] = (
    (851, "android/apk/AndroidManifest.xml"),
    (851, "android/apk/manifests/u2/AndroidManifest.xml"),
    (851, "android/apk/manifests/u3/AndroidManifest.xml"),
    (823, "docs/maps/overview.md"),
)


def _add_finding(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    rel_path: str,
    message: str,
) -> None:
    """Append a normalized finding entry."""
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": rel_path,
            "message": message,
        }
    )


def _read_nonempty_text(
    root: Path,
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
) -> str | None:
    """Validate that a repository file exists, is a file, and is non-empty UTF-8 text."""
    target = root / rel_path
    if not target.exists():
        _add_finding(findings, issue, "error", rel_path, "missing required file")
        return None
    if not target.is_file():
        _add_finding(findings, issue, "error", rel_path, "expected regular file")
        return None
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError) as exc:
        _add_finding(findings, issue, "error", rel_path, f"unable to read file: {exc}")
        return None
    if not text.strip():
        _add_finding(findings, issue, "error", rel_path, "required file is empty")
        return None
    return text


def _check_file_tokens(
    root: Path,
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
    required_tokens: tuple[str, ...],
) -> None:
    """Ensure a file exists, is non-empty, and contains every required token."""
    text = _read_nonempty_text(root, findings, issue, rel_path)
    if text is None:
        return
    for token in required_tokens:
        if token not in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"missing required token: {token}",
            )


def _check_android_lock_json(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify android/components.lock.json is a valid JSON object referencing arm64-v8a."""
    rel_path = "android/components.lock.json"
    text = _read_nonempty_text(root, findings, 250, rel_path)
    if text is None:
        return
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        _add_finding(findings, 250, "error", rel_path, f"invalid JSON: {exc}")
        return
    if not isinstance(parsed, dict):
        _add_finding(findings, 250, "error", rel_path, "JSON root must be an object")
        return
    if '"arm64-v8a"' not in text:
        _add_finding(
            findings,
            250,
            "error",
            rel_path,
            'missing required token: "arm64-v8a"',
        )


def _check_retired_paths(root: Path, findings: list[dict[str, Any]]) -> None:
    """Emit errors if any retired path has been reintroduced."""
    for issue, rel_path in RETIRED_PATHS:
        if (root / rel_path).exists():
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                "retired path must not exist",
            )


def _build_report(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Assemble the shared Wave 79 audit report payload."""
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
    """Run all Wave 79 Wave 10 checks against ``root`` without mutating files."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    for issue, rel_path, tokens in FILE_RULES:
        _check_file_tokens(repo_root, findings, issue, rel_path, tokens)
    _check_android_lock_json(repo_root, findings)
    _check_retired_paths(repo_root, findings)
    return _build_report(findings)


run_audit = audit_repo


def _format_text(report: dict[str, Any]) -> str:
    """Format an audit report as concise human-readable text."""
    lines = [
        (
            f"Wave {report['wave']} audit: "
            f"errors={report['error_count']} "
            f"warnings={report['warning_count']} "
            f"total={report['total_findings']} "
            f"clean={report['clean']}"
        )
    ]
    for finding in report["findings"]:
        lines.append(
            f"[{finding['severity']}] #{finding['issue']} "
            f"{finding['path']}: {finding['message']}"
        )
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments matching the shared Wave 79 contract."""
    parser = argparse.ArgumentParser(
        description=(
            "Audit Wave 79 Wave 10 invariants for 20W handheld copy deferral, "
            "U2/U3 acceptance, Android packaging, MSYS2 toolchain, and code map."
        )
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path("."),
        help="Path to the repository root (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the audit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any finding (error or warning) is present.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 when passing or 1 on audit failure."""
    args = _parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
