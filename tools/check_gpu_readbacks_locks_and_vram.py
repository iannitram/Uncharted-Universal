# Teaching guide — What it does: Audits U3 readback default parity (#191, #157), GPU lock ordering / EOP readbacks (#112, #111), and VRAM budget / arena probation (#140).
# How it fits: Pure stdlib read-only Wave 4 checker for Wave Train 18; report mode exits 0 and --strict exits 1 when open gaps remain.
# What to read next: docs/gpu-readbacks-lock-order-and-vram-plan.md and tests/test_wave48_gpu_readbacks_locks_and_vram.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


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


def evaluate_readback_ab_cost(
    off_runs: list[dict[str, float]],
    on_runs: list[dict[str, float]],
    max_fps_drop_pct: float = 5.0,
) -> dict[str, Any]:
    """Evaluate 3+ OFF vs 3+ ON benchmark runs for readback toggle cost (#191, #157)."""
    if len(off_runs) < 3 or len(on_runs) < 3:
        raise ValueError("Both off_runs and on_runs must contain at least 3 runs.")

    required_keys = ("avg_fps", "low_1pct_fps", "p99_ms")
    for label, runs in (("off_runs", off_runs), ("on_runs", on_runs)):
        for idx, run in enumerate(runs):
            for key in required_keys:
                if key not in run:
                    raise ValueError(f"{label}[{idx}] missing required metric: {key}")

    def _mean(runs: list[dict[str, float]], key: str) -> float:
        return sum(float(r[key]) for r in runs) / len(runs)

    off_avg_fps = _mean(off_runs, "avg_fps")
    on_avg_fps = _mean(on_runs, "avg_fps")
    if off_avg_fps <= 0:
        raise ValueError("off_runs mean avg_fps must be positive.")

    off_low_1pct = _mean(off_runs, "low_1pct_fps")
    on_low_1pct = _mean(on_runs, "low_1pct_fps")
    off_p99_ms = _mean(off_runs, "p99_ms")
    on_p99_ms = _mean(on_runs, "p99_ms")

    fps_delta = on_avg_fps - off_avg_fps
    fps_cost_pct = ((off_avg_fps - on_avg_fps) / off_avg_fps) * 100.0
    p99_ms_delta = on_p99_ms - off_p99_ms
    recommendation = (
        "default_on_candidate"
        if fps_cost_pct <= max_fps_drop_pct
        else "keep_off_or_location_gate"
    )

    return {
        "off_run_count": len(off_runs),
        "on_run_count": len(on_runs),
        "max_fps_drop_pct": float(max_fps_drop_pct),
        "off_mean_avg_fps": round(off_avg_fps, 3),
        "on_mean_avg_fps": round(on_avg_fps, 3),
        "off_mean_low_1pct_fps": round(off_low_1pct, 3),
        "on_mean_low_1pct_fps": round(on_low_1pct, 3),
        "off_mean_p99_ms": round(off_p99_ms, 3),
        "on_mean_p99_ms": round(on_p99_ms, 3),
        "fps_delta": round(fps_delta, 3),
        "fps_cost_pct": round(fps_cost_pct, 3),
        "p99_ms_delta": round(p99_ms_delta, 3),
        "recommendation": recommendation,
    }


def check_u3_readback_default_parity_191(root: Path) -> dict[str, Any]:
    """Audit #191 / #157: explicit BB_READBACK_SMALL_BUFFERS parity between run_env.rs and vk_rasterizer.cpp."""
    run_env = _read_text(root / "crates/core/src/run_env.rs")
    rasterizer = _read_text(
        root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    )

    if run_env is None and rasterizer is None:
        return _make_check(
            "u3_readback_default_parity_191",
            "#191,#157",
            "missing",
            "crates/core/src/run_env.rs and vk_rasterizer.cpp not found under root",
            {},
        )

    gaps: list[str] = []
    evidence: dict[str, Any] = {
        "run_env_present": run_env is not None,
        "vk_rasterizer_present": rasterizer is not None,
        "run_env_sets_small_buffers_explicitly": False,
        "run_env_mentions_tiny_readback": False,
        "vk_rasterizer_has_note_small_written_buffers": False,
        "vk_rasterizer_defaults_unset_to_on": False,
    }

    if run_env is None:
        gaps.append("missing crates/core/src/run_env.rs")
    else:
        has_tiny = "BB_TINY_READBACK" in run_env
        has_explicit_small = bool(
            re.search(
                r'BB_READBACK_SMALL_BUFFERS["\']?\s*(?:,|=>|=)\s*["\']?[01]',
                run_env,
            )
            or 'BB_READBACK_SMALL_BUFFERS=0' in run_env
            or 'BB_READBACK_SMALL_BUFFERS=1' in run_env
        )
        evidence["run_env_mentions_tiny_readback"] = has_tiny
        evidence["run_env_sets_small_buffers_explicitly"] = has_explicit_small
        if not has_explicit_small:
            gaps.append(
                "crates/core/src/run_env.rs does not explicitly set BB_READBACK_SMALL_BUFFERS (0/1) for U3 parity"
            )

    if rasterizer is None:
        gaps.append(
            "missing gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
        )
    else:
        has_fn = "NoteSmallWrittenBuffers" in rasterizer
        # Heuristic: inversion pattern checks env value starts with '0' to disable (unset -> ON)
        defaults_unset_on = bool(
            re.search(
                r"BB_READBACK_SMALL_BUFFERS[\s\S]{0,240}!=\s*'0'",
                rasterizer,
            )
            or re.search(
                r"BB_READBACK_SMALL_BUFFERS[\s\S]{0,240}==\s*'0'",
                rasterizer,
            )
        )
        # Safe opt-in pattern explicitly checks == '1'
        defaults_unset_off = bool(
            re.search(
                r"BB_READBACK_SMALL_BUFFERS[\s\S]{0,240}==\s*'1'",
                rasterizer,
            )
        )
        evidence["vk_rasterizer_has_note_small_written_buffers"] = has_fn
        evidence["vk_rasterizer_defaults_unset_to_on"] = (
            defaults_unset_on and not defaults_unset_off
        )
        if not has_fn:
            gaps.append("vk_rasterizer.cpp missing NoteSmallWrittenBuffers")
        elif evidence["vk_rasterizer_defaults_unset_to_on"] and not evidence[
            "run_env_sets_small_buffers_explicitly"
        ]:
            gaps.append(
                "vk_rasterizer.cpp treats unset BB_READBACK_SMALL_BUFFERS as ON while run_env.rs leaves it unset"
            )

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "BB_READBACK_SMALL_BUFFERS U3 default parity verified between run_env.rs and vk_rasterizer.cpp"
    )
    return _make_check(
        "u3_readback_default_parity_191", "#191,#157", status, summary, evidence
    )


def check_gpu_lock_order_and_eop_readback_112_111(root: Path) -> dict[str, Any]:
    """Audit #112 / #111: gpu_modified_ranges lock-order markers, EOP readback knobs, and U1 ch.3 coverage."""
    buffer_cache = _read_text(
        root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    )
    run_env = _read_text(root / "crates/core/src/run_env.rs")
    rasterizer = _read_text(
        root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    )

    if buffer_cache is None and run_env is None and rasterizer is None:
        return _make_check(
            "gpu_lock_order_and_eop_readback_112_111",
            "#112,#111",
            "missing",
            "buffer_cache.cpp, run_env.rs, and vk_rasterizer.cpp not found under root",
            {},
        )

    combined_eop = (run_env or "") + "\n" + (rasterizer or "")
    has_gpu_mod_ranges = bool(buffer_cache and "gpu_modified_ranges" in buffer_cache)
    has_lock_order_guard = bool(
        buffer_cache
        and re.search(r"lock_order|lock-order|IsRegionGpuModified", buffer_cache)
        and re.search(r"lock_order|lock-order|deadlock|#112", buffer_cache, re.IGNORECASE)
    )
    has_small_gate = "BB_READBACK_SMALL_GATE" in combined_eop
    has_copy64_eop = "BB_COPY64_EOP_READBACK" in combined_eop
    has_u1_ch3_coverage = bool(
        re.search(r"u1.*ch.*3|chapter\s*3.*vine|rope.*swing|#111", combined_eop, re.IGNORECASE)
    )

    evidence: dict[str, Any] = {
        "has_gpu_modified_ranges": has_gpu_mod_ranges,
        "has_lock_order_guard": has_lock_order_guard,
        "has_bb_readback_small_gate": has_small_gate,
        "has_bb_copy64_eop_readback": has_copy64_eop,
        "has_u1_ch3_coverage_marker": has_u1_ch3_coverage,
    }
    gaps: list[str] = []
    if not has_gpu_mod_ranges:
        gaps.append("buffer_cache.cpp missing gpu_modified_ranges")
    if not has_lock_order_guard:
        gaps.append("buffer_cache.cpp missing explicit lock-order guard marker (#112)")
    if not has_small_gate:
        gaps.append("missing BB_READBACK_SMALL_GATE wiring (#111)")
    if not has_copy64_eop:
        gaps.append("missing BB_COPY64_EOP_READBACK wiring (#111)")
    if not has_u1_ch3_coverage:
        gaps.append("missing U1 chapter 3 readback coverage marker (#111)")

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "gpu_modified_ranges lock-order guard, EOP readback knobs, and U1 ch.3 coverage verified"
    )
    return _make_check(
        "gpu_lock_order_and_eop_readback_112_111",
        "#112,#111",
        status,
        summary,
        evidence,
    )


def _read_dir_texts(directory: Path) -> str:
    if not directory.is_dir():
        return ""
    chunks: list[str] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix in {".h", ".hpp", ".cpp", ".cc", ".c"}:
            text = _read_text(path)
            if text is not None:
                chunks.append(text)
    return "\n".join(chunks)


def check_vram_budget_and_arena_probation_140(root: Path) -> dict[str, Any]:
    """Audit #140: VRAM eviction budget (vk_vram.h) and fence-retired buffer-arena probation."""
    bc_dir = root / "gpu/shadps4/video_core/buffer_cache"
    tc_dir = root / "gpu/shadps4/video_core/texture_cache"
    vk_dir = root / "gpu/shadps4/video_core/renderer_vulkan"

    if not bc_dir.is_dir() and not tc_dir.is_dir() and not vk_dir.is_dir():
        return _make_check(
            "vram_budget_and_arena_probation_140",
            "#140",
            "missing",
            "buffer_cache, texture_cache, and renderer_vulkan directories not found under root",
            {},
        )

    bc_text = _read_dir_texts(bc_dir)
    tc_text = _read_dir_texts(tc_dir)
    vk_inst = _read_text(vk_dir / "vk_instance.cpp") or ""
    vk_vram_present = (vk_dir / "vk_vram.h").is_file() or (
        root / "gpu/shadps4/video_core/vk_vram.h"
    ).is_file()

    combined = "\n".join((bc_text, tc_text, vk_inst))
    has_vram_budget = vk_vram_present or bool(
        re.search(r"vk_vram\.h|vram_budget|VramBudget", combined)
    )
    has_arena_probation = bool(
        re.search(r"probation|fence.*unmap|defer.*unmap|retired_arenas", combined, re.IGNORECASE)
    )

    evidence: dict[str, Any] = {
        "vk_vram_h_present": vk_vram_present,
        "has_vram_eviction_budget": has_vram_budget,
        "has_arena_probation": has_arena_probation,
    }
    gaps: list[str] = []
    if not has_vram_budget:
        gaps.append("missing vk_vram.h / VRAM eviction budget marker (#140 drakolordx7 0cdde58e4)")
    if not has_arena_probation:
        gaps.append(
            "missing GPU-fence buffer-arena probation marker (#140 Mevlock 2d0b81552/8174c3153)"
        )

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "VRAM eviction budget and fence-retired buffer-arena probation markers verified"
    )
    return _make_check(
        "vram_budget_and_arena_probation_140", "#140", status, summary, evidence
    )


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        check_u3_readback_default_parity_191(root),
        check_gpu_lock_order_and_eop_readback_112_111(root),
        check_vram_budget_and_arena_probation_140(root),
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
    print(f"GPU readbacks / locks / VRAM audit ({report['root']})")
    for chk in report["checks"]:
        print(
            f"  [{chk['status'].upper()}] {chk['id']} ({chk['issue']}): {chk['summary']}"
        )
    s = report["summary"]
    print(f"Summary: {s['passed']}/{s['total']} passed, {s['open_gaps']} open gap(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit U3 readback default parity (#191, #157), GPU locks/EOP readbacks (#112, #111), and VRAM budget/probation (#140)."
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
