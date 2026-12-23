# SPDX-License-Identifier: GPL-2.0-only
"""Wave 66 Wave 2 auditor: Apple CI triggers, Android relay/7.09 boot, and repo hygiene."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Sequence

WAVE = 66
ISSUES: tuple[int, ...] = (695, 916, 852, 917, 620, 821, 671)
STALE_UPSTREAM = "spacepepperoni/" + "uncharted_Linux"
LEGACY_PREPARE = "prepare" + ".py"
FORBIDDEN_LICENSE_RE = re.compile(
    r"SPDX-License-Identifier:\s*(?:" + "GPL" + r"-3\.0|MIT|Apache)", re.I
)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    file: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "issue": self.issue,
            "severity": self.severity,
            "file": self.file,
            "message": self.message,
        }


def _first_existing(root: Path, candidates: Sequence[str]) -> str:
    for rel in candidates:
        if (root / rel).is_file():
            return rel
    return candidates[0]


def _read_text(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def check_issue_695(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    ios_rel = ".github/workflows/apple-ios.yml"
    ios_text = _read_text(root, ios_rel)
    if ios_text is None:
        findings.append(Finding(695, "error", ios_rel, "Missing Apple iOS workflow file."))
    else:
        for token in (
            "crates/runtime/src/**",
            "crates/runtime/Cargo.toml",
            "crates/core/**",
            "Cargo.toml",
            "Cargo.lock",
        ):
            if token not in ios_text:
                findings.append(Finding(695, "error", ios_rel, f"Missing path trigger: {token}"))
    gpu_rel = ".github/workflows/apple-gpu.yml"
    gpu_text = _read_text(root, gpu_rel)
    if gpu_text is None:
        findings.append(Finding(695, "error", gpu_rel, "Missing Apple GPU workflow file."))
    else:
        for token in ("apple/**", "gpu/**"):
            if token not in gpu_text:
                findings.append(Finding(695, "error", gpu_rel, f"Missing path trigger: {token}"))
    return findings


def check_issue_916(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    dropbox_rel = _first_existing(
        root,
        (
            "android/apk/java/DropboxAuth.java",
            "android/apk/java/org/uncharted/DropboxAuth.java",
        ),
    )
    dropbox_text = _read_text(root, dropbox_rel)
    if dropbox_text is not None and re.search(r'\bAPP_KEY\s*=\s*"[^"]+"', dropbox_text):
        findings.append(Finding(916, "error", dropbox_rel, "Hardcoded Dropbox APP_KEY detected."))
    download_rel = _first_existing(
        root,
        (
            "android/apk/java/GameDownload.java",
            "android/apk/java/org/uncharted/GameDownload.java",
        ),
    )
    download_text = _read_text(root, download_rel)
    if download_text is not None:
        for dead in ("Stage704DownloadState", "CBridgeGameFilesBackend", "RunGameFilesPhase"):
            if dead in download_text:
                findings.append(
                    Finding(916, "warning", download_rel, f"Dead Stage 7.04 symbol remains: {dead}")
                )
    job_rel = _first_existing(
        root,
        (
            "android/apk/java/GameDownloadJob.java",
            "android/apk/java/org/uncharted/GameDownloadJob.java",
        ),
    )
    job_text = _read_text(root, job_rel)
    if job_text is not None and "JOB_ID = 704" in job_text:
        findings.append(
            Finding(916, "warning", job_rel, "Dead GameDownloadJob (JOB_ID = 704) remains.")
        )
    bridge_rel = _first_existing(
        root,
        ("android/android_bridge.cpp", "android/apk/native/android_bridge.cpp"),
    )
    bridge_text = _read_text(root, bridge_rel)
    if bridge_text is None:
        findings.append(Finding(916, "error", bridge_rel, "Missing android_bridge.cpp."))
    elif "bb_android_open_vulkan_driver" not in bridge_text:
        findings.append(
            Finding(
                916,
                "error",
                bridge_rel,
                "android_bridge.cpp bypasses bb_android_open_vulkan_driver.",
            )
        )
    return findings


def check_issue_852(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    lock_rel = "android/components.lock.json"
    lock_text = _read_text(root, lock_rel)
    if lock_text is None:
        findings.append(Finding(852, "error", lock_rel, "Missing android/components.lock.json."))
    elif "v1.0.0-rc.2" in lock_text:
        findings.append(
            Finding(
                852,
                "warning",
                lock_rel,
                "Stale save-relay pin v1.0.0-rc.2; expected v1.0.0-rc.3 or newer.",
            )
        )
    jni_rel = _first_existing(
        root, ("android/save_relay_jni.c", "android/apk/native/save_relay_jni.c")
    )
    java_rel = _first_existing(
        root,
        (
            "android/apk/java/SaveRelay.java",
            "android/apk/java/org/uncharted/SaveRelay.java",
        ),
    )
    for rel in (jni_rel, java_rel):
        text = _read_text(root, rel)
        if text is None:
            findings.append(Finding(852, "error", rel, f"Missing required relay file: {rel}"))
            continue
        for symbol in ("save_relay_download_game_files", "save_relay_game_files_status"):
            if symbol not in text:
                findings.append(
                    Finding(852, "error", rel, f"Missing required relay export: {symbol}")
                )
    for dead_rel in ("crates/core/src/game_download.rs", "crates/core/src/hub_android.rs"):
        if (root / dead_rel).is_file():
            findings.append(
                Finding(852, "warning", dead_rel, "Legacy Stage 7.04 downloader module still present.")
            )
    return findings


def check_issue_917(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    build_rel = _first_existing(
        root, ("android/build_apks.sh", "android/scripts/build_apks.sh")
    )
    build_text = _read_text(root, build_rel)
    if build_text is None:
        findings.append(Finding(917, "error", build_rel, "Missing android/build_apks.sh."))
    else:
        if "/home/deck/dev/save-relay" in build_text:
            findings.append(
                Finding(
                    917,
                    "error",
                    build_rel,
                    "Hardcoded path /home/deck/dev/save-relay in build_apks.sh.",
                )
            )
        if build_text.count("libadrenotools") > 2:
            findings.append(
                Finding(
                    917,
                    "warning",
                    build_rel,
                    "Duplicate libadrenotools setup in build_apks.sh.",
                )
            )
    bridge_cpp = _read_text(root, "android/save_relay_bridge.cpp")
    save_relay_rs = _read_text(root, "android/apk/src/save_relay.rs")
    if (
        bridge_cpp is not None
        and save_relay_rs is not None
        and "bb_android_save_relay_" in save_relay_rs
        and build_text is not None
        and "save_relay_bridge.cpp" not in build_text
    ):
        findings.append(
            Finding(
                917,
                "warning",
                "android/save_relay_bridge.cpp",
                "save_relay_bridge.cpp is not compiled in android/build_apks.sh.",
            )
        )
    return findings


def check_issue_620(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    cmake_rel = "gpu/CMakeLists.txt"
    cmake_text = _read_text(root, cmake_rel)
    if cmake_text is None:
        findings.append(Finding(620, "error", cmake_rel, "Missing gpu/CMakeLists.txt."))
    else:
        for token in ("VK_KHR_android_surface", "ANativeWindow"):
            if token not in cmake_text:
                findings.append(
                    Finding(620, "error", cmake_rel, f"Missing Android Vulkan target hook: {token}")
                )
    build_rel = _first_existing(
        root, ("android/build_apks.sh", "android/scripts/build_apks.sh")
    )
    build_text = _read_text(root, build_rel)
    if build_text is None:
        findings.append(Finding(620, "error", build_rel, "Missing android/build_apks.sh."))
    else:
        for lib in ("libFEXCore", "libSDL3", "libbbgpu.so"):
            if lib not in build_text:
                findings.append(
                    Finding(620, "error", build_rel, f"Missing arm64-v8a link dependency: {lib}")
                )
    bridge_rel = _first_existing(
        root, ("android/android_bridge.cpp", "android/apk/native/android_bridge.cpp")
    )
    bridge_text = _read_text(root, bridge_rel)
    if bridge_text is not None and "FEXCore" not in bridge_text:
        findings.append(
            Finding(620, "warning", bridge_rel, "Guest ELF/SELF loader and FEXCore wiring missing.")
        )
    return findings


def check_issue_821(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for rel in (
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        "README.md",
        "install.sh",
        "shell.nix",
        "packaging/linux/build_dlss.sh",
    ):
        text = _read_text(root, rel)
        if text is None:
            if rel == ".github/ISSUE_TEMPLATE/bug_report.yml":
                findings.append(Finding(821, "warning", rel, "Missing bug report issue template."))
            continue
        if STALE_UPSTREAM in text:
            findings.append(
                Finding(821, "error", rel, f"Stale upstream repository reference: {STALE_UPSTREAM}")
            )
    return findings


def check_issue_671(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    probe_rel = "src/probe.c"
    probe_text = _read_text(root, probe_rel)
    if probe_text is None:
        findings.append(Finding(671, "error", probe_rel, "Missing src/probe.c."))
    elif LEGACY_PREPARE in probe_text:
        findings.append(
            Finding(
                671,
                "error",
                probe_rel,
                "Legacy prepare script ref; use 'uncharted-universal prepare'.",
            )
        )
    readme_rel = "packaging/windows/README-Uncharted.txt"
    readme_text = _read_text(root, readme_rel)
    if readme_text is None:
        findings.append(Finding(671, "error", readme_rel, "Missing Windows README."))
    elif "1.02" in readme_text and "01.00" not in readme_text:
        findings.append(
            Finding(
                671,
                "error",
                readme_rel,
                "Windows README references 1.02 without SUPPORTED 01.00.",
            )
        )
    return findings


CHECKERS = {
    695: check_issue_695,
    916: check_issue_916,
    852: check_issue_852,
    917: check_issue_917,
    620: check_issue_620,
    821: check_issue_821,
    671: check_issue_671,
}


def audit_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for issue in ISSUES:
        findings.extend(CHECKERS[issue](root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    findings = audit_repo(root)
    error_count = sum(1 for item in findings if item.severity == "error")
    warning_count = sum(1 for item in findings if item.severity == "warning")
    by_issue = {str(issue): 0 for issue in ISSUES}
    for item in findings:
        by_issue[str(item.issue)] = by_issue.get(str(item.issue), 0) + 1
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": [item.to_dict() for item in findings],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 66 Wave 2 auditor")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {WAVE}: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(f"  [#{item['issue']}] {item['severity']}: {item['file']} — {item['message']}")
    return 1 if args.strict and not report["clean"] else 0


if __name__ == "__main__":
    sys.exit(main())
