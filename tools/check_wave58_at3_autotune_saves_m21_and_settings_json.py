# Teaching guide — What it does: Static audit checker for Wave 58 AT3 benchmark, auto-tune cards/VRAM/dump/location, crash help, per-game save isolation, M21b safe area, M21e live resize, and 4-way settings.json atomic consolidation.
# How it fits: Runs in non-strict JSON report mode by default for ci_unittest.py compatibility and exits non-zero under --strict when any Wave 58 Wave 2 finding is present.
# What to read next: tests/test_wave58_at3_autotune_saves_m21_and_settings_json.py and docs/wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md.
#
# License: GPL-2.0-only

"""Wave 58 Wave 2 static checker for issues #173, #166, #165, #1022, #433, #436, #921."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 58
CHECKER_NAME = "check_wave58_at3_autotune_saves_m21_and_settings_json"
ISSUES = [173, 166, 165, 1022, 433, 436, 921]
CHECKER_ISSUES = ISSUES


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _read_tree_text(root: Path, rel_dir: str, suffixes: tuple[str, ...] = (".cpp", ".h", ".rs", ".md")) -> str:
    base = root / rel_dir
    if not base.is_dir():
        return ""
    chunks: List[str] = []
    for p in sorted(base.rglob("*")):
        if p.is_file() and p.suffix in suffixes:
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(chunks)


def _make_finding(
    code: str,
    issue: int,
    message: str,
    path: str = "",
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "code": code,
        "issue": issue,
        "message": message,
    }
    if path:
        item["path"] = path
    if details:
        item["details"] = details
    return item


def _check_173_at3_benchmark_mode_and_report(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    pad_rs = _read_text(root / "crates/runtime/src/pad.rs")
    run_env_rs = _read_text(root / "crates/core/src/run_env.rs")
    launch_rs = _read_text(root / "crates/core/src/launch.rs")
    combined_env = "\n".join([pad_rs, run_env_rs, launch_rs])

    if "BB_BENCHMARK" not in combined_env:
        findings.append(
            _make_finding(
                "BENCH_MISSING_ENV_FLAG",
                173,
                "BB_BENCHMARK deterministic scripted camera path flag missing from pad.rs/run_env.rs/launch.rs.",
                path="crates/runtime/src/pad.rs",
            )
        )

    gpu_shim = _read_tree_text(root, "gpu/shim", (".cpp", ".cc", ".c", ".h", ".hpp"))
    if "BB_FRAME_STATS" not in gpu_shim:
        findings.append(
            _make_finding(
                "BENCH_MISSING_FRAME_STATS",
                173,
                "BB_FRAME_STATS frame/VRAM counter emission missing under gpu/shim/.",
                path="gpu/shim",
            )
        )

    required_fields = (
        "game",
        "seconds",
        "settings",
        "frame_ms",
        "p50",
        "p95",
        "p99",
        "avg_fps",
        "vram_peak_mib",
        "stalls_over_40ms",
        "ended",
    )
    missing_fields = [f for f in required_fields if f not in combined_env]
    if "benchmark.json" not in combined_env or missing_fields:
        findings.append(
            _make_finding(
                "BENCH_MISSING_REPORT_FIELDS",
                173,
                "benchmark.json report schema missing required AT3 fields.",
                path="crates/core/src/launch.rs",
                details={
                    "has_benchmark_json": "benchmark.json" in combined_env,
                    "missing_fields": missing_fields,
                },
            )
        )

    return findings


def _check_166_autotune_cards_vram_dump_and_location(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    tune_rs = _read_text(root / "crates/core/src/tune.rs")
    dump_rs = _read_text(root / "crates/core/src/dump.rs")
    recipe_rs = _read_text(root / "crates/core/src/recipe.rs")
    settings_rs = _read_text(root / "app/src/vm/settings.rs")

    cards = ("Handheld 30", "Balanced 60", "Max quality")
    missing_cards = [c for c in cards if c not in tune_rs and c not in settings_rs]
    if missing_cards:
        findings.append(
            _make_finding(
                "AUTOTUNE_MISSING_CARDS",
                166,
                "Auto-tune outcome cards missing from tune.rs / app/src/vm/settings.rs.",
                path="crates/core/src/tune.rs",
                details={"missing_cards": missing_cards},
            )
        )

    has_vram_gate = ("6144" in tune_rs) and bool(
        re.search(r"frame_gen|framegen|frame generation", tune_rs, re.IGNORECASE)
    ) and ("4K" in tune_rs or "3840x2160" in tune_rs)
    if not has_vram_gate:
        findings.append(
            _make_finding(
                "AUTOTUNE_MISSING_VRAM_GATE",
                166,
                "VRAM < 6 GiB (6144 MiB) gate disabling frame generation and 4K missing in crates/core/src/tune.rs.",
                path="crates/core/src/tune.rs",
            )
        )

    combined_probe = tune_rs + "\n" + settings_rs
    has_igpu_warn = ("--probe" in combined_probe) and bool(
        re.search(r"integrated|iGPU", combined_probe, re.IGNORECASE)
    ) and bool(re.search(r"discrete|dGPU", combined_probe, re.IGNORECASE))
    if not has_igpu_warn:
        findings.append(
            _make_finding(
                "AUTOTUNE_MISSING_IGPU_WARNING",
                166,
                "Integrated-GPU warning when a discrete GPU exists via --probe is missing.",
                path="crates/core/src/tune.rs",
            )
        )

    combined_dump = dump_rs + "\n" + recipe_rs
    has_dump_refusal = ("1.02" in combined_dump) and ("1.00" in combined_dump) and bool(
        re.search(r"itemzflow", combined_dump, re.IGNORECASE)
    ) and bool(re.search(r"SELF", combined_dump))
    if not has_dump_refusal:
        findings.append(
            _make_finding(
                "AUTOTUNE_MISSING_DUMP_REFUSAL",
                166,
                "Plain-language dump refusal (1.02 vs 1.00) or Itemzflow SELF header check missing in dump.rs/recipe.rs.",
                path="crates/core/src/dump.rs",
            )
        )

    combined_loc = tune_rs + "\n" + settings_rs
    if "where.json" not in combined_loc:
        findings.append(
            _make_finding(
                "AUTOTUNE_MISSING_LOCATION_TOGGLES",
                166,
                "Location-scoped glitch/flicker toggles reading where.json missing in tune.rs/settings.rs.",
                path="app/src/vm/settings.rs",
            )
        )

    return findings


def _check_165_crash_help_where_known_issues_and_playthrough(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    savedata_rs = _read_text(root / "crates/runtime/src/savedata.rs")
    crash_rs = _read_text(root / "crates/runtime/src/crash.rs")
    known_json_text = _read_text(root / "crates/core/data/known_issues.json")
    logs_rs = _read_text(root / "crates/core/src/logs.rs")
    after_crash_rs = _read_text(root / "app/src/vm/after_crash.rs")

    if "where.json" not in savedata_rs:
        findings.append(
            _make_finding(
                "CRASH_MISSING_WHERE_JSON",
                165,
                "savedata.rs does not write where.json chapter metadata on save.",
                path="crates/runtime/src/savedata.rs",
            )
        )

    if not crash_rs or not re.search(r"signature", crash_rs, re.IGNORECASE):
        findings.append(
            _make_finding(
                "CRASH_MISSING_SIGNATURE",
                165,
                "One-line crash signature emission missing in crates/runtime/src/crash.rs.",
                path="crates/runtime/src/crash.rs",
            )
        )

    required_issue_fields = (
        "id",
        "game",
        "contains",
        "message",
        "toggle",
        "fixed_in_build",
        "issue_url",
    )
    missing_schema = [f for f in required_issue_fields if f not in known_json_text and f not in logs_rs]
    if "KnownIssue" not in logs_rs or "playthrough.jsonl" not in logs_rs or missing_schema:
        findings.append(
            _make_finding(
                "CRASH_MISSING_KNOWN_ISSUE_SCHEMA",
                165,
                "KnownIssue schema, known_issues.json fields, or playthrough.jsonl writer incomplete.",
                path="crates/core/src/logs.rs",
                details={
                    "has_known_issue_struct": "KnownIssue" in logs_rs,
                    "has_playthrough_jsonl": "playthrough.jsonl" in logs_rs,
                    "missing_fields": missing_schema,
                },
            )
        )

    has_after_crash = bool(
        re.search(r"workaround", after_crash_rs, re.IGNORECASE)
    ) and bool(re.search(r"duplicate|issue_url|bug_report", after_crash_rs, re.IGNORECASE))
    if not has_after_crash:
        findings.append(
            _make_finding(
                "CRASH_MISSING_AFTER_CRASH_FLOW",
                165,
                "app/src/vm/after_crash.rs missing one-click workaround or duplicate-linked bug report flow.",
                path="app/src/vm/after_crash.rs",
            )
        )

    return findings


def _check_1022_per_game_save_folder_isolation(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    saves_rs = _read_text(root / "crates/core/src/saves.rs")
    launch_rs = _read_text(root / "crates/core/src/launch.rs")
    combined = saves_rs + "\n" + launch_rs

    has_games = all(g in combined for g in ("u1", "u2", "u3"))
    flat_shared = bool(re.search(r'SHARED_FLAT_SAVE_ROOT|save_root\s*=\s*"saves"', combined))
    if not has_games or flat_shared:
        findings.append(
            _make_finding(
                "SAVES_FLAT_SHARED_ROOT",
                1022,
                "u1, u2, and u3 must resolve isolated per-game save directories without sharing a flat save root.",
                path="crates/core/src/saves.rs",
                details={"has_u1_u2_u3": has_games, "flat_shared_detected": flat_shared},
            )
        )

    has_legacy = bool(re.search(r"#?83|legacy", saves_rs, re.IGNORECASE)) and bool(
        re.search(r"migrat|preserve", saves_rs, re.IGNORECASE)
    )
    if not has_legacy:
        findings.append(
            _make_finding(
                "SAVES_MISSING_LEGACY_MIGRATION",
                1022,
                "crates/core/src/saves.rs missing legacy #83 per-game folder layout preservation or migration.",
                path="crates/core/src/saves.rs",
            )
        )

    return findings


def _check_433_m21b_gpu_safe_area_hud_anchoring(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    aspect_rs = _read_text(root / "crates/core/src/aspect.rs")
    res_md = _read_text(root / "docs/resolution.md")
    gpu_shim = _read_tree_text(root, "gpu/shim", (".cpp", ".cc", ".c", ".h", ".hpp"))

    ratios = ("6:5", "3:2", "16:9", "16:10")
    combined_aspect = aspect_rs + "\n" + res_md
    missing_ratios = [r for r in ratios if r not in combined_aspect]
    if missing_ratios:
        findings.append(
            _make_finding(
                "M21B_MISSING_SAFE_AREA_RATIOS",
                433,
                "Safe-area aspect ratio coverage missing one or more required ratios (6:5, 3:2, 16:9, 16:10).",
                path="crates/core/src/aspect.rs",
                details={"missing_ratios": missing_ratios},
            )
        )

    has_anchor = bool(re.search(r"safe_area|safeArea", gpu_shim)) and bool(
        re.search(r"hud|menu|pause|map", gpu_shim, re.IGNORECASE)
    )
    if not has_anchor:
        findings.append(
            _make_finding(
                "M21B_MISSING_UI_ANCHORING",
                433,
                "gpu/shim/ 2D UI/post passes missing safe-area rectangle anchoring for HUD/menus/pause/map.",
                path="gpu/shim",
            )
        )

    return findings


def _check_436_m21e_live_resize_and_fold_restart_prompt(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    display_rs = _read_text(root / "crates/runtime/src/display.rs")
    gpu_shim = _read_tree_text(root, "gpu/shim", (".cpp", ".cc", ".c", ".h", ".hpp"))
    combined = display_rs + "\n" + gpu_shim

    has_rescale = bool(re.search(r"presenter_only|presenter-only|rescale", combined, re.IGNORECASE)) and (
        "2092x1080" in combined and "2208x1840" in combined
    )
    if not has_rescale:
        findings.append(
            _make_finding(
                "M21E_MISSING_LIVE_RESIZE_RESCALE",
                436,
                "Live window resize / Pixel Fold (2092x1080 <-> 2208x1840) presenter-only rescale missing.",
                path="crates/runtime/src/display.rs",
            )
        )

    has_restart_prompt = bool(re.search(r"restart", display_rs, re.IGNORECASE)) and bool(
        re.search(r"rerender|re-render|full_rerender", display_rs, re.IGNORECASE)
    )
    if not has_restart_prompt:
        findings.append(
            _make_finding(
                "M21E_MISSING_FOLD_RESTART_PROMPT",
                436,
                "Restart-for-full-rerender prompt state missing in crates/runtime/src/display.rs.",
                path="crates/runtime/src/display.rs",
            )
        )

    return findings


def _check_921_four_way_settings_json_atomic_consolidation(root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    settings_file_rs = _read_text(root / "app/src/settings_file.rs")
    launch_settings_rs = _read_text(root / "crates/core/src/launch_settings.rs")
    language_rs = _read_text(root / "crates/core/src/language.rs")
    settings_store_rs = _read_text(root / "app/src/settings_store.rs")
    commands_rs = _read_text(root / "crates/cli/src/commands.rs")

    if settings_file_rs and re.search(r"\bfs::write\s*\(", settings_file_rs):
        findings.append(
            _make_finding(
                "SETTINGS_NON_ATOMIC_WRITE",
                921,
                "app/src/settings_file.rs uses non-atomic fs::write instead of centralized atomic helper.",
                path="app/src/settings_file.rs",
            )
        )

    core_settings = launch_settings_rs + "\n" + language_rs + "\n" + settings_store_rs
    has_atomic = (".tmp" in core_settings) and ("rename" in core_settings) and ("settings.json" in core_settings)
    if not has_atomic:
        findings.append(
            _make_finding(
                "SETTINGS_MISSING_ATOMIC_HELPER",
                921,
                "Centralized atomic .tmp + rename settings.json helper missing in crates/core.",
                path="crates/core/src/launch_settings.rs",
            )
        )

    if "prompts::Choice::from_id" not in commands_rs:
        findings.append(
            _make_finding(
                "SETTINGS_MISSING_CHOICE_FROM_ID",
                921,
                "crates/cli/src/commands.rs does not reuse prompts::Choice::from_id.",
                path="crates/cli/src/commands.rs",
            )
        )

    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root)
    findings: List[Dict[str, Any]] = []
    findings.extend(_check_173_at3_benchmark_mode_and_report(root))
    findings.extend(_check_166_autotune_cards_vram_dump_and_location(root))
    findings.extend(_check_165_crash_help_where_known_issues_and_playthrough(root))
    findings.extend(_check_1022_per_game_save_folder_isolation(root))
    findings.extend(_check_433_m21b_gpu_safe_area_hud_anchoring(root))
    findings.extend(_check_436_m21e_live_resize_and_fold_restart_prompt(root))
    findings.extend(_check_921_four_way_settings_json_atomic_consolidation(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": ISSUES,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the repository root to audit (default: current directory).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any audit finding is reported.",
    )
    args = parser.parse_args(argv)
    report = run_audit(Path(args.repo_root))
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.strict and report["findings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
