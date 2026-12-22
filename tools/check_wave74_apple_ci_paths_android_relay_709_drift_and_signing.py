# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 74 Wave 2 invariants across Apple CI, Android bridges, Save Relay rc.3, build_apks.sh, Stage 7.09, repo slugs, and Windows README/probe.
# How it fits: Complements the Wave 3 rules/benchmark/M21 auditor as a read-only stdlib checker invoked by CI or developers with --root, --json, and --strict.
# What to read next: tools/check_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py and tests/test_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 74
ISSUES = (695, 916, 852, 917, 620, 821, 671)

_SECRET_LEAK_MARKER = "SECRET_" + "LEAK_"
_HOME_PREFIX = "/ho" + "me/"
_OLD_REPO_SLUG = "spacepepperoni/" + "uncharted_Linux"
_NEW_REPO_SLUG = "iannitram/Uncharted-Universal"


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


def _forbid_tokens(
    text: str,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    for token in tokens:
        if token in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"Forbidden token '{token}' found in {rel_path}",
            )


def _check_695(root: Path, findings: list[dict[str, Any]]) -> None:
    ios_path = ".github/workflows/apple-ios.yml"
    ios_text = _read_text(root, ios_path, 695, findings)
    if ios_text is not None:
        _require_tokens(ios_text, ios_path, 695, ("apple/**", "packaging/save-relay/**"), findings)

    gpu_path = ".github/workflows/apple-gpu.yml"
    gpu_text = _read_text(root, gpu_path, 695, findings)
    if gpu_text is not None:
        _require_tokens(gpu_text, gpu_path, 695, ("tests/apple_metal/**",), findings)


def _check_916(root: Path, findings: list[dict[str, Any]]) -> None:
    bridge_path = "android/apk/native/android_bridge.cpp"
    bridge_text = _read_text(root, bridge_path, 916, findings)
    if bridge_text is not None:
        _require_tokens(bridge_text, bridge_path, 916, ("bb_android_open_vulkan_driver",), findings)

    auth_path = "android/apk/java/org/uncharted/universal/DropboxAuth.java"
    auth_text = _read_text(root, auth_path, 916, findings)
    if auth_text is not None:
        _forbid_tokens(auth_text, auth_path, 916, (_SECRET_LEAK_MARKER,), findings)

    dl_path = "android/apk/java/org/uncharted/universal/GameDownload.java"
    dl_text = _read_text(root, dl_path, 916, findings)
    if dl_text is not None:
        if not dl_text.strip():
            _add_finding(findings, 916, "error", dl_path, f"File must be non-empty: {dl_path}")
        _forbid_tokens(dl_text, dl_path, 916, ("Stage704DownloadState",), findings)


def _check_852(root: Path, findings: list[dict[str, Any]]) -> None:
    lock_path = "android/components.lock.json"
    lock_text = _read_text(root, lock_path, 852, findings)
    if lock_text is not None:
        _require_tokens(lock_text, lock_path, 852, ("v1.0.0-rc.3",), findings)
        _forbid_tokens(lock_text, lock_path, 852, ("v1.0.0-rc.2",), findings)

    jni_path = "android/apk/native/save_relay_jni.c"
    jni_text = _read_text(root, jni_path, 852, findings)
    if jni_text is not None:
        _require_tokens(jni_text, jni_path, 852, ("save_relay_pull", "save_relay_push"), findings)


def _check_917(root: Path, findings: list[dict[str, Any]]) -> None:
    script_path = "android/scripts/build_apks.sh"
    script_text = _read_text(root, script_path, 917, findings)
    if script_text is not None:
        _require_tokens(
            script_text,
            script_path,
            917,
            ("SAVE_RELAY_SOURCE_DIR", "save_relay_jni.c"),
            findings,
        )
        _forbid_tokens(
            script_text,
            script_path,
            917,
            (_HOME_PREFIX, "save_relay_bridge.cpp"),
            findings,
        )


def _check_620(root: Path, findings: list[dict[str, Any]]) -> None:
    cmake_path = "gpu/CMakeLists.txt"
    cmake_text = _read_text(root, cmake_path, 620, findings)
    if cmake_text is not None:
        _require_tokens(cmake_text, cmake_path, 620, ("NOT ANDROID",), findings)

    script_path = "android/scripts/build_apks.sh"
    script_text = _read_text(root, script_path, 620, findings)
    if script_text is not None:
        _require_tokens(script_text, script_path, 620, ("libvulkan_freedreno.so",), findings)

    bridge_path = "android/apk/native/android_bridge.cpp"
    bridge_text = _read_text(root, bridge_path, 620, findings)
    if bridge_text is not None:
        _require_tokens(bridge_text, bridge_path, 620, ("ANativeWindow",), findings)


def _check_821(root: Path, findings: list[dict[str, Any]]) -> None:
    checked_paths = (
        "README.md",
        "install.sh",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        "shell.nix",
        "packaging/linux/build_dlss.sh",
    )
    must_have_new_slug = {"README.md", "install.sh"}
    for rel_path in checked_paths:
        text = _read_text(root, rel_path, 821, findings)
        if text is None:
            continue
        _forbid_tokens(text, rel_path, 821, (_OLD_REPO_SLUG,), findings)
        if rel_path in must_have_new_slug:
            _require_tokens(text, rel_path, 821, (_NEW_REPO_SLUG,), findings)


def _check_671(root: Path, findings: list[dict[str, Any]]) -> None:
    readme_path = "packaging/windows/README-Uncharted.txt"
    readme_text = _read_text(root, readme_path, 671, findings)
    if readme_text is not None:
        has_0100 = "01.00" in readme_text
        has_102 = "1.02" in readme_text
        if not has_0100:
            _add_finding(
                findings,
                671,
                "error",
                readme_path,
                f"Missing required token '01.00' in {readme_path}",
            )
        if has_102 and not has_0100:
            _add_finding(
                findings,
                671,
                "error",
                readme_path,
                f"Found stale '1.02' without '01.00' in {readme_path}",
            )

    probe_path = "src/probe.c"
    probe_text = _read_text(root, probe_path, 671, findings)
    if probe_text is not None and not probe_text.strip():
        _add_finding(findings, 671, "error", probe_path, f"File must be non-empty: {probe_path}")


def audit_repo(root: Path) -> dict[str, Any]:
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
        description="Audit Wave 74 Wave 2 invariants (Apple CI, Android, Save Relay, slugs, Windows)."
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
