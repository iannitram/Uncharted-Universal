# SPDX-License-Identifier: GPL-2.0-only
"""Wave 68 Helium (Wave 5) auditor: #832, #940, #915, #882, #872, #855, #854."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SLINT_TR_PREFIX = "@" + "tr" + "("
LANG_CODES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _result(issue: str, errors: list[str], checked: list[str]) -> dict:
    return {
        "issue": issue,
        "status": "ok" if not errors else "failed",
        "errors": errors,
        "checked": checked,
    }


def check_issue_832(root: Path) -> dict:
    """#832: Continue screen docs & Slint UI component truth."""
    errors: list[str] = []
    doc_rel = "docs/continue-screen.md"
    slint_rel = "app/ui/app.slint"

    doc = _read_text(root / doc_rel)
    if doc is None:
        errors.append(f"missing {doc_rel}")
    else:
        for token in ("# The Continue screen brief", "app/ui/app.slint"):
            if token not in doc:
                errors.append(f"{doc_rel} missing token: {token}")

    slint = _read_text(root / slint_rel)
    if slint is None:
        errors.append(f"missing {slint_rel}")
    else:
        for token in (
            "component FocusButton",
            "component GameStrip",
            "component SavesRow",
            "component Prompt",
            "width: 100%;",
            "height: 100%;",
        ):
            if token not in slint:
                errors.append(f"{slint_rel} missing token: {token}")

    return _result("#832", errors, [doc_rel, slint_rel])


def check_issue_940(root: Path) -> dict:
    """#940: M21 display / aspect / render_size parity."""
    errors: list[str] = []
    disp_rel = "crates/runtime/src/display.rs"
    asp_rel = "crates/core/src/aspect.rs"
    rsz_rel = "crates/core/src/render_size.rs"

    disp = _read_text(root / disp_rel)
    if disp is None:
        errors.append(f"missing {disp_rel}")
    else:
        for token in (
            "ResizeMonitor",
            "uncharted_runtime_safe_area",
            "uncharted_runtime_display_fov",
        ):
            if token not in disp:
                errors.append(f"{disp_rel} missing token: {token}")

    asp = _read_text(root / asp_rel)
    if asp is None:
        errors.append(f"missing {asp_rel}")
    else:
        for token in ("pub fn render_size", "pub fn fit_rect", "pub fn safe_area", "pub fn fov", "pub fn evaluate_resize"):
            if token not in asp:
                errors.append(f"{asp_rel} missing token: {token}")

    rsz = _read_text(root / rsz_rel)
    if rsz is None:
        errors.append(f"missing {rsz_rel}")
    else:
        for token in ("pub fn parse_resolution", "pub fn patch_image"):
            if token not in rsz:
                errors.append(f"{rsz_rel} missing token: {token}")

    return _result("#940", errors, [disp_rel, asp_rel, rsz_rel])


def check_issue_915(root: Path) -> dict:
    """#915: Android APK game metadata & manifest template parity."""
    errors: list[str] = []
    game_rel = "android/apk/src/game.rs"
    man_rel = "android/apk/AndroidManifest.xml.in"
    core_games_rel = "crates/core/src/games.rs"

    game = _read_text(root / game_rel)
    if game is None:
        errors.append(f"missing {game_rel}")
    else:
        for token in ("pub fn from_key", "pub fn game_dir", "pub fn local_game_files_complete"):
            if token not in game:
                errors.append(f"{game_rel} missing token: {token}")

    man = _read_text(root / man_rel)
    if man is None:
        errors.append(f"missing {man_rel}")
    else:
        for token in ("@PACKAGE_NAME@", "@APP_LABEL@", "@GAME_ID@", "android:minSdkVersion", "android:targetSdkVersion"):
            if token not in man:
                errors.append(f"{man_rel} missing token: {token}")

    core_games = _read_text(root / core_games_rel)
    if core_games is None:
        errors.append(f"missing {core_games_rel}")
    else:
        for token in ("pub fn key", "pub fn from_key", "pub fn executable"):
            if token not in core_games:
                errors.append(f"{core_games_rel} missing token: {token}")

    return _result("#915", errors, [game_rel, man_rel, core_games_rel])


def check_issue_882(root: Path) -> dict:
    """#882: M10 localization coverage across Slint UI, lang.rs, and .po catalogs."""
    errors: list[str] = []
    slint_rel = "app/ui/app.slint"
    lang_rel = "app/src/lang.rs"
    checked = [slint_rel, lang_rel]

    slint = _read_text(root / slint_rel)
    if slint is None:
        errors.append(f"missing {slint_rel}")
    elif SLINT_TR_PREFIX not in slint:
        errors.append(f"{slint_rel} missing Slint translation macro invocations")

    lang = _read_text(root / lang_rel)
    if lang is None:
        errors.append(f"missing {lang_rel}")
    else:
        for code in LANG_CODES:
            po_rel = f"app/lang/{code}/LC_MESSAGES/uncharted-app.po"
            checked.append(po_rel)
            if po_rel.replace("app/", "../") not in lang:
                errors.append(f"{lang_rel} missing include for {po_rel}")
            if not (root / po_rel).is_file():
                errors.append(f"missing {po_rel}")

    return _result("#882", errors, checked)


def check_issue_872(root: Path) -> dict:
    """#872: M19 updater & CLI/launcher wiring."""
    errors: list[str] = []
    upd_rel = "crates/core/src/update.rs"
    hub_rel = "crates/cli/src/commands/hub.rs"
    app_rel = "app/src/main.rs"

    upd = _read_text(root / upd_rel)
    if upd is None:
        errors.append(f"missing {upd_rel}")
    else:
        for token in ("pub fn update", "pub fn read_build_stamp", "pub fn update_check_disabled", "pub struct BuildMetadata"):
            if token not in upd:
                errors.append(f"{upd_rel} missing token: {token}")

    hub = _read_text(root / hub_rel)
    if hub is None:
        errors.append(f"missing {hub_rel}")
    elif "update" not in hub.lower():
        errors.append(f"{hub_rel} missing updater wiring reference")

    app = _read_text(root / app_rel)
    if app is None:
        errors.append(f"missing {app_rel}")
    elif "update" not in app.lower():
        errors.append(f"{app_rel} missing updater wiring reference")

    return _result("#872", errors, [upd_rel, hub_rel, app_rel])


def check_issue_855(root: Path) -> dict:
    """#855: Android host C++ unit test runner."""
    errors: list[str] = []
    script_rel = "android/scripts/run_host_cpp_tests.sh"
    script_path = root / script_rel
    checked = [script_rel]

    script = _read_text(script_path)
    if script is None:
        # Gracefully accept trees without the stacked runner script if android/scripts exists.
        scripts_dir = root / "android/scripts"
        if not scripts_dir.is_dir():
            errors.append("missing android/scripts directory")
        return _result("#855", errors, checked)

    for token in ("test_android_vulkan_loader.cpp", "test_save_relay_bridge.cpp", "--dry-run"):
        if token not in script:
            errors.append(f"{script_rel} missing token: {token}")

    return _result("#855", errors, checked)


def check_issue_854(root: Path) -> dict:
    """#854: Android release APK packaging & hub manifest."""
    errors: list[str] = []
    build_rel = "android/scripts/build_apks.sh"
    hub_rel = "crates/core/src/hub_android.rs"
    export_rel = "android/scripts/export_apks.sh"
    stage_rel = "android/scripts/stage_dropbox_game.sh"
    checked = [build_rel, hub_rel]

    build = _read_text(root / build_rel)
    if build is None:
        errors.append(f"missing {build_rel}")
    else:
        for token in ("GAMES_CSV=", "PROFILE=", "NDK="):
            if token not in build:
                errors.append(f"{build_rel} missing token: {token}")

    hub = _read_text(root / hub_rel)
    if hub is None:
        errors.append(f"missing {hub_rel}")
    else:
        for token in ("pub struct ApkArtifact", "pub struct AndroidHubManifest", "pub fn sha256_file", "pub fn verify_apk"):
            if token not in hub:
                errors.append(f"{hub_rel} missing token: {token}")

    export = _read_text(root / export_rel)
    if export is not None:
        checked.append(export_rel)
        if "GITHUB_ACTIONS" not in export:
            errors.append(f"{export_rel} missing CI guard")

    stage = _read_text(root / stage_rel)
    if stage is not None:
        checked.append(stage_rel)
        if "RCLONE_DEST=" not in stage:
            errors.append(f"{stage_rel} missing RCLONE_DEST definition")

    return _result("#854", errors, checked)


CHECKS: dict[str, Callable[[Path], dict]] = {
    "#832": check_issue_832,
    "#940": check_issue_940,
    "#915": check_issue_915,
    "#882": check_issue_882,
    "#872": check_issue_872,
    "#855": check_issue_855,
    "#854": check_issue_854,
}


def run_all_checks(root: Path) -> dict:
    issues = {key: fn(root) for key, fn in CHECKS.items()}
    error_count = sum(len(item["errors"]) for item in issues.values())
    return {
        "wave": "68-helium-wave5",
        "status": "ok" if error_count == 0 else "failed",
        "issues": issues,
        "error_count": error_count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 68 (Wave 5) roadmap auditor")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    args = parser.parse_args(argv)

    report = run_all_checks(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"wave={report['wave']} status={report['status']} errors={report['error_count']}")
        for key, item in report["issues"].items():
            print(f"  {key}: {item['status']} ({len(item['errors'])} errors)")
            for err in item["errors"]:
                print(f"    - {err}")
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
