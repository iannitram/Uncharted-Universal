# Teaching guide — What it does: Audits tune/vm benchmark parsing dedup (#943), Windows ViGEmBus driver hygiene (#624), and overlay gamepad nav readiness (#167).
# How it fits: Read-only Wave 4 checker in Wave Train 19; pure Python 3 stdlib supporting JSON report mode and --strict CI gating.
# What to read next: docs/tune-bench-dedup-and-controller-hygiene-plan.md and tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ISSUES = [943, 624, 167]
SELF_REL_PATHS = {
    "tools/check_tune_bench_dedup_and_controller_hygiene.py",
    "tests/test_wave49_tune_bench_dedup_and_controller_hygiene.py",
}
SCAN_SUFFIXES = {".sh", ".ps1", ".bat", ".cmd", ".py"}


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _add_finding(
    findings: list[dict[str, Any]],
    check_id: str,
    code: str,
    path: str,
    detail: str,
) -> None:
    findings.append(
        {
            "check": check_id,
            "code": code,
            "path": path,
            "detail": detail,
        }
    )


def _check_tune_bench_and_upscaler_dedup_943(root: Path) -> dict[str, Any]:
    check_id = "tune_bench_and_upscaler_dedup_943"
    findings: list[dict[str, Any]] = []
    tune_rel = "crates/core/src/tune.rs"
    settings_rel = "app/src/vm/settings.rs"
    tune_text = _read_text(root / tune_rel)
    settings_text = _read_text(root / settings_rel)

    if tune_text is None or settings_text is None:
        missing = []
        if tune_text is None:
            missing.append(tune_rel)
        if settings_text is None:
            missing.append(settings_rel)
        _add_finding(
            findings,
            check_id,
            "tune_or_vm_settings_missing",
            ", ".join(missing),
            f"Missing required source file(s): {', '.join(missing)}",
        )
    else:
        if 'r["avg_fps"].as_f64()' in settings_text and "parse_bench" not in settings_text:
            _add_finding(
                findings,
                check_id,
                "vm_settings_unvalidated_raw_bench_json",
                settings_rel,
                "Parses raw r[\"avg_fps\"].as_f64() without calling parse_bench.",
            )

        if "pub fn bench_from(" in tune_text or "pub fn cards_from(" in tune_text:
            exposed = []
            if "pub fn bench_from(" in tune_text:
                exposed.append("pub fn bench_from(")
            if "pub fn cards_from(" in tune_text:
                exposed.append("pub fn cards_from(")
            _add_finding(
                findings,
                check_id,
                "tune_unused_bench_from_or_cards_from",
                tune_rel,
                f"Still exposes unused helper(s): {', '.join(exposed)}.",
            )

        unreachable = [
            label
            for label in ("fsr411", "xess")
            if f'"{label}"' in settings_text and f'"{label}"' not in tune_text
        ]
        if unreachable:
            _add_finding(
                findings,
                check_id,
                "vm_settings_unreachable_upscaler_labels",
                settings_rel,
                f"Contains upscaler label(s) not emitted by tune.rs: {', '.join(unreachable)}.",
            )

    return {
        "id": check_id,
        "issues": [943],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_windows_vigembus_driver_hygiene_624(root: Path) -> dict[str, Any]:
    check_id = "windows_vigembus_driver_hygiene_624"
    findings: list[dict[str, Any]] = []
    scan_dirs = [root / "packaging" / "windows", root / "tools", root / "tests"]

    vgamepad_pattern = re.compile(r"pip\s+install\s+vgamepad|vgamepad==", re.IGNORECASE)
    vigem_msi_pattern = re.compile(r"msiexec.*vigembus|vigembus.*msiexec", re.IGNORECASE | re.DOTALL)

    for base in scan_dirs:
        if not base.is_dir():
            continue
        for file_path in sorted(base.rglob("*")):
            if not file_path.is_file() or file_path.suffix.lower() not in SCAN_SUFFIXES:
                continue
            rel = file_path.relative_to(root).as_posix()
            if rel in SELF_REL_PATHS:
                continue
            text = _read_text(file_path)
            if text is None:
                continue
            if vgamepad_pattern.search(text) or vigem_msi_pattern.search(text):
                _add_finding(
                    findings,
                    check_id,
                    "automated_vgamepad_or_unattended_vigem_msi",
                    rel,
                    "Script invokes pip install vgamepad, vgamepad==, or msiexec with ViGEmBus.",
                )

    guard_found = False
    plan_rel = "docs/tune-bench-dedup-and-controller-hygiene-plan.md"
    plan_text = _read_text(root / plan_rel)
    if plan_text is not None and "sc query vigembus" in plan_text.lower():
        guard_found = True

    win_dir = root / "packaging" / "windows"
    if not guard_found and win_dir.is_dir():
        for file_path in sorted(win_dir.rglob("*")):
            if not file_path.is_file():
                continue
            text = _read_text(file_path)
            if text is not None and "sc query vigembus" in text.lower():
                guard_found = True
                break

    if not guard_found:
        _add_finding(
            findings,
            check_id,
            "missing_vigembus_preflight_guard",
            plan_rel,
            "No 'sc query ViGEmBus' preflight guard found in packaging/windows/ or plan doc.",
        )

    return {
        "id": check_id,
        "issues": [624],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_game_mode_menu_after_1_0_boundary_167(root: Path) -> dict[str, Any]:
    check_id = "game_mode_menu_after_1_0_boundary_167"
    findings: list[dict[str, Any]] = []
    overlay_rel = "gpu/shim/bbport_overlay.cpp"
    overlay_text = _read_text(root / overlay_rel)

    if overlay_text is None or "ImGuiConfigFlags_NavEnableGamepad" not in overlay_text:
        reason = (
            "Overlay source file is missing."
            if overlay_text is None
            else "Missing ImGuiConfigFlags_NavEnableGamepad flag."
        )
        _add_finding(
            findings,
            check_id,
            "overlay_missing_gamepad_nav_flag",
            overlay_rel,
            reason,
        )

    return {
        "id": check_id,
        "issues": [167],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        _check_tune_bench_and_upscaler_dedup_943(root),
        _check_windows_vigembus_driver_hygiene_624(root),
        _check_game_mode_menu_after_1_0_boundary_167(root),
    ]
    all_findings = [f for check in checks for f in check["findings"]]
    return {
        "schema_version": 1,
        "checker": "check_tune_bench_dedup_and_controller_hygiene",
        "root": str(root),
        "issues": list(ISSUES),
        "checks": checks,
        "findings": all_findings,
        "finding_count": len(all_findings),
        "ok": len(all_findings) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit for #943, #624, and #167."
    )
    parser.add_argument("--root", default=".", help="Repository root to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = run_audit(Path(args.root))
    report["strict"] = bool(args.strict)

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        status = "PASS" if report["ok"] else "FINDINGS"
        print(f"[{status}] finding_count={report['finding_count']}")
        for finding in report["findings"]:
            print(f"  - ({finding['check']}) {finding['code']}: {finding['path']} — {finding['detail']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
