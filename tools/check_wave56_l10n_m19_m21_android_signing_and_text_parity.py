# Teaching guide — What it does: Audits Wave 56 Wave 4 repo contracts for M10 Slint l10n (#882), M19 updater (#872), M21 display patcher/FFI (#940), Android workspace/gamepad drift (#915), Android signing/APK scan/hub (#854), Android C++ test suites (#855), and text fixes (#671).
# How it fits: Pure Python 3 stdlib auditor with CI-safe non-strict report mode and strict synthetic-fixture gate mode under GPL-2.0-only.
# What to read next: tests/test_wave56_l10n_m19_m21_android_signing_and_text_parity.py and docs/wave56-l10n-m19-android-apple-recomp-and-governance-plan.md.
"""Wave 56 Wave 4 auditor for #882, #872, #940, #915, #854, #855, and #671."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 56
ISSUES = [882, 872, 940, 915, 854, 855, 671]
CHECKER_ISSUES = ISSUES

_UNWRAPPED_SLINT_PHRASES = (
    "Saves",
    "Settings",
    "Tuning...",
    "Tune this device",
    "  Choose   ",
    "Left/Right  Change",
    "Please wait",
    "Left and Right move",
)
_CHOICE_VARIANTS = (
    "Profile",
    "FrameRate",
    "Resolution",
    "Upscaler",
    "Quality",
    "FrameGeneration",
    "StereoMode",
)
_GAMEPAD_KEYWORDS = (
    "xbox",
    "x-box",
    "xinput",
    "sixaxis",
    "ps3 controller",
    "pro controller",
)
_ANDROID_DISPLAY_EXPORTS = (
    "render_size",
    "fit_rect",
    "safe_area",
    "movie_fit_rect",
    "fov",
    "resize_needs_restart",
)
_RUNTIME_DISPLAY_FFI_CALLS = (
    "uncharted_runtime_display_fov",
    "uncharted_runtime_movie_fit_rect",
    "uncharted_runtime_safe_area",
    "uncharted_runtime_resize_needs_restart",
)
_ANDROID_CPP_TEST_SUITES = (
    "tests/test_android_vulkan_loader.cpp",
    "android/test_save_relay_bridge.cpp",
    "android/test_save_relay_real.cpp",
)
_TERNARY_OR_CONCAT_RE = re.compile(
    r"\b(?:text|label)\s*:\s*([^;]+);"
)
_QUOTED_STR_RE = re.compile(r'"([^"\\]*(?:\\.[^"\\]*)*)"')
_TR_WRAPPED_RE = re.compile(r'@tr\s*\(\s*"([^"\\]*(?:\\.[^"\\]*)*)"')
_ANDROID_EXPORT_RE = re.compile(r"\bpub\s+(?:unsafe\s+)?extern\s+\"C\"\s+fn\s+(uncharted_android_[A-Za-z0-9_]+)\s*\(")
_ANDROID_APK_UNVERSIONED_RE = re.compile(r"uncharted-\$\{?game\}?-thin\.apk")
_VERSION_CODE_1_RE = re.compile(r'android:versionCode\s*=\s*"1"')
_VERSION_NAME_STALE_RE = re.compile(r'android:versionName\s*=\s*"0\.3\.15"')
_SAMSUNG_VENDOR_RE = re.compile(r"0x144[dD]")
_PREPARE_U1_8_RE = re.compile(r"\b8\s+files\b", re.IGNORECASE)
_PREPARE_U23_6_RE = re.compile(r"\b6\s+files\b", re.IGNORECASE)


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


def _check_result(issue: int, findings: list[dict[str, Any]], details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "issue": issue,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details or {},
    }


def check_882_l10n_slint_and_texts(root: Path) -> dict[str, Any]:
    """Audit #882 M10 Slint ternary/concat @tr coverage, 11 Choice labels, and &Texts routing."""
    findings: list[dict[str, Any]] = []
    details: dict[str, Any] = {"unwrapped_literals": [], "missing_texts_routes": []}

    slint_rel = "app/ui/app.slint"
    slint_text = _read_text(root / slint_rel)
    if slint_text is None:
        findings.append(_finding("L10N_SLINT_MISSING", 882, slint_rel, "Missing app/ui/app.slint."))
    else:
        unwrapped: list[str] = []
        for match in _TERNARY_OR_CONCAT_RE.finditer(slint_text):
            expr = match.group(1)
            if "?" not in expr and "+" not in expr:
                continue
            tr_literals = set(_TR_WRAPPED_RE.findall(expr))
            for lit in _QUOTED_STR_RE.findall(expr):
                if lit in tr_literals or not lit.strip():
                    continue
                if any(ch.isalpha() for ch in lit) and (
                    any(phrase in lit for phrase in _UNWRAPPED_SLINT_PHRASES) or len(lit.strip()) >= 3
                ):
                    unwrapped.append(lit)
        if unwrapped:
            details["unwrapped_literals"] = unwrapped
            findings.append(
                _finding(
                    "L10N_SLINT_UNWRAPPED_EXPR_LITERAL",
                    882,
                    slint_rel,
                    f"Found {len(unwrapped)} unwrapped string literal(s) in ternary/concatenated text/label binding(s): {unwrapped[:8]}.",
                )
            )

    lang_rel = "app/src/lang.rs"
    lang_text = _read_text(root / lang_rel)
    if lang_text is None:
        findings.append(_finding("L10N_LANG_RS_MISSING", 882, lang_rel, "Missing app/src/lang.rs."))
    else:
        fn_marker = "the_slint_file_shows_no_untranslated_text"
        idx = lang_text.find(fn_marker)
        if idx < 0:
            findings.append(
                _finding(
                    "L10N_LANG_GUARD_MISSING",
                    882,
                    lang_rel,
                    f"Missing {fn_marker} guard test in app/src/lang.rs.",
                )
            )
        else:
            snippet = lang_text[idx : idx + 2200]
            scans_exprs = ("?" in snippet and "+" in snippet) or ("ternary" in snippet.lower()) or ("@tr" in snippet and ("expr" in snippet.lower() or "split" in snippet or "find(" in snippet))
            if not scans_exprs:
                findings.append(
                    _finding(
                        "L10N_LANG_GUARD_SHALLOW",
                        882,
                        lang_rel,
                        f"{fn_marker} does not appear to scan ternary/? and + concatenated expression literals.",
                    )
                )

    main_rel = "app/src/main.rs"
    main_text = _read_text(root / main_rel)
    if main_text is None:
        findings.append(_finding("L10N_MAIN_RS_MISSING", 882, main_rel, "Missing app/src/main.rs."))
    else:
        if "_ => choice.label.clone()" in main_text:
            findings.append(
                _finding(
                    "L10N_CHOICE_FALLBACK_UNTRANSLATED",
                    882,
                    main_rel,
                    "apply_settings falls back to `_ => choice.label.clone()` instead of translating all 11 Choice variants.",
                )
            )
        missing_variants = [v for v in _CHOICE_VARIANTS if f"Choice::{v}" not in main_text]
        if missing_variants:
            findings.append(
                _finding(
                    "L10N_CHOICE_VARIANTS_MISSING",
                    882,
                    main_rel,
                    f"Missing explicit Choice translation arm(s): {', '.join(missing_variants)}.",
                )
            )
        for fn_name in ("show_fleet", "apply_first", "apply_saves", "apply_trophies"):
            pat = re.compile(rf"fn\s+{fn_name}\s*\([^)]*&\s*Texts")
            if not pat.search(main_text):
                details["missing_texts_routes"].append(f"{main_rel}:{fn_name}")
                findings.append(
                    _finding(
                        "L10N_TEXTS_ROUTE_MISSING",
                        882,
                        main_rel,
                        f"{fn_name} does not accept `&Texts` in app/src/main.rs.",
                    )
                )

    for rel in (
        "app/src/card.rs",
        "app/src/firstrun.rs",
        "app/src/vm/saves.rs",
        "app/src/vm/fleet.rs",
        "app/src/vm/trophies.rs",
    ):
        text = _read_text(root / rel)
        if text is None:
            findings.append(_finding("L10N_MODULE_MISSING", 882, rel, f"Missing {rel}."))
        elif "&Texts" not in text and "& Texts" not in text:
            details["missing_texts_routes"].append(rel)
            findings.append(
                _finding(
                    "L10N_MODULE_MISSING_TEXTS",
                    882,
                    rel,
                    f"{rel} does not route `&Texts` for localization.",
                )
            )

    return _check_result(882, findings, details)


def check_872_m19_updater_and_install_sh(root: Path) -> dict[str, Any]:
    """Audit #872 M19 save-preserving updater callers, env flags, and install.sh repo."""
    findings: list[dict[str, Any]] = []
    caller_hits: list[str] = []

    for rel in ("app/src/work.rs", "crates/cli/src/commands/hub.rs"):
        text = _read_text(root / rel)
        if text is None:
            findings.append(_finding("M19_FILE_MISSING", 872, rel, f"Missing {rel}."))
            continue
        code_only = text.split("#[cfg(test)]", 1)[0]
        if "update::update(" in code_only or "uncharted_core::update::update(" in code_only:
            caller_hits.append(rel)
        if "setup::install_all_pulled" in code_only and "bundle::install" in code_only and rel not in caller_hits:
            findings.append(
                _finding(
                    "M19_BYPASSES_UPDATER",
                    872,
                    rel,
                    f"{rel} invokes setup::install_all_pulled / bundle::install without calling update::update.",
                )
            )

    if not caller_hits:
        findings.append(
            _finding(
                "M19_NO_PRODUCTION_CALLER",
                872,
                "app/src/work.rs",
                "No non-test production caller of update::update found in app/src/work.rs or crates/cli/src/commands/hub.rs.",
            )
        )

    rust_update_blob = "\n".join(
        _read_text(root / rel) or ""
        for rel in ("crates/core/src/update.rs", "app/src/work.rs", "crates/cli/src/commands/hub.rs")
    )
    pkg_text = _read_text(root / "packaging/linux/package.sh")
    if pkg_text is None:
        findings.append(_finding("M19_PACKAGE_SH_MISSING", 872, "packaging/linux/package.sh", "Missing packaging/linux/package.sh."))
    for env_name in ("LINUX_BUILD", "NO_UPDATE_CHECK"):
        if env_name not in rust_update_blob:
            findings.append(
                _finding(
                    "M19_ENV_NOT_HONORED",
                    872,
                    "crates/core/src/update.rs",
                    f"Rust update-check logic does not honor {env_name}.",
                )
            )

    install_text = _read_text(root / "install.sh")
    if install_text is None:
        findings.append(_finding("M19_INSTALL_SH_MISSING", 872, "install.sh", "Missing install.sh."))
    else:
        if "spacepepperoni/uncharted_Linux" in install_text:
            findings.append(
                _finding(
                    "M19_INSTALL_SH_STALE_REPO",
                    872,
                    "install.sh",
                    "install.sh still points at spacepepperoni/uncharted_Linux instead of iannitram/Uncharted-Universal.",
                )
            )
        if "iannitram/Uncharted-Universal" not in install_text:
            findings.append(
                _finding(
                    "M19_INSTALL_SH_MISSING_CANONICAL_REPO",
                    872,
                    "install.sh",
                    "install.sh does not reference canonical repo iannitram/Uncharted-Universal.",
                )
            )

    return _check_result(872, findings, {"production_callers": caller_hits})


def check_940_m21_display_patcher_and_ffi(root: Path) -> dict[str, Any]:
    """Audit #940 M21 display patcher consolidation and unchanged runtime FFI wiring."""
    findings: list[dict[str, Any]] = []

    render_text = _read_text(root / "crates/core/src/render_size.rs")
    aspect_text = _read_text(root / "crates/core/src/aspect.rs")
    runtime_disp_text = _read_text(root / "crates/runtime/src/display.rs")
    bbgpu_text = _read_text(root / "gpu/shim/bbgpu.cpp")
    resize_h_text = _read_text(root / "gpu/shim/bbport_resize.h")

    if render_text is None:
        findings.append(_finding("M21_RENDER_SIZE_MISSING", 940, "crates/core/src/render_size.rs", "Missing crates/core/src/render_size.rs."))
    if aspect_text is None:
        findings.append(_finding("M21_ASPECT_MISSING", 940, "crates/core/src/aspect.rs", "Missing crates/core/src/aspect.rs."))
    if runtime_disp_text is None:
        findings.append(_finding("M21_RUNTIME_DISPLAY_MISSING", 940, "crates/runtime/src/display.rs", "Missing crates/runtime/src/display.rs."))
    else:
        if "uncharted_core::aspect::resize_needs_restart" not in runtime_disp_text and "aspect::resize_needs_restart" not in runtime_disp_text:
            findings.append(
                _finding(
                    "M21_RESIZE_NEEDS_RESTART_DUPLICATED",
                    940,
                    "crates/runtime/src/display.rs",
                    "crates/runtime/src/display.rs does not delegate resize_needs_restart to uncharted_core::aspect::resize_needs_restart.",
                )
            )
        if render_text is not None and "fn parse_size" in render_text and "fn game_res_env" in runtime_disp_text:
            findings.append(
                _finding(
                    "M21_DUPLICATE_WXH_PARSER",
                    940,
                    "crates/runtime/src/display.rs",
                    "Duplicate WxH parsers detected: parse_size in render_size.rs and game_res_env in runtime/src/display.rs.",
                )
            )

    cpp_blob = "\n".join(part for part in (bbgpu_text, resize_h_text) if part is not None)
    if bbgpu_text is None:
        findings.append(_finding("M21_BBGPU_MISSING", 940, "gpu/shim/bbgpu.cpp", "Missing gpu/shim/bbgpu.cpp."))
    if resize_h_text is None:
        findings.append(_finding("M21_RESIZE_HEADER_MISSING", 940, "gpu/shim/bbport_resize.h", "Missing gpu/shim/bbport_resize.h."))
    if cpp_blob:
        missing_ffi = [sym for sym in _RUNTIME_DISPLAY_FFI_CALLS if sym not in cpp_blob]
        if missing_ffi:
            findings.append(
                _finding(
                    "M21_CPP_FFI_UNCALLED",
                    940,
                    "gpu/shim/bbgpu.cpp",
                    f"C++ resize/display shim does not call runtime FFI symbol(s): {', '.join(missing_ffi)}.",
                )
            )
        duplicated_cpp = [
            sym
            for sym in ("BbResizeTracker", "bbgpu_fov_scale", "bbgpu_movie_fit_rect", "bbgpu_safe_area")
            if sym in cpp_blob and any(ffi not in cpp_blob for ffi in _RUNTIME_DISPLAY_FFI_CALLS)
        ]
        if duplicated_cpp:
            findings.append(
                _finding(
                    "M21_CPP_DISPLAY_DUPLICATION",
                    940,
                    "gpu/shim/bbport_resize.h",
                    f"C++ duplicates display helpers without delegating to FFI: {', '.join(duplicated_cpp)}.",
                )
            )

    return _check_result(940, findings)


def check_915_android_workspace_and_gamepad_drift(root: Path) -> dict[str, Any]:
    """Audit #915 android/apk standalone workspace drift, gamepad prompts, stick flick, and driver header parity."""
    findings: list[dict[str, Any]] = []

    cargo_rel = "android/apk/Cargo.toml"
    cargo_text = _read_text(root / cargo_rel)
    disp_rel = "android/apk/src/display.rs"
    disp_text = _read_text(root / disp_rel)
    if cargo_text is None:
        findings.append(_finding("ANDROID_CARGO_MISSING", 915, cargo_rel, f"Missing {cargo_rel}."))
    elif "[workspace]" in cargo_text and disp_text is not None:
        reimpl = [fn for fn in _ANDROID_DISPLAY_EXPORTS if f"fn {fn}" in disp_text]
        exports = _ANDROID_EXPORT_RE.findall(disp_text)
        if reimpl and exports:
            findings.append(
                _finding(
                    "ANDROID_STANDALONE_DISPLAY_DRIFT",
                    915,
                    cargo_rel,
                    f"Standalone [workspace] duplicates {len(reimpl)} display fn(s) and exports {len(exports)} uncharted_android_* C-ABI symbol(s).",
                )
            )
    if disp_text is None:
        findings.append(_finding("ANDROID_DISPLAY_MISSING", 915, disp_rel, f"Missing {disp_rel}."))

    pad_rel = "android/apk/src/gamepad.rs"
    pad_text = _read_text(root / pad_rel)
    if pad_text is None:
        findings.append(_finding("ANDROID_GAMEPAD_MISSING", 915, pad_rel, f"Missing {pad_rel}."))
    else:
        pad_lower = pad_text.lower()
        missing_kw = [kw for kw in _GAMEPAD_KEYWORDS if f'"{kw}"' not in pad_lower]
        if missing_kw:
            findings.append(
                _finding(
                    "ANDROID_GAMEPAD_PROMPT_KEYWORDS_MISSING",
                    915,
                    pad_rel,
                    f"PromptStyle::from_android_device missing keyword(s): {', '.join(missing_kw)}.",
                )
            )
        if "stick_x_held: bool" in pad_text:
            findings.append(
                _finding(
                    "ANDROID_GAMEPAD_STICK_BOOL_DRIFT",
                    915,
                    pad_rel,
                    "gamepad.rs uses `stick_x_held: bool` instead of directional `Option<Nav>`.",
                )
            )
        elif "Option<Nav>" not in pad_text:
            findings.append(
                _finding(
                    "ANDROID_GAMEPAD_STICK_NAV_MISSING",
                    915,
                    pad_rel,
                    "gamepad.rs does not track horizontal stick state via `Option<Nav>`.",
                )
            )

    drv_rs_rel = "android/apk/src/driver.rs"
    drv_h_rel = "android/driver_loader.h"
    drv_rs = _read_text(root / drv_rs_rel)
    drv_h = _read_text(root / drv_h_rel)
    if drv_rs is None:
        findings.append(_finding("ANDROID_DRIVER_RS_MISSING", 915, drv_rs_rel, f"Missing {drv_rs_rel}."))
    if drv_h is None:
        findings.append(_finding("ANDROID_DRIVER_H_MISSING", 915, drv_h_rel, f"Missing {drv_h_rel}."))
    if drv_rs is not None and drv_h is not None:
        rs_has_samsung = "VENDOR_ID_SAMSUNG" in drv_rs and bool(_SAMSUNG_VENDOR_RE.search(drv_rs))
        h_has_samsung = "VENDOR_ID_SAMSUNG" in drv_h and bool(_SAMSUNG_VENDOR_RE.search(drv_h))
        if rs_has_samsung != h_has_samsung or not rs_has_samsung:
            findings.append(
                _finding(
                    "ANDROID_VENDOR_SAMSUNG_DRIFT",
                    915,
                    drv_rs_rel,
                    "VENDOR_ID_SAMSUNG (0x144D) missing or out of parity between driver.rs and driver_loader.h.",
                )
            )
        rs_has_tuning = "android_vulkan_tuning" in drv_rs
        h_has_tuning = "android_vulkan_tuning" in drv_h
        if rs_has_tuning != h_has_tuning or not rs_has_tuning:
            findings.append(
                _finding(
                    "ANDROID_VULKAN_TUNING_DRIFT",
                    915,
                    drv_h_rel,
                    "android_vulkan_tuning struct missing or out of parity between driver.rs and driver_loader.h.",
                )
            )

    return _check_result(915, findings)


def check_854_android_signing_apk_scan_and_hub(root: Path) -> dict[str, Any]:
    """Audit #854 Android shared signing key, versioned APKs, ZIP scan, prepare gate, and hub wiring."""
    findings: list[dict[str, Any]] = []

    build_rel = "android/scripts/build_apks.sh"
    build_text = _read_text(root / build_rel)
    if build_text is None:
        findings.append(_finding("ANDROID_BUILD_APKS_MISSING", 854, build_rel, f"Missing {build_rel}."))
    else:
        if "debug.keystore" in build_text and "mktemp" in build_text:
            findings.append(
                _finding(
                    "ANDROID_EPHEMERAL_KEYSTORE",
                    854,
                    build_rel,
                    "build_apks.sh uses an ephemeral mktemp debug.keystore breaking SharedTokenProvider across U1/U2/U3.",
                )
            )
        if _ANDROID_APK_UNVERSIONED_RE.search(build_text):
            findings.append(
                _finding(
                    "ANDROID_UNVERSIONED_APK_NAME",
                    854,
                    build_rel,
                    "build_apks.sh emits unversioned uncharted-$game-thin.apk instead of uncharted-<game>-<version>.apk.",
                )
            )

    manifest_rel = "android/apk/manifests/u1/AndroidManifest.xml"
    manifest_text = _read_text(root / manifest_rel)
    if manifest_text is None:
        findings.append(_finding("ANDROID_MANIFEST_MISSING", 854, manifest_rel, f"Missing {manifest_rel}."))
    else:
        if _VERSION_CODE_1_RE.search(manifest_text) and _VERSION_NAME_STALE_RE.search(manifest_text):
            findings.append(
                _finding(
                    "ANDROID_MANIFEST_HARDCODED_VERSION",
                    854,
                    manifest_rel,
                    'AndroidManifest.xml hardcodes stale android:versionCode="1" and android:versionName="0.3.15".',
                )
            )

    scan_rel = "tools/check_no_game_data.sh"
    scan_text = _read_text(root / scan_rel)
    if scan_text is None:
        findings.append(_finding("ANDROID_NO_GAME_DATA_SH_MISSING", 854, scan_rel, f"Missing {scan_rel}."))
    elif ".apk" not in scan_text or not any(tok in scan_text for tok in ("unzip", "zipfile", "jar tf", "zipinfo")):
        findings.append(
            _finding(
                "ANDROID_APK_ZIP_SCAN_MISSING",
                854,
                scan_rel,
                "tools/check_no_game_data.sh does not inspect .apk ZIP contents for SELF/ELF payloads.",
            )
        )

    stage_rel = "android/scripts/stage_dropbox_game.sh"
    stage_text = _read_text(root / stage_rel)
    if stage_text is None:
        findings.append(_finding("ANDROID_STAGE_SCRIPT_MISSING", 854, stage_rel, f"Missing {stage_rel}."))
    else:
        required = ("uncharted-universal prepare", "boot-linked.bin", "content.bin", "patches.bin")
        missing_req = [tok for tok in required if tok not in stage_text]
        if missing_req:
            findings.append(
                _finding(
                    "ANDROID_STAGE_MISSING_PREPARE_GATE",
                    854,
                    stage_rel,
                    f"stage_dropbox_game.sh missing prepare gate token(s): {', '.join(missing_req)}.",
                )
            )

    hub_android_rel = "crates/core/src/hub_android.rs"
    hub_android_text = _read_text(root / hub_android_rel)
    if hub_android_text is None:
        findings.append(_finding("ANDROID_HUB_MANIFEST_MISSING", 854, hub_android_rel, f"Missing {hub_android_rel}."))
    else:
        callers = "\n".join(
            _read_text(root / rel) or ""
            for rel in ("crates/core/src/hub/service.rs", "crates/cli/src/commands/hub.rs")
        )
        if "AndroidHubManifest" not in callers and "hub_android::" not in callers:
            findings.append(
                _finding(
                    "ANDROID_HUB_MANIFEST_UNCALLED",
                    854,
                    "crates/core/src/hub/service.rs",
                    "AndroidHubManifest (hub_android) has no production caller in hub/service.rs or cli/commands/hub.rs.",
                )
            )

    return _check_result(854, findings)


def check_855_android_cpp_test_suites(root: Path) -> dict[str, Any]:
    """Audit #855 execution of all 3 Android host C++ test suites."""
    findings: list[dict[str, Any]] = []
    combined_parts: list[str] = []
    for rel in (
        "build.sh",
        "android/scripts/run_host_cpp_tests.sh",
        ".github/workflows/check.yml",
        "docs/ci-workflows-unblock-patch.md",
    ):
        text = _read_text(root / rel)
        if text is not None:
            combined_parts.append(text)

    if not (_read_text(root / "build.sh") or _read_text(root / "android/scripts/run_host_cpp_tests.sh")):
        findings.append(
            _finding(
                "ANDROID_CPP_RUNNER_MISSING",
                855,
                "android/scripts/run_host_cpp_tests.sh",
                "Missing both build.sh and android/scripts/run_host_cpp_tests.sh.",
            )
        )
    else:
        combined = "\n".join(combined_parts)
        missing_suites = [suite for suite in _ANDROID_CPP_TEST_SUITES if Path(suite).name not in combined]
        if missing_suites:
            findings.append(
                _finding(
                    "ANDROID_CPP_SUITE_NOT_WIRED",
                    855,
                    "android/scripts/run_host_cpp_tests.sh",
                    f"Missing Android host C++ test suite(s) in runner/CI: {', '.join(missing_suites)}.",
                )
            )

    return _check_result(855, findings)


def check_671_user_facing_text_fixes(root: Path) -> dict[str, Any]:
    """Audit #671 prepare file count, probe.c prepare hint, and Windows README raw-mouse claim."""
    findings: list[dict[str, Any]] = []

    prep_blob = "\n".join(
        _read_text(root / rel) or ""
        for rel in ("crates/core/src/prepare.rs", "crates/cli/src/commands/prepare.rs")
    )
    if not prep_blob.strip():
        findings.append(_finding("TEXT_PREPARE_RS_MISSING", 671, "crates/core/src/prepare.rs", "Missing prepare.rs."))
    else:
        if _PREPARE_U1_8_RE.search(prep_blob) or _PREPARE_U23_6_RE.search(prep_blob):
            findings.append(
                _finding(
                    "TEXT_PREPARE_OFF_BY_ONE_COUNT",
                    671,
                    "crates/core/src/prepare.rs",
                    "prepare.rs reports stale file count omitting install.json (8 vs 9 for U1, 6 vs 7 for U2/U3).",
                )
            )

    probe_rel = "src/probe.c"
    probe_text = _read_text(root / probe_rel)
    if probe_text is not None and "run prepare.py first" in probe_text:
        findings.append(
            _finding(
                "TEXT_PROBE_STALE_PREPARE_PY",
                671,
                probe_rel,
                "src/probe.c tells users 'run prepare.py first' instead of 'uncharted-universal prepare'.",
            )
        )

    win_readme_rel = "packaging/windows/README-Uncharted.txt"
    win_readme = _read_text(root / win_readme_rel)
    if win_readme is None:
        findings.append(_finding("TEXT_WINDOWS_README_MISSING", 671, win_readme_rel, f"Missing {win_readme_rel}."))
    elif "needs the 1.02 update folder" in win_readme:
        findings.append(
            _finding(
                "TEXT_WINDOWS_README_STALE_UPDATE_CLAIM",
                671,
                win_readme_rel,
                "README-Uncharted.txt still claims 'needs the 1.02 update folder' for raw mouse.",
            )
        )

    return _check_result(671, findings)


def run_all_checks(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 56 Wave 4 checks against repo_root and return structured JSON report."""
    checks = [
        check_882_l10n_slint_and_texts(repo_root),
        check_872_m19_updater_and_install_sh(repo_root),
        check_940_m21_display_patcher_and_ffi(repo_root),
        check_915_android_workspace_and_gamepad_drift(repo_root),
        check_854_android_signing_apk_scan_and_hub(repo_root),
        check_855_android_cpp_test_suites(repo_root),
        check_671_user_facing_text_fixes(repo_root),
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
    parser = argparse.ArgumentParser(description="Wave 56 Wave 4 auditor (#882, #872, #940, #915, #854, #855, #671).")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root to audit.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is present.")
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
