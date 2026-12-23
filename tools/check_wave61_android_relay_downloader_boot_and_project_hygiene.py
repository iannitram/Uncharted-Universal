# Teaching guide — What it does: Audits Wave 5 (Wave 61) Android Save Relay downloader, boot wiring, repo hygiene, and governance invariants.
# How it fits: Provides stdlib-only static drift checks for issues #916, #852, #917, #620, #821, #671, and #23 in Wave Train 31.
# What to read next: docs/wave61-apple-arm64-ios-static-android-relay-boot-and-governance-plan.md and tests/test_wave61_android_relay_downloader_boot_and_project_hygiene.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Iterable

ISSUES: tuple[int, ...] = (916, 852, 917, 620, 821, 671, 23)


@dataclass(frozen=True)
class Finding:
    """Single static-audit finding for a Wave 61 Wave 5 issue."""

    issue: int
    code: str
    path: str
    message: str


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _rel(repo_root: Path, path: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def _iter_files(repo_root: Path) -> list[Path]:
    if not repo_root.exists():
        return []
    return [p for p in sorted(repo_root.rglob("*")) if p.is_file()]


def _find_by_suffix(repo_root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for p in _iter_files(repo_root):
        rel = _rel(repo_root, p)
        if any(rel.endswith(suf) for suf in suffixes):
            out.append(p)
    return out


def check_issue_916(repo_root: Path) -> list[Finding]:
    """Check Android triple-stack downloader redundancy and Vulkan driver wiring."""
    findings: list[Finding] = []
    downloader_layers: list[str] = []
    for path in _find_by_suffix(repo_root, ("GameDownload.java", "DropboxAuth.java")):
        text = _read_text(path)
        if "games/u1/.installed" in text or "DropboxAuth" in text or "HttpURLConnection" in text:
            downloader_layers.append(_rel(repo_root, path))

    rs_dl = repo_root / "crates/core/src/game_download.rs"
    if rs_dl.exists():
        downloader_layers.append("crates/core/src/game_download.rs")

    for path in _find_by_suffix(repo_root, (".java", ".rs", ".cpp")):
        text = _read_text(path)
        rel = _rel(repo_root, path)
        if "Stage704DownloadState" in text or "CBridgeGameFilesBackend" in text:
            findings.append(
                Finding(
                    issue=916,
                    code="ANDROID_DEAD_STAGE704_BACKEND",
                    path=rel,
                    message="Dead Stage704DownloadState / CBridgeGameFilesBackend remains in tree.",
                )
            )
            if rel not in downloader_layers:
                downloader_layers.append(rel)

    if len(downloader_layers) >= 2:
        findings.append(
            Finding(
                issue=916,
                code="ANDROID_TRIPLE_STACK_DOWNLOADER",
                path=",".join(downloader_layers),
                message=f"Redundant Android downloader stacks coexist: {', '.join(downloader_layers)}.",
            )
        )

    for path in _find_by_suffix(repo_root, ("GameDownloadJob.java",)):
        text = _read_text(path)
        if "JOB_ID = 704" in text or "JOB_ID=704" in text:
            findings.append(
                Finding(
                    issue=916,
                    code="ANDROID_DEAD_GAME_DOWNLOAD_JOB",
                    path=_rel(repo_root, path),
                    message="Dead GameDownloadJob.java (JOB_ID = 704) is still present.",
                )
            )

    for path in _find_by_suffix(repo_root, ("Relay.java",)):
        text = _read_text(path)
        if "pushSaves" in text and "nativePushSaves" not in text and "bb_android_save_relay" not in text:
            findings.append(
                Finding(
                    issue=916,
                    code="ANDROID_UNWIRED_PUSH_SAVES",
                    path=_rel(repo_root, path),
                    message="Relay.pushSaves is not wired to nativePushSaves / bb_android_save_relay.",
                )
            )

    bridge = repo_root / "android/apk/native/android_bridge.cpp"
    if bridge.exists():
        text = _read_text(bridge)
        if "bb_android_open_vulkan_driver" not in text:
            findings.append(
                Finding(
                    issue=916,
                    code="ANDROID_BYPASSED_VULKAN_DRIVER_HOOK",
                    path="android/apk/native/android_bridge.cpp",
                    message="android_bridge.cpp does not call bb_android_open_vulkan_driver.",
                )
            )
    return findings


def check_issue_852(repo_root: Path) -> list[Finding]:
    """Check Stage 7.04 Save Relay transport compliance (v1.0.0-rc.3)."""
    findings: list[Finding] = []
    for path in _find_by_suffix(repo_root, ("GameDownload.java",)):
        text = _read_text(path)
        has_http = "HttpURLConnection" in text
        has_ffi = (
            "save_relay_download_game_files" in text
            and "save_relay_game_files_status" in text
        )
        if has_http and not has_ffi:
            findings.append(
                Finding(
                    issue=852,
                    code="STAGE704_CUSTOM_JAVA_HTTP",
                    path=_rel(repo_root, path),
                    message=(
                        "GameDownload.java uses custom HttpURLConnection instead of "
                        "save_relay_download_game_files / save_relay_game_files_status JNI FFI."
                    ),
                )
            )

    for path in _find_by_suffix(repo_root, (".java", ".rs", ".cpp")):
        text = _read_text(path)
        if "CBridgeGameFilesBackend" in text:
            findings.append(
                Finding(
                    issue=852,
                    code="STAGE704_ORPHANED_CBRIDGE",
                    path=_rel(repo_root, path),
                    message="Orphaned CBridgeGameFilesBackend violates save-relay#305/#324 ruling.",
                )
            )

    lock = repo_root / "android/components.lock.json"
    if lock.exists():
        text = _read_text(lock)
        if "v1.0.0-rc.3" not in text:
            findings.append(
                Finding(
                    issue=852,
                    code="ANDROID_LOCK_VERSION_DRIFT",
                    path="android/components.lock.json",
                    message="android/components.lock.json does not pin Save Relay to v1.0.0-rc.3.",
                )
            )
    return findings


def check_issue_917(repo_root: Path) -> list[Finding]:
    """Check Android Save Relay bridge and 4x manifest deduplication."""
    findings: list[Finding] = []
    dup_bridge = repo_root / "android/save_relay_bridge.cpp"
    rs_bridge = repo_root / "android/apk/src/save_relay.rs"
    if dup_bridge.exists() and rs_bridge.exists():
        findings.append(
            Finding(
                issue=917,
                code="ANDROID_DUP_SAVE_RELAY_BRIDGE",
                path="android/save_relay_bridge.cpp",
                message="Uncompiled duplicate android/save_relay_bridge.cpp coexists with android/apk/src/save_relay.rs.",
            )
        )

    manifest_files = ("GameInfo.java", "save_relay_bridge.cpp", "save_relay.rs", "game.rs")
    hardcoded_hits: list[str] = []
    for suf in manifest_files:
        for path in _find_by_suffix(repo_root, (suf,)):
            text = _read_text(path)
            uses_single_source = "packaging/save-relay/uncharted-" in text
            has_hardcoded = bool(re.search(r"uncharted-[123]\.json", text)) and not uses_single_source
            if has_hardcoded or (uses_single_source is False and "manifest" in text.lower() and "uncharted" in text.lower()):
                hardcoded_hits.append(_rel(repo_root, path))
    if len(hardcoded_hits) >= 2:
        findings.append(
            Finding(
                issue=917,
                code="ANDROID_DUP_SAVE_RELAY_MANIFESTS",
                path=",".join(hardcoded_hits),
                message=(
                    f"Hardcoded Save Relay manifests duplicated across {len(hardcoded_hits)} files "
                    "instead of single-source packaging/save-relay/uncharted-{1,2,3}.json."
                ),
            )
        )

    build_sh = repo_root / "android/scripts/build_apks.sh"
    if build_sh.exists():
        text = _read_text(build_sh)
        if "/home/deck/dev/save-relay" in text:
            findings.append(
                Finding(
                    issue=917,
                    code="ANDROID_HARDCODED_DECK_PATH",
                    path="android/scripts/build_apks.sh",
                    message="build_apks.sh hardcodes /home/deck/dev/save-relay instead of an env var.",
                )
            )

    cmake_hits: list[str] = []
    for path in _find_by_suffix(repo_root, ("CMakeLists.txt",)):
        text = _read_text(path)
        if "add_subdirectory" in text and "adrenotools" in text:
            cmake_hits.append(_rel(repo_root, path))
    if len(cmake_hits) >= 2:
        findings.append(
            Finding(
                issue=917,
                code="ANDROID_DUP_ADRENOTOOLS_CMAKE",
                path=",".join(cmake_hits),
                message=f"Duplicated libadrenotools CMake logic across {len(cmake_hits)} files.",
            )
        )
    return findings


def check_issue_620(repo_root: Path) -> list[Finding]:
    """Check Stage 7.09 Android full game boot linking and dispatch."""
    findings: list[Finding] = []
    build_sh = repo_root / "android/scripts/build_apks.sh"
    bridge = repo_root / "android/apk/native/android_bridge.cpp"

    if build_sh.exists():
        text = _read_text(build_sh)
        for req in ("libbbgpu.so", "libFEXCore", "libSDL3", "arm64-v8a"):
            if req not in text:
                findings.append(
                    Finding(
                        issue=620,
                        code="ANDROID_BOOT_MISSING_LINK_TARGET",
                        path="android/scripts/build_apks.sh",
                        message=f"build_apks.sh is missing {req} for Stage 7.09 full game boot.",
                    )
                )

    if bridge.exists():
        text = _read_text(bridge)
        for req in ("VK_KHR_android_surface", "ANativeWindow"):
            if req not in text:
                findings.append(
                    Finding(
                        issue=620,
                        code="ANDROID_BOOT_MISSING_SURFACE_HOOK",
                        path="android/apk/native/android_bridge.cpp",
                        message=f"android_bridge.cpp is missing {req} surface wiring.",
                    )
                )
        if "game_files_present" in text and "smoke_probe_only" in text:
            findings.append(
                Finding(
                    issue=620,
                    code="ANDROID_BOOT_SMOKE_ONLY",
                    path="android/apk/native/android_bridge.cpp",
                    message="android_bridge.cpp stops at synthetic smoke probe instead of real ELF/SELF + PRX + NID HLE dispatch.",
                )
            )
        if "game_files_present" in text and not all(
            tok in text for tok in ("PRX", "NID")
        ):
            findings.append(
                Finding(
                    issue=620,
                    code="ANDROID_BOOT_MISSING_HLE_DISPATCH",
                    path="android/apk/native/android_bridge.cpp",
                    message="android_bridge.cpp lacks PS4 ELF/SELF + PRX + NID HLE dispatch when game_files_present=1.",
                )
            )
    return findings


def check_issue_821(repo_root: Path) -> list[Finding]:
    """Check repository and bug-report template hygiene."""
    findings: list[Finding] = []
    bug_yml = repo_root / ".github/ISSUE_TEMPLATE/bug_report.yml"
    if bug_yml.exists():
        text = _read_text(bug_yml)
        if "spacepepperoni" in text:
            findings.append(
                Finding(
                    issue=821,
                    code="HYGIENE_STALE_OWNER_IN_TEMPLATE",
                    path=".github/ISSUE_TEMPLATE/bug_report.yml",
                    message="bug_report.yml references stale owner spacepepperoni.",
                )
            )
        if "Copy log for GitHub" in text:
            findings.append(
                Finding(
                    issue=821,
                    code="HYGIENE_DELETED_LAUNCHER_REF",
                    path=".github/ISSUE_TEMPLATE/bug_report.yml",
                    message="bug_report.yml references removed Python launcher 'Advanced -> Copy log for GitHub'.",
                )
            )

    for rel in ("README.md", "install.sh"):
        p = repo_root / rel
        if not p.exists():
            continue
        text = _read_text(p)
        if "spacepepperoni/uncharted_Linux" in text:
            findings.append(
                Finding(
                    issue=821,
                    code="HYGIENE_STALE_REPO_URL",
                    path=rel,
                    message=f"{rel} references stale spacepepperoni/uncharted_Linux repository.",
                )
            )
        if rel == "install.sh" and "--report" in text and "case" not in text and "report)" not in text:
            findings.append(
                Finding(
                    issue=821,
                    code="HYGIENE_UNHANDLED_REPORT_FLAG",
                    path=rel,
                    message="install.sh documents or mentions --report without handling it.",
                )
            )

    shell_nix = repo_root / "shell.nix"
    if shell_nix.exists() and "native_probe/" in _read_text(shell_nix):
        findings.append(
            Finding(
                issue=821,
                code="HYGIENE_DELETED_NATIVE_PROBE",
                path="shell.nix",
                message="shell.nix references deleted native_probe/ directory.",
            )
        )

    dlss_sh = repo_root / "packaging/linux/build_dlss.sh"
    if dlss_sh.exists() and "launcher/uncharted_launcher.py" in _read_text(dlss_sh):
        findings.append(
            Finding(
                issue=821,
                code="HYGIENE_DELETED_PY_LAUNCHER",
                path="packaging/linux/build_dlss.sh",
                message="build_dlss.sh references deleted launcher/uncharted_launcher.py.",
            )
        )
    return findings


def check_issue_671(repo_root: Path) -> list[Finding]:
    """Check prepare file count (install.json) and documentation truth."""
    findings: list[Finding] = []
    for path in _find_by_suffix(repo_root, ("prepare.rs",)):
        text = _read_text(path)
        rel = _rel(repo_root, path)
        if re.search(r"(?:u1|uncharted.?1).{0,40}\b8\s*files?\b", text, re.IGNORECASE) or (
            "install.json" not in text and "prepared" in text.lower()
        ):
            findings.append(
                Finding(
                    issue=671,
                    code="PREPARE_WRONG_FILE_COUNT_U1",
                    path=rel,
                    message="prepare.rs omits install.json from prepared-file count (8 instead of 9 on U1 / 6 instead of 7 on U2/U3).",
                )
            )
        if re.search(r"(?:u2|u3|uncharted.?[23]).{0,40}\b6\s*files?\b", text, re.IGNORECASE):
            findings.append(
                Finding(
                    issue=671,
                    code="PREPARE_WRONG_FILE_COUNT_U23",
                    path=rel,
                    message="prepare.rs prints 6 instead of 7 prepared files on U2/U3.",
                )
            )

    probe_c = repo_root / "src/probe.c"
    if probe_c.exists() and "prepare.py" in _read_text(probe_c):
        findings.append(
            Finding(
                issue=671,
                code="PROBE_STALE_PREPARE_PY",
                path="src/probe.c",
                message="src/probe.c references deleted prepare.py instead of 'uncharted-universal prepare'.",
            )
        )

    win_readme = repo_root / "packaging/windows/README-Uncharted.txt"
    if win_readme.exists():
        text = _read_text(win_readme)
        if "1.02" in text and "raw mouse" in text.lower():
            findings.append(
                Finding(
                    issue=671,
                    code="WIN_README_BAD_102_CLAIM",
                    path="packaging/windows/README-Uncharted.txt",
                    message="README-Uncharted.txt claims raw mouse requires unsupported 1.02 update folder (01.00 only).",
                )
            )
    return findings


def check_issue_23(repo_root: Path) -> list[Finding]:
    """Check standing Goals & rules invariants across repository files."""
    findings: list[Finding] = []
    title_id_re = re.compile("CU" + "SA" + r"\d{5}")
    dump_root_tok = "dvdroot_" + "ps4"
    for path in _iter_files(repo_root):
        rel = _rel(repo_root, path)
        if path.suffix.lower() not in (".md", ".rs", ".c", ".cpp", ".h", ".py", ".java", ".sh", ".yml", ".yaml", ".txt", ".json"):
            continue
        text = _read_text(path)
        if title_id_re.search(text):
            findings.append(
                Finding(
                    issue=23,
                    code="RULE_FORBIDDEN_TITLE_ID",
                    path=rel,
                    message="Forbidden raw 5-digit title ID token detected.",
                )
            )
        if dump_root_tok in text:
            findings.append(
                Finding(
                    issue=23,
                    code="RULE_FORBIDDEN_DUMP_ROOT",
                    path=rel,
                    message="Forbidden legacy dump root directory token detected.",
                )
            )
        if rel.endswith((".rs", ".c", ".cpp", ".py")) and re.search(
            r"SPDX-License-Identifier:\s*(?:MIT|Apache-2\.0)", text
        ):
            findings.append(
                Finding(
                    issue=23,
                    code="RULE_LICENSE_BLEED",
                    path=rel,
                    message="MIT/Apache-2.0 license header detected in GPL-2.0-only authored file.",
                )
            )
        if rel.endswith(".md"):
            for m in re.finditer(r"(\d+)\s*W\b", text):
                watts = int(m.group(1))
                if "phoenix" in text.lower() and watts > 20:
                    findings.append(
                        Finding(
                            issue=23,
                            code="RULE_POWER_BUDGET_EXCEEDED",
                            path=rel,
                            message=f"Phoenix handheld power budget claim {watts}W exceeds 20W ceiling.",
                        )
                    )
            if re.search(r"\b(?:120\s*FPS|uncapped\s*FPS)\b", text, re.IGNORECASE):
                findings.append(
                    Finding(
                        issue=23,
                        code="RULE_FPS_CEILING_EXCEEDED",
                        path=rel,
                        message="Design target exceeds 60 FPS ceiling (120 FPS / uncapped FPS).",
                    )
                )
            if "benchmark" in rel.lower() or "power" in rel.lower():
                if re.search(r"\b\d+(?:\.\d+)?\s*(?:W|FPS|ms)\b", text) and not (
                    "measured" in text.lower() and "read" in text.lower()
                ):
                    findings.append(
                        Finding(
                            issue=23,
                            code="RULE_UNLABELED_METRICS",
                            path=rel,
                            message="Benchmark/power report contains metrics without explicit 'measured' vs 'read' labels.",
                        )
                    )
    return findings


_CHECKS = {
    916: check_issue_916,
    852: check_issue_852,
    917: check_issue_917,
    620: check_issue_620,
    821: check_issue_821,
    671: check_issue_671,
    23: check_issue_23,
}


def audit_repo(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    """Run selected Wave 5 checks against ``repo_root``."""
    selected = tuple(ISSUES) if issues is None else tuple(issues)
    out: list[Finding] = []
    for issue in selected:
        fn = _CHECKS.get(issue)
        if fn is None:
            raise ValueError(f"Unsupported issue number for Wave 5 auditor: {issue}")
        out.extend(fn(repo_root))
    return out


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    return tuple(int(tok.strip().lstrip("#")) for tok in raw.split(",") if tok.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 61 Wave 5 auditor (#916, #852, #917, #620, #821, #671, #23)"
    )
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--issues", type=str, default=None, help="Comma-separated issue numbers")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is reported")
    args = parser.parse_args(argv)

    selected = _parse_issues(args.issues)
    findings = audit_repo(args.repo_root, issues=selected)

    if args.json:
        print(
            json.dumps(
                {
                    "issues": list(selected),
                    "count": len(findings),
                    "findings": [asdict(f) for f in findings],
                },
                indent=2,
            )
        )
    else:
        for f in findings:
            print(f"[#{f.issue}] {f.code} {f.path}: {f.message}")
        if not findings:
            print(f"OK: 0 findings across issues {selected}")

    if args.strict and findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
