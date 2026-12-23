# Teaching guide — What it does: Audit Wave 53 Android triple-stack downloader, save-relay v1.0.0-rc.3 isolation, Stage 7.09 boot, Stage 7.08 dual driver, and Stage 7.06 insets/hotplug.
# How it fits: Wave 53 / Wave Train 23 checker for issues #916, #852, #917, #1148, #250, #620, #536, #853 (GPL-2.0-only, pure Python stdlib).
# What to read next: docs/wave53-android-3app-boot-and-gpu-movie-vram-plan.md and tests/test_wave53_android_3app_relay_and_full_boot.py

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 53
ISSUES = [916, 852, 917, 1148, 250, 620, 536, 853]
CHECKER_ISSUES = ISSUES


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _line_of_match(text: str, pattern: str, flags: int = 0) -> int:
    match = re.search(pattern, text, flags)
    if not match:
        return 1
    return text.count("\n", 0, match.start()) + 1


def _finding(code: str, file_rel: str, line: int, message: str) -> dict[str, Any]:
    return {
        "code": code,
        "file": file_rel,
        "line": max(1, int(line)),
        "message": message,
    }


def _check_result(check_id: str, issue: int, findings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def check_android_downloader_and_dead_job_cleanup(repo_root: Path) -> dict[str, Any]:
    """Audit Java Dropbox downloader, dead GameDownloadJob, and Vulkan driver-loader bypass."""
    findings: list[dict[str, Any]] = []

    game_dl_rel = "android/apk/java/org/uncharted/universal/GameDownload.java"
    game_dl_path = repo_root / game_dl_rel
    if game_dl_path.is_file():
        text = _read_text(game_dl_path)
        if "content.dropboxapi.com/2/files/download" in text:
            findings.append(
                _finding(
                    "ANDROID_CUSTOM_JAVA_DROPBOX_DOWNLOADER",
                    game_dl_rel,
                    _line_of_match(text, r"content\.dropboxapi\.com/2/files/download"),
                    "GameDownload.java calls content.dropboxapi.com/2/files/download directly instead of save-relay JNI (#852).",
                )
            )
        if "JOB_ID = 704" in text or re.search(r"\bJOB_ID\s*=\s*704\b", text):
            findings.append(
                _finding(
                    "ANDROID_DEAD_GAME_DOWNLOAD_JOB_PRESENT",
                    game_dl_rel,
                    _line_of_match(text, r"\bJOB_ID\s*=\s*704\b"),
                    "GameDownload.java retains dead JOB_ID = 704 reference (#916).",
                )
            )

    dead_job_rel = "android/apk/java/org/uncharted/universal/GameDownloadJob.java"
    dead_job_path = repo_root / dead_job_rel
    if dead_job_path.is_file():
        text = _read_text(dead_job_path)
        line = _line_of_match(text, r"\bJOB_ID\s*=\s*704\b") if "704" in text else 1
        findings.append(
            _finding(
                "ANDROID_DEAD_GAME_DOWNLOAD_JOB_PRESENT",
                dead_job_rel,
                line,
                "Dead GameDownloadJob.java (JOB_ID = 704) is still present (#916).",
            )
        )

    bridge_rel = "android/apk/native/android_bridge.cpp"
    bridge_path = repo_root / bridge_rel
    if bridge_path.is_file():
        text = _read_text(bridge_path)
        if re.search(r'dlopen\(\s*"libvulkan\.so', text) and "bb_android_open_vulkan_driver" not in text:
            findings.append(
                _finding(
                    "ANDROID_BRIDGE_BYPASSES_DRIVER_LOADER",
                    bridge_rel,
                    _line_of_match(text, r'dlopen\(\s*"libvulkan\.so'),
                    "android_bridge.cpp calls dlopen(\"libvulkan.so\" directly without bb_android_open_vulkan_driver (#916).",
                )
            )

    return _check_result("check_android_downloader_and_dead_job_cleanup", 916, findings)


def check_save_relay_rc3_3app_isolation_and_bridge_hygiene(repo_root: Path) -> dict[str, Any]:
    """Audit save-relay v1.0.0-rc.3 pin, deck paths, orphan bridge, and universal-libs dependency."""
    findings: list[dict[str, Any]] = []

    licenses_rel = "android/LICENSES.md"
    licenses_path = repo_root / licenses_rel
    if licenses_path.is_file():
        text = _read_text(licenses_path)
        if "v1.0.0-rc.2" in text:
            findings.append(
                _finding(
                    "ANDROID_LICENSES_STALE_RC2_PIN",
                    licenses_rel,
                    _line_of_match(text, r"v1\.0\.0-rc\.2"),
                    "android/LICENSES.md still references stale save-relay v1.0.0-rc.2 instead of v1.0.0-rc.3 (#917/#1148).",
                )
            )

    build_apks_rel = "android/scripts/build_apks.sh"
    build_apks_path = repo_root / build_apks_rel
    build_apks_text = _read_text(build_apks_path) if build_apks_path.is_file() else ""
    if build_apks_text and "/home/deck/dev/save-relay" in build_apks_text:
        findings.append(
            _finding(
                "ANDROID_HARDCODED_DECK_RELAY_PATH",
                build_apks_rel,
                _line_of_match(build_apks_text, r"/home/deck/dev/save-relay"),
                "build_apks.sh hardcodes /home/deck/dev/save-relay (#917).",
            )
        )

    cmake_rel = "gpu/CMakeLists.txt"
    cmake_path = repo_root / cmake_rel
    cmake_text = _read_text(cmake_path) if cmake_path.is_file() else ""

    bridge_rel = "android/save_relay_bridge.cpp"
    bridge_path = repo_root / bridge_rel
    if bridge_path.is_file():
        referenced_in_build = "save_relay_bridge.cpp" in build_apks_text
        referenced_in_cmake = "save_relay_bridge.cpp" in cmake_text
        if not referenced_in_build and not referenced_in_cmake:
            findings.append(
                _finding(
                    "UNCOMPILED_SAVE_RELAY_BRIDGE_ORPHAN",
                    bridge_rel,
                    1,
                    "android/save_relay_bridge.cpp exists on disk but is unreferenced in build_apks.sh and gpu/CMakeLists.txt (#917/#250).",
                )
            )

    cargo_rel = "Cargo.toml"
    cargo_path = repo_root / cargo_rel
    if cargo_path.is_file():
        text = _read_text(cargo_path)
        if re.search(r'(?m)^\s*universal-libs\s*=', text) or re.search(
            r'package\s*=\s*"universal-libs"', text
        ):
            findings.append(
                _finding(
                    "FORBIDDEN_UNIVERSAL_LIBS_DEPENDENCY",
                    cargo_rel,
                    _line_of_match(text, r"universal-libs"),
                    "Cargo.toml declares a forbidden hard dependency on universal-libs (#1148).",
                )
            )

    return _check_result("check_save_relay_rc3_3app_isolation_and_bridge_hygiene", 1148, findings)


def check_android_709_full_boot_and_708_dual_driver(repo_root: Path) -> dict[str, Any]:
    """Audit Stage 7.09 libbbgpu/libFEXCore boot handoff and Stage 7.08 Mali 0x13B5 dual driver."""
    findings: list[dict[str, Any]] = []

    build_apks_rel = "android/scripts/build_apks.sh"
    build_apks_path = repo_root / build_apks_rel
    if build_apks_path.is_file():
        text = _read_text(build_apks_path)
        if "libbbgpu.so" not in text or "libFEXCore" not in text:
            missing: list[str] = []
            if "libbbgpu.so" not in text:
                missing.append("libbbgpu.so")
            if "libFEXCore" not in text:
                missing.append("libFEXCore")
            findings.append(
                _finding(
                    "ANDROID_BUILD_APKS_MISSING_BBGPU_OR_FEXCORE",
                    build_apks_rel,
                    1,
                    f"build_apks.sh is missing required Stage 7.09 library link(s): {', '.join(missing)} (#620).",
                )
            )

    bridge_rel = "android/apk/native/android_bridge.cpp"
    bridge_path = repo_root / bridge_rel
    if bridge_path.is_file():
        text = _read_text(bridge_path)
        has_stub = "Surface frame rendered" in text
        has_guest_handoff = bool(
            re.search(
                r"(eboot\.bin|big2-ps4_Shipping\.elf|big3-ps4_Shipping\.elf|launch_guest|boot_guest_elf|fexcore_boot)",
                text,
            )
        )
        if has_stub and not has_guest_handoff:
            findings.append(
                _finding(
                    "ANDROID_BRIDGE_DIAGNOSTICS_STUB_ON_PLAY",
                    bridge_rel,
                    _line_of_match(text, r"Surface frame rendered"),
                    "android_bridge.cpp renders 'Surface frame rendered' stub without guest ELF/SELF boot handoff (#620).",
                )
            )

    driver_rel = "android/driver_loader.cpp"
    driver_path = repo_root / driver_rel
    if driver_path.is_file():
        text = _read_text(driver_path)
        has_qualcomm = bool(re.search(r"0x5143", text, re.IGNORECASE))
        has_mali = bool(re.search(r"0x13b5", text, re.IGNORECASE))
        if has_qualcomm and not has_mali:
            findings.append(
                _finding(
                    "ANDROID_DRIVER_LOADER_MISSING_TENSOR_MALI_0X13B5",
                    driver_rel,
                    _line_of_match(text, r"0x5143", re.IGNORECASE),
                    "driver_loader.cpp handles Qualcomm 0x5143 but lacks ARM/Mali Tensor G2 vendor 0x13B5 (#536).",
                )
            )
        elif not has_mali:
            findings.append(
                _finding(
                    "ANDROID_DRIVER_LOADER_MISSING_TENSOR_MALI_0X13B5",
                    driver_rel,
                    1,
                    "driver_loader.cpp lacks ARM/Mali Tensor G2 vendor 0x13B5 alongside Qualcomm 0x5143 (#536).",
                )
            )

    return _check_result("check_android_709_full_boot_and_708_dual_driver", 620, findings)


def check_android_706_display_insets_and_hotplug(repo_root: Path) -> dict[str, Any]:
    """Audit Stage 7.06 DisplayAdaptation/WindowMetrics insets and InputDeviceListener hotplug."""
    findings: list[dict[str, Any]] = []

    bridge_rel = "android/apk/native/android_bridge.cpp"
    bridge_path = repo_root / bridge_rel
    if bridge_path.is_file():
        text = _read_text(bridge_path)
        discards_adaptation = bool(
            re.search(r"\(void\)\s*uncharted_apk_session_on_display_change", text)
            or re.search(r"let\s+_\s*=\s*uncharted_apk_session_on_display_change", text)
        )
        hardcoded_720p_no_insets = (
            "1280" in text and "720" in text and "WindowMetrics" not in text
        )
        if discards_adaptation:
            findings.append(
                _finding(
                    "ANDROID_BRIDGE_DISCARDS_DISPLAY_ADAPTATION",
                    bridge_rel,
                    _line_of_match(text, r"uncharted_apk_session_on_display_change"),
                    "android_bridge.cpp discards the return value of uncharted_apk_session_on_display_change (#853).",
                )
            )
        elif hardcoded_720p_no_insets:
            findings.append(
                _finding(
                    "ANDROID_BRIDGE_DISCARDS_DISPLAY_ADAPTATION",
                    bridge_rel,
                    _line_of_match(text, r"1280"),
                    "android_bridge.cpp hardcodes 1280x720 without WindowMetrics cutout insets propagation (#853).",
                )
            )

    home_rel = "android/apk/java/org/uncharted/universal/Home.java"
    home_path = repo_root / home_rel
    if home_path.is_file():
        text = _read_text(home_path)
        if "InputDeviceListener" not in text:
            findings.append(
                _finding(
                    "ANDROID_HOME_MISSING_INPUT_DEVICE_LISTENER",
                    home_rel,
                    1,
                    "Home.java is missing InputDeviceListener controller hotplug registration (#853).",
                )
            )

    return _check_result("check_android_706_display_insets_and_hotplug", 853, findings)


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 53 Wave 4 Android checks against repo_root."""
    root = Path(repo_root)
    checks = [
        check_android_downloader_and_dead_job_cleanup(root),
        check_save_relay_rc3_3app_isolation_and_bridge_hygiene(root),
        check_android_709_full_boot_and_708_dual_driver(root),
        check_android_706_display_insets_and_hotplug(root),
    ]
    finding_count = sum(len(check["findings"]) for check in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _format_human(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} Android 3-App / Relay / Full Boot Audit — "
        f"ok={report['ok']} findings={report['finding_count']}",
    ]
    for check in report["checks"]:
        status = "PASS" if check["ok"] else "FAIL"
        lines.append(f"[{status}] {check['id']} (issue #{check['issue']})")
        for finding in check["findings"]:
            lines.append(
                f"  - {finding['code']} ({finding['file']}:{finding['line']}): {finding['message']}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 53 Android downloader, save-relay rc.3, full boot, dual driver, and insets/hotplug."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=_default_repo_root(),
        help="Path to the repository root to audit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the structured JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_human(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
