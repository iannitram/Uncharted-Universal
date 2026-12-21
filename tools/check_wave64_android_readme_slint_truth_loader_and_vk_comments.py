# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (819, 820, 824, 830, 839, 840, 844)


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


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def check_issue_819(root: Path) -> list[Finding]:
    """Check android/README.md inventory parity and android/components.lock.json."""
    findings: list[Finding] = []
    readme = root / "android" / "README.md"
    if not readme.is_file():
        findings.append(
            Finding(
                issue=819,
                severity="error",
                file="android/README.md",
                message="Missing android/README.md inventory documentation.",
            )
        )
        return findings

    text = _read_text(readme)
    required_items: tuple[tuple[str, str], ...] = (
        (r"save-relay", "save-relay pin in android/components.lock.json"),
        (r"components\.lock\.json", "android/components.lock.json reference"),
        (r"android/apk/", "android/apk/ per-game APK workspace"),
        (r"\bu1\b", "u1 game variant in android/apk/"),
        (r"\bu2\b", "u2 game variant in android/apk/"),
        (r"\bu3\b", "u3 game variant in android/apk/"),
        (r"build_apks\.sh", "build_apks.sh script"),
        (r"stage_dropbox_game\.sh", "stage_dropbox_game.sh script"),
        (r"driver_loader", "driver_loader native bridge"),
        (r"fex_bridge", "fex_bridge native bridge"),
        (r"save_relay_jni", "save_relay_jni native bridge"),
        (r"save_relay_bridge", "save_relay_bridge retirement/boundary note"),
        (r"test_save_relay_bridge\.cpp", "test_save_relay_bridge.cpp host test"),
        (r"test_save_relay_real\.cpp", "test_save_relay_real.cpp host test"),
    )
    for pattern, label in required_items:
        if not re.search(pattern, text):
            findings.append(
                Finding(
                    issue=819,
                    severity="error",
                    file="android/README.md",
                    message=f"Missing required inventory entry: {label}.",
                )
            )

    lock_path = root / "android" / "components.lock.json"
    if lock_path.is_file():
        lock_text = _read_text(lock_path)
        if '"save-relay"' not in lock_text:
            findings.append(
                Finding(
                    issue=819,
                    severity="error",
                    file="android/components.lock.json",
                    message='Missing "save-relay" entry in android/components.lock.json.',
                )
            )
    return findings


def check_issue_820(root: Path) -> list[Finding]:
    """Check android/apk/README.md, Cargo.toml, and ROADMAP.md for native Java/JNI truth."""
    findings: list[Finding] = []
    apk_readme = root / "android" / "apk" / "README.md"
    if not apk_readme.is_file():
        findings.append(
            Finding(
                issue=820,
                severity="error",
                file="android/apk/README.md",
                message="Missing android/apk/README.md.",
            )
        )
    else:
        text = _read_text(apk_readme)
        if re.search(r"slint::android::init|\bslint\b", text, re.IGNORECASE):
            findings.append(
                Finding(
                    issue=820,
                    severity="error",
                    file="android/apk/README.md",
                    message="Stale Slint claim found; Android UI uses native Java/JNI.",
                )
            )
        if re.search(r"Stages\s+7\.04\s*[–-]\s*7\.06", text):
            findings.append(
                Finding(
                    issue=820,
                    severity="error",
                    file="android/apk/README.md",
                    message='Stale future-tense "Stages 7.04–7.06" placeholder prose remains.',
                )
            )
        required_surface = (
            "Home.java",
            "Screen.java",
            "android_bridge.cpp",
            "save_relay_jni.c",
            "src/display.rs",
            "src/save_relay.rs",
            "res/",
        )
        for token in required_surface:
            if token not in text:
                findings.append(
                    Finding(
                        issue=820,
                        severity="error",
                        file="android/apk/README.md",
                        message=f"Missing shipped native Java/JNI surface item: {token}.",
                    )
                )

    cargo = root / "android" / "apk" / "Cargo.toml"
    if cargo.is_file():
        cargo_text = _read_text(cargo)
        if re.search(r"^\s*slint[\s=_-]", cargo_text, re.MULTILINE | re.IGNORECASE):
            findings.append(
                Finding(
                    issue=820,
                    severity="error",
                    file="android/apk/Cargo.toml",
                    message="Unexpected slint dependency in android/apk/Cargo.toml.",
                )
            )

    roadmap = root / "ROADMAP.md"
    if roadmap.is_file():
        roadmap_text = _read_text(roadmap)
        if "slint::android::init" in roadmap_text:
            findings.append(
                Finding(
                    issue=820,
                    severity="error",
                    file="ROADMAP.md",
                    message="Stale slint::android::init Android UI claim in ROADMAP.md.",
                )
            )
    return findings


def check_issue_824(root: Path) -> list[Finding]:
    """Check crates/core/src/{patches.rs,link.rs} cite crates/runtime::loader."""
    findings: list[Finding] = []
    targets = (
        ("crates/core/src/patches.rs", "BBPATCH2", True),
        ("crates/core/src/link.rs", "BBPROBE5", False),
    )
    for rel_path, format_tag, needs_max_bytes in targets:
        path = root / rel_path
        if not path.is_file():
            findings.append(
                Finding(
                    issue=824,
                    severity="error",
                    file=rel_path,
                    message=f"Missing {rel_path}.",
                )
            )
            continue
        text = _read_text(path)
        has_runtime = bool(
            re.search(r"crates/runtime|runtime::loader|loader/patches\.rs", text)
        )
        if not has_runtime:
            findings.append(
                Finding(
                    issue=824,
                    severity="error",
                    file=rel_path,
                    message=f"{format_tag} doc comments must cite crates/runtime (runtime::loader / loader/patches.rs).",
                )
            )
        if "src/probe.c" in text and not has_runtime:
            findings.append(
                Finding(
                    issue=824,
                    severity="error",
                    file=rel_path,
                    message=f"{format_tag} doc comments cite only legacy src/probe.c.",
                )
            )
        if needs_max_bytes and not re.search(r"MAX_PATCH_BYTES\s*=\s*4096", text):
            findings.append(
                Finding(
                    issue=824,
                    severity="error",
                    file=rel_path,
                    message="Missing MAX_PATCH_BYTES = 4096 attribution in patches.rs.",
                )
            )
    return findings


def check_issue_830(root: Path) -> list[Finding]:
    """Check crates/runtime docstrings and STOP messages for deleted Python/C references."""
    findings: list[Finding] = []
    files = (
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/display.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/time.rs",
    )
    stale_patterns: tuple[tuple[str, str], ...] = (
        (r"\brun\.py\b", "deleted run.py"),
        (r"scripts/trophies\.py", "deleted scripts/trophies.py"),
        (r"scripts/mods\.py", "deleted scripts/mods.py"),
        (r"\bruntime_thread\.c\b", "deleted runtime_thread.c"),
        (r"\bcompat_win\.c\b", "deleted compat_win.c"),
        (
            r"(thread|errno)\s+(is|are)?\s*not\s+yet\s+in\s+Rust",
            "stale claim that thread or errno is not yet in Rust",
        ),
    )
    for rel_path in files:
        path = root / rel_path
        if not path.is_file():
            continue
        text = _read_text(path)
        for pattern, desc in stale_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                findings.append(
                    Finding(
                        issue=830,
                        severity="error",
                        file=rel_path,
                        message=f"Stale reference to {desc}.",
                    )
                )
        if rel_path.endswith("services.rs"):
            if re.search(r"STOP[^\n]*(run\.py|runtime_thread\.c|compat_win\.c|not yet in Rust)", text, re.IGNORECASE):
                findings.append(
                    Finding(
                        issue=830,
                        severity="error",
                        file=rel_path,
                        message="Stale STOP diagnostic message in services.rs.",
                    )
                )
    return findings


def check_issue_839(root: Path) -> list[Finding]:
    """Check gpu/CMakeLists.txt trophy ownership and bbnet exclusions."""
    findings: list[Finding] = []
    cmake = root / "gpu" / "CMakeLists.txt"
    if not cmake.is_file():
        findings.append(
            Finding(
                issue=839,
                severity="error",
                file="gpu/CMakeLists.txt",
                message="Missing gpu/CMakeLists.txt.",
            )
        )
        return findings

    text = _read_text(cmake)
    if re.search(r"troph(y|ies)\s+(stay|remain)s?\s+in\s+(the\s+)?C\s+runtime", text, re.IGNORECASE):
        findings.append(
            Finding(
                issue=839,
                severity="error",
                file="gpu/CMakeLists.txt",
                message="Stale claim that trophies stay in C runtime.",
            )
        )
    if "crates/runtime/src/trophy.rs" not in text:
        findings.append(
            Finding(
                issue=839,
                severity="error",
                file="gpu/CMakeLists.txt",
                message="Must attribute trophy handling to crates/runtime/src/trophy.rs.",
            )
        )
    for excluded in ("np_trophy.cpp", "trophy_ui.cpp"):
        if excluded not in text:
            findings.append(
                Finding(
                    issue=839,
                    severity="error",
                    file="gpu/CMakeLists.txt",
                    message=f"Missing explicit bbnet exclusion note for {excluded}.",
                )
            )

    doc_ok = False
    for doc_rel in ("docs/code-map.md", "docs/wave-trains-status.md"):
        doc_path = root / doc_rel
        if doc_path.is_file():
            doc_text = _read_text(doc_path)
            if (
                "crates/runtime/src/trophy.rs" in doc_text
                and "np_trophy.cpp" in doc_text
                and "trophy_ui.cpp" in doc_text
            ):
                doc_ok = True
                break
    if not doc_ok:
        findings.append(
            Finding(
                issue=839,
                severity="error",
                file="docs/code-map.md",
                message="Missing matching trophy/bbnet exclusion note in docs/code-map.md or docs/wave-trains-status.md.",
            )
        )
    return findings


def check_issue_840(root: Path) -> list[Finding]:
    """Check gpu/shadps4/common/path_util.cpp #646 first-use BuildUserPaths() comment."""
    findings: list[Finding] = []
    rel_path = "gpu/shadps4/common/path_util.cpp"
    path = root / rel_path
    if not path.is_file():
        findings.append(
            Finding(
                issue=840,
                severity="error",
                file=rel_path,
                message=f"Missing {rel_path}.",
            )
        )
        return findings

    text = _read_text(path)
    if re.search(r"pre-`?main`?", text, re.IGNORECASE) or re.search(r"\brun\.py\b", text):
        findings.append(
            Finding(
                issue=840,
                severity="error",
                file=rel_path,
                message="Stale pre-main or run.py BB_GPU_USER_DIR comment remains.",
            )
        )
    if not ("BuildUserPaths()" in text and "bbgpu_init" in text and "#646" in text):
        findings.append(
            Finding(
                issue=840,
                severity="error",
                file=rel_path,
                message="Must document first-use BuildUserPaths() / bbgpu_init lazy initialization (#646).",
            )
        )
    return findings


def check_issue_844(root: Path) -> list[Finding]:
    """Check Vulkan env default attribution to crates/core/src/run_env.rs."""
    findings: list[Finding] = []
    targets = (
        ("gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", "BB_JITTER_PS"),
        ("gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "BB_COPY64_EOP_READBACK"),
        ("gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "BB_TINY_READBACK"),
    )
    for rel_path, env_var in targets:
        path = root / rel_path
        if not path.is_file():
            findings.append(
                Finding(
                    issue=844,
                    severity="error",
                    file=rel_path,
                    message=f"Missing {rel_path}.",
                )
            )
            continue
        text = _read_text(path)
        if re.search(r"\brun\.py\b", text):
            findings.append(
                Finding(
                    issue=844,
                    severity="error",
                    file=rel_path,
                    message=f"Stale run.py reference found in {rel_path}.",
                )
            )
        if "crates/core/src/run_env.rs" not in text:
            findings.append(
                Finding(
                    issue=844,
                    severity="error",
                    file=rel_path,
                    message=f"Must attribute {env_var} default to crates/core/src/run_env.rs.",
                )
            )
    return findings


_CHECKS = {
    819: check_issue_819,
    820: check_issue_820,
    824: check_issue_824,
    830: check_issue_830,
    839: check_issue_839,
    840: check_issue_840,
    844: check_issue_844,
}


def audit_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for issue in ISSUES:
        findings.extend(_CHECKS[issue](root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    findings = audit_repo(root)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    by_issue = {str(issue): sum(1 for f in findings if f.issue == issue) for issue in ISSUES}
    return {
        "wave": 64,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": [f.to_dict() for f in findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 64 Wave 2 auditor for Android doc truth, loader attribution, and Vulkan comments."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any findings (including warnings) exist.",
    )
    args = parser.parse_args(argv)
    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"Wave 64 (Wave 2) audit: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            assert isinstance(item, dict)
            print(f"  [#{item['issue']}] {item['severity']}: {item['file']} - {item['message']}")
    if args.strict:
        return 1 if report["total_findings"] else 0
    return 1 if report["error_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
