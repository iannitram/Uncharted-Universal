# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Wave 72 (Wave 5) static auditor for continue-screen docs, M21 display scaling, APK identity drift, Slint l10n, M19 updater, host C++ tests, and Android packaging.
# How it fits: Complements tests/test_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py and docs/wave72-gpu-sidequeue-pgo-wave64-m21-l10n-updater-and-apk-plan.md.
# What to read next: tools/check_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ISSUES = ("#832", "#940", "#915", "#882", "#872", "#855", "#854")
LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")


def _add(findings: list[dict[str, str]], issue: str, severity: str, path: str, message: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": path, "message": message})


def _read_text(root: Path, rel: str, issue: str, findings: list[dict[str, str]]) -> str | None:
    target = root / rel
    if not target.is_file():
        _add(findings, issue, "error", rel, f"missing required file: {rel}")
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _require_tokens(
    findings: list[dict[str, str]],
    issue: str,
    rel: str,
    text: str,
    tokens: tuple[str, ...],
) -> None:
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"missing required token: {tok}")


def check_832_continue_screen(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate docs/continue-screen.md and app/ui/app.slint Continue screen anchors."""
    doc_rel = "docs/continue-screen.md"
    slint_rel = "app/ui/app.slint"
    doc_text = _read_text(root, doc_rel, "#832", findings)
    slint_text = _read_text(root, slint_rel, "#832", findings)

    if doc_text is not None:
        _require_tokens(
            findings,
            "#832",
            doc_rel,
            doc_text,
            (
                "# The Continue screen brief: Uncharted 1, 2 and 3",
                "## Save card fields",
                "## Actions",
                "## Controller path, all states",
                "<data>/input.ini",
                "mouse_raw",
                "mouse_aim_sensitivity",
                "BB_SAVEDATA_DIRS",
            ),
        )
    if slint_text is not None:
        _require_tokens(
            findings,
            "#832",
            slint_rel,
            slint_text,
            ("FocusButton", "GameStrip", "SavesRow", "Prompt"),
        )


def check_940_m21_display_scaling(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate M21 display scaling exports across runtime and core crates."""
    disp_rel = "crates/runtime/src/display.rs"
    aspect_rel = "crates/core/src/aspect.rs"
    rsize_rel = "crates/core/src/render_size.rs"

    disp_text = _read_text(root, disp_rel, "#940", findings)
    aspect_text = _read_text(root, aspect_rel, "#940", findings)
    rsize_text = _read_text(root, rsize_rel, "#940", findings)

    if disp_text is not None:
        _require_tokens(
            findings,
            "#940",
            disp_rel,
            disp_text,
            ("ResizeMonitor", "uncharted_runtime_safe_area", "uncharted_runtime_display_fov"),
        )
    if aspect_text is not None:
        _require_tokens(findings, "#940", aspect_rel, aspect_text, ("pub fn render_size(",))
    if rsize_text is not None:
        _require_tokens(findings, "#940", rsize_rel, rsize_text, ("pub fn to_byte_write(", "Error::RenderSize"))


def check_915_apk_identity_drift(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate thin APK identity alignment against AndroidManifest template and games.rs."""
    apk_rel = "android/apk/src/game.rs"
    manifest_rel = "android/apk/AndroidManifest.xml.in"
    games_rel = "crates/core/src/games.rs"

    apk_text = _read_text(root, apk_rel, "#915", findings)
    manifest_text = _read_text(root, manifest_rel, "#915", findings)
    games_text = _read_text(root, games_rel, "#915", findings)

    if apk_text is not None:
        _require_tokens(findings, "#915", apk_rel, apk_text, ("pub const fn key(",))
    if manifest_text is not None:
        _require_tokens(
            findings,
            "#915",
            manifest_rel,
            manifest_text,
            ("<manifest", 'package="@PACKAGE_NAME@"', "<application", "<activity"),
        )
    if games_text is not None:
        _require_tokens(findings, "#915", games_rel, games_text, ("pub fn key(", "Uncharted"))


def check_882_slint_l10n(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate Slint translation macro usage, lang.rs wiring, and all 7 PO catalogues."""
    slint_rel = "app/ui/app.slint"
    lang_rel = "app/src/lang.rs"
    slint_text = _read_text(root, slint_rel, "#882", findings)
    lang_text = _read_text(root, lang_rel, "#882", findings)

    tr_token = "@" + "tr("
    if slint_text is not None:
        tr_hits = slint_text.count(tr_token)
        if tr_hits < 10:
            _add(findings, "#882", "error", slint_rel, f"expected >= 10 Slint tr macro calls, found {tr_hits}")

    if lang_text is not None:
        _require_tokens(findings, "#882", lang_rel, lang_text, ("LC_MESSAGES/uncharted-app.po",))
        for loc in LOCALES:
            if loc not in lang_text:
                _add(findings, "#882", "error", lang_rel, f"missing locale reference: {loc}")

    for loc in LOCALES:
        po_rel = f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po"
        po_text = _read_text(root, po_rel, "#882", findings)
        if po_text is None:
            continue
        msgids = len(re.findall(r'^msgid "', po_text, re.M))
        if msgids < 50:
            _add(findings, "#882", "warning", po_rel, f"expected >= 50 msgid entries, found {msgids}")


def check_872_m19_updater(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate M19 backup-first updater in core, hub CLI, and app entry point."""
    upd_rel = "crates/core/src/update.rs"
    hub_rel = "crates/cli/src/commands/hub.rs"
    main_rel = "app/src/main.rs"

    upd_text = _read_text(root, upd_rel, "#872", findings)
    hub_text = _read_text(root, hub_rel, "#872", findings)
    main_text = _read_text(root, main_rel, "#872", findings)

    if upd_text is not None:
        _require_tokens(
            findings,
            "#872",
            upd_rel,
            upd_text,
            ("pub struct Updated", "pub fn update(", "backup::backup_saves(", "saves::is_synced("),
        )
    if hub_text is not None:
        _require_tokens(findings, "#872", hub_rel, hub_text, ("pub fn hub(", "update"))
    if main_text is not None:
        _require_tokens(findings, "#872", main_rel, main_text, ("hub",))


def check_855_android_host_cpp_tests(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate Android host C++ tests and their driver/relay units."""
    test_files = (
        "android/test_save_relay_bridge.cpp",
        "android/test_save_relay_real.cpp",
        "android/test_wave17_driver_loader.cpp",
    )
    for rel in test_files:
        text = _read_text(root, rel, "#855", findings)
        if text is not None:
            _require_tokens(findings, "#855", rel, text, ("int main(", "#include <cassert>"))

    dl_h = _read_text(root, "android/driver_loader.h", "#855", findings)
    dl_cpp = _read_text(root, "android/driver_loader.cpp", "#855", findings)
    sr_h = _read_text(root, "android/save_relay_bridge.h", "#855", findings)
    sr_cpp = _read_text(root, "android/save_relay_bridge.cpp", "#855", findings)

    if dl_h is not None:
        _require_tokens(findings, "#855", "android/driver_loader.h", dl_h, ("BbAndroidVulkanCaps",))
    if dl_cpp is not None:
        _require_tokens(findings, "#855", "android/driver_loader.cpp", dl_cpp, ("driver_loader.h",))
    if sr_h is not None:
        _require_tokens(findings, "#855", "android/save_relay_bridge.h", sr_h, ("SaveRelayHttpSink",))
    if sr_cpp is not None:
        _require_tokens(findings, "#855", "android/save_relay_bridge.cpp", sr_cpp, ("save_relay",))

    runner_path = root / "android/scripts/run_host_cpp_tests.sh"
    if runner_path.is_file():
        runner_text = runner_path.read_text(encoding="utf-8", errors="replace")
        if "test_save_relay_bridge.cpp" not in runner_text:
            _add(
                findings,
                "#855",
                "warning",
                "android/scripts/run_host_cpp_tests.sh",
                "runner script present but does not reference test_save_relay_bridge.cpp",
            )


def check_854_android_packaging(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate APK build script toolchain and hub_android.rs SHA-256 verification."""
    script_rel = "android/scripts/build_apks.sh"
    hub_rel = "crates/core/src/hub_android.rs"

    script_text = _read_text(root, script_rel, "#854", findings)
    hub_text = _read_text(root, hub_rel, "#854", findings)

    if script_text is not None:
        _require_tokens(findings, "#854", script_rel, script_text, ("aapt2", "zipalign", "apksigner"))
    if hub_text is not None:
        _require_tokens(findings, "#854", hub_rel, hub_text, ("pub fn sha256_file(", "pub fn is_valid_apk_path("))


def run_audit(repo_root: Path) -> dict[str, object]:
    """Run all Wave 5 checks against repo_root and return a structured report."""
    findings: list[dict[str, str]] = []
    check_832_continue_screen(repo_root, findings)
    check_940_m21_display_scaling(repo_root, findings)
    check_915_apk_identity_drift(repo_root, findings)
    check_882_slint_l10n(repo_root, findings)
    check_872_m19_updater(repo_root, findings)
    check_855_android_host_cpp_tests(repo_root, findings)
    check_854_android_packaging(repo_root, findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    return {
        "wave": 72,
        "group": "wave5",
        "repo_root": str(repo_root),
        "clean": error_count == 0 and warning_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "issues_checked": list(ISSUES),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 72 Wave 5 static auditor")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Path to repository root")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--strict", action="store_true", help="Fail on warnings as well as errors")
    args = parser.parse_args(argv)

    report = run_audit(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "CLEAN" if report["clean"] else "FAIL"
        print(
            f"Wave 72 Wave 5 audit: {status} "
            f"(errors={report['error_count']}, warnings={report['warning_count']})"
        )
        for item in report["findings"]:
            print(f"  [{item['severity'].upper()}] {item['issue']} {item['path']}: {item['message']}")

    if report["error_count"] > 0:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
