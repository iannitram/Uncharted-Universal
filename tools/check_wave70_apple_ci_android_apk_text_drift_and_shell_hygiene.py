# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 70 Wave 2 invariants for Apple CI, Android APK, Save Relay, and text hygiene.
# How it fits: Complements Wave 70 Wave 3 checks under the repo #23 JSON auditor contract without external dependencies.
# What to read next: tests/test_wave70_apple_ci_android_apk_text_drift_and_shell_hygiene.py and docs/wave70-apple-ci-android-apk-rules23-at3-and-m21-plan.md.
"""Static auditor for Wave 70 Wave 2 (#695, #916, #852, #917, #620, #821, #671)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WAVE = 70
ISSUES = (695, 916, 852, 917, 620, 821, 671)

_LEGACY_REPO_SLUG = "spacepepperoni/" + "uncharted_Linux"
_CURRENT_REPO_SLUG = "iannitram/Uncharted-Universal"
_LEGACY_PREPARE_SCRIPT = "prepare" + ".py"
_SECRET_SENTINEL = "SECRET_" + "LEAK_"
_APP_KEY_PATTERN = re.compile(r'APP_KEY\s*=\s*"[^"\n]+"')


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _first_existing(root: Path, rel_candidates: tuple[str, ...]) -> Path | None:
    for rel in rel_candidates:
        candidate = root / rel
        if candidate.is_file():
            return candidate
    return None


def _rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _add(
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


def check_695_apple_ci(root: Path, findings: list[dict[str, Any]]) -> None:
    ios_path = root / ".github/workflows/apple-ios.yml"
    gpu_path = root / ".github/workflows/apple-gpu.yml"

    if not ios_path.is_file():
        _add(findings, 695, "error", ".github/workflows/apple-ios.yml", "Missing Apple iOS workflow.")
    else:
        ios_text = _read_text(ios_path)
        for token in ("apple/**", "packaging/save-relay/**"):
            if token not in ios_text:
                _add(
                    findings,
                    695,
                    "error",
                    ".github/workflows/apple-ios.yml",
                    f"Apple iOS workflow missing required path filter: {token}.",
                )
        for token in ("crates/runtime/src/**", "Cargo.lock"):
            if token not in ios_text:
                _add(
                    findings,
                    695,
                    "warning",
                    ".github/workflows/apple-ios.yml",
                    f"Apple iOS workflow should also trigger on {token}.",
                )

    if not gpu_path.is_file():
        _add(findings, 695, "error", ".github/workflows/apple-gpu.yml", "Missing Apple GPU workflow.")
    else:
        gpu_text = _read_text(gpu_path)
        if "tests/apple_metal/**" not in gpu_text:
            _add(
                findings,
                695,
                "error",
                ".github/workflows/apple-gpu.yml",
                "Apple GPU workflow missing required path filter: tests/apple_metal/**.",
            )
        for token in ("apple/**", "gpu/**"):
            if token not in gpu_text:
                _add(
                    findings,
                    695,
                    "warning",
                    ".github/workflows/apple-gpu.yml",
                    f"Apple GPU workflow should also trigger on {token}.",
                )


def check_916_android_java_and_bridge(root: Path, findings: list[dict[str, Any]]) -> None:
    dropbox_path = _first_existing(
        root,
        (
            "android/apk/java/org/uncharted/universal/DropboxAuth.java",
            "android/apk/java/DropboxAuth.java",
        ),
    )
    game_dl_path = _first_existing(
        root,
        (
            "android/apk/java/org/uncharted/universal/GameDownload.java",
            "android/apk/java/GameDownload.java",
        ),
    )
    bridge_path = _first_existing(
        root,
        (
            "android/apk/native/android_bridge.cpp",
            "android/android_bridge.cpp",
        ),
    )

    if bridge_path is None:
        _add(
            findings,
            916,
            "error",
            "android/apk/native/android_bridge.cpp",
            "Missing Android native bridge source file.",
        )
    else:
        bridge_text = _read_text(bridge_path)
        if "bb_android_open_vulkan_driver" not in bridge_text:
            _add(
                findings,
                916,
                "error",
                _rel(root, bridge_path),
                "Android bridge missing bb_android_open_vulkan_driver entry point.",
            )

    if dropbox_path is not None:
        db_text = _read_text(dropbox_path)
        db_rel = _rel(root, dropbox_path)
        if _SECRET_SENTINEL in db_text:
            _add(
                findings,
                916,
                "error",
                db_rel,
                "DropboxAuth.java contains forbidden secret sentinel literal.",
            )
        elif _APP_KEY_PATTERN.search(db_text):
            _add(
                findings,
                916,
                "warning",
                db_rel,
                "DropboxAuth.java still defines a legacy APP_KEY string literal.",
            )

    if game_dl_path is not None:
        dl_text = _read_text(game_dl_path)
        if "Stage704DownloadState" in dl_text:
            _add(
                findings,
                916,
                "warning",
                _rel(root, game_dl_path),
                "GameDownload.java still references legacy Stage704DownloadState.",
            )


def check_852_save_relay_cutover(root: Path, findings: list[dict[str, Any]]) -> None:
    lock_path = root / "android/components.lock.json"
    jni_path = _first_existing(
        root,
        (
            "android/apk/native/save_relay_jni.c",
            "android/save_relay_jni.c",
        ),
    )

    if not lock_path.is_file():
        _add(findings, 852, "error", "android/components.lock.json", "Missing Android components lock file.")
    else:
        lock_text = _read_text(lock_path)
        if "v1.0.0-rc.2" in lock_text:
            _add(
                findings,
                852,
                "error",
                "android/components.lock.json",
                "Android components lock still references outdated v1.0.0-rc.2.",
            )
        if "v1.0.0-rc.3" not in lock_text:
            _add(
                findings,
                852,
                "error",
                "android/components.lock.json",
                "Android components lock must pin v1.0.0-rc.3.",
            )

    if jni_path is None:
        _add(
            findings,
            852,
            "error",
            "android/apk/native/save_relay_jni.c",
            "Missing Save Relay JNI bridge source file.",
        )
    else:
        jni_text = _read_text(jni_path)
        jni_rel = _rel(root, jni_path)
        for symbol in ("save_relay_pull", "save_relay_push"):
            if symbol not in jni_text:
                _add(
                    findings,
                    852,
                    "error",
                    jni_rel,
                    f"Save Relay JNI bridge missing required symbol: {symbol}.",
                )
        for symbol in ("save_relay_download_game_files", "save_relay_game_files_status"):
            if symbol not in jni_text:
                _add(
                    findings,
                    852,
                    "warning",
                    jni_rel,
                    f"Save Relay JNI bridge missing follow-up symbol: {symbol}.",
                )


def check_917_build_apks_hygiene(root: Path, findings: list[dict[str, Any]]) -> None:
    script_path = _first_existing(
        root,
        (
            "android/scripts/build_apks.sh",
            "android/build_apks.sh",
        ),
    )

    if script_path is None:
        _add(findings, 917, "error", "android/scripts/build_apks.sh", "Missing Android APK build script.")
    else:
        script_text = _read_text(script_path)
        script_rel = _rel(root, script_path)
        if "/home/" in script_text:
            _add(
                findings,
                917,
                "error",
                script_rel,
                "APK build script contains hardcoded developer /home/ path.",
            )
        for token in ("SAVE_RELAY_SOURCE_DIR", "save_relay_jni.c"):
            if token not in script_text:
                _add(
                    findings,
                    917,
                    "error",
                    script_rel,
                    f"APK build script missing required token: {token}.",
                )

    legacy_cpp = root / "android/save_relay_bridge.cpp"
    if legacy_cpp.is_file():
        _add(
            findings,
            917,
            "warning",
            "android/save_relay_bridge.cpp",
            "Uncompiled legacy Save Relay C++ bridge is still present.",
        )


def check_620_android_boot_readiness(root: Path, findings: list[dict[str, Any]]) -> None:
    cmake_path = root / "gpu/CMakeLists.txt"
    if not cmake_path.is_file():
        _add(findings, 620, "error", "gpu/CMakeLists.txt", "Missing GPU CMakeLists.txt.")
    else:
        cmake_text = _read_text(cmake_path)
        if "NOT ANDROID" not in cmake_text:
            _add(
                findings,
                620,
                "error",
                "gpu/CMakeLists.txt",
                "gpu/CMakeLists.txt missing NOT ANDROID guard for desktop dependencies.",
            )
        if "VK_KHR_android_surface" not in cmake_text:
            _add(
                findings,
                620,
                "warning",
                "gpu/CMakeLists.txt",
                "gpu/CMakeLists.txt does not yet reference VK_KHR_android_surface.",
            )

    script_path = _first_existing(
        root,
        (
            "android/scripts/build_apks.sh",
            "android/build_apks.sh",
        ),
    )
    if script_path is None:
        _add(findings, 620, "error", "android/scripts/build_apks.sh", "Missing Android APK build script.")
    elif "libvulkan_freedreno.so" not in _read_text(script_path):
        _add(
            findings,
            620,
            "error",
            _rel(root, script_path),
            "APK build script missing libvulkan_freedreno.so packaging entry.",
        )

    bridge_path = _first_existing(
        root,
        (
            "android/apk/native/android_bridge.cpp",
            "android/android_bridge.cpp",
        ),
    )
    if bridge_path is None:
        _add(
            findings,
            620,
            "error",
            "android/apk/native/android_bridge.cpp",
            "Missing Android native bridge source file.",
        )
    else:
        bridge_text = _read_text(bridge_path)
        bridge_rel = _rel(root, bridge_path)
        if "ANativeWindow" not in bridge_text:
            _add(
                findings,
                620,
                "error",
                bridge_rel,
                "Android bridge missing ANativeWindow surface wiring.",
            )
        if "FEXCore" not in bridge_text:
            _add(
                findings,
                620,
                "warning",
                bridge_rel,
                "Android bridge does not yet reference FEXCore integration.",
            )


def check_821_upstream_repo_hygiene(root: Path, findings: list[dict[str, Any]]) -> None:
    targets = (
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        "README.md",
        "install.sh",
        "shell.nix",
        "packaging/linux/build_dlss.sh",
    )
    for rel in targets:
        path = root / rel
        if not path.is_file():
            if rel in ("README.md", "install.sh"):
                _add(findings, 821, "error", rel, f"Missing required repository file: {rel}.")
            elif rel == ".github/ISSUE_TEMPLATE/bug_report.yml":
                _add(findings, 821, "warning", rel, "Missing bug report issue template.")
            continue

        text = _read_text(path)
        if _LEGACY_REPO_SLUG in text:
            _add(
                findings,
                821,
                "error",
                rel,
                f"File contains legacy upstream repository reference: {_LEGACY_REPO_SLUG}.",
            )
        if rel in ("README.md", "install.sh") and _CURRENT_REPO_SLUG not in text:
            _add(
                findings,
                821,
                "error",
                rel,
                f"File missing current repository slug: {_CURRENT_REPO_SLUG}.",
            )


def check_671_windows_text_fixes(root: Path, findings: list[dict[str, Any]]) -> None:
    readme_path = root / "packaging/windows/README-Uncharted.txt"
    probe_path = root / "src/probe.c"

    if not readme_path.is_file():
        _add(
            findings,
            671,
            "error",
            "packaging/windows/README-Uncharted.txt",
            "Missing Windows packaging README.",
        )
    else:
        readme_text = _read_text(readme_path)
        if "01.00" not in readme_text:
            _add(
                findings,
                671,
                "error",
                "packaging/windows/README-Uncharted.txt",
                "Windows README must specify version 01.00.",
            )
        if "1.02" in readme_text and "01.00" not in readme_text:
            _add(
                findings,
                671,
                "error",
                "packaging/windows/README-Uncharted.txt",
                "Windows README references 1.02 without 01.00.",
            )

    if not probe_path.is_file():
        _add(findings, 671, "error", "src/probe.c", "Missing src/probe.c source file.")
    elif _LEGACY_PREPARE_SCRIPT in _read_text(probe_path):
        _add(
            findings,
            671,
            "warning",
            "src/probe.c",
            f"src/probe.c still mentions legacy {_LEGACY_PREPARE_SCRIPT} script.",
        )


def audit_repo(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    check_695_apple_ci(root, findings)
    check_916_android_java_and_bridge(root, findings)
    check_852_save_relay_cutover(root, findings)
    check_917_build_apks_hygiene(root, findings)
    check_620_android_boot_readiness(root, findings)
    check_821_upstream_repo_hygiene(root, findings)
    check_671_windows_text_fixes(root, findings)

    by_issue = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
        if item["severity"] == "error":
            error_count += 1
        else:
            warning_count += 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 70 Wave 2 static repository auditor.")
    parser.add_argument("--root", default=".", help="Repository root path to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit audit report as JSON.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is reported.")
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit: "
            f"{report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}")

    if args.strict and not report["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
