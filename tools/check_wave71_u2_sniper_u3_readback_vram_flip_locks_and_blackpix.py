# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 71 Wave 2 invariants for U2 sniper hooks, readbacks, VRAM budgets, flip locks, pacing, and NaN guards.
# How it fits: Implements the repo #23 static JSON auditor contract alongside Wave 71 Wave 3 checks without external dependencies.
# What to read next: tests/test_wave71_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py and docs/wave71-u2-sniper-gpu-readbacks-vram-locks-and-train-perf-plan.md.
"""Static auditor for Wave 71 Wave 2 (#430, #191, #140, #112, #111, #157, #130)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 71
ISSUES = (430, 191, 140, 112, 111, 157, 130)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _add(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    path: str,
    message: str,
) -> None:
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": path,
            "message": message,
        }
    )


def _require_file(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
    *,
    non_empty: bool = False,
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        _add(findings, issue, "error", rel_path, f"Missing required file: {rel_path}.")
        return None
    text = _read_text(target)
    if non_empty and not text.strip():
        _add(findings, issue, "error", rel_path, f"Required file is empty: {rel_path}.")
        return None
    return text


def _require_tokens(
    text: str | None,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    if text is None:
        return
    for token in tokens:
        if token not in text:
            _add(
                findings,
                issue,
                "error",
                rel_path,
                f"Missing required token '{token}' in {rel_path}.",
            )


def check_issue_430(root: Path, findings: list[dict[str, Any]]) -> None:
    """#430: U2 Ch. 22 Monastery sniper gate-hold hook registrations and state helpers."""
    hooks_rel = "crates/runtime/src/pad/hooks.rs"
    hooks_text = _require_file(root, hooks_rel, 430, findings)
    _require_tokens(
        hooks_text,
        hooks_rel,
        430,
        (
            "super::u2sniper::gate_on_102",
            "gate_off_102",
            "gate_on_100",
            "gate_off_100",
            "animate_100",
        ),
        findings,
    )

    sniper_rel = "crates/runtime/src/pad/u2sniper.rs"
    sniper_text = _require_file(root, sniper_rel, 430, findings, non_empty=True)
    _require_tokens(sniper_text, sniper_rel, 430, ("GuestRegs", "OnceLock"), findings)


def check_issue_191(root: Path, findings: list[dict[str, Any]]) -> None:
    """#191: U3 BB_TINY_READBACK and small-buffer readback gating."""
    rb_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h"
    rb_text = _require_file(root, rb_rel, 191, findings)
    _require_tokens(
        rb_text,
        rb_rel,
        191,
        (
            "ReadbackImageToHost",
            "size == 0 || width == 0 || height == 0 || !on_complete",
            "scheduler.Record",
        ),
        findings,
    )

    tc_rel = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
    tc_text = _require_file(root, tc_rel, 191, findings)
    _require_tokens(
        tc_text,
        tc_rel,
        191,
        ("TextureCache::TinyReadback", "BB_TINY_READBACK"),
        findings,
    )

    toggles_rel = "gpu/shim/bbport_toggles.h"
    toggles_text = _require_file(root, toggles_rel, 191, findings)
    _require_tokens(toggles_text, toggles_rel, 191, ("bb_setjmp", "bb_longjmp"), findings)


def check_issue_140(root: Path, findings: list[dict[str, Any]]) -> None:
    """#140: Small-card VRAM budget fallback policy and buffer-arena probation."""
    vram_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h"
    vram_text = _require_file(root, vram_rel, 140, findings)
    _require_tokens(
        vram_text,
        vram_rel,
        140,
        (
            "AllocateImageWithFallback",
            "ImageAllocPolicy",
            "ImageAllocPath",
            "Reclaim(",
            "RelaxedBudget",
            "HostFallback",
        ),
        findings,
    )

    arena_rel = "gpu/shadps4/video_core/buffer_cache/arena_probation.h"
    arena_text = _require_file(root, arena_rel, 140, findings)
    _require_tokens(arena_text, arena_rel, 140, ("FreeArenaRun",), findings)

    bc_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    bc_text = _require_file(root, bc_rel, 140, findings)
    _require_tokens(
        bc_text,
        bc_rel,
        140,
        ("BufferCache::DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
        findings,
    )

    _require_file(root, "crates/core/src/tune.rs", 140, findings, non_empty=True)


def check_issue_112(root: Path, findings: list[dict[str, Any]]) -> None:
    """#112: U2 freezes at deaths, cutscenes, and tower puzzles (flip/GPU locks)."""
    pres_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    pres_text = _require_file(root, pres_rel, 112, findings)
    _require_tokens(
        pres_text,
        pres_rel,
        112,
        ("vk_image_readback.h", "ReadbackImageToHost", "Presenter::PrepareFrame"),
        findings,
    )

    rast_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    rast_text = _require_file(root, rast_rel, 112, findings)
    _require_tokens(
        rast_text,
        rast_rel,
        112,
        ("DrainDrawPipe", "scheduler.PopPendingOperations()"),
        findings,
    )


def check_issue_111(root: Path, findings: list[dict[str, Any]]) -> None:
    """#111: Readback pacing, GC pressure thresholds, and EOP scalar copy."""
    tc_rel = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
    tc_text = _require_file(root, tc_rel, 111, findings)
    _require_tokens(
        tc_text,
        tc_rel,
        111,
        (
            "TextureCache::ProcessDownloadImages",
            "BB_GC_PRESSURE_PERCENT",
            "critical_gc_memory",
        ),
        findings,
    )

    rast_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    rast_text = _require_file(root, rast_rel, 111, findings)
    _require_tokens(
        rast_text,
        rast_rel,
        111,
        ("NoteSmallWrittenBuffers", "BB_COPY64_EOP_READBACK"),
        findings,
    )


def check_issue_157(root: Path, findings: list[dict[str, Any]]) -> None:
    """#157: U2 Ch. 2 FPS resolution parser sharing and host profile detection."""
    gpu_rel = "gpu/shim/bbgpu.cpp"
    gpu_text = _require_file(root, gpu_rel, 157, findings)
    _require_tokens(
        gpu_text,
        gpu_rel,
        157,
        (
            "ActiveRenderSize",
            "BbRenderSizeParse::ParseResolution",
            "BB_GAME_RES",
            "BB_WINDOW_SIZE",
        ),
        findings,
    )

    prof_rel = "crates/core/src/profile.rs"
    prof_text = _require_file(root, prof_rel, 157, findings)
    _require_tokens(
        prof_text,
        prof_rel,
        157,
        ("pub fn parse_cpu_model", "pub fn host_device_strings", "pub fn detect_host"),
        findings,
    )


def check_issue_130(root: Path, findings: list[dict[str, Any]]) -> None:
    """#130: U-BLACKPIX NaN guard applied strictly before clamp on float colour outputs."""
    ctx_rel = "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp"
    ctx_text = _require_file(root, ctx_rel, 130, findings)
    _require_tokens(
        ctx_text,
        ctx_rel,
        130,
        (
            "bbport_nan_guard.h",
            "BbNanGuard::ExportNanGuard()",
            "BbNanGuard::NanGuardMode()",
            "OpIsNan",
            "OpFClamp",
            "65504.0f",
        ),
        findings,
    )
    if ctx_text is not None:
        nan_pos = ctx_text.find("OpIsNan")
        clamp_pos = ctx_text.find("OpFClamp")
        if nan_pos != -1 and clamp_pos != -1 and nan_pos >= clamp_pos:
            _add(
                findings,
                130,
                "error",
                ctx_rel,
                "OpIsNan must appear BEFORE OpFClamp so NaN inputs are sanitized before clamping.",
            )

    guard_rel = "gpu/shim/bbport_nan_guard.h"
    guard_text = _require_file(root, guard_rel, 130, findings)
    _require_tokens(guard_text, guard_rel, 130, ("BB_NAN_GUARD",), findings)

    sirit_rel = "gpu/third_party/sirit/include/sirit/sirit.h"
    sirit_text = _require_file(root, sirit_rel, 130, findings, non_empty=True)
    _require_tokens(sirit_text, sirit_rel, 130, ("OpNClamp",), findings)


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 71 Wave 2 static checks against ``root``."""
    resolved = root.resolve()
    findings: list[dict[str, Any]] = []

    check_issue_430(resolved, findings)
    check_issue_191(resolved, findings)
    check_issue_140(resolved, findings)
    check_issue_112(resolved, findings)
    check_issue_111(resolved, findings)
    check_issue_157(resolved, findings)
    check_issue_130(resolved, findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    by_issue: dict[str, int] = {str(issue): 0 for issue in ISSUES}
    for item in findings:
        key = str(item["issue"])
        by_issue[key] = by_issue.get(key, 0) + 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "ok": error_count == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} Wave 2 audit: "
        f"errors={report['error_count']} warnings={report['warning_count']} "
        f"clean={report['clean']}",
    ]
    for item in report["findings"]:
        lines.append(
            f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 71 Wave 2 invariants (#430, #191, #140, #112, #111, #157, #130)."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        default=".",
        help="Repository root directory to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any warning or error is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(_format_text(report))

    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
