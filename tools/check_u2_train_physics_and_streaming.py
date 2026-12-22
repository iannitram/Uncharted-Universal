# Teaching guide — What it does: Audits U2 jungle train ~23 FPS profiling hooks (#115), Steam Deck 30 Hz jump-velocity timestep guards (#117), and iSubMesh streaming soak diagnostics (#109).
# How it fits: Pure stdlib read-only Wave 2 checker for Wave Train 19; report mode exits 0 and --strict exits 1 when findings remain.
# What to read next: docs/u2-jungle-train-physics-and-streaming-plan.md and tests/test_wave49_u2_train_physics_and_streaming.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
REQUIRED_ISSUES = [115, 117, 109]


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _make_check(
    check_id: str,
    issues: list[int],
    status: str,
    summary: str,
    findings: list[str],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issues": issues,
        "status": status,  # "pass" | "gap" | "missing"
        "summary": summary,
        "findings": findings,
        "evidence": evidence,
    }


def _scan_dir_for_token(base: Path, token: str, suffixes: tuple[str, ...]) -> bool:
    if not base.is_dir():
        return False
    for path in base.rglob("*"):
        if path.is_file() and path.suffix in suffixes:
            text = _read_text(path)
            if text and token in text:
                return True
    return False


def evaluate_jungle_train_ab_gain(
    baseline_runs: list[dict[str, float]],
    candidate_runs: list[dict[str, float]],
    min_gain_pct: float = 20.0,
) -> dict[str, Any]:
    """Evaluate 3+ baseline vs 3+ candidate runs for the U2 jungle train >=20% FPS target (#115)."""
    if len(baseline_runs) < 3 or len(candidate_runs) < 3:
        raise ValueError(
            "Both baseline_runs and candidate_runs must contain at least 3 runs."
        )

    required_keys = ("avg_fps", "low_1pct_fps", "p99_ms")
    for label, runs in (("baseline_runs", baseline_runs), ("candidate_runs", candidate_runs)):
        for idx, run in enumerate(runs):
            for key in required_keys:
                if key not in run:
                    raise ValueError(f"{label}[{idx}] missing required metric: {key}")

    def _mean(runs: list[dict[str, float]], key: str) -> float:
        return sum(float(r[key]) for r in runs) / len(runs)

    base_avg = _mean(baseline_runs, "avg_fps")
    if base_avg <= 0.0:
        raise ValueError("baseline_runs mean avg_fps must be positive.")

    cand_avg = _mean(candidate_runs, "avg_fps")
    base_low = _mean(baseline_runs, "low_1pct_fps")
    cand_low = _mean(candidate_runs, "low_1pct_fps")
    base_p99 = _mean(baseline_runs, "p99_ms")
    cand_p99 = _mean(candidate_runs, "p99_ms")

    avg_fps_gain_pct = ((cand_avg - base_avg) / base_avg) * 100.0
    low_1pct_delta = cand_low - base_low
    p99_ms_delta = cand_p99 - base_p99
    verdict = (
        "meets_target"
        if (avg_fps_gain_pct >= min_gain_pct and low_1pct_delta >= 0.0)
        else "below_target"
    )

    return {
        "baseline_run_count": len(baseline_runs),
        "candidate_run_count": len(candidate_runs),
        "min_gain_pct": float(min_gain_pct),
        "baseline_mean_avg_fps": round(base_avg, 3),
        "candidate_mean_avg_fps": round(cand_avg, 3),
        "baseline_mean_low_1pct_fps": round(base_low, 3),
        "candidate_mean_low_1pct_fps": round(cand_low, 3),
        "baseline_mean_p99_ms": round(base_p99, 3),
        "candidate_mean_p99_ms": round(cand_p99, 3),
        "avg_fps_gain_pct": round(avg_fps_gain_pct, 3),
        "low_1pct_delta": round(low_1pct_delta, 3),
        "p99_ms_delta": round(p99_ms_delta, 3),
        "verdict": verdict,
    }


def check_u2_jungle_train_soak_and_frame_stats_115(root: Path) -> dict[str, Any]:
    """Audit #115: soak/ab scripts, BB_FRAME_STATS wiring, and jungle-train profiling marker."""
    soak_path = root / "tools/soak.sh"
    ab_path = root / "tools/ab.sh"
    vk_rast_path = root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    buf_cache_path = root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"

    soak_exists = soak_path.is_file()
    ab_exists = ab_path.is_file()
    vk_rast = _read_text(vk_rast_path)
    buf_cache = _read_text(buf_cache_path)

    gpu_has_frame_stats = _scan_dir_for_token(
        root / "gpu", "BB_FRAME_STATS", (".cpp", ".cc", ".c", ".h", ".hpp")
    )
    runtime_has_frame_stats = _scan_dir_for_token(
        root / "crates/runtime", "BB_FRAME_STATS", (".rs", ".c", ".h")
    )
    frame_stats_wired = gpu_has_frame_stats or runtime_has_frame_stats

    marker_re = re.compile(r"#115|jungle[_\s-]train", re.IGNORECASE)
    vk_has_marker = bool(vk_rast and marker_re.search(vk_rast))
    bc_has_marker = bool(buf_cache and marker_re.search(buf_cache))
    has_profile_marker = vk_has_marker or bc_has_marker

    findings: list[str] = []
    if not soak_exists:
        findings.append("missing_tools_soak_sh")
    if not ab_exists:
        findings.append("missing_tools_ab_sh")
    if not frame_stats_wired:
        findings.append("missing_bb_frame_stats_wiring")
    if vk_rast is None and buf_cache is None:
        findings.append("missing_gpu_profiler_targets")
    elif not has_profile_marker:
        findings.append("missing_jungle_train_profile_marker_115")

    status = "pass" if not findings else ("missing" if (not soak_exists and not ab_exists and vk_rast is None and buf_cache is None) else "gap")
    summary = (
        "soak.sh, ab.sh, BB_FRAME_STATS wiring, and #115 profiling marker present."
        if status == "pass"
        else f"Found {len(findings)} gap(s) for #115 jungle train profiling."
    )
    return _make_check(
        "u2_jungle_train_soak_and_frame_stats_115",
        [115],
        status,
        summary,
        findings,
        {
            "soak_sh_present": soak_exists,
            "ab_sh_present": ab_exists,
            "bb_frame_stats_gpu": gpu_has_frame_stats,
            "bb_frame_stats_runtime": runtime_has_frame_stats,
            "vk_rasterizer_present": vk_rast is not None,
            "buffer_cache_present": buf_cache is not None,
            "profile_marker_present": has_profile_marker,
        },
    )


def check_steam_deck_jump_velocity_timestep_117(root: Path) -> dict[str, Any]:
    """Audit #117: runtime time module and run_env.rs carry 30 Hz jump-velocity guard markers."""
    time_rs = root / "crates/runtime/src/time.rs"
    time_mod_rs = root / "crates/runtime/src/time/mod.rs"
    run_env_path = root / "crates/core/src/run_env.rs"

    time_text: str | None = None
    time_file_used: str | None = None
    if time_rs.is_file():
        time_text = _read_text(time_rs)
        time_file_used = "crates/runtime/src/time.rs"
    elif time_mod_rs.is_file():
        time_text = _read_text(time_mod_rs)
        time_file_used = "crates/runtime/src/time/mod.rs"

    run_env_text = _read_text(run_env_path)

    marker_re = re.compile(
        r"#117|jump[_\s-]velocity|raycaster[_\s-]timestep|30\s*hz",
        re.IGNORECASE,
    )
    time_has_marker = bool(time_text and marker_re.search(time_text))
    run_env_has_marker = bool(run_env_text and marker_re.search(run_env_text))

    findings: list[str] = []
    if time_text is None:
        findings.append("missing_runtime_time_module")
    elif not time_has_marker:
        findings.append("missing_timestep_guard_marker_in_time_117")
    if run_env_text is None:
        findings.append("missing_run_env_rs")
    elif not run_env_has_marker:
        findings.append("missing_timestep_guard_marker_in_run_env_117")

    status = "pass" if not findings else ("missing" if (time_text is None and run_env_text is None) else "gap")
    summary = (
        "Runtime time module and run_env.rs carry #117 30 Hz jump-velocity guard markers."
        if status == "pass"
        else f"Found {len(findings)} gap(s) for #117 Steam Deck 30 Hz jump velocity."
    )
    return _make_check(
        "steam_deck_jump_velocity_timestep_117",
        [117],
        status,
        summary,
        findings,
        {
            "time_module_file": time_file_used,
            "time_has_marker": time_has_marker,
            "run_env_present": run_env_text is not None,
            "run_env_has_marker": run_env_has_marker,
        },
    )


def check_u2_isubmesh_streaming_soak_109(root: Path) -> dict[str, Any]:
    """Audit #109: buffer_cache.cpp has iSubMesh diagnostics and never suppresses the assertion."""
    buf_cache_path = root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    buf_cache = _read_text(buf_cache_path)

    findings: list[str] = []
    assert_suppressed = False
    has_diag_marker = False

    if buf_cache is None:
        findings.append("missing_buffer_cache_cpp")
        status = "missing"
    else:
        assert_suppressed = "suppress_isubmesh_assert" in buf_cache
        diag_re = re.compile(r"#109|iSubMesh", re.IGNORECASE)
        eop_re = re.compile(r"eop|resource[_\s-]lifetime|lifetime", re.IGNORECASE)
        has_diag_marker = bool(diag_re.search(buf_cache) and eop_re.search(buf_cache))
        if assert_suppressed:
            findings.append("isubmesh_assert_suppressed")
        if not has_diag_marker:
            findings.append("missing_isubmesh_eop_diagnostic_109")
        status = "pass" if not findings else "gap"

    summary = (
        "buffer_cache.cpp has #109 iSubMesh EOP/lifetime diagnostics without assertion suppression."
        if status == "pass"
        else f"Found {len(findings)} gap(s) for #109 U2 iSubMesh streaming assertion."
    )
    return _make_check(
        "u2_isubmesh_streaming_soak_109",
        [109],
        status,
        summary,
        findings,
        {
            "buffer_cache_present": buf_cache is not None,
            "assert_suppressed": assert_suppressed,
            "has_diag_marker": has_diag_marker,
        },
    )


def audit_repo(root: Path) -> dict[str, Any]:
    checks = [
        check_u2_jungle_train_soak_and_frame_stats_115(root),
        check_steam_deck_jump_velocity_timestep_117(root),
        check_u2_isubmesh_streaming_soak_109(root),
    ]
    finding_count = sum(len(c["findings"]) for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": 49,
        "issues": list(REQUIRED_ISSUES),
        "root": str(root),
        "checks": checks,
        "finding_count": finding_count,
        "ok": finding_count == 0,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Wave Train 19 Wave 2 (#115, #117, #109) U2 train physics and streaming."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root directory to inspect (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding or missing target is reported.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Wave 49 Wave 2 audit ({report['root']}): {report['finding_count']} finding(s)")
        for check in report["checks"]:
            print(f"  [{check['status']}] {check['id']}: {check['summary']}")
            for finding in check["findings"]:
                print(f"    - {finding}")
    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
