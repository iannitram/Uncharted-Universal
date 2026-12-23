# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 78 Wave 2 invariants covering Apple CI workflow paths, Android JNI/relay/driver wiring, lockfile JSON pinning, slug consistency, and Windows README version checks.
# How it fits: Runs standalone from the repo root with pure Python stdlib and emits a strict JSON or text report compatible with Wave Train 48 CI gates.
# What to read next: tests/test_wave78_apple_ci_paths_android_relay_709_drift_and_signing.py and docs/wave78-apple-ci-android-709-rules23-at3-and-m21-plan.md.
"""Wave 78 (Wave 2) auditor for Apple CI paths, Android relay, 709 drift, and signing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 78
ISSUES: tuple[int, ...] = (695, 916, 852, 917, 620, 821, 671)

_SECRET_PREFIX = "SECRET_" + "LEAK_"
_HOME_PREFIX = "/" + "ho" + "me/"
_LEGACY_SLUG = "spacepepperoni/" + "uncharted_Linux"
_CURRENT_SLUG = "iannitram/Uncharted-Universal"

_SLUG_FILES: tuple[str, ...] = (
    "README.md",
    "install.sh",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    "shell.nix",
    "packaging/linux/build_dlss.sh",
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


def _forbid_tokens(
    text: str,
    tokens: tuple[str, ...],
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
) -> None:
    for token in tokens:
        if token in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"Found forbidden token '{token}' in {rel_path}",
            )


def _check_695(root: Path, findings: list[dict[str, Any]]) -> None:
    ios_path = ".github/workflows/apple-ios.yml"
    ios_text = _read_non_empty(root, ios_path, 695, findings)
    if ios_text is not None:
        _require_tokens(ios_text, ("apple/**", "packaging/save-relay/**"), ios_path, 695, findings)

    gpu_path = ".github/workflows/apple-gpu.yml"
    gpu_text = _read_non_empty(root, gpu_path, 695, findings)
    if gpu_text is not None:
        _require_tokens(gpu_text, ("tests/apple_metal/**",), gpu_path, 695, findings)


def _check_916(root: Path, findings: list[dict[str, Any]]) -> None:
    bridge_path = "android/apk/native/android_bridge.cpp"
    bridge_text = _read_non_empty(root, bridge_path, 916, findings)
    if bridge_text is not None:
        _require_tokens(bridge_text, ("bb_android_open_vulkan_driver",), bridge_path, 916, findings)

    auth_path = "android/apk/java/org/uncharted/universal/DropboxAuth.java"
    auth_text = _read_non_empty(root, auth_path, 916, findings)
    if auth_text is not None:
        _forbid_tokens(auth_text, (_SECRET_PREFIX,), auth_path, 916, findings)

    dl_path = "android/apk/java/org/uncharted/universal/GameDownload.java"
    dl_text = _read_non_empty(root, dl_path, 916, findings)
    if dl_text is not None:
        _forbid_tokens(dl_text, ("Stage704DownloadState",), dl_path, 916, findings)


def _check_852(root: Path, findings: list[dict[str, Any]]) -> None:
    lock_path = "android/components.lock.json"
    lock_text = _read_non_empty(root, lock_path, 852, findings)
    if lock_text is not None:
        try:
            parsed = json.loads(lock_text)
        except json.JSONDecodeError as exc:
            _add_finding(
                findings,
                852,
                "error",
                lock_path,
                f"Malformed JSON in {lock_path}: {exc.msg}",
            )
        else:
            if not isinstance(parsed, dict):
                _add_finding(
                    findings,
                    852,
                    "error",
                    lock_path,
                    f"Expected JSON object in {lock_path}",
                )
        _require_tokens(lock_text, ("v1.0.0-rc.3",), lock_path, 852, findings)
        _forbid_tokens(lock_text, ("v1.0.0-rc.2",), lock_path, 852, findings)

    jni_path = "android/apk/native/save_relay_jni.c"
    jni_text = _read_non_empty(root, jni_path, 852, findings)
    if jni_text is not None:
        _require_tokens(jni_text, ("save_relay_pull", "save_relay_push"), jni_path, 852, findings)


def _check_917(root: Path, findings: list[dict[str, Any]]) -> None:
    build_path = "android/scripts/build_apks.sh"
    build_text = _read_non_empty(root, build_path, 917, findings)
    if build_text is not None:
        _require_tokens(
            build_text,
            ("SAVE_RELAY_SOURCE_DIR", "save_relay_jni.c"),
            build_path,
            917,
            findings,
        )
        _forbid_tokens(
            build_text,
            (_HOME_PREFIX, "save_relay_bridge.cpp"),
            build_path,
            917,
            findings,
        )


def _check_620(root: Path, findings: list[dict[str, Any]]) -> None:
    cmake_path = "gpu/CMakeLists.txt"
    cmake_text = _read_non_empty(root, cmake_path, 620, findings)
    if cmake_text is not None:
        _require_tokens(cmake_text, ("NOT ANDROID",), cmake_path, 620, findings)

    build_path = "android/scripts/build_apks.sh"
    build_text = _read_non_empty(root, build_path, 620, findings)
    if build_text is not None:
        _require_tokens(build_text, ("libvulkan_freedreno.so",), build_path, 620, findings)

    bridge_path = "android/apk/native/android_bridge.cpp"
    bridge_text = _read_non_empty(root, bridge_path, 620, findings)
    if bridge_text is not None:
        _require_tokens(bridge_text, ("ANativeWindow",), bridge_path, 620, findings)


def _check_821(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel_path in _SLUG_FILES:
        text = _read_non_empty(root, rel_path, 821, findings)
        if text is None:
            continue
        _forbid_tokens(text, (_LEGACY_SLUG,), rel_path, 821, findings)
        if rel_path in ("README.md", "install.sh"):
            _require_tokens(text, (_CURRENT_SLUG,), rel_path, 821, findings)


def _check_671(root: Path, findings: list[dict[str, Any]]) -> None:
    readme_path = "packaging/windows/README-Uncharted.txt"
    readme_text = _read_non_empty(root, readme_path, 671, findings)
    if readme_text is not None:
        if "01.00" not in readme_text:
            if "1.02" in readme_text:
                _add_finding(
                    findings,
                    671,
                    "error",
                    readme_path,
                    f"Stale version '1.02' without required '01.00' in {readme_path}",
                )
            else:
                _add_finding(
                    findings,
                    671,
                    "error",
                    readme_path,
                    f"Missing required token '01.00' in {readme_path}",
                )

    probe_path = "src/probe.c"
    _read_non_empty(root, probe_path, 671, findings)


def audit_repo(root: Path) -> dict[str, Any]:
    """Audit Wave 78 Wave 2 invariants under ``root`` and return a structured report."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []

    _check_695(repo_root, findings)
    _check_916(repo_root, findings)
    _check_852(repo_root, findings)
    _check_917(repo_root, findings)
    _check_620(repo_root, findings)
    _check_821(repo_root, findings)
    _check_671(repo_root, findings)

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
        description="Audit Wave 78 Wave 2 invariants (Apple CI, Android relay, 709 drift, signing).",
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
    """CLI entry point for Wave 78 Wave 2 auditor."""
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
