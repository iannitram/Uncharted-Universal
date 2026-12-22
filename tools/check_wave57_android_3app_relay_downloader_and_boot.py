# Teaching guide — What it does: Audits Wave 57 Wave 4 repo contracts for Android triple-stack cleanup (#916), Stage 704 Save Relay game-files migration (#852), bridge compilation and manifest dedup (#917), 3-app rc.3 isolation (#1148), Stage 709 full game boot (#620), dual-vendor Vulkan (#536), and controller/insets/4 KB page-size guard (#853).
# How it fits: Pure Python 3 stdlib auditor with CI-safe non-strict report mode and strict synthetic-fixture gate mode under GPL-2.0-only.
# What to read next: tests/test_wave57_android_3app_relay_downloader_and_boot.py and docs/wave57-android-3app-full-boot-and-gpu-flip-vram-plan.md.
"""Wave 57 Wave 4 auditor for #916, #852, #917, #1148, #620, #536, and #853."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 57
ISSUES = [916, 852, 917, 1148, 620, 536, 853]
CHECKER_ISSUES = ISSUES

_ISOLATION_FOLDERS = {
    "packaging/save-relay/uncharted-1.json": "SAVEDATA01",
    "packaging/save-relay/uncharted-2.json": "SAVEDATA02",
    "packaging/save-relay/uncharted-3.json": "SAVEDATA03",
}
_DISPLAY_ADAPTATION_FIELDS = (
    "safe_area",
    "fov",
    "movie_fit_rect",
    "target_render_size",
    "needs_restart",
    "touch_overlay",
)
_HARDCODED_1280X720_RE = re.compile(r"\b1280\s*[,xX×]\s*720\b")
_PAGESIZE_4096_RE = re.compile(
    r"(?:sysconf\s*\(\s*_SC_PAGESIZE\s*\)|pagesize|page_size)[^;\n]{0,40}==\s*4096",
    re.IGNORECASE,
)
_BB_SAVE_RELAY_SYM_RE = re.compile(r'extern\s+"C"\s*\{?[^};]*\bbb_android_save_relay_')
_VENDOR_ADRENO_RE = re.compile(r"0x5143", re.IGNORECASE)
_VENDOR_MALI_RE = re.compile(r"0x13[bB]5")
_WILDCARD_SAVEDATA_RE = re.compile(r"SAVEDATA0\*")
_SHARED_TOKEN_AUTHORITY_RE = re.compile(r'android:authorities\s*=\s*"([^"]+)"')
_HARD_UNIVERSAL_LIBS_RE = re.compile(r'^\s*universal[-_]libs\s*=', re.MULTILINE)


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _finding(
    code: str,
    issue: int,
    rel_path: str,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "severity": severity,
        "file": rel_path,
        "message": message,
    }


def _check_result(
    issue: int,
    findings: list[dict[str, Any]],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "issue": issue,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details or {},
    }


def check_916_android_triple_stack_and_dead_jobservice(root: Path) -> dict[str, Any]:
    """Audit #916 Android custom Dropbox/tar stack, layout divergence, and dead JobService/driver loader."""
    findings: list[dict[str, Any]] = []

    gd_rel = "android/apk/java/org/uncharted/universal/GameDownload.java"
    db_rel = "android/apk/java/org/uncharted/universal/DropboxAuth.java"
    gd_text = _read_text(root / gd_rel)
    db_text = _read_text(root / db_rel)
    custom_hits: list[str] = []
    if gd_text is not None:
        for tok in ("/2/files/download", "extractTar"):
            if tok in gd_text:
                custom_hits.append(f"{gd_rel}:{tok}")
    if db_text is not None:
        for tok in ("APP_KEY", "/oauth2/token"):
            if tok in db_text:
                custom_hits.append(f"{db_rel}:{tok}")
    if custom_hits:
        findings.append(
            _finding(
                "ANDROID_JAVA_CUSTOM_DROPBOX_OR_TAR",
                916,
                gd_rel if gd_text is not None else db_rel,
                f"Java downloader/auth retains custom Dropbox/tar logic: {', '.join(custom_hits)}.",
            )
        )

    info_rel = "android/apk/java/org/uncharted/universal/GameInfo.java"
    bridge_rel = "android/apk/native/android_bridge.cpp"
    info_text = _read_text(root / info_rel) or ""
    bridge_text = _read_text(root / bridge_rel) or ""
    layout_blob = info_text + "\n" + bridge_text
    has_dot_installed = ".installed" in layout_blob
    has_canonical_layout = any(
        tok in layout_blob
        for tok in ("game-files.json", "Stage704DownloadState", "CBridgeGameFilesBackend")
    )
    if layout_blob.strip() and has_dot_installed and not has_canonical_layout:
        findings.append(
            _finding(
                "ANDROID_INSTALL_LAYOUT_DIVERGENCE",
                916,
                info_rel,
                "GameInfo.java / android_bridge.cpp relies on .installed without game-files.json / Stage704DownloadState / CBridgeGameFilesBackend.",
            )
        )

    job_rel = "android/apk/java/org/uncharted/universal/GameDownloadJob.java"
    job_text = _read_text(root / job_rel)
    manifest_text = _read_text(root / "android/apk/AndroidManifest.xml.in") or ""
    home_rel = "android/apk/java/org/uncharted/universal/Home.java"
    home_text = _read_text(root / home_rel)
    java_callers = (home_text or "") + "\n" + (gd_text or "")
    has_job_scheduler_caller = ".schedule(" in java_callers
    dead_reasons: list[str] = []
    if job_text is not None and not has_job_scheduler_caller:
        dead_reasons.append("dead GameDownloadJob.java present with zero JobScheduler callers")
    if gd_text is not None and "JOB_ID = 704" in gd_text and not has_job_scheduler_caller:
        dead_reasons.append("dead GameDownload.JOB_ID = 704 present")
    if not has_job_scheduler_caller:
        for stale_manifest_tok in (
            'android:name="org.uncharted.universal.GameDownloadJob"',
            "RECEIVE_BOOT_COMPLETED",
            "RUN_USER_INITIATED_JOBS",
        ):
            if stale_manifest_tok in manifest_text:
                dead_reasons.append(f"stale manifest entry {stale_manifest_tok}")
    if home_text is not None and "Relay.pushSaves" not in home_text:
        dead_reasons.append("Home.java does not wire Relay.pushSaves")
    if bridge_text:
        if 'dlopen("libvulkan.so"' in bridge_text and "bb_android_open_vulkan_driver" not in bridge_text:
            dead_reasons.append("android_bridge.cpp open-codes dlopen(\"libvulkan.so\") bypassing bb_android_open_vulkan_driver")
        if "ApplyPixelFoldOrientation" in bridge_text:
            dead_reasons.append("android_bridge.cpp duplicates ApplyPixelFoldOrientation")
    if dead_reasons:
        findings.append(
            _finding(
                "ANDROID_DEAD_JOBSERVICE_OR_BYPASSED_DRIVER_LOADER",
                916,
                job_rel if job_text is not None else bridge_rel,
                f"Dead JobService, unwired Relay.pushSaves, or bypassed driver loader: {'; '.join(dead_reasons)}.",
            )
        )

    return _check_result(916, findings, {"custom_hits": custom_hits, "dead_reasons": dead_reasons})


def check_852_stage704_save_relay_gamefiles_migration(root: Path) -> dict[str, Any]:
    """Audit #852 Stage 704 Save Relay game-files FFI exposure and orphaned core downloader modules."""
    findings: list[dict[str, Any]] = []

    ffi_files = (
        "android/apk/native/save_relay.h",
        "android/apk/native/save_relay_jni.c",
        "android/apk/java/org/uncharted/universal/SaveRelay.java",
    )
    missing_ffi: list[str] = []
    for rel in ffi_files:
        text = _read_text(root / rel)
        if text is None:
            missing_ffi.append(f"{rel} (missing)")
            continue
        for sym in ("save_relay_download_game_files", "save_relay_game_files_status"):
            if sym not in text:
                missing_ffi.append(f"{rel}:{sym}")
    if missing_ffi:
        findings.append(
            _finding(
                "STAGE704_SAVE_RELAY_GAMEFILES_FFI_MISSING",
                852,
                "android/apk/native/save_relay.h",
                f"Missing Stage 704 Save Relay game-files FFI exposure: {', '.join(missing_ffi)}.",
            )
        )

    orphaned: list[str] = []
    callers_blob = "\n".join(
        _read_text(root / rel) or ""
        for rel in (
            "crates/core/src/hub/service.rs",
            "crates/cli/src/commands/hub.rs",
            "app/src/work.rs",
        )
    )
    gd_rs_rel = "crates/core/src/game_download.rs"
    gd_rs_text = _read_text(root / gd_rs_rel)
    if gd_rs_text is not None and (
        "download_resumable" in gd_rs_text or ".uu-download/part/" in gd_rs_text
    ):
        if "game_download::" not in callers_blob and "download_resumable" not in callers_blob:
            orphaned.append(gd_rs_rel)
    hub_android_rel = "crates/core/src/hub_android.rs"
    hub_android_text = _read_text(root / hub_android_rel)
    if hub_android_text is not None and "AndroidHubManifest" in hub_android_text:
        if "AndroidHubManifest" not in callers_blob and "hub_android::" not in callers_blob:
            orphaned.append(hub_android_rel)
    if orphaned:
        findings.append(
            _finding(
                "STAGE704_ORPHANED_CORE_DOWNLOADER_MODULES",
                852,
                orphaned[0],
                f"Orphaned core downloader/hub module(s) with no production caller: {', '.join(orphaned)}.",
            )
        )

    return _check_result(852, findings, {"missing_ffi": missing_ffi, "orphaned": orphaned})


def check_917_save_relay_bridge_and_manifest_dedup(root: Path) -> dict[str, Any]:
    """Audit #917 Save Relay bridge compilation, manifest dedup, build_apks hygiene, and host C++ tests."""
    findings: list[dict[str, Any]] = []

    build_rel = "android/scripts/build_apks.sh"
    build_text = _read_text(root / build_rel) or ""
    bridge_cpp_rel = "android/save_relay_bridge.cpp"
    bridge_rs_rel = "android/apk/src/save_relay.rs"
    bridge_rs_text = _read_text(root / bridge_rs_rel) or ""

    bridge_uncompiled: list[str] = []
    if _read_text(root / bridge_cpp_rel) is not None and "save_relay_bridge.cpp" not in build_text:
        bridge_uncompiled.append(f"{bridge_cpp_rel} not compiled in {build_rel}")
    if _BB_SAVE_RELAY_SYM_RE.search(bridge_rs_text) and "save_relay_bridge.cpp" not in build_text:
        bridge_uncompiled.append(f"dead bb_android_save_relay_* extern C stubs in {bridge_rs_rel}")
    if bridge_uncompiled:
        findings.append(
            _finding(
                "ANDROID_UNCOMPILED_SAVE_RELAY_BRIDGE",
                917,
                bridge_cpp_rel,
                f"Save Relay bridge wiring incomplete: {'; '.join(bridge_uncompiled)}.",
            )
        )

    dup_manifest_files: list[str] = []
    for rel in (
        "android/apk/java/org/uncharted/universal/GameInfo.java",
        "android/apk/src/save_relay.rs",
        "android/apk/src/game.rs",
    ):
        text = _read_text(root / rel)
        if text is None:
            continue
        if (
            '"saves_from":"launcher"' in text
            or '\\"saves_from\\":\\"launcher\\"' in text
            or "SAVEDATA0" in text
        ):
            dup_manifest_files.append(rel)
    if dup_manifest_files:
        findings.append(
            _finding(
                "ANDROID_4X_DUPLICATED_MANIFEST_JSON",
                917,
                dup_manifest_files[0],
                f"Inline duplicated Save Relay manifest JSON found in: {', '.join(dup_manifest_files)}.",
            )
        )

    build_hygiene: list[str] = []
    if not build_text:
        build_hygiene.append(f"missing {build_rel}")
    else:
        if "/home/deck/dev/save-relay" in build_text:
            build_hygiene.append("hardcoded /home/deck/dev/save-relay path")
        if build_text.count("libadrenotools") > 2:
            build_hygiene.append("duplicated libadrenotools CMake logic")
    if build_hygiene:
        findings.append(
            _finding(
                "ANDROID_BUILD_APKS_HARDCODED_PATH_OR_ADRENOTOOLS_DUP",
                917,
                build_rel,
                f"build_apks.sh issue(s): {', '.join(build_hygiene)}.",
            )
        )

    runner_blob = "\n".join(
        _read_text(root / rel) or ""
        for rel in (
            "build.sh",
            "android/scripts/run_host_cpp_tests.sh",
            "CMakeLists.txt",
            ".github/workflows/check.yml",
        )
    )
    missing_cpp_tests = [
        name
        for name in ("test_save_relay_bridge.cpp", "test_android_vulkan_loader.cpp")
        if name not in runner_blob
    ]
    if missing_cpp_tests:
        findings.append(
            _finding(
                "ANDROID_CPP_TESTS_UNWIRED",
                917,
                "android/scripts/run_host_cpp_tests.sh",
                f"Host C++ test(s) not wired into a runner target: {', '.join(missing_cpp_tests)}.",
            )
        )

    return _check_result(917, findings)


def check_1148_three_app_save_relay_rc3_isolation(root: Path) -> dict[str, Any]:
    """Audit #1148 Save Relay v1.0.0-rc.3 pins, per-game folder isolation, provider authorities, and Cargo."""
    findings: list[dict[str, Any]] = []

    pin_files = (
        "android/components.lock.json",
        "apple/ios/components.lock.json",
        "packaging/save-relay/upstream.json",
        "android/LICENSES.md",
    )
    pin_issues: list[str] = []
    for rel in pin_files:
        text = _read_text(root / rel)
        if text is None:
            pin_issues.append(f"{rel} (missing)")
            continue
        if "v1.0.0-rc.2" in text:
            pin_issues.append(f"{rel} has stale v1.0.0-rc.2")
        if "v1.0.0-rc.3" not in text:
            pin_issues.append(f"{rel} missing v1.0.0-rc.3")
    if pin_issues:
        findings.append(
            _finding(
                "SAVE_RELAY_STALE_RC2_PIN",
                1148,
                "android/components.lock.json",
                f"Save Relay rc.3 pin parity failed: {', '.join(pin_issues)}.",
            )
        )

    isolation_issues: list[str] = []
    for rel, expected_folder in _ISOLATION_FOLDERS.items():
        text = _read_text(root / rel)
        if text is None:
            isolation_issues.append(f"{rel} (missing)")
            continue
        if expected_folder not in text:
            isolation_issues.append(f"{rel} missing {expected_folder}")
        if _WILDCARD_SAVEDATA_RE.search(text):
            isolation_issues.append(f"{rel} contains wildcard SAVEDATA0*")
        for other_rel, other_folder in _ISOLATION_FOLDERS.items():
            if other_rel != rel and other_folder in text:
                isolation_issues.append(f"{rel} cross-contaminates {other_folder}")
    if isolation_issues:
        findings.append(
            _finding(
                "SAVE_RELAY_3APP_ISOLATION_DRIFT",
                1148,
                "packaging/save-relay/uncharted-1.json",
                f"3-app Save Relay folder isolation drift: {', '.join(isolation_issues)}.",
            )
        )

    manifest_rel = "android/apk/AndroidManifest.xml.in"
    manifest_text = _read_text(root / manifest_rel)
    authority_problem = False
    if manifest_text is None:
        authority_problem = True
    else:
        auth_matches = _SHARED_TOKEN_AUTHORITY_RE.findall(manifest_text)
        has_param_auth = any(
            ("${" in val or "@GAME" in val or "{{game}}" in val)
            for val in auth_matches
        )
        has_static_shared = any("SharedToken" in val and "${" not in val and "@" not in val for val in auth_matches)
        perm_line_ok = (
            "READ_SHARED_TOKEN" in manifest_text
            and (
                "${applicationId}" in manifest_text
                or "${GAME_ID}" in manifest_text
                or "@PACKAGE@" in manifest_text
            )
        )
        if not has_param_auth or has_static_shared or ("READ_SHARED_TOKEN" in manifest_text and not perm_line_ok):
            authority_problem = True
    if authority_problem:
        findings.append(
            _finding(
                "ANDROID_3APP_PROVIDER_AUTHORITY_COLLISION",
                1148,
                manifest_rel,
                "SharedTokenProvider android:authorities or READ_SHARED_TOKEN is missing or not parameterized per game APK.",
            )
        )

    cargo_rel = "Cargo.toml"
    cargo_text = _read_text(root / cargo_rel)
    if cargo_text is None or _HARD_UNIVERSAL_LIBS_RE.search(cargo_text):
        findings.append(
            _finding(
                "UNIVERSAL_LIBS_HARD_DEPENDENCY",
                1148,
                cargo_rel,
                "Root Cargo.toml is missing or declares a hard dependency on universal-libs.",
            )
        )

    return _check_result(1148, findings)


def check_620_stage709_android_full_game_boot(root: Path) -> dict[str, Any]:
    """Audit #620 Stage 709 Android arm64-v8a libbbgpu.so build, APK native libs, and full boot entry."""
    findings: list[dict[str, Any]] = []

    cmake_rel = "gpu/CMakeLists.txt"
    cmake_text = _read_text(root / cmake_rel)
    if (
        cmake_text is None
        or "arm64-v8a" not in cmake_text
        or "VK_KHR_android_surface" not in cmake_text
        or ("bbgpu" not in cmake_text and "libbbgpu.so" not in cmake_text)
    ):
        findings.append(
            _finding(
                "ANDROID_709_CMAKE_LIBBBGPU_MISSING",
                620,
                cmake_rel,
                "gpu/CMakeLists.txt lacks Android arm64-v8a libbbgpu.so + VK_KHR_android_surface configuration.",
            )
        )

    build_rel = "android/scripts/build_apks.sh"
    build_text = _read_text(root / build_rel) or ""
    missing_libs = [
        lib for lib in ("libbbgpu.so", "libFEXCore", "libSDL3", "lib/arm64-v8a") if lib not in build_text
    ]
    if missing_libs:
        findings.append(
            _finding(
                "ANDROID_709_APK_NATIVE_LIBS_MISSING",
                620,
                build_rel,
                f"build_apks.sh does not package required native lib token(s): {', '.join(missing_libs)}.",
            )
        )

    bridge_rel = "android/apk/native/android_bridge.cpp"
    bridge_text = _read_text(root / bridge_rel)
    if bridge_text is None:
        findings.append(
            _finding(
                "ANDROID_709_DIAGNOSTICS_STUB_BOOT",
                620,
                bridge_rel,
                "Missing android_bridge.cpp full-boot loader entry.",
            )
        )
    else:
        boot_tokens = ("game_files_present", "libc.prx", "libSceFios2.prx", "FEXCore")
        missing_boot = [tok for tok in boot_tokens if tok not in bridge_text]
        if missing_boot or "diagnostics_only" in bridge_text:
            findings.append(
                _finding(
                    "ANDROID_709_DIAGNOSTICS_STUB_BOOT",
                    620,
                    bridge_rel,
                    f"android_bridge.cpp stops at diagnostics stub or lacks full-boot tokens: {', '.join(missing_boot)}.",
                )
            )

    return _check_result(620, findings)


def check_536_stage708_snapdragon_and_tensor_mali_vulkan(root: Path) -> dict[str, Any]:
    """Audit #536 Stage 708 dual-vendor Qualcomm Adreno (0x5143) and Tensor Mali (0x13b5) Vulkan loading."""
    findings: list[dict[str, Any]] = []

    cpp_rel = "android/driver_loader.cpp"
    rs_rel = "android/apk/src/driver.rs"
    cpp_text = _read_text(root / cpp_rel) or ""
    rs_text = _read_text(root / rs_rel) or ""
    blob = cpp_text + "\n" + rs_text

    missing: list[str] = []
    if not cpp_text:
        missing.append(f"{cpp_rel} (missing)")
    if not rs_text:
        missing.append(f"{rs_rel} (missing)")
    if not _VENDOR_ADRENO_RE.search(blob):
        missing.append("Adreno 0x5143")
    if not _VENDOR_MALI_RE.search(blob):
        missing.append("Mali 0x13b5")
    for tok in (
        "BB_ANDROID_DRIVER_BUNDLED",
        "BB_ANDROID_DRIVER_CUSTOM",
        "BB_ANDROID_DRIVER_SYSTEM",
        "libvulkan.so",
    ):
        if tok not in blob:
            missing.append(tok)
    if "fallback_stock_adreno" in blob.lower() or "silent fallback" in blob.lower():
        missing.append("fail-closed violation (silent stock Adreno fallback)")

    if missing:
        findings.append(
            _finding(
                "ANDROID_708_DUAL_VENDOR_VULKAN_INCOMPLETE",
                536,
                cpp_rel,
                f"Dual-vendor Vulkan loader incomplete: {', '.join(missing)}.",
            )
        )

    return _check_result(536, findings)


def check_853_stage706_controller_insets_and_4kb_pagesize(root: Path) -> dict[str, Any]:
    """Audit #853 Stage 706 DisplayAdaptation insets, controller wiring, and 4 KB page-size guard."""
    findings: list[dict[str, Any]] = []

    bridge_rel = "android/apk/native/android_bridge.cpp"
    home_rel = "android/apk/java/org/uncharted/universal/Home.java"
    screen_rel = "android/apk/java/org/uncharted/universal/Screen.java"
    bridge_text = _read_text(root / bridge_rel) or ""
    home_text = _read_text(root / home_rel) or ""
    screen_text = _read_text(root / screen_rel) or ""

    ctrl_missing: list[str] = []
    for field in _DISPLAY_ADAPTATION_FIELDS:
        if field not in bridge_text:
            ctrl_missing.append(f"DisplayAdaptation.{field}")
    if "WindowMetrics" not in bridge_text and "WindowMetrics" not in home_text and "WindowMetrics" not in screen_text:
        ctrl_missing.append("WindowMetrics")
    if _HARDCODED_1280X720_RE.search(bridge_text):
        ctrl_missing.append("hardcoded 1280x720")
    for sym in (
        "InputDeviceListener",
        "uncharted_apk_session_connect_gamepad",
        "uncharted_apk_session_disconnect_gamepad",
    ):
        if sym not in (bridge_text + "\n" + home_text + "\n" + screen_text):
            ctrl_missing.append(sym)
    if ctrl_missing:
        findings.append(
            _finding(
                "ANDROID_706_CONTROLLER_OR_DISPLAY_INSETS_DROPPED",
                853,
                bridge_rel,
                f"Display insets or controller wiring missing: {', '.join(ctrl_missing)}.",
            )
        )

    entry_rel = "android/apk/src/entry.rs"
    entry_text = _read_text(root / entry_rel) or ""
    if not _PAGESIZE_4096_RE.search(bridge_text) or not _PAGESIZE_4096_RE.search(entry_text):
        findings.append(
            _finding(
                "ANDROID_16KB_PAGESIZE_GUARD_MISSING",
                853,
                entry_rel,
                "Both android_bridge.cpp and entry.rs must enforce fail-closed page-size == 4096 checks.",
            )
        )

    return _check_result(853, findings)


def run_all_checks(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 57 Wave 4 checks against repo_root and return structured JSON report."""
    checks = [
        check_916_android_triple_stack_and_dead_jobservice(repo_root),
        check_852_stage704_save_relay_gamefiles_migration(repo_root),
        check_917_save_relay_bridge_and_manifest_dedup(repo_root),
        check_1148_three_app_save_relay_rc3_isolation(repo_root),
        check_620_stage709_android_full_game_boot(repo_root),
        check_536_stage708_snapdragon_and_tensor_mali_vulkan(repo_root),
        check_853_stage706_controller_insets_and_4kb_pagesize(repo_root),
    ]
    finding_count = sum(c["finding_count"] for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(repo_root),
        "passed": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} Wave 4 Audit ({report['repo_root']}): "
        f"{'PASS' if report['passed'] else 'FINDINGS'} ({report['finding_count']} finding(s))"
    ]
    for chk in report["checks"]:
        status = "OK" if chk["passed"] else f"{chk['finding_count']} finding(s)"
        lines.append(f"  #{chk['issue']}: {status}")
        for f in chk["findings"]:
            lines.append(f"    - [{f['code']}] {f['file']}: {f['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 57 Wave 4 auditor (#916, #852, #917, #1148, #620, #536, #853)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict", action="store_true", help="Exit 1 when any finding is present."
    )
    args = parser.parse_args(argv)

    report = run_all_checks(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
