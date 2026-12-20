# Teaching guide — What it does: Audits AT3 BB_BENCHMARK report/pad hooks, auto-tune VRAM/dump/location gates, crash-help known_issues.json/where.json, and per-game save folder isolation.
# How it fits: Pure stdlib Wave 54 (Train 24, Wave 2) read-only checker covering issues #173, #166, #165, and #1022 under GPL-2.0-only.
# What to read next: tests/test_wave54_benchmark_autotune_crash_and_saves.py and docs/wave54-benchmark-autotune-m21-and-settings-plan.md.
"""Wave 54 checker for #173 (AT3 benchmark), #166 (auto-tune), #165 (crash help), and #1022 (saves)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 54
ISSUES = [173, 166, 165, 1022]
CHECKER_ISSUES = ISSUES

_ALLOWED_GAMES = frozenset({"u1", "u2", "u3"})
_ALLOWED_ENDED = frozenset({"ok", "crash"})
_VRAM_GATE_MIB = 6144
_AUTOTUNE_CARDS = ("handheld_30", "balanced_60", "max_quality")


def _is_int_not_bool(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(
    code: str,
    issue: int,
    path: str,
    message: str,
    severity: str = "warn",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def validate_benchmark_report_and_repeatability(
    reports: list[dict[str, Any]],
    max_spread_pct: float = 5.0,
) -> dict[str, Any]:
    """Validate AT3 benchmark.json schema across >= 3 matching runs and check avg_fps spread."""
    if not isinstance(reports, list) or len(reports) < 3:
        raise ValueError("At least 3 consecutive benchmark reports are required for AT3 repeatability.")
    if not _is_real_number(max_spread_pct) or float(max_spread_pct) < 0.0:
        raise ValueError("max_spread_pct must be a non-negative finite number.")

    fps_values: list[float] = []
    ref_game: str | None = None
    ref_settings: dict[str, Any] | None = None

    for idx, report in enumerate(reports):
        if not isinstance(report, dict):
            raise ValueError(f"Report #{idx} must be a dict.")

        game = report.get("game")
        if game not in _ALLOWED_GAMES:
            raise ValueError(f"Report #{idx} has invalid game {game!r}; expected one of {sorted(_ALLOWED_GAMES)}.")

        seconds = report.get("seconds")
        if not _is_int_not_bool(seconds) or seconds <= 0:
            raise ValueError(f"Report #{idx} field 'seconds' must be a positive int (not bool).")

        settings = report.get("settings")
        if not isinstance(settings, dict):
            raise ValueError(f"Report #{idx} field 'settings' must be a dict.")

        frame_ms = report.get("frame_ms")
        if not isinstance(frame_ms, dict):
            raise ValueError(f"Report #{idx} field 'frame_ms' must be a dict.")
        p50 = frame_ms.get("p50")
        p95 = frame_ms.get("p95")
        p99 = frame_ms.get("p99")
        if not (_is_real_number(p50) and _is_real_number(p95) and _is_real_number(p99)):
            raise ValueError(f"Report #{idx} 'frame_ms' p50/p95/p99 must be finite numbers.")
        p50_f, p95_f, p99_f = float(p50), float(p95), float(p99)
        if not (0.0 < p50_f <= p95_f <= p99_f):
            raise ValueError(f"Report #{idx} 'frame_ms' must satisfy 0 < p50 <= p95 <= p99.")

        avg_fps = report.get("avg_fps")
        if not _is_real_number(avg_fps) or float(avg_fps) <= 0.0:
            raise ValueError(f"Report #{idx} field 'avg_fps' must be a finite number > 0.")

        vram_peak_mib = report.get("vram_peak_mib")
        if not _is_int_not_bool(vram_peak_mib) or vram_peak_mib < 0:
            raise ValueError(f"Report #{idx} field 'vram_peak_mib' must be a non-negative int (not bool).")

        stalls_over_40ms = report.get("stalls_over_40ms")
        if not _is_int_not_bool(stalls_over_40ms) or stalls_over_40ms < 0:
            raise ValueError(f"Report #{idx} field 'stalls_over_40ms' must be a non-negative int (not bool).")

        ended = report.get("ended")
        if ended not in _ALLOWED_ENDED:
            raise ValueError(f"Report #{idx} field 'ended' must be 'ok' or 'crash'.")

        if ref_game is None:
            ref_game = game
            ref_settings = settings
        else:
            if game != ref_game:
                raise ValueError(f"Report #{idx} game {game!r} does not match reference game {ref_game!r}.")
            if settings != ref_settings:
                raise ValueError(f"Report #{idx} settings do not match reference settings.")

        fps_values.append(float(avg_fps))

    mean_avg_fps = sum(fps_values) / len(fps_values)
    spread_pct = ((max(fps_values) - min(fps_values)) / mean_avg_fps) * 100.0
    max_spread_f = float(max_spread_pct)
    return {
        "game": ref_game,
        "runs": len(reports),
        "mean_avg_fps": mean_avg_fps,
        "min_avg_fps": min(fps_values),
        "max_avg_fps": max(fps_values),
        "spread_pct": spread_pct,
        "max_spread_pct": max_spread_f,
        "repeatable": spread_pct <= max_spread_f,
    }


def evaluate_autotune_vram_and_igpu_gates(
    vram_mib: int,
    is_igpu_with_dgpu_present: bool,
) -> dict[str, Any]:
    """Evaluate M5 auto-tune #171 hardware gates for VRAM (< 6 GiB) and iGPU fallback warning."""
    if not _is_int_not_bool(vram_mib) or vram_mib < 0:
        raise ValueError("vram_mib must be a non-negative int (not bool).")
    allow_high_tier = vram_mib >= _VRAM_GATE_MIB
    return {
        "vram_mib": vram_mib,
        "allow_frame_gen": allow_high_tier,
        "allow_4k": allow_high_tier,
        "warn_igpu_fallback": bool(is_igpu_with_dgpu_present),
        "cards": list(_AUTOTUNE_CARDS),
    }


def check_at3_benchmark_json_and_deterministic_pad_path(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #173 AT3 benchmark.json fields and deterministic pad camera script hook."""
    findings: list[dict[str, Any]] = []
    bench_rel = "crates/runtime/src/benchmark.rs"
    bench_text = _read_text(repo_root / bench_rel)
    required_tokens = ("BB_BENCHMARK", "benchmark.json", "stalls_over_40ms", "vram_peak_mib", "frame_ms")
    if bench_text is None:
        findings.append(
            _finding(
                "BENCHMARK_REPORT_MISSING_AT3_FIELDS",
                173,
                bench_rel,
                f"Missing {bench_rel}; cannot verify AT3 benchmark.json schema fields.",
            )
        )
    else:
        missing = [tok for tok in required_tokens if tok not in bench_text]
        if missing:
            findings.append(
                _finding(
                    "BENCHMARK_REPORT_MISSING_AT3_FIELDS",
                    173,
                    bench_rel,
                    f"Missing AT3 benchmark tokens in {bench_rel}: {', '.join(missing)}.",
                )
            )

    pad_candidates = ("crates/runtime/src/pad/mod.rs", "crates/runtime/src/pad.rs")
    existing_pads: list[tuple[str, str]] = []
    for rel in pad_candidates:
        text = _read_text(repo_root / rel)
        if text is not None:
            existing_pads.append((rel, text))

    if existing_pads:
        has_script = any(
            ("benchmark" in text.lower() or "scripted" in text.lower())
            for _, text in existing_pads
        )
        if not has_script:
            findings.append(
                _finding(
                    "BENCHMARK_PAD_SCRIPT_MISSING",
                    173,
                    existing_pads[0][0],
                    "Pad module exists without deterministic 'benchmark' or 'scripted' camera path hook.",
                )
            )
    return findings


def check_autotune_vram_gates_dump_refusal_and_location_fixes(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #166 auto-tune 6 GiB VRAM gate, location toggles, and dump 1.02/Itemzflow refusal."""
    findings: list[dict[str, Any]] = []
    tune_rel = "crates/core/src/tune.rs"
    tune_text = _read_text(repo_root / tune_rel)
    if tune_text is None:
        findings.append(
            _finding(
                "AUTOTUNE_MISSING_6GB_VRAM_FRAMEGEN_GATE",
                166,
                tune_rel,
                f"Missing {tune_rel}; cannot verify 6 GiB VRAM frame-gen/4K gate.",
            )
        )
        findings.append(
            _finding(
                "AUTOTUNE_MISSING_LOCATION_TOGGLE_HOOK",
                166,
                tune_rel,
                f"Missing {tune_rel}; cannot verify location-based fix toggle hook.",
            )
        )
    else:
        tune_lower = tune_text.lower()
        has_vram_gate = (
            "6144" in tune_text
            or "6 * 1024" in tune_text
            or ("vram" in tune_lower and "frame_gen" in tune_lower)
        )
        if not has_vram_gate:
            findings.append(
                _finding(
                    "AUTOTUNE_MISSING_6GB_VRAM_FRAMEGEN_GATE",
                    166,
                    tune_rel,
                    "crates/core/src/tune.rs lacks 6144 MiB / 6 * 1024 / VRAM frame_gen gate (#171).",
                )
            )

        has_location_hook = any(
            token in tune_lower for token in ("where.json", "location", "chapter")
        )
        if not has_location_hook:
            findings.append(
                _finding(
                    "AUTOTUNE_MISSING_LOCATION_TOGGLE_HOOK",
                    166,
                    tune_rel,
                    "crates/core/src/tune.rs lacks location-based toggle hook (where.json/location/chapter) (#178).",
                )
            )

    dump_rel = "crates/core/src/dump.rs"
    dump_text = _read_text(repo_root / dump_rel)
    if dump_text is None:
        findings.append(
            _finding(
                "DUMP_CHECK_MISSING_102_OR_ITEMZFLOW_REFUSAL",
                166,
                dump_rel,
                f"Missing {dump_rel}; cannot verify 1.02 and Itemzflow header refusal (#172).",
            )
        )
    else:
        dump_lower = dump_text.lower()
        if "1.02" not in dump_text or "itemzflow" not in dump_lower:
            findings.append(
                _finding(
                    "DUMP_CHECK_MISSING_102_OR_ITEMZFLOW_REFUSAL",
                    166,
                    dump_rel,
                    "crates/core/src/dump.rs must cover both '1.02' version refusal and 'Itemzflow' header refusal (#172).",
                )
            )
    return findings


def check_crash_help_known_issues_schema_and_where_json(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #165 KnownIssue expanded schema in logs.rs and where.json writer in savedata.rs."""
    findings: list[dict[str, Any]] = []
    logs_rel = "crates/core/src/logs.rs"
    logs_text = _read_text(repo_root / logs_rel)
    if logs_text is None:
        findings.append(
            _finding(
                "KNOWN_ISSUES_STUB_MISSING_TOGGLE_OR_LINK",
                165,
                logs_rel,
                f"Missing {logs_rel}; cannot verify KnownIssue workaround toggle, build, and issue URL fields.",
            )
        )
    else:
        match = re.search(r"struct\s+KnownIssue\b[^{]*\{([^}]*)\}", logs_text, re.DOTALL)
        body = match.group(1) if match else logs_text
        has_toggle = "toggle" in body
        has_link = "issue_url" in body or "issue_link" in body
        has_fixed_or_build = "fixed_in" in body or "build" in body
        if not (match and has_toggle and has_link and has_fixed_or_build):
            findings.append(
                _finding(
                    "KNOWN_ISSUES_STUB_MISSING_TOGGLE_OR_LINK",
                    165,
                    logs_rel,
                    "KnownIssue in crates/core/src/logs.rs must include toggle, issue_url/issue_link, and fixed_in/build (#175).",
                )
            )

    savedata_rel = "crates/runtime/src/savedata.rs"
    savedata_text = _read_text(repo_root / savedata_rel)
    if savedata_text is None or "where.json" not in savedata_text:
        findings.append(
            _finding(
                "SAVEDATA_MISSING_WHERE_JSON_WRITER",
                165,
                savedata_rel,
                "crates/runtime/src/savedata.rs must write out/where.json with zero game bytes (#168).",
            )
        )
    return findings


def check_per_game_save_folder_isolation(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #1022 per-game save folder isolation in crates/core/src/saves.rs."""
    saves_rel = "crates/core/src/saves.rs"
    saves_text = _read_text(repo_root / saves_rel)
    isolation_markers = ("Game::", "game.id", "uncharted-1", "u1", "per_game", "relay_saves_dir")
    if saves_text is None or not any(marker in saves_text for marker in isolation_markers):
        return [
            _finding(
                "FLAT_SHARED_SAVE_FOLDER_WITHOUT_PER_GAME_SUBDIR",
                1022,
                saves_rel,
                "crates/core/src/saves.rs lacks per-game save directory isolation markers (legacy uncharted_pc #83).",
            )
        ]
    return []


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 54 Wave 2 checks against repo_root and return structured report."""
    root = Path(repo_root)
    findings: list[dict[str, Any]] = []
    findings.extend(check_at3_benchmark_json_and_deterministic_pad_path(root))
    findings.extend(check_autotune_vram_gates_dump_refusal_and_location_fixes(root))
    findings.extend(check_crash_help_known_issues_schema_and_where_json(root))
    findings.extend(check_per_game_save_folder_isolation(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(root),
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _format_text_report(report: dict[str, Any]) -> str:
    status = "OK" if report["ok"] else f"{report['finding_count']} finding(s)"
    lines = [f"Wave {report['wave']} checker (#{', #'.join(str(i) for i in report['issues'])}): {status}"]
    for item in report["findings"]:
        lines.append(f"- [{item['code']}] (#{item['issue']}) {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 54 AT3 benchmark, auto-tune gates, crash help, and per-game save isolation."
    )
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Path to repository root.")
    parser.add_argument("--json", action="store_true", help="Emit report as JSON.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any findings are reported.")
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text_report(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
