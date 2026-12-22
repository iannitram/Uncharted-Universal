# Teaching guide — What it does: Audits runtime BB_BENCHMARK AT3, auto-tune cards/VRAM gates, dump check, and crash-help known_issues.json/where.json contracts (Refs #173, #166, #165).
# How it fits: Read-only Wave Train 17 Wave 2 checker complementing docs/benchmark-autotune-crash-help-plan.md.
# What to read next: tests/test_wave47_benchmark_autotune_and_crash_help.py, docs/benchmark-autotune-crash-help-plan.md, and crates/core/src/tune.rs.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BENCHMARK_RS = "crates/runtime/src/benchmark.rs"
BENCHMARK_RUN_RS = "crates/runtime/src/benchmark_run.rs"
PAD_READ_RS = "crates/runtime/src/pad/read.rs"
PAD_HOST_RS = "crates/runtime/src/pad/host.rs"
TUNE_RS = "crates/core/src/tune.rs"
DUMP_RS = "crates/core/src/dump.rs"
LOGS_RS = "crates/core/src/logs.rs"
KNOWN_ISSUES_JSON = "crates/core/data/known_issues.json"
AFTER_CRASH_RS = "app/src/vm/after_crash.rs"
SETTINGS_VM_RS = "app/src/vm/settings.rs"

REQUIRED_BENCH_KEYS: tuple[str, ...] = (
    "game",
    "seconds",
    "settings",
    "frame_ms",
    "avg_fps",
    "vram_peak_mib",
    "stalls_over_40ms",
    "ended",
)
REQUIRED_FRAME_MS_KEYS: tuple[str, ...] = ("p50", "p95", "p99")
REQUIRED_TUNE_CARDS: tuple[str, ...] = ("Handheld 30", "Balanced 60", "Max quality")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_benchmark_report(
    payload: dict[str, Any],
    *,
    repeatability_fps: list[float] | None = None,
    max_spread: float = 0.05,
) -> dict[str, Any]:
    """Validate a single #173 benchmark.json payload and optional 3-run avg_fps spread."""
    errors: list[str] = []

    if not isinstance(payload, dict):
        return {
            "valid": False,
            "errors": ["Benchmark report payload must be a JSON object."],
            "repeatability_spread": None,
            "repeatability_ok": None,
        }

    missing = [key for key in REQUIRED_BENCH_KEYS if key not in payload]
    if missing:
        errors.append(f"Missing required benchmark.json key(s): {', '.join(missing)}.")

    game = payload.get("game")
    if "game" in payload and (not isinstance(game, str) or not game.strip()):
        errors.append("Field 'game' must be a non-empty string.")

    seconds = payload.get("seconds")
    if "seconds" in payload and (not isinstance(seconds, int) or isinstance(seconds, bool) or seconds <= 0):
        errors.append("Field 'seconds' must be a positive integer.")

    settings = payload.get("settings")
    if "settings" in payload and not isinstance(settings, dict):
        errors.append("Field 'settings' must be an object.")

    frame_ms = payload.get("frame_ms")
    if "frame_ms" in payload:
        if not isinstance(frame_ms, dict):
            errors.append("Field 'frame_ms' must be an object with p50, p95, p99.")
        else:
            missing_pct = [k for k in REQUIRED_FRAME_MS_KEYS if k not in frame_ms]
            if missing_pct:
                errors.append(f"Field 'frame_ms' missing key(s): {', '.join(missing_pct)}.")
            else:
                vals = [frame_ms[k] for k in REQUIRED_FRAME_MS_KEYS]
                if not all(_is_number(v) and v > 0 for v in vals):
                    errors.append("Field 'frame_ms' percentiles must all be positive numbers.")
                elif not (vals[0] <= vals[1] <= vals[2]):
                    errors.append("Field 'frame_ms' percentiles must satisfy p50 <= p95 <= p99.")

    avg_fps = payload.get("avg_fps")
    if "avg_fps" in payload and (not _is_number(avg_fps) or avg_fps <= 0):
        errors.append("Field 'avg_fps' must be a positive number.")

    vram_peak = payload.get("vram_peak_mib")
    if "vram_peak_mib" in payload and (not _is_number(vram_peak) or vram_peak < 0):
        errors.append("Field 'vram_peak_mib' must be a non-negative number.")

    stalls = payload.get("stalls_over_40ms")
    if "stalls_over_40ms" in payload and (
        not isinstance(stalls, int) or isinstance(stalls, bool) or stalls < 0
    ):
        errors.append("Field 'stalls_over_40ms' must be a non-negative integer.")

    ended = payload.get("ended")
    if "ended" in payload and (not isinstance(ended, str) or not ended.strip()):
        errors.append("Field 'ended' must be a non-empty string.")

    spread: float | None = None
    repeatability_ok: bool | None = None
    if repeatability_fps is not None:
        if len(repeatability_fps) < 3:
            errors.append("Repeatability check requires at least 3 avg_fps runs.")
            repeatability_ok = False
        elif not all(_is_number(v) and v > 0 for v in repeatability_fps):
            errors.append("All repeatability avg_fps values must be positive numbers.")
            repeatability_ok = False
        else:
            mean_fps = sum(repeatability_fps) / len(repeatability_fps)
            spread = (max(repeatability_fps) - min(repeatability_fps)) / mean_fps
            repeatability_ok = spread <= max_spread
            if not repeatability_ok:
                errors.append(
                    f"Repeatability avg_fps spread {spread * 100:.2f}% exceeds {max_spread * 100:.2f}% limit."
                )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "repeatability_spread": spread,
        "repeatability_ok": repeatability_ok,
    }


def _check_benchmark_at3(root: Path) -> dict[str, Any]:
    bench_text = _read_text(root / BENCHMARK_RS)
    run_text = _read_text(root / BENCHMARK_RUN_RS)
    combined_bench = bench_text + "\n" + run_text
    pad_text = _read_text(root / PAD_READ_RS) + "\n" + _read_text(root / PAD_HOST_RS)

    has_benchmark_files = bool(bench_text or run_text)
    has_env_token = "BB_BENCHMARK" in combined_bench
    missing_schema_keys = [key for key in REQUIRED_BENCH_KEYS if key not in combined_bench]
    has_pad_override = "BB_BENCHMARK" in pad_text and "benchmark_pad" in pad_text

    findings: list[dict[str, Any]] = []
    if not has_benchmark_files:
        findings.append(
            {
                "issue": 173,
                "check": "missing_benchmark_runtime",
                "path": BENCHMARK_RS,
                "symbol": "BB_BENCHMARK",
                "message": f"Neither {BENCHMARK_RS} nor {BENCHMARK_RUN_RS} is present.",
            }
        )
    else:
        if not has_env_token:
            findings.append(
                {
                    "issue": 173,
                    "check": "benchmark_missing_env_token",
                    "path": BENCHMARK_RS,
                    "symbol": "BB_BENCHMARK",
                    "message": "Benchmark runtime sources do not reference BB_BENCHMARK.",
                }
            )
        if missing_schema_keys:
            findings.append(
                {
                    "issue": 173,
                    "check": "benchmark_schema_incomplete",
                    "path": BENCHMARK_RUN_RS,
                    "symbol": ", ".join(missing_schema_keys),
                    "message": f"Missing benchmark.json schema key(s): {', '.join(missing_schema_keys)}.",
                }
            )
    if not has_pad_override:
        findings.append(
            {
                "issue": 173,
                "check": "benchmark_pad_override_missing",
                "path": PAD_READ_RS,
                "symbol": "benchmark_pad",
                "message": "Scripted pad override (BB_BENCHMARK / benchmark_pad) not found in pad sources.",
            }
        )

    return {
        "id": "benchmark_at3",
        "issues": [173],
        "has_benchmark_files": has_benchmark_files,
        "has_env_token": has_env_token,
        "missing_schema_keys": missing_schema_keys,
        "has_pad_override": has_pad_override,
        "findings": findings,
    }


def _check_autotune(root: Path) -> dict[str, Any]:
    tune_text = _read_text(root / TUNE_RS)
    settings_text = _read_text(root / SETTINGS_VM_RS)
    dump_text = _read_text(root / DUMP_RS)
    combined_tune = tune_text + "\n" + settings_text

    missing_cards = [card for card in REQUIRED_TUNE_CARDS if card not in combined_tune]
    has_vram_gate = bool(tune_text) and ("vram" in tune_text.lower()) and (
        "6144" in tune_text or "6 " in tune_text or "6*" in tune_text or "6 *" in tune_text or "6_144" in tune_text
    )
    has_integrated_check = "integrated" in tune_text.lower()
    has_dump_check = bool(dump_text) and ("encrypted" in dump_text.lower()) and ("fn check" in dump_text)

    findings: list[dict[str, Any]] = []
    if not tune_text:
        findings.append(
            {
                "issue": 166,
                "check": "missing_tune_module",
                "path": TUNE_RS,
                "symbol": "tune",
                "message": f"Auto-tune module {TUNE_RS} is missing.",
            }
        )
    else:
        if missing_cards:
            findings.append(
                {
                    "issue": 166,
                    "check": "autotune_missing_cards",
                    "path": TUNE_RS,
                    "symbol": ", ".join(missing_cards),
                    "message": f"Missing outcome card label(s): {', '.join(missing_cards)}.",
                }
            )
        if not has_vram_gate:
            findings.append(
                {
                    "issue": 166,
                    "check": "autotune_missing_vram_gate",
                    "path": TUNE_RS,
                    "symbol": "vram",
                    "message": "6 GB VRAM gate not detected in crates/core/src/tune.rs.",
                }
            )
        if not has_integrated_check:
            findings.append(
                {
                    "issue": 166,
                    "check": "autotune_missing_integrated_warning",
                    "path": TUNE_RS,
                    "symbol": "integrated",
                    "message": "Integrated-GPU detection/warning not found in crates/core/src/tune.rs.",
                }
            )
    if not has_dump_check:
        findings.append(
            {
                "issue": 166,
                "check": "dump_check_missing_or_incomplete",
                "path": DUMP_RS,
                "symbol": "check",
                "message": f"Dump header/encryption check not found in {DUMP_RS}.",
            }
        )

    return {
        "id": "autotune",
        "issues": [166],
        "missing_cards": missing_cards,
        "has_vram_gate": has_vram_gate,
        "has_integrated_check": has_integrated_check,
        "has_dump_check": has_dump_check,
        "findings": findings,
    }


def _check_crash_help(root: Path) -> dict[str, Any]:
    logs_text = _read_text(root / LOGS_RS)
    after_crash_text = _read_text(root / AFTER_CRASH_RS)
    catalog_path = root / KNOWN_ISSUES_JSON

    catalog_present = catalog_path.is_file()
    catalog_valid_json = False
    entry_count = 0
    invalid_entries = 0

    if catalog_present:
        try:
            raw = json.loads(_read_text(catalog_path))
            if isinstance(raw, list):
                catalog_valid_json = True
                entry_count = len(raw)
                for item in raw:
                    if not isinstance(item, dict):
                        invalid_entries += 1
                        continue
                    has_id = isinstance(item.get("id"), str) and bool(item["id"].strip())
                    has_match = any(
                        isinstance(item.get(k), str) and bool(item[k].strip())
                        for k in ("contains", "signature")
                    )
                    has_msg = isinstance(item.get("message"), str) and bool(item["message"].strip())
                    if not (has_id and has_match and has_msg):
                        invalid_entries += 1
        except json.JSONDecodeError:
            catalog_valid_json = False

    has_known_issue_struct = "struct KnownIssue" in logs_text
    has_where_json = "where.json" in logs_text or "where.json" in after_crash_text
    has_playthrough_log = "playthrough.jsonl" in logs_text or "playthrough.jsonl" in after_crash_text

    findings: list[dict[str, Any]] = []
    if not catalog_present:
        findings.append(
            {
                "issue": 165,
                "check": "missing_known_issues_catalog",
                "path": KNOWN_ISSUES_JSON,
                "symbol": "known_issues.json",
                "message": f"Crash catalog {KNOWN_ISSUES_JSON} is missing.",
            }
        )
    elif not catalog_valid_json or entry_count == 0 or invalid_entries > 0:
        findings.append(
            {
                "issue": 165,
                "check": "invalid_known_issues_catalog",
                "path": KNOWN_ISSUES_JSON,
                "symbol": "KnownIssue",
                "message": (
                    f"Invalid known_issues.json (valid_json={catalog_valid_json}, "
                    f"entries={entry_count}, invalid_entries={invalid_entries})."
                ),
            }
        )
    if not has_known_issue_struct:
        findings.append(
            {
                "issue": 165,
                "check": "missing_known_issue_struct",
                "path": LOGS_RS,
                "symbol": "KnownIssue",
                "message": f"KnownIssue struct not found in {LOGS_RS}.",
            }
        )
    if not has_where_json:
        findings.append(
            {
                "issue": 165,
                "check": "missing_where_json_reference",
                "path": AFTER_CRASH_RS,
                "symbol": "where.json",
                "message": "where.json reference missing in logs.rs / after_crash.rs.",
            }
        )
    if not has_playthrough_log:
        findings.append(
            {
                "issue": 165,
                "check": "missing_playthrough_jsonl_reference",
                "path": AFTER_CRASH_RS,
                "symbol": "playthrough.jsonl",
                "message": "playthrough.jsonl reference missing in logs.rs / after_crash.rs.",
            }
        )

    return {
        "id": "crash_help",
        "issues": [165],
        "catalog_present": catalog_present,
        "catalog_valid_json": catalog_valid_json,
        "entry_count": entry_count,
        "invalid_entries": invalid_entries,
        "has_known_issue_struct": has_known_issue_struct,
        "has_where_json": has_where_json,
        "has_playthrough_log": has_playthrough_log,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved = root.resolve()
    checks = [
        _check_benchmark_at3(resolved),
        _check_autotune(resolved),
        _check_crash_help(resolved),
    ]
    all_findings: list[dict[str, Any]] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved),
        "issues": [173, 166, 165],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {c["id"]: c for c in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        "Benchmark AT3, Auto-Tune & Crash-Help Audit (#173, #166, #165)",
        f"Root: {report['root']}",
        f"Status: {report['status']} ({report['finding_count']} finding(s))",
        "",
    ]
    for check_id, check in report["checks"].items():
        state = "OK" if not check["findings"] else f"FINDINGS ({len(check['findings'])})"
        lines.append(f"[{state}] {check_id}")
        for item in check["findings"]:
            lines.append(f"  - [#{item['issue']}] {item['check']} @ {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit BB_BENCHMARK AT3, auto-tune cards/VRAM gates, dump checks, and crash-help catalog."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to inspect.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when open findings remain.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text(report))

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
