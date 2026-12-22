# Teaching guide — What it does: Audits Wave 54 Wave 5 campaign sniper gate, GPU lock ordering, scoped glitch-fix pacing, lighting/vertex/particle guards, and handheld 1.0 playthrough.jsonl acceptance.
# How it fits: Pure stdlib read-only checker for issues #430, #112, #111, #157, #154, #160, #130, #77, and #78 in swarm/wave54-roadmap-build-train.
# What to read next: tests/test_wave54_campaign_sniper_locks_gpu_and_acceptance.py and docs/wave54-apple-metal-release-and-campaign-soak-plan.md.
"""Wave 54 Wave 5 static checker for campaign stability, GPU guards, and 1.0 acceptance."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 54
ISSUES = [430, 112, 111, 157, 154, 160, 130, 77, 78]
CHECKER_ISSUES = ISSUES

REQUIRED_PACING_MODES: tuple[tuple[int, str], ...] = (
    (30, "mailbox"),
    (30, "fifo"),
    (60, "mailbox"),
    (60, "fifo"),
)
MIN_30HZ_ACCEPTANCE_FPS = 29.0


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _finding(code: str, issue: int, path: str, message: str, severity: str = "error") -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def evaluate_four_mode_pacing_matrix(
    runs: list[dict[str, Any]],
    baseline_fps: float,
    max_fps_loss: float = 5.0,
) -> dict[str, Any]:
    """Evaluate 30/60 Hz x Mailbox/FIFO pacing runs against bounce/sink and FPS-loss gates."""
    if not _is_finite_number(baseline_fps) or float(baseline_fps) <= 0.0:
        raise ValueError(f"baseline_fps must be a finite positive number, got {baseline_fps!r}")
    if not _is_finite_number(max_fps_loss) or float(max_fps_loss) < 0.0:
        raise ValueError(f"max_fps_loss must be a finite non-negative number, got {max_fps_loss!r}")

    base = float(baseline_fps)
    limit = float(max_fps_loss)

    seen_modes: set[tuple[int, str]] = set()
    zero_bounce_or_sink = True
    fps_30hz_ok = True
    fps_60hz_ok = True
    max_observed_60hz_fps_loss: float | None = None

    for run in runs:
        hz = run.get("hz")
        mode = run.get("present_mode")
        avg_fps = run.get("avg_fps")
        bounce_or_sink = run.get("bounce_or_sink")

        if not _is_strict_int(hz) or hz not in (30, 60):
            raise ValueError(f"Invalid run hz {hz!r}; expected 30 or 60")
        if not isinstance(mode, str) or mode.strip().lower() not in ("mailbox", "fifo"):
            raise ValueError(f"Invalid present_mode {mode!r}; expected 'mailbox' or 'fifo'")
        if not _is_finite_number(avg_fps) or float(avg_fps) < 0.0:
            raise ValueError(f"Invalid avg_fps {avg_fps!r}")
        if not isinstance(bounce_or_sink, bool):
            raise ValueError(f"Invalid bounce_or_sink {bounce_or_sink!r}; expected bool")

        norm_mode = mode.strip().lower()
        seen_modes.add((hz, norm_mode))
        fps_val = float(avg_fps)

        if bounce_or_sink:
            zero_bounce_or_sink = False

        if hz == 60:
            loss = base - fps_val
            if max_observed_60hz_fps_loss is None or loss > max_observed_60hz_fps_loss:
                max_observed_60hz_fps_loss = loss
            if loss > limit:
                fps_60hz_ok = False
        else:
            if fps_val < MIN_30HZ_ACCEPTANCE_FPS:
                fps_30hz_ok = False

    missing_modes = [[hz, mode] for (hz, mode) in REQUIRED_PACING_MODES if (hz, mode) not in seen_modes]
    all_modes_covered = len(missing_modes) == 0
    passes_acceptance = all_modes_covered and zero_bounce_or_sink and fps_60hz_ok and fps_30hz_ok

    return {
        "all_modes_covered": all_modes_covered,
        "missing_modes": missing_modes,
        "max_observed_60hz_fps_loss": max_observed_60hz_fps_loss,
        "zero_bounce_or_sink": zero_bounce_or_sink,
        "passes_acceptance": passes_acceptance,
    }


def validate_playthrough_acceptance_jsonl(
    lines: list[str],
    game: str,
    required_chapters: int,
) -> dict[str, Any]:
    """Validate handheld 1.0 playthrough.jsonl records for U2 (26 ch) or U3 (22 ch)."""
    norm_game = game.strip().lower()
    if not norm_game:
        raise ValueError("game must be a non-empty string")
    if not _is_strict_int(required_chapters) or required_chapters <= 0:
        raise ValueError(f"required_chapters must be a positive int, got {required_chapters!r}")

    covered: set[int] = set()
    total_assertions = 0
    save_reload_verified = False
    credits_verified = False

    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        record = json.loads(stripped)
        if not isinstance(record, dict):
            raise ValueError(f"JSONL line {idx} must be an object")

        build = record.get("build")
        chapter = record.get("chapter")
        preset_hz = record.get("preset_hz")
        avg_fps = record.get("avg_fps")
        assertions = record.get("assertions")
        save_reload_ok = record.get("save_reload_ok", False)
        credits_rolled = record.get("credits_rolled", False)

        if not isinstance(build, str) or not build.strip():
            raise ValueError(f"JSONL line {idx} has invalid build: {build!r}")
        if not _is_strict_int(chapter) or not (1 <= chapter <= required_chapters):
            raise ValueError(
                f"JSONL line {idx} has chapter {chapter!r} outside 1..{required_chapters}"
            )
        if not _is_strict_int(preset_hz) or preset_hz not in (30, 60):
            raise ValueError(f"JSONL line {idx} has invalid preset_hz: {preset_hz!r}")
        if not _is_finite_number(avg_fps) or float(avg_fps) <= 0.0:
            raise ValueError(f"JSONL line {idx} has invalid avg_fps: {avg_fps!r}")
        if not _is_strict_int(assertions) or assertions < 0:
            raise ValueError(f"JSONL line {idx} has invalid assertions: {assertions!r}")
        if not isinstance(save_reload_ok, bool) or not isinstance(credits_rolled, bool):
            raise ValueError(f"JSONL line {idx} has non-bool save_reload_ok/credits_rolled")

        covered.add(chapter)
        total_assertions += assertions
        if save_reload_ok:
            save_reload_verified = True
        if chapter == required_chapters and credits_rolled:
            credits_verified = True

    missing_chapters = [ch for ch in range(1, required_chapters + 1) if ch not in covered]
    passes_1_0_acceptance = (
        len(missing_chapters) == 0
        and total_assertions == 0
        and save_reload_verified
        and credits_verified
    )

    return {
        "game": norm_game,
        "covered_chapters": sorted(covered),
        "missing_chapters": missing_chapters,
        "total_assertions": total_assertions,
        "save_reload_verified": save_reload_verified,
        "credits_verified": credits_verified,
        "passes_1_0_acceptance": passes_1_0_acceptance,
    }


def check_u2_monastery_sniper_gate_and_live_npc_count(repo_root: Path) -> list[dict[str, Any]]:
    """Check U2 Monastery sniper live-NPC tunnel-gate / bridge-side audit marker."""
    findings: list[dict[str, Any]] = []
    sniper_rs = repo_root / "crates" / "runtime" / "src" / "pad" / "u2sniper.rs"
    if sniper_rs.is_file():
        low = _read_text(sniper_rs).lower()
        markers = ("live_npc", "live npc", "tunnel_gate", "bridge_side", "e8d4a6b")
        if not any(m in low for m in markers):
            findings.append(
                _finding(
                    "U2_MONASTERY_SNIPER_GATE_HOLD_UNVERIFIED",
                    430,
                    "crates/runtime/src/pad/u2sniper.rs",
                    "u2sniper.rs lacks Monastery live-NPC tunnel-gate / bridge-side tracking or Mevlock e8d4a6b marker.",
                )
            )
    return findings


def check_u2_flip_lock_order_and_u1_u2_readback_pacing(repo_root: Path) -> list[dict[str, Any]]:
    """Check GPU flip lock-order guard and location-scoped glitch-fix FPS gating."""
    findings: list[dict[str, Any]] = []

    gpu_candidates = [
        repo_root / "gpu" / "shadps4" / "video_core" / "buffer_cache" / "buffer_cache.cpp",
        repo_root / "gpu" / "shadps4" / "video_core" / "amdgpu" / "landing_gate.h",
    ]
    existing_gpu = [p for p in gpu_candidates if p.is_file()]
    if existing_gpu:
        combined = "\n".join(_read_text(p) for p in existing_gpu).lower()
        has_region = any(
            tok in combined
            for tok in ("lock_order", "lock-order", "flip_wait", "isregiongpumodified", "gpu_modified_ranges")
        )
        has_guard = any(
            tok in combined
            for tok in ("mutex", "guard", "scoped_lock", "deadlock", "atomic", "lock_guard", "unique_lock")
        )
        if not (has_region and has_guard):
            findings.append(
                _finding(
                    "GPU_MODIFIED_RANGES_FLIP_LOCK_ORDER_UNGUARDED",
                    112,
                    existing_gpu[0].relative_to(repo_root).as_posix(),
                    "Buffer-cache / landing-gate sources lack gpu_modified_ranges vs flip-wait lock-order guard.",
                )
            )

    run_env = repo_root / "crates" / "core" / "src" / "run_env.rs"
    if run_env.is_file():
        low = _read_text(run_env).lower()
        has_scope = any(tok in low for tok in ("bb_frame_stats", "location", "chapter", "u2", "u1"))
        has_cost = any(
            tok in low for tok in ("readback", "glitch", "fps", "scope", "gate", "chapter_2", "chapter_3")
        )
        if not (has_scope and has_cost):
            findings.append(
                _finding(
                    "U2_GLITCH_FIX_GLOBAL_FPS_PENALTY_UNGATED",
                    157,
                    "crates/core/src/run_env.rs",
                    "run_env.rs lacks location-scoped glitch-fix cost or BB_FRAME_STATS gating note.",
                )
            )

    return findings


def check_campaign_flashlight_vertex_nan_and_particle_blend(repo_root: Path) -> list[dict[str, Any]]:
    """Check vk_rasterizer.cpp for flashlight, vertex NaN/stale-buffer, and particle blend guards."""
    findings: list[dict[str, Any]] = []
    vk_rast = repo_root / "gpu" / "shadps4" / "video_core" / "renderer_vulkan" / "vk_rasterizer.cpp"
    if vk_rast.is_file():
        low = _read_text(vk_rast).lower()
        has_light = any(tok in low for tok in ("flashlight", "spot_light", "spotlight", "torch", "shadow"))
        has_vertex = any(tok in low for tok in ("isnan", "nan", "stale_vertex", "vertex_buffer"))
        has_particle = any(tok in low for tok in ("particle", "blend", "post_process", "clamp", "unfilled"))
        if not (has_light and has_vertex and has_particle):
            findings.append(
                _finding(
                    "CAMPAIGN_GPU_LIGHT_VERTEX_OR_PARTICLE_GUARD_MISSING",
                    154,
                    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                    "vk_rasterizer.cpp must cover flashlight sampling, vertex NaN/stale-buffer guard, and particle blend clamp.",
                )
            )
    return findings


def check_handheld_1_0_playthrough_jsonl_logger(repo_root: Path) -> list[dict[str, Any]]:
    """Check crates/core/src/logs.rs for playthrough.jsonl acceptance logger fields."""
    findings: list[dict[str, Any]] = []
    logs_rs = repo_root / "crates" / "core" / "src" / "logs.rs"
    if logs_rs.is_file():
        low = _read_text(logs_rs).lower()
        has_file = "playthrough.jsonl" in low
        has_preset = "preset" in low
        has_fps = "avg_fps" in low
        has_loc = "location" in low or "chapter" in low
        if not (has_file and has_preset and has_fps and has_loc):
            findings.append(
                _finding(
                    "PLAYTHROUGH_JSONL_ACCEPTANCE_LOGGER_MISSING",
                    77,
                    "crates/core/src/logs.rs",
                    "logs.rs must emit playthrough.jsonl records containing preset, avg_fps, and location/chapter.",
                )
            )
    return findings


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 54 Wave 5 checks against repo_root and return a structured report."""
    root = Path(repo_root).resolve()
    findings: list[dict[str, Any]] = []
    findings.extend(check_u2_monastery_sniper_gate_and_live_npc_count(root))
    findings.extend(check_u2_flip_lock_order_and_u1_u2_readback_pacing(root))
    findings.extend(check_campaign_flashlight_vertex_nan_and_particle_blend(root))
    findings.extend(check_handheld_1_0_playthrough_jsonl_logger(root))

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
    status = "OK" if report["ok"] else "FINDINGS"
    lines = [
        f"wave54-campaign-sniper-locks-gpu-and-acceptance: {status} "
        f"(findings={report['finding_count']}, repo={report['repo_root']})"
    ]
    for item in report["findings"]:
        lines.append(
            f"  [{item['code']}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Wave 54 Wave 5 campaign stability, GPU guards, and handheld 1.0 acceptance."
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the repository root to audit (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.repo_root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text_report(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
