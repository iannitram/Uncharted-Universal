# Teaching guide — What it does: Audits Android Stages 7.09 (#620), 7.06 (#853), 4 KB page-size guards (#853), and 7.08 Mali/Turnip driver readiness (#536).
# How it fits: Pure stdlib read-only checker for CI/swarm Wave Train 16; report mode exits 0 and --strict exits 1 when open gaps remain.
# What to read next: docs/android-709-full-boot-and-706-plan.md and tests/test_wave46_android_boot_and_controller_709.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

PAGE_SIZE_FILES = (
    "android/apk/native/android_bridge.cpp",
    "android/apk/src/entry.rs",
    "android/synthetic/fex_smoke.cpp",
    "android/synthetic/fexcore_smoke_entry.cpp",
)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _make_check(
    check_id: str,
    issue: str,
    status: str,
    summary: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "status": status,  # "pass" | "gap" | "missing"
        "summary": summary,
        "evidence": evidence,
    }


def check_stage_709_boot(root: Path) -> dict[str, Any]:
    """Audit #620: libbbgpu.so Android build, APK linking, and PS4 guest boot wiring."""
    cmake_path = root / "gpu/CMakeLists.txt"
    build_sh_path = root / "android/scripts/build_apks.sh"
    bridge_path = root / "android/apk/native/android_bridge.cpp"

    cmake_text = _read_text(cmake_path)
    build_sh_text = _read_text(build_sh_path)
    bridge_text = _read_text(bridge_path)

    gaps: list[str] = []
    evidence: dict[str, Any] = {}

    if cmake_text is None:
        gaps.append("missing gpu/CMakeLists.txt")
        evidence["gpu_cmake"] = {"present": False}
    else:
        has_android = bool(re.search(r"\bANDROID\b", cmake_text))
        has_android_surface = "VK_KHR_android_surface" in cmake_text or "ANativeWindow" in cmake_text
        has_shared_bbgpu = bool(re.search(r"bbgpu.*SHARED|SHARED.*bbgpu|libbbgpu\.so", cmake_text))
        evidence["gpu_cmake"] = {
            "present": True,
            "has_android": has_android,
            "has_android_surface_or_window": has_android_surface,
            "has_shared_bbgpu": has_shared_bbgpu,
        }
        if not (has_android and has_android_surface and has_shared_bbgpu):
            gaps.append("gpu/CMakeLists.txt lacks full arm64-v8a ANDROID/VK_KHR_android_surface/libbbgpu.so wiring")

    if build_sh_text is None:
        gaps.append("missing android/scripts/build_apks.sh")
        evidence["build_apks_sh"] = {"present": False}
    else:
        has_fex = "libFEXCore" in build_sh_text
        has_sdl3 = "libSDL3" in build_sh_text
        has_bbgpu = "libbbgpu" in build_sh_text
        evidence["build_apks_sh"] = {
            "present": True,
            "links_fexcore": has_fex,
            "links_sdl3": has_sdl3,
            "links_bbgpu": has_bbgpu,
        }
        if not (has_fex and has_sdl3 and has_bbgpu):
            gaps.append("android/scripts/build_apks.sh does not yet link all of libFEXCore, libSDL3, and libbbgpu.so")

    if bridge_text is None:
        gaps.append("missing android/apk/native/android_bridge.cpp")
        evidence["android_bridge"] = {"present": False}
    else:
        has_game_files_gate = "game_files_present" in bridge_text
        has_exec_names = any(
            name in bridge_text
            for name in ("eboot.bin", "big2-ps4_Shipping.elf", "big3-ps4_Shipping.elf")
        )
        has_prx = "libSceFios2.prx" in bridge_text or "libc.prx" in bridge_text
        evidence["android_bridge"] = {
            "present": True,
            "has_game_files_present": has_game_files_gate,
            "has_ps4_exec_names": has_exec_names,
            "has_companion_prx": has_prx,
        }
        if not (has_game_files_gate and has_exec_names and has_prx):
            gaps.append("android_bridge.cpp lacks full PS4 ELF/SELF + sce_module PRX boot wiring")

    if cmake_text is None and build_sh_text is None and bridge_text is None:
        status = "missing"
        summary = "Stage 7.09 source files not found under root"
    elif gaps:
        status = "gap"
        summary = "; ".join(gaps)
    else:
        status = "pass"
        summary = "Stage 7.09 Android libbbgpu.so, APK linking, and guest boot markers present"

    return _make_check("stage_709_full_boot", "#620", status, summary, evidence)


def check_stage_706_display_and_controller(root: Path) -> dict[str, Any]:
    """Audit #853 Finding 1: DisplayAdaptation, WindowMetrics cutouts, and controller hotplug/focus."""
    display_rs = _read_text(root / "android/apk/src/display.rs")
    bridge_cpp = _read_text(root / "android/apk/native/android_bridge.cpp")
    home_java = _read_text(root / "android/apk/java/org/uncharted/universal/Home.java")
    screen_java = _read_text(root / "android/apk/java/org/uncharted/universal/Screen.java")

    gaps: list[str] = []
    evidence: dict[str, Any] = {}

    if display_rs is None:
        gaps.append("missing android/apk/src/display.rs")
        evidence["display_rs"] = {"present": False}
    else:
        required_fields = ("safe_area", "fov", "movie_fit_rect", "needs_restart", "touch_overlay")
        found = {field: field in display_rs for field in required_fields}
        evidence["display_rs"] = {"present": True, "fields": found}
        missing_fields = [k for k, v in found.items() if not v]
        if missing_fields:
            gaps.append(f"display.rs missing DisplayAdaptation fields: {', '.join(missing_fields)}")

    if bridge_cpp is None:
        gaps.append("missing android/apk/native/android_bridge.cpp")
        evidence["android_bridge_display_input"] = {"present": False}
    else:
        uses_safe_area = "safe_area" in bridge_cpp
        uses_movie_fit = "movie_fit_rect" in bridge_cpp
        uses_touch_overlay = "touch_overlay" in bridge_cpp
        uses_needs_restart = "needs_restart" in bridge_cpp
        uses_window_metrics = "WindowMetrics" in bridge_cpp or "DisplayCutout" in bridge_cpp
        wires_gamepad = "uncharted_apk_session_connect_gamepad" in bridge_cpp
        hardcodes_720p = bool(re.search(r"\b1280\s*,\s*720\b", bridge_cpp))
        evidence["android_bridge_display_input"] = {
            "present": True,
            "uses_safe_area": uses_safe_area,
            "uses_movie_fit_rect": uses_movie_fit,
            "uses_touch_overlay": uses_touch_overlay,
            "uses_needs_restart": uses_needs_restart,
            "uses_window_metrics": uses_window_metrics,
            "wires_gamepad": wires_gamepad,
            "hardcodes_1280x720": hardcodes_720p,
        }
        if not (uses_safe_area and uses_movie_fit and uses_touch_overlay and uses_needs_restart):
            gaps.append("android_bridge.cpp does not yet consume full DisplayAdaptation fields")
        if not uses_window_metrics:
            gaps.append("android_bridge.cpp does not query Android WindowMetrics/DisplayCutout insets")
        if not wires_gamepad:
            gaps.append("android_bridge.cpp missing uncharted_apk_session_connect_gamepad hotplug wiring")
        if hardcodes_720p:
            gaps.append("android_bridge.cpp still contains hardcoded 1280x720 render size")

    java_combined = "\n".join(text for text in (home_java, screen_java) if text is not None)
    if home_java is None and screen_java is None:
        gaps.append("missing Home.java and Screen.java")
        evidence["java_ui"] = {"present": False}
    else:
        has_listener = "InputDeviceListener" in java_combined
        has_focus = (
            "setFocusable" in java_combined
            or "requestFocus" in java_combined
            or "onKeyDown" in java_combined
            or "dispatchKeyEvent" in java_combined
        )
        evidence["java_ui"] = {
            "home_present": home_java is not None,
            "screen_present": screen_java is not None,
            "has_input_device_listener": has_listener,
            "has_controller_focus_or_key_nav": has_focus,
        }
        if not has_listener:
            gaps.append("Home.java/Screen.java missing InputManager.InputDeviceListener hotplug registration")
        if not has_focus:
            gaps.append("Home.java/Screen.java missing controller focus/key navigation")

    if display_rs is None and bridge_cpp is None and home_java is None and screen_java is None:
        status = "missing"
        summary = "Stage 7.06 source files not found under root"
    elif gaps:
        status = "gap"
        summary = "; ".join(gaps)
    else:
        status = "pass"
        summary = "Stage 7.06 DisplayAdaptation, WindowMetrics insets, and controller hotplug/focus wired"

    return _make_check("stage_706_display_and_controller", "#853", status, summary, evidence)


def check_page_size_guard(root: Path) -> dict[str, Any]:
    """Audit #853 Finding 2: fail-closed 4096-byte kernel page-size guard across 4 files."""
    details: dict[str, Any] = {}
    gaps: list[str] = []

    bridge_text = _read_text(root / "android/apk/native/android_bridge.cpp")
    if bridge_text is None:
        details["android/apk/native/android_bridge.cpp"] = {"present": False, "guarded": False}
        gaps.append("missing android/apk/native/android_bridge.cpp")
    else:
        has_sysconf = "sysconf(_SC_PAGESIZE)" in bridge_text
        strict_4k = bool(re.search(r"!=?\s*4096|4096\s*!=|!=\s*4096", bridge_text)) and has_sysconf
        has_strict_neq = bool(re.search(r"page_size\s*!=\s*4096|sysconf\(_SC_PAGESIZE\)\s*!=\s*4096", bridge_text))
        details["android/apk/native/android_bridge.cpp"] = {
            "present": True,
            "has_sysconf_pagesize": has_sysconf,
            "guarded": has_strict_neq or (strict_4k and "!= 4096" in bridge_text),
        }
        if not details["android/apk/native/android_bridge.cpp"]["guarded"]:
            gaps.append("android_bridge.cpp lacks strict sysconf(_SC_PAGESIZE) != 4096 guard")

    entry_text = _read_text(root / "android/apk/src/entry.rs")
    if entry_text is None:
        details["android/apk/src/entry.rs"] = {"present": False, "guarded": False}
        gaps.append("missing android/apk/src/entry.rs")
    else:
        has_const = "REQUIRED_PAGE_SIZE_BYTES" in entry_text and "4096" in entry_text
        has_fn = "validate_page_size" in entry_text
        has_err = "UnsupportedPageSize" in entry_text
        guarded = has_const and has_fn and has_err
        details["android/apk/src/entry.rs"] = {
            "present": True,
            "has_required_page_size_bytes": has_const,
            "has_validate_page_size": has_fn,
            "has_unsupported_page_size_error": has_err,
            "guarded": guarded,
        }
        if not guarded:
            gaps.append("entry.rs lacks fail-closed REQUIRED_PAGE_SIZE_BYTES / validate_page_size guard")

    for rel in ("android/synthetic/fex_smoke.cpp", "android/synthetic/fexcore_smoke_entry.cpp"):
        text = _read_text(root / rel)
        if text is None:
            details[rel] = {"present": False, "guarded": False}
            gaps.append(f"missing {rel}")
            continue
        has_sysconf = "sysconf(_SC_PAGESIZE)" in text
        has_neq_4096 = bool(re.search(r"\bps\s*!=\s*4096\b", text))
        has_weak_lt = bool(re.search(r"\bps\s*<\s*4096\b", text))
        guarded = has_sysconf and has_neq_4096 and not has_weak_lt
        details[rel] = {
            "present": True,
            "has_sysconf_pagesize": has_sysconf,
            "rejects_not_equal_4096": has_neq_4096,
            "has_weak_less_than_4096": has_weak_lt,
            "guarded": guarded,
        }
        if not guarded:
            gaps.append(f"{rel} does not strictly enforce ps != 4096")

    if all(not entry["present"] for entry in details.values()):
        status = "missing"
        summary = "Page-size guard target files not found under root"
    elif gaps:
        status = "gap"
        summary = "; ".join(gaps)
    else:
        status = "pass"
        summary = "Fail-closed 4096-byte page-size guard verified across all 4 files (Trains 6-7)"

    return _make_check("page_size_4k_guard", "#853", status, summary, details)


def check_stage_708_drivers(root: Path) -> dict[str, Any]:
    """Audit #536: Qualcomm Adreno/Turnip (0x5143) vs ARM Mali/Tensor (0x13b5) driver routing."""
    loader_cpp = _read_text(root / "android/driver_loader.cpp")
    driver_rs = _read_text(root / "android/apk/src/driver.rs")

    gaps: list[str] = []
    evidence: dict[str, Any] = {}

    for label, text in (("driver_loader_cpp", loader_cpp), ("driver_rs", driver_rs)):
        if text is None:
            gaps.append(f"missing {'android/driver_loader.cpp' if label == 'driver_loader_cpp' else 'android/apk/src/driver.rs'}")
            evidence[label] = {"present": False}
            continue
        has_qualcomm = bool(re.search(r"0x5143", text, re.IGNORECASE))
        has_mali = bool(re.search(r"0x13b5", text, re.IGNORECASE))
        has_system_mode = "BB_ANDROID_DRIVER_SYSTEM" in text or "SystemMali" in text or "system_mali" in text
        has_adrenotools = "adrenotools" in text.lower() or "turnip" in text.lower()
        has_vk13 = "VK_API_VERSION_1_3" in text or "1.3" in text or "vulkan_1_3" in text.lower()
        evidence[label] = {
            "present": True,
            "has_qualcomm_0x5143": has_qualcomm,
            "has_mali_0x13b5": has_mali,
            "has_system_mali_mode": has_system_mode,
            "has_turnip_or_adrenotools": has_adrenotools,
            "has_vulkan_1_3_check": has_vk13,
        }
        if not (has_qualcomm and has_mali and has_system_mode and has_adrenotools):
            gaps.append(f"{label} missing Qualcomm/Mali vendor ID or driver mode markers")

    if loader_cpp is None and driver_rs is None:
        status = "missing"
        summary = "Stage 7.08 driver files not found under root"
    elif gaps:
        status = "gap"
        summary = "; ".join(gaps)
    else:
        status = "pass"
        summary = "Stage 7.08 Qualcomm Turnip (0x5143) and Tensor Mali (0x13b5) markers present"

    return _make_check("stage_708_mali_turnip_drivers", "#536", status, summary, evidence)


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        check_stage_709_boot(root),
        check_stage_706_display_and_controller(root),
        check_page_size_guard(root),
        check_stage_708_drivers(root),
    ]
    open_gaps = sum(1 for c in checks if c["status"] != "pass")
    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(root),
        "checks": checks,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "open_gaps": open_gaps,
        },
    }


def _print_text_report(report: dict[str, Any]) -> None:
    print(f"Android 7.06/7.08/7.09 audit ({report['root']})")
    for chk in report["checks"]:
        tag = chk["status"].upper()
        print(f"  [{tag}] {chk['id']} ({chk['issue']}): {chk['summary']}")
    s = report["summary"]
    print(f"Summary: {s['passed']}/{s['total']} passed, {s['open_gaps']} open gap(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Android Stages 7.09 (#620), 7.06 (#853), 4 KB page-size guard, and 7.08 drivers (#536)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any open gap exists")
    args = parser.parse_args(argv)

    report = run_audit(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        _print_text_report(report)

    if args.strict and report["summary"]["open_gaps"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
