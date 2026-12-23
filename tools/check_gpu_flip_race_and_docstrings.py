# Teaching guide — What it does: Audits GPU deferred-flip thread race (#592), odd-width movie stride/fit-rect drift (#675), and stale module docstrings/code-map refs (#823).
# How it fits: Pure stdlib read-only Wave 5 checker for Wave Train 16; report mode exits 0 and --strict exits 1 when open gaps remain.
# What to read next: tests/test_wave46_gpu_flip_race_and_docstrings.py and docs/code-map.md.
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


def compute_movie_pitch_drift(
    window_w: int,
    window_h: int,
    macroblock_align: int = 16,
) -> dict[str, int]:
    """Compute even-rounded display dimensions vs macroblock-aligned decode pitch."""
    if window_w <= 0 or window_h <= 0:
        raise ValueError("window dimensions must be positive")
    if macroblock_align <= 0 or (macroblock_align & (macroblock_align - 1)) != 0:
        raise ValueError("macroblock_align must be a positive power of two")

    even_w = window_w & ~1
    even_h = window_h & ~1
    mask = macroblock_align - 1
    aligned_w = (window_w + mask) & ~mask
    aligned_h = (window_h + mask) & ~mask
    return {
        "window_w": window_w,
        "window_h": window_h,
        "even_display_w": even_w,
        "even_display_h": even_h,
        "aligned_pitch_w": aligned_w,
        "aligned_pitch_h": aligned_h,
        "width_drift_px": aligned_w - even_w,
        "height_drift_px": aligned_h - even_h,
        "raw_width_pad_px": aligned_w - window_w,
    }


def check_gpu_deferred_flip_race(root: Path) -> dict[str, Any]:
    """Audit #592: SignalFlip / LandingGate::Active() vs draw_scheduler.Flush / current_cmdbuf.end()."""
    liverpool = _read_text(root / "gpu/shadps4/video_core/amdgpu/liverpool.cpp")
    scheduler = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp")
    presenter = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp")
    gate = _read_text(root / "gpu/shadps4/video_core/landing_gate.h")

    if all(t is None for t in (liverpool, scheduler, presenter, gate)):
        return _make_check(
            "gpu_deferred_flip_race",
            "#592",
            "missing",
            "GPU flip-race source files not found under root",
            {},
        )

    evidence: dict[str, Any] = {
        "liverpool_present": liverpool is not None,
        "vk_scheduler_present": scheduler is not None,
        "vk_presenter_present": presenter is not None,
        "landing_gate_present": gate is not None,
    }
    gaps: list[str] = []

    if liverpool is not None:
        has_signal_flip = "SignalFlip" in liverpool
        has_landing_gate = "LandingGate" in liverpool
        evidence["liverpool_has_signal_flip"] = has_signal_flip
        evidence["liverpool_uses_landing_gate"] = has_landing_gate
        if has_signal_flip and has_landing_gate:
            gaps.append("liverpool.cpp posts SignalFlip under LandingGate (verify command-thread handoff)")

    if scheduler is not None:
        has_submit_exec = "SubmitExecution" in scheduler
        has_cmdbuf_end = "current_cmdbuf.end()" in scheduler
        has_submit_mutex = "submit_mutex" in scheduler
        has_record_mutex = bool(
            re.search(r"record_mutex|recording_mutex|cmdbuf_mutex|command_thread_handoff", scheduler)
        )
        evidence["scheduler_has_submit_execution"] = has_submit_exec
        evidence["scheduler_has_cmdbuf_end"] = has_cmdbuf_end
        evidence["scheduler_has_submit_mutex"] = has_submit_mutex
        evidence["scheduler_has_record_serialization"] = has_record_mutex
        if has_submit_exec and has_cmdbuf_end and has_submit_mutex and not has_record_mutex:
            gaps.append("vk_scheduler.cpp SubmitExecution calls current_cmdbuf.end() with submit_mutex only (no recording-thread lock/handoff)")

    if presenter is not None:
        has_prepare_frame = "PrepareFrame" in presenter
        has_draw_flush = "draw_scheduler" in presenter and "Flush" in presenter
        evidence["presenter_has_prepare_frame"] = has_prepare_frame
        evidence["presenter_flushes_draw_scheduler"] = has_draw_flush
        if has_prepare_frame and has_draw_flush and gaps:
            gaps.append("vk_presenter.cpp PrepareFrame flushes draw_scheduler on flip caller thread")

    # Deduplicate summary while keeping deterministic order
    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "No unserialized LandingGate deferred-flip flush pattern detected"
    )
    return _make_check("gpu_deferred_flip_race", "#592", status, summary, evidence)


def check_movie_stride_and_fit_rect(root: Path) -> dict[str, Any]:
    """Audit #675: odd-width even rounding vs 16-px macroblock decode pitch alignment."""
    drift_1835 = compute_movie_pitch_drift(1835, 1032)
    display_rs = _read_text(root / "crates/runtime/src/display.rs")
    videodec_cpp = _read_text(root / "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp")
    avplayer_cpp = _read_text(root / "gpu/shadps4/core/libraries/avplayer/avplayer_source.cpp")

    if all(t is None for t in (display_rs, videodec_cpp, avplayer_cpp)):
        return _make_check(
            "movie_stride_and_fit_rect",
            "#675",
            "missing",
            "Movie decode / display patch source files not found under root",
            {"sample_1835x1032": drift_1835},
        )

    evidence: dict[str, Any] = {
        "sample_1835x1032": drift_1835,
        "display_rs_present": display_rs is not None,
        "videodec2_impl_present": videodec_cpp is not None,
        "avplayer_source_present": avplayer_cpp is not None,
    }
    gaps: list[str] = []

    if display_rs is not None:
        has_even_mask = bool(re.search(r"&\s*!1", display_rs))
        evidence["display_rs_has_even_mask"] = has_even_mask
    else:
        has_even_mask = False

    combined_video = "\n".join(t for t in (videodec_cpp, avplayer_cpp) if t is not None)
    has_active_crop = bool(
        re.search(r"display_width|crop_right|active_width|src_rect", combined_video)
    )
    evidence["video_has_active_width_crop"] = has_active_crop

    if has_even_mask and drift_1835["width_drift_px"] > 0 and not has_active_crop:
        gaps.append(
            f"display.rs rounds 1835x1032 to {drift_1835['even_display_w']}x{drift_1835['even_display_h']} "
            f"while 16-px macroblock pitch is {drift_1835['aligned_pitch_w']}x{drift_1835['aligned_pitch_h']} "
            f"({drift_1835['width_drift_px']} px drift) without explicit display_width/crop_right guard"
        )

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else f"Movie active-width crop marker present (1835x1032 drift math: {drift_1835['width_drift_px']} px)"
    )
    return _make_check("movie_stride_and_fit_rect", "#675", status, summary, evidence)


def check_stale_docstrings_and_codemap(root: Path) -> dict[str, Any]:
    """Audit #823: launch.rs docstrings, cli/main.rs usage block, and docs/code-map.md hub_discover.rs."""
    launch_rs = _read_text(root / "crates/core/src/launch.rs")
    cli_main_rs = _read_text(root / "crates/cli/src/main.rs")
    code_map = _read_text(root / "docs/code-map.md")

    if all(t is None for t in (launch_rs, cli_main_rs, code_map)):
        return _make_check(
            "stale_docstrings_and_codemap",
            "#823",
            "missing",
            "launch.rs, cli/main.rs, and docs/code-map.md not found under root",
            {},
        )

    gaps: list[str] = []
    evidence: dict[str, Any] = {}

    if launch_rs is not None:
        header = "\n".join(launch_rs.splitlines()[:50])
        stale_tokens = [
            tok
            for tok in ("run.py", "runtime_services.c", "calls the second trait Game")
            if tok in header
        ]
        evidence["launch_rs_stale_tokens"] = stale_tokens
        if stale_tokens:
            gaps.append(f"crates/core/src/launch.rs header contains stale refs: {', '.join(stale_tokens)}")

    if cli_main_rs is not None:
        top_lines = "\n".join(cli_main_rs.splitlines()[:40])
        has_playtest_in_commands = '"playtest"' in cli_main_rs
        has_playtest_in_usage = "playtest" in top_lines
        evidence["cli_main_has_playtest_in_commands"] = has_playtest_in_commands
        evidence["cli_main_has_playtest_in_usage"] = has_playtest_in_usage
        if has_playtest_in_commands and not has_playtest_in_usage:
            gaps.append("crates/cli/src/main.rs usage header omits 'playtest' present in COMMANDS")

    if code_map is not None:
        has_bundle = "hub_bundle.rs" in code_map
        has_service = "hub_service.rs" in code_map
        has_discover = "hub_discover.rs" in code_map
        evidence["code_map_hub_tests"] = {
            "hub_bundle.rs": has_bundle,
            "hub_service.rs": has_service,
            "hub_discover.rs": has_discover,
        }
        if has_bundle and has_service and not has_discover:
            gaps.append("docs/code-map.md lists hub_bundle.rs and hub_service.rs without hub_discover.rs")

    status = "gap" if gaps else "pass"
    summary = "; ".join(gaps) if gaps else "launch.rs, cli/main.rs, and docs/code-map.md docstring refs clean"
    return _make_check("stale_docstrings_and_codemap", "#823", status, summary, evidence)


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        check_gpu_deferred_flip_race(root),
        check_movie_stride_and_fit_rect(root),
        check_stale_docstrings_and_codemap(root),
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
    print(f"GPU flip-race / movie-stride / docstring audit ({report['root']})")
    for chk in report["checks"]:
        print(f"  [{chk['status'].upper()}] {chk['id']} ({chk['issue']}): {chk['summary']}")
    s = report["summary"]
    print(f"Summary: {s['passed']}/{s['total']} passed, {s['open_gaps']} open gap(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit GPU deferred-flip race (#592), movie stride/fit-rect drift (#675), and stale docstrings (#823)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any open gap exists")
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
