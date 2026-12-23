# Teaching guide — What it does: Audits shadPS4 triage doc accuracy (#838), MODS/continue/keyboard doc drift (#832), and U2/U3 playthrough acceptance (#77, #78).
# How it fits: Read-only Wave 5 checker in Wave Train 19; pure Python 3 stdlib supporting JSON report mode and --strict CI gating.
# What to read next: tests/test_wave49_shadps4_triage_mods_docs_and_acceptance.py and docs/shadps4-triage.md.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ISSUES = [838, 832, 77, 78]

MODS_DRIFT_TOKENS = (
    "dvdroot_ps4",
    "CUSA03173",
    'AppVer="01.09"',
    "patches/Bloodborne.xml",
    "~/.local/share/bbport",
    "--dump",
    "bash run.sh",
)

HISTORICAL_QUALIFIERS = (
    "deleted",
    "removed",
    "former",
    "historical",
    "legacy",
    "retired",
)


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


def _check_shadps4_triage_doc_accuracy_838(root: Path) -> dict[str, Any]:
    check_id = "shadps4_triage_doc_accuracy_838"
    findings: list[dict[str, Any]] = []
    triage_rel = "docs/shadps4-triage.md"
    triage_text = _read_text(root / triage_rel)

    if triage_text is None:
        _add_finding(
            findings,
            check_id,
            "shadps4_triage_missing",
            triage_rel,
            "Missing docs/shadps4-triage.md.",
        )
    else:
        lower = triage_text.lower()
        if (
            "screenshot and imgui overlay removed as a port trim" in lower
            or ("BbOverlay" not in triage_text and "DumpRaw" not in triage_text)
        ):
            _add_finding(
                findings,
                check_id,
                "triage_false_imgui_capture_removed_claim",
                triage_rel,
                "Claims screenshot/ImGui overlay removed or omits BbOverlay/DumpRaw.",
            )

        if "#4818 pending upstream" in lower:
            _add_finding(
                findings,
                check_id,
                "triage_stale_4818_pending_claim",
                triage_rel,
                "Still marks #4818 as pending upstream.",
            )

        if "vk_instance.cpp" not in triage_text:
            _add_finding(
                findings,
                check_id,
                "triage_missing_vk_instance_entry",
                triage_rel,
                "Omits vk_instance.cpp entry.",
            )

        if "runtime_file.c" in triage_text:
            unqualified = False
            for line in triage_text.splitlines():
                if "runtime_file.c" in line:
                    line_lower = line.lower()
                    if not any(q in line_lower for q in HISTORICAL_QUALIFIERS):
                        unqualified = True
                        break
            if unqualified:
                _add_finding(
                    findings,
                    check_id,
                    "triage_stale_deleted_runtime_file_c",
                    triage_rel,
                    "References deleted runtime_file.c without a historical/deleted qualifier.",
                )

    return {
        "id": check_id,
        "issues": [838],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_mods_continue_keyboard_docs_drift_832(root: Path) -> dict[str, Any]:
    check_id = "mods_continue_keyboard_docs_drift_832"
    findings: list[dict[str, Any]] = []
    mods_rel = "docs/MODS.md"
    mods_text = _read_text(root / mods_rel)

    if mods_text is None:
        _add_finding(
            findings,
            check_id,
            "mods_doc_missing",
            mods_rel,
            "Missing docs/MODS.md.",
        )

    for rel in (mods_rel, "docs/ru/MODS.md"):
        text = mods_text if rel == mods_rel else _read_text(root / rel)
        if text is None:
            continue
        hits = [tok for tok in MODS_DRIFT_TOKENS if tok in text]
        if hits:
            _add_finding(
                findings,
                check_id,
                "mods_doc_bloodborne_or_broken_cli_drift",
                rel,
                f"Contains Bloodborne/broken CLI leftover(s): {', '.join(hits)}.",
            )

    continue_rel = "docs/continue-screen.md"
    continue_text = _read_text(root / continue_rel)
    if continue_text is not None:
        clower = continue_text.lower()
        if "waiting for the owner's 'approved'" in clower or "python launcher" in clower:
            _add_finding(
                findings,
                check_id,
                "continue_screen_stale_draft_or_python_launcher",
                continue_rel,
                "Contains stale draft approval or Python launcher wording.",
            )

    keyboard_rel = "docs/keyboard-prompts.md"
    keyboard_text = _read_text(root / keyboard_rel)
    if keyboard_text is not None:
        has_empty_steam_deck = bool(
            re.search(r"## Steam Deck buttons \(Linux fork\)\s*\Z", keyboard_text)
        )
        if (
            "runtime_pad.c" in keyboard_text
            or "Tk keysym" in keyboard_text
            or has_empty_steam_deck
        ):
            reasons = []
            if "runtime_pad.c" in keyboard_text:
                reasons.append("runtime_pad.c")
            if "Tk keysym" in keyboard_text:
                reasons.append("Tk keysym")
            if has_empty_steam_deck:
                reasons.append("empty trailing Steam Deck section")
            _add_finding(
                findings,
                check_id,
                "keyboard_prompts_stale_c_or_tk_drift",
                keyboard_rel,
                f"Contains stale drift: {', '.join(reasons)}.",
            )

    return {
        "id": check_id,
        "issues": [832],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_m_u2_m_u3_playthrough_acceptance_77_78(root: Path) -> dict[str, Any]:
    check_id = "m_u2_m_u3_playthrough_acceptance_77_78"
    findings: list[dict[str, Any]] = []

    logs_candidates = [
        "crates/core/src/logs.rs",
        "crates/core/src/logs/mod.rs",
    ]
    has_playthrough_jsonl = False
    for rel in logs_candidates:
        text = _read_text(root / rel)
        if text is not None and "playthrough.jsonl" in text:
            has_playthrough_jsonl = True
            break
    if not has_playthrough_jsonl:
        _add_finding(
            findings,
            check_id,
            "missing_playthrough_jsonl_logger",
            "crates/core/src/logs.rs",
            "No playthrough.jsonl writer found in crates/core/src/logs.rs or logs/mod.rs.",
        )

    u2_rel = "docs/playthrough-u2.md"
    if not (root / u2_rel).is_file():
        _add_finding(
            findings,
            check_id,
            "missing_u2_playthrough_checklist_77",
            u2_rel,
            "Missing docs/playthrough-u2.md checklist for #77.",
        )

    u3_rel = "docs/playthrough-u3.md"
    if not (root / u3_rel).is_file():
        _add_finding(
            findings,
            check_id,
            "missing_u3_playthrough_checklist_78",
            u3_rel,
            "Missing docs/playthrough-u3.md checklist for #78.",
        )

    return {
        "id": check_id,
        "issues": [77, 78],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        _check_shadps4_triage_doc_accuracy_838(root),
        _check_mods_continue_keyboard_docs_drift_832(root),
        _check_m_u2_m_u3_playthrough_acceptance_77_78(root),
    ]
    all_findings = [f for check in checks for f in check["findings"]]
    return {
        "schema_version": 1,
        "checker": "check_shadps4_triage_mods_docs_and_acceptance",
        "root": str(root),
        "issues": list(ISSUES),
        "checks": checks,
        "findings": all_findings,
        "finding_count": len(all_findings),
        "ok": len(all_findings) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit for #838, #832, #77, and #78."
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
