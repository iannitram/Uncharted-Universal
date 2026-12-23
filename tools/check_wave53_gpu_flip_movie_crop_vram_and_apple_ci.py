# Teaching guide — What it does: Audit Wave 53 deferred-flip GPU handoff, intro movie crop geometry, U3 readback cost/defaults, VRAM budget/probation, and Apple CI path filters.
# How it fits: Wave 53 / Wave Train 23 checker for issues #592, #675, #191, #140, #695 (GPL-2.0-only, pure Python stdlib).
# What to read next: docs/wave53-android-3app-boot-and-gpu-movie-vram-plan.md and tests/test_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 53
ISSUES = [592, 675, 191, 140, 695]
CHECKER_ISSUES = ISSUES


def compute_movie_active_crop(
    decoded_w: int,
    decoded_h: int,
    pitched_w: int,
    client_w: int,
    client_h: int,
) -> dict[str, Any]:
    """Compute active crop dimensions and UV scaling for macroblock-padded/pitched movie frames."""
    for name, value in (
        ("decoded_w", decoded_w),
        ("decoded_h", decoded_h),
        ("pitched_w", pitched_w),
        ("client_w", client_w),
        ("client_h", client_h),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer, got {value!r}")

    active_h = 1080 if (decoded_w == 1920 and decoded_h == 1088) else decoded_h
    active_w = min(decoded_w, pitched_w)
    u_max = round(active_w / pitched_w, 6)
    unclamped_right_dark_px = max(0, pitched_w - client_w)
    macroblock_bottom_pad_px = max(0, decoded_h - active_h)
    uv_scale_x = (client_w / pitched_w) if pitched_w > client_w else 1.0
    uv_scale_y = active_h / decoded_h

    return {
        "decoded_w": decoded_w,
        "decoded_h": decoded_h,
        "pitched_w": pitched_w,
        "client_w": client_w,
        "client_h": client_h,
        "active_w": active_w,
        "active_h": active_h,
        "u_max": u_max,
        "unclamped_right_dark_px": unclamped_right_dark_px,
        "macroblock_bottom_pad_px": macroblock_bottom_pad_px,
        "uv_scale_x": uv_scale_x,
        "uv_scale_y": uv_scale_y,
    }


def evaluate_u3_readback_cost(
    off_runs: list[dict[str, float]],
    on_runs: list[dict[str, float]],
    max_fps_drop_pct: float = 5.0,
) -> dict[str, Any]:
    """Compare >=3 OFF and >=3 ON U3 readback benchmark runs to decide default-ON viability."""
    if len(off_runs) < 3 or len(on_runs) < 3:
        raise ValueError("off_runs and on_runs must each contain at least 3 benchmark runs")

    required_keys = ("avg_fps", "low_1pct_fps", "p99_ms")
    for label, runs in (("off_runs", off_runs), ("on_runs", on_runs)):
        for idx, run in enumerate(runs):
            missing = [k for k in required_keys if k not in run]
            if missing:
                raise ValueError(f"{label}[{idx}] missing required keys: {', '.join(missing)}")

    off_avg_fps = statistics.fmean(float(r["avg_fps"]) for r in off_runs)
    on_avg_fps = statistics.fmean(float(r["avg_fps"]) for r in on_runs)
    if off_avg_fps <= 0.0:
        raise ValueError(f"off_avg_fps must be positive, got {off_avg_fps!r}")

    off_low_1pct = statistics.fmean(float(r["low_1pct_fps"]) for r in off_runs)
    on_low_1pct = statistics.fmean(float(r["low_1pct_fps"]) for r in on_runs)
    off_p99 = statistics.fmean(float(r["p99_ms"]) for r in off_runs)
    on_p99 = statistics.fmean(float(r["p99_ms"]) for r in on_runs)

    fps_drop_pct = ((off_avg_fps - on_avg_fps) / off_avg_fps) * 100.0
    p99_delta_ms = on_p99 - off_p99
    recommend_default_on = fps_drop_pct <= max_fps_drop_pct

    return {
        "off_run_count": len(off_runs),
        "on_run_count": len(on_runs),
        "off_avg_fps": off_avg_fps,
        "on_avg_fps": on_avg_fps,
        "off_low_1pct_fps": off_low_1pct,
        "on_low_1pct_fps": on_low_1pct,
        "off_p99_ms": off_p99,
        "on_p99_ms": on_p99,
        "fps_drop_pct": fps_drop_pct,
        "p99_delta_ms": p99_delta_ms,
        "max_fps_drop_pct": max_fps_drop_pct,
        "recommend_default_on": recommend_default_on,
    }


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _line_of_match(text: str, pattern: str, flags: int = 0) -> int:
    match = re.search(pattern, text, flags)
    if not match:
        return 1
    return text.count("\n", 0, match.start()) + 1


def _finding(code: str, file_rel: str, line: int, message: str) -> dict[str, Any]:
    return {
        "code": code,
        "file": file_rel,
        "line": max(1, int(line)),
        "message": message,
    }


def _check_result(check_id: str, issue: int, findings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def check_deferred_flip_gpu_thread_handoff(repo_root: Path) -> dict[str, Any]:
    """Audit liverpool.cpp for PrepareEopFlipInline GPU-thread deferral."""
    findings: list[dict[str, Any]] = []
    liverpool_rel = "gpu/shadps4/video_core/amdgpu/liverpool.cpp"
    liverpool_path = repo_root / liverpool_rel
    if liverpool_path.is_file():
        text = _read_text(liverpool_path)
        has_inline_handoff = "PrepareEopFlipInline" in text
        if not has_inline_handoff:
            line = (
                _line_of_match(text, r"draw_scheduler\.Flush|SignalFlip")
                if ("draw_scheduler.Flush" in text or "SignalFlip" in text)
                else 1
            )
            findings.append(
                _finding(
                    "DEFERRED_FLIP_MISSING_INLINE_GPU_HANDOFF",
                    liverpool_rel,
                    line,
                    "liverpool.cpp lacks PrepareEopFlipInline GPU-thread deferral handoff (#592).",
                )
            )
    return _check_result("check_deferred_flip_gpu_thread_handoff", 592, findings)


def check_u1_movie_crop_and_u3_readback_default_parity(repo_root: Path) -> dict[str, Any]:
    """Audit U1 1088/pitch movie crop (#675) and U3 BB_READBACK_SMALL_BUFFERS default parity (#191)."""
    findings: list[dict[str, Any]] = []

    videodec_rel = "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp"
    presenter_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    movie_files = [
        (rel, repo_root / rel)
        for rel in (videodec_rel, presenter_rel)
        if (repo_root / rel).is_file()
    ]
    if movie_files:
        combined = "\n".join(_read_text(p) for _, p in movie_files)
        has_padding_or_pitch = ("1088" in combined) or ("pitched" in combined.lower())
        has_active_crop = bool(
            re.search(r"(1080|active_width|movie_fit_rect)", combined)
        )
        if has_padding_or_pitch and not has_active_crop:
            first_rel, first_path = movie_files[0]
            first_text = _read_text(first_path)
            findings.append(
                _finding(
                    "MOVIE_DECODE_UNCLAMPED_1088_OR_PITCH_STRIDE",
                    first_rel,
                    _line_of_match(first_text, r"1088|pitched", re.IGNORECASE),
                    "Movie decode/present references 1088 macroblock height or pitched width without 1080/active_width/movie_fit_rect clamping (#675).",
                )
            )

    raster_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    run_env_rel = "crates/core/src/run_env.rs"
    raster_path = repo_root / raster_rel
    run_env_path = repo_root / run_env_rel
    if raster_path.is_file() and run_env_path.is_file():
        raster_text = _read_text(raster_path)
        run_env_text = _read_text(run_env_path)
        implicit_on_in_raster = (
            "NoteSmallWrittenBuffers" in raster_text
            and "BB_READBACK_SMALL_BUFFERS" in raster_text
            and bool(
                re.search(
                    r"(default_on\s*=\s*true|!env\s*\|\|\s*env\[0\]\s*!=\s*'0'|value_or\(\s*true\s*\)|getenv\([^)]*BB_READBACK_SMALL_BUFFERS[^)]*\)\s*==\s*nullptr)",
                    raster_text,
                )
            )
        )
        explicit_in_run_env = bool(
            re.search(r'BB_READBACK_SMALL_BUFFERS["\']?\s*[,=:]\s*["\'][01]["\']', run_env_text)
        )
        if implicit_on_in_raster and not explicit_in_run_env:
            findings.append(
                _finding(
                    "U3_SMALL_BUFFER_READBACK_IMPLICIT_ON_MISMATCH",
                    raster_rel,
                    _line_of_match(raster_text, r"NoteSmallWrittenBuffers|BB_READBACK_SMALL_BUFFERS"),
                    "vk_rasterizer.cpp treats unset BB_READBACK_SMALL_BUFFERS as ON while run_env.rs leaves it unset instead of explicit '0'/'1' (#191).",
                )
            )

    return _check_result("check_u1_movie_crop_and_u3_readback_default_parity", 675, findings)


def check_vram_budget_and_arena_probation(repo_root: Path) -> dict[str, Any]:
    """Audit small-card VRAM budget header and fence-gated buffer-arena probation (#140)."""
    findings: list[dict[str, Any]] = []
    bc_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    vram_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h"
    bc_path = repo_root / bc_rel
    vram_path = repo_root / vram_rel
    if bc_path.is_file():
        bc_text = _read_text(bc_path)
        has_vram_budget = vram_path.is_file() or bool(
            re.search(r"(vk_vram\.h|vram_budget)", bc_text, re.IGNORECASE)
        )
        if not has_vram_budget:
            findings.append(
                _finding(
                    "VRAM_BUDGET_HEADER_MISSING",
                    vram_rel,
                    1,
                    "buffer_cache.cpp exists without vk_vram.h or VRAM budget tracking (#140).",
                )
            )
        has_probation_fence = bool(re.search(r"probation", bc_text, re.IGNORECASE)) and bool(
            re.search(r"fence", bc_text, re.IGNORECASE)
        )
        if not has_probation_fence:
            findings.append(
                _finding(
                    "BUFFER_ARENA_PROBATION_MISSING_FENCE_GATE",
                    bc_rel,
                    _line_of_match(bc_text, r"reclaim|unmap", re.IGNORECASE),
                    "buffer_cache.cpp lacks fence-gated arena probation before reclaiming memory (#140).",
                )
            )

    return _check_result("check_vram_budget_and_arena_probation", 140, findings)


def check_apple_workflow_path_filters(repo_root: Path) -> dict[str, Any]:
    """Audit read-only .github/workflows/apple-ios.yml and apple-gpu.yml path filters (#695)."""
    findings: list[dict[str, Any]] = []

    ios_rel = ".github/workflows/apple-ios.yml"
    ios_path = repo_root / ios_rel
    if ios_path.is_file():
        text = _read_text(ios_path)
        has_runtime = "crates/runtime/**" in text or "crates/runtime/src/**" in text
        has_core = "crates/core/**" in text
        has_cargo_toml = "Cargo.toml" in text
        has_cargo_lock = "Cargo.lock" in text
        missing_ios: list[str] = []
        if not has_runtime:
            missing_ios.append("crates/runtime/**")
        if not has_core:
            missing_ios.append("crates/core/**")
        if not has_cargo_toml:
            missing_ios.append("Cargo.toml")
        if not has_cargo_lock:
            missing_ios.append("Cargo.lock")
        if missing_ios:
            findings.append(
                _finding(
                    "APPLE_IOS_WORKFLOW_MISSING_RUNTIME_OR_CARGO_PATHS",
                    ios_rel,
                    _line_of_match(text, r"paths:"),
                    f"apple-ios.yml paths: filter is missing: {', '.join(missing_ios)} (#695).",
                )
            )

    gpu_rel = ".github/workflows/apple-gpu.yml"
    gpu_path = repo_root / gpu_rel
    if gpu_path.is_file():
        text = _read_text(gpu_path)
        missing_gpu: list[str] = []
        if "apple/**" not in text:
            missing_gpu.append("apple/**")
        if "gpu/**" not in text:
            missing_gpu.append("gpu/**")
        if missing_gpu:
            findings.append(
                _finding(
                    "APPLE_GPU_WORKFLOW_MISSING_APPLE_OR_GPU_PATHS",
                    gpu_rel,
                    _line_of_match(text, r"paths:"),
                    f"apple-gpu.yml paths: filter is missing: {', '.join(missing_gpu)} (#695).",
                )
            )

    return _check_result("check_apple_workflow_path_filters", 695, findings)


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 53 Wave 5 GPU/movie/VRAM/Apple-CI checks against repo_root."""
    root = Path(repo_root)
    checks = [
        check_deferred_flip_gpu_thread_handoff(root),
        check_u1_movie_crop_and_u3_readback_default_parity(root),
        check_vram_budget_and_arena_probation(root),
        check_apple_workflow_path_filters(root),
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


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _format_human(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} GPU Flip / Movie Crop / VRAM / Apple CI Audit — "
        f"ok={report['ok']} findings={report['finding_count']}",
    ]
    for check in report["checks"]:
        status = "PASS" if check["ok"] else "FAIL"
        lines.append(f"[{status}] {check['id']} (issue #{check['issue']})")
        for finding in check["findings"]:
            lines.append(
                f"  - {finding['code']} ({finding['file']}:{finding['line']}): {finding['message']}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 53 deferred-flip handoff, movie crop, U3 readback parity, VRAM probation, and Apple CI paths."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=_default_repo_root(),
        help="Path to the repository root to audit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the structured JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_human(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
