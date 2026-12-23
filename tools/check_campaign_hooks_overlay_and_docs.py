# Teaching guide — What it does: Audits U2 Monastery sniper gate hold (#430), overlay Russian T(en, ru) literals (#70), GPU known issues (#160, #154, #130), and pre-Universal docs drift (#833).
# How it fits: Pure stdlib read-only Wave 5 checker for Wave Train 18; report mode exits 0 and --strict exits 1 when open gaps remain.
# What to read next: tests/test_wave48_campaign_hooks_overlay_and_docs.py and docs/code-map.md.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

OVERLAY_LITERALS_70: tuple[str, ...] = (
    "FPS counter in the corner",
    "Preset",
    "Apply and restart the game",
    "Sharpening (RCAS)",
    "Live resolution changes",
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


def check_u2_monastery_sniper_hook_430(root: Path) -> dict[str, Any]:
    """Audit #430: U2 Monastery sniper / tunnel-gate live-NPC hold coverage."""
    sniper_rs = _read_text(root / "crates/runtime/src/pad/u2sniper.rs")
    hooks_rs = _read_text(root / "crates/runtime/src/pad/hooks.rs")

    if sniper_rs is None and hooks_rs is None:
        return _make_check(
            "u2_monastery_sniper_hook_430",
            "#430",
            "missing",
            "crates/runtime/src/pad/u2sniper.rs and hooks.rs not found under root",
            {},
        )

    combined = (sniper_rs or "") + "\n" + (hooks_rs or "")
    has_live_npc_hold = bool(
        re.search(r"live.?npc|tunnel.?gate|gate.?hold|bridge.*wave", combined, re.IGNORECASE)
    )
    has_commit_marker = bool(
        re.search(r"e8d4a6b|fc5be37|f0458df|76781d2|#430", combined, re.IGNORECASE)
    )

    evidence: dict[str, Any] = {
        "u2sniper_rs_present": sniper_rs is not None,
        "hooks_rs_present": hooks_rs is not None,
        "has_live_npc_gate_hold": has_live_npc_hold,
        "has_mevlock_430_marker": has_commit_marker,
    }
    gaps: list[str] = []
    if sniper_rs is None:
        gaps.append("missing crates/runtime/src/pad/u2sniper.rs")
    if not has_live_npc_hold:
        gaps.append("pad hooks missing U2 Monastery tunnel-gate / live-NPC hold logic")
    if not has_commit_marker:
        gaps.append("pad hooks missing #430 / Mevlock e8d4a6b reference marker")

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "U2 Monastery sniper tunnel-gate live-NPC hold (#430 / e8d4a6b) verified"
    )
    return _make_check("u2_monastery_sniper_hook_430", "#430", status, summary, evidence)


def check_overlay_russian_literals_70(root: Path) -> dict[str, Any]:
    """Audit #70: T(en, ru) wrapper and untranslated bare English ImGui literals in bbport_overlay.cpp."""
    overlay = _read_text(root / "gpu/shim/bbport_overlay.cpp")
    if overlay is None:
        return _make_check(
            "overlay_russian_literals_70",
            "#70",
            "missing",
            "gpu/shim/bbport_overlay.cpp not found under root",
            {},
        )

    has_t_wrapper = bool(
        re.search(r"const\s+char\s*\*\s*T\s*\(\s*const\s+char\s*\*", overlay)
    )
    has_bb_lang_8 = "BB_LANGUAGE" in overlay and '"8"' in overlay

    bare_literals: list[str] = []
    missing_stable_ids: list[str] = []
    for line in overlay.splitlines():
        for lit in OVERLAY_LITERALS_70:
            if f'"{lit}"' not in line:
                continue
            wrapped_in_t = bool(re.search(rf'\bT\(\s*"{re.escape(lit)}', line))
            if not wrapped_in_t:
                bare_literals.append(lit)
            if (
                ("ImGui::Checkbox(" in line or "ImGui::BeginCombo(" in line)
                and "###" not in line
            ):
                missing_stable_ids.append(lit)

    evidence: dict[str, Any] = {
        "has_t_en_ru_wrapper": has_t_wrapper,
        "has_bb_language_8": has_bb_lang_8,
        "bare_untranslated_literals": sorted(set(bare_literals)),
        "widgets_missing_stable_id": sorted(set(missing_stable_ids)),
    }
    gaps: list[str] = []
    if not has_t_wrapper:
        gaps.append("bbport_overlay.cpp missing const char* T(en, ru) wrapper")
    if not has_bb_lang_8:
        gaps.append("bbport_overlay.cpp missing BB_LANGUAGE==\"8\" check")
    if bare_literals:
        gaps.append(
            f"bare untranslated literals: {', '.join(sorted(set(bare_literals)))}"
        )
    if missing_stable_ids:
        gaps.append(
            f"Checkbox/BeginCombo missing ###id suffix: {', '.join(sorted(set(missing_stable_ids)))}"
        )

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "overlay T(en, ru) wrapper, BB_LANGUAGE=8, and checked literals with ###id verified"
    )
    return _make_check("overlay_russian_literals_70", "#70", status, summary, evidence)


def check_gpu_visual_known_issues_160_154_130(root: Path) -> dict[str, Any]:
    """Audit #160, #154, #130: diagnostic tracking entries in known_issues.json or docs/."""
    ki_path = root / "crates/core/data/known_issues.json"
    ki_text = _read_text(ki_path)
    docs_dir = root / "docs"

    if ki_text is None and not docs_dir.is_dir():
        return _make_check(
            "gpu_visual_known_issues_160_154_130",
            "#160,#154,#130",
            "missing",
            "crates/core/data/known_issues.json and docs/ not found under root",
            {},
        )

    docs_chunks: list[str] = []
    if docs_dir.is_dir():
        for doc_file in sorted(docs_dir.glob("*.md")):
            text = _read_text(doc_file)
            if text is not None:
                docs_chunks.append(text)
    corpus = (ki_text or "") + "\n" + "\n".join(docs_chunks)

    has_160 = bool(
        re.search(r"#160|sully.*vertex|vertex.*explosion", corpus, re.IGNORECASE)
    )
    has_154 = bool(
        re.search(r"#154|flashlight.*torch|torch.*project", corpus, re.IGNORECASE)
    )
    has_130 = bool(
        re.search(r"#130|U-BLACKPIX|black pixel mass", corpus, re.IGNORECASE)
    )

    evidence: dict[str, Any] = {
        "known_issues_json_present": ki_text is not None,
        "has_160_sully_vertex_explosion": has_160,
        "has_154_u2_flashlight": has_154,
        "has_130_blackpix": has_130,
    }
    gaps: list[str] = []
    if not has_160:
        gaps.append("missing U3 Sully vertex explosion tracking (#160)")
    if not has_154:
        gaps.append("missing U2 ch.2/4 flashlight projection tracking (#154)")
    if not has_130:
        gaps.append("missing U-BLACKPIX particle/blend mass tracking (#130)")

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "GPU visual known issues (#160, #154, #130) tracked in known_issues.json / docs/"
    )
    return _make_check(
        "gpu_visual_known_issues_160_154_130",
        "#160,#154,#130",
        status,
        summary,
        evidence,
    )


def check_active_docs_pre_universal_drift_833(root: Path) -> dict[str, Any]:
    """Audit #833: stale pre-Universal tokens across active top-level docs/ pages."""
    doc_rules: list[tuple[str, tuple[str, ...]]] = [
        ("docs/README.md", ("approved spec",)),
        ("docs/BUILDING_LINUX.md", ("uncharted_pc.git", "out/bb-probe")),
        ("docs/LINUX_BUILD.md", ("~/uncharted_pc", "run.sh")),
        ("docs/PKG.md", ("tests/test_pkg.py",)),
        ("docs/maps/overview.md", ("src/runtime*.c", "sync-upstream.yml")),
    ]

    present_count = 0
    stale_hits: dict[str, list[str]] = {}
    for rel, bad_tokens in doc_rules:
        text = _read_text(root / rel)
        if text is None:
            continue
        present_count += 1
        hits = [tok for tok in bad_tokens if tok in text]
        if hits:
            stale_hits[rel] = hits

    if present_count == 0:
        return _make_check(
            "active_docs_pre_universal_drift_833",
            "#833",
            "missing",
            "none of the #833 target docs/ files found under root",
            {},
        )

    evidence: dict[str, Any] = {
        "files_checked": present_count,
        "stale_hits": stale_hits,
    }
    gaps = [f"{rel} contains stale token(s): {', '.join(hits)}" for rel, hits in stale_hits.items()]
    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "active docs/ pages free of checked pre-Universal #833 drift tokens"
    )
    return _make_check(
        "active_docs_pre_universal_drift_833", "#833", status, summary, evidence
    )


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        check_u2_monastery_sniper_hook_430(root),
        check_overlay_russian_literals_70(root),
        check_gpu_visual_known_issues_160_154_130(root),
        check_active_docs_pre_universal_drift_833(root),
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
    print(f"Campaign hooks / overlay / known issues / docs audit ({report['root']})")
    for chk in report["checks"]:
        print(
            f"  [{chk['status'].upper()}] {chk['id']} ({chk['issue']}): {chk['summary']}"
        )
    s = report["summary"]
    print(f"Summary: {s['passed']}/{s['total']} passed, {s['open_gaps']} open gap(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit U2 sniper gate hold (#430), overlay Russian literals (#70), GPU known issues (#160, #154, #130), and docs drift (#833)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    parser.add_argument(
        "--strict", action="store_true", help="Exit 1 when any open gap exists"
    )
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
