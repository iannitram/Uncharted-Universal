# Teaching guide — What it does: Audits M21 display/ResizeMonitor consolidation, android/apk drift, M19 updater wiring, and M10 Slint/Rust localization.
# How it fits: Wave Train 22 (Wave 52, Refs #940, #915, #872, #882, GPL-2.0-only).
# What to read next: docs/m19-updater-wiring-plan.md and tests/test_wave52_m21_apk_m19_updater_and_l10n.py
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 52
ISSUES = [940, 915, 872, 882]
CHECKER_ISSUES = ISSUES

DEAD_RUNTIME_DISPLAY_EXPORTS = (
    "uncharted_runtime_display_fov",
    "uncharted_runtime_movie_fit_rect",
    "uncharted_runtime_resize_needs_restart",
    "uncharted_runtime_safe_area",
)
CONTROLLER_FAMILY_TOKENS = ("xbox", "xinput", "sixaxis", "pro controller")
LINUX_PACKAGE_MARKERS = ("LINUX_BUILD", "NO_UPDATE_CHECK")
STATUS_HELPERS = ("show_fleet", "apply_first", "apply_saves", "apply_trophies")

_SLINT_PROP_RE = re.compile(r"\b(?:text|label)\s*:\s*([^;]+);")
_QUOTED_STR_RE = re.compile(r'"([^"\\]*(?:\\.[^"\\]*)*)"')
_TR_CALL_RE = re.compile(r"@tr\s*\(")
_EMPTY_WORKSPACE_RE = re.compile(r"^\s*\[workspace\]\s*$", re.MULTILINE)
_STATUS_HELPER_SIG_RE = re.compile(
    r"\bfn\s+(" + "|".join(STATUS_HELPERS) + r")\s*\(([^)]*)\)"
)


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(code: str, rel_file: str, line: int, message: str) -> dict[str, Any]:
    return {"code": code, "file": rel_file, "line": line, "message": message}


def find_untranslated_slint_ternary_literals(slint_text: str) -> list[tuple[int, str]]:
    """Detect untranslated string literals on Slint text:/label: properties, including ternaries."""
    hits: list[tuple[int, str]] = []
    for lineno, raw_line in enumerate(slint_text.splitlines(), start=1):
        code = raw_line.split("//", 1)[0]
        prop_match = _SLINT_PROP_RE.search(code)
        if not prop_match:
            continue
        expr = prop_match.group(1).strip()
        if not _QUOTED_STR_RE.search(expr):
            continue
        if _TR_CALL_RE.search(expr):
            # Ignore expressions where every quoted literal is wrapped inside @tr(...).
            stripped = re.sub(r'@tr\s*\(\s*"(?:[^"\\]|\\.)*"\s*(?:,[^)]*)?\)', "", expr)
            if not _QUOTED_STR_RE.search(stripped):
                continue
        for lit in _QUOTED_STR_RE.findall(expr):
            if any(ch.isalpha() for ch in lit):
                hits.append((lineno, expr))
                break
    return hits


def _check_m21_display_and_resize_consolidation(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    disp_rel = "crates/runtime/src/display.rs"
    disp_text = _read_text(repo_root / disp_rel)
    if disp_text is not None:
        has_parse_size = False
        has_game_res_env = False
        game_res_line = 1
        for lineno, line in enumerate(disp_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            for export in DEAD_RUNTIME_DISPLAY_EXPORTS:
                if re.search(rf"\bfn\s+{export}\b", code):
                    findings.append(
                        _finding(
                            "DEAD_RUNTIME_DISPLAY_C_EXPORTS",
                            disp_rel,
                            lineno,
                            f"Uncalled C export '{export}' remains in display.rs",
                        )
                    )
            if re.search(r"\bstruct\s+ResizeMonitor\b", code):
                findings.append(
                    _finding(
                        "DEAD_RUNTIME_DISPLAY_C_EXPORTS",
                        disp_rel,
                        lineno,
                        "Duplicate struct ResizeMonitor in runtime display.rs",
                    )
                )
            if re.search(r"\bfn\s+parse_size\b", code):
                has_parse_size = True
            if re.search(r"\bfn\s+game_res_env\b", code):
                has_game_res_env = True
                game_res_line = lineno
        if has_parse_size and has_game_res_env:
            findings.append(
                _finding(
                    "DEAD_RUNTIME_DISPLAY_C_EXPORTS",
                    disp_rel,
                    game_res_line,
                    "Duplicate WxH parsers (fn parse_size and fn game_res_env) coexist in display.rs",
                )
            )

    resize_rel = "gpu/shim/bbport_resize.h"
    resize_text = _read_text(repo_root / resize_rel)
    if resize_text is not None:
        for lineno, line in enumerate(resize_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if re.search(r"\b(?:class|struct)\s+BbResizeTracker\b", code):
                findings.append(
                    _finding(
                        "DUPLICATE_SHIM_RESIZE_TRACKER",
                        resize_rel,
                        lineno,
                        "BbResizeTracker reimplemented in gpu/shim/bbport_resize.h outside uncharted_core",
                    )
                )

    return {
        "id": "check_m21_display_and_resize_consolidation",
        "issue": 940,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_android_apk_workspace_and_gamepad_drift(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    cargo_rel = "android/apk/Cargo.toml"
    cargo_text = _read_text(repo_root / cargo_rel)
    if cargo_text is not None:
        match = _EMPTY_WORKSPACE_RE.search(cargo_text)
        if match:
            after = cargo_text[match.end() :]
            next_section = re.search(r"^\s*\[", after, re.MULTILINE)
            ws_body = after[: next_section.start()] if next_section else after
            if "members" not in ws_body:
                line_no = cargo_text[: match.start()].count("\n") + 1
                findings.append(
                    _finding(
                        "ANDROID_APK_ISOLATED_WORKSPACE",
                        cargo_rel,
                        line_no,
                        "android/apk/Cargo.toml declares an empty standalone [workspace]",
                    )
                )

    disp_rel = "android/apk/src/display.rs"
    disp_text = _read_text(repo_root / disp_rel)
    if disp_text is not None:
        for lineno, line in enumerate(disp_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            exp = re.search(r"\bfn\s+(uncharted_android_[A-Za-z0-9_]*)\b", code)
            if exp:
                findings.append(
                    _finding(
                        "DEAD_ANDROID_DISPLAY_EXPORTS",
                        disp_rel,
                        lineno,
                        f"Dead C-ABI display wrapper '{exp.group(1)}' remains in android/apk/src/display.rs",
                    )
                )

    pad_rel = "android/apk/src/gamepad.rs"
    pad_text = _read_text(repo_root / pad_rel)
    if pad_text is not None:
        lower = pad_text.lower()
        for lineno, line in enumerate(pad_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if re.search(r"\bstick_x_held\s*:\s*bool\b", code):
                findings.append(
                    _finding(
                        "ANDROID_GAMEPAD_CLASSIFIER_DRIFT",
                        pad_rel,
                        lineno,
                        "gamepad.rs uses stick_x_held: bool instead of Option<Nav>",
                    )
                )
        missing_families = [tok for tok in CONTROLLER_FAMILY_TOKENS if f'"{tok}"' not in lower]
        if missing_families:
            findings.append(
                _finding(
                    "ANDROID_GAMEPAD_CLASSIFIER_DRIFT",
                    pad_rel,
                    1,
                    f"gamepad.rs missing controller family tokens: {missing_families}",
                )
            )

    return {
        "id": "check_android_apk_workspace_and_gamepad_drift",
        "issue": 915,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_m19_updater_wiring_and_markers(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    hub_rel = "crates/cli/src/commands/hub.rs"
    hub_text = _read_text(repo_root / hub_rel)
    if hub_text is not None and "bundle::install" in hub_text and "update::update" not in hub_text:
        line_no = 1
        for idx, line in enumerate(hub_text.splitlines(), start=1):
            if "bundle::install" in line:
                line_no = idx
                break
        findings.append(
            _finding(
                "CLI_HUB_BYPASSES_SAVE_PRESERVING_UPDATE",
                hub_rel,
                line_no,
                "hub.rs calls bundle::install without update::update save-preserving path",
            )
        )

    work_rel = "app/src/work.rs"
    work_text = _read_text(repo_root / work_rel)
    if (
        work_text is not None
        and "PairPull" in work_text
        and "bundle::install" in work_text
        and "update::update" not in work_text
    ):
        line_no = 1
        for idx, line in enumerate(work_text.splitlines(), start=1):
            if "bundle::install" in line:
                line_no = idx
                break
        findings.append(
            _finding(
                "APP_WORK_MISSING_UPDATE_WIRING",
                work_rel,
                line_no,
                "app/src/work.rs handles PairPull via bundle::install without update::update",
            )
        )

    pkg_rel = "packaging/linux/package.sh"
    pkg_text = _read_text(repo_root / pkg_rel)
    update_text = _read_text(repo_root / "crates/core/src/update.rs") or ""
    if pkg_text is not None:
        for lineno, line in enumerate(pkg_text.splitlines(), start=1):
            code = line.split("#", 1)[0]
            for marker in LINUX_PACKAGE_MARKERS:
                if marker in code and marker not in update_text:
                    findings.append(
                        _finding(
                            "UNREAD_LINUX_PACKAGE_MARKERS",
                            pkg_rel,
                            lineno,
                            f"package.sh writes marker '{marker}' with no reader in crates/core/src/update.rs",
                        )
                    )

    return {
        "id": "check_m19_updater_wiring_and_markers",
        "issue": 872,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_m10_slint_and_choice_localization(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    slint_rel = "app/ui/app.slint"
    slint_text = _read_text(repo_root / slint_rel)
    if slint_text is not None:
        for lineno, expr in find_untranslated_slint_ternary_literals(slint_text):
            findings.append(
                _finding(
                    "SLINT_UNTRANSLATED_TERNARY_OR_LITERAL",
                    slint_rel,
                    lineno,
                    f"Untranslated Slint text/label expression: {expr}",
                )
            )

    main_rel = "app/src/main.rs"
    main_text = _read_text(repo_root / main_rel)
    if main_text is not None:
        for lineno, line in enumerate(main_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if re.search(r"_\s*=>\s*choice\.label\.clone\(\)", code):
                findings.append(
                    _finding(
                        "INCOMPLETE_CHOICE_LABEL_TRANSLATION",
                        main_rel,
                        lineno,
                        "Choice label match falls back to untranslated choice.label.clone()",
                    )
                )
            sig = _STATUS_HELPER_SIG_RE.search(code)
            if sig and "&Texts" not in sig.group(2):
                findings.append(
                    _finding(
                        "UNLOCALIZED_STATUS_HELPERS",
                        main_rel,
                        lineno,
                        f"Helper '{sig.group(1)}' does not accept texts: &Texts",
                    )
                )

    return {
        "id": "check_m10_slint_and_choice_localization",
        "issue": 882,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 52 checks for #940, #915, #872, and #882."""
    root = Path(repo_root)
    checks = [
        _check_m21_display_and_resize_consolidation(root),
        _check_android_apk_workspace_and_gamepad_drift(root),
        _check_m19_updater_wiring_and_markers(root),
        _check_m10_slint_and_choice_localization(root),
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 52 M21 display/ResizeMonitor, android/apk, M19 updater, and M10 localization."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to repository root (defaults to parent of tools/).",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any finding is reported.",
    )
    args = parser.parse_args(argv)
    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report["ok"] else "FINDINGS"
        print(f"wave52 m21/apk/m19/l10n [{status}]: {report['finding_count']} finding(s)")
        for check in report["checks"]:
            for item in check["findings"]:
                print(f"  [{item['code']}] {item['file']}:{item['line']} {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
