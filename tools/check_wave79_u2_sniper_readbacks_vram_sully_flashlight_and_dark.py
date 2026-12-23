# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 79 Wave 7 invariants for U2 sniper hooks, GPU readbacks, VRAM fallback, draw-pipe drain, GC pressure, render size, and SPIR-V NaN guards.
# How it fits: Pure stdlib read-only static auditor emitting structured JSON findings compatible with --strict CI checks.
# What to read next: tests/test_wave79_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

WAVE = 79
ISSUES = (430, 191, 140, 112, 111, 157, 130)

FILE_TOKEN_SPECS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (
        430,
        "crates/runtime/src/pad/hooks.rs",
        (
            "super::u2sniper::gate_on_102",
            "gate_off_102",
            "gate_on_100",
            "gate_off_100",
            "animate_100",
        ),
    ),
    (
        430,
        "crates/runtime/src/pad/u2sniper.rs",
        ("GuestRegs", "OnceLock"),
    ),
    (
        191,
        "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h",
        (
            "ReadbackImageToHost",
            "size == 0 || width == 0 || height == 0 || !on_complete",
            "scheduler.Record",
        ),
    ),
    (
        191,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        ("TextureCache::TinyReadback", "BB_TINY_READBACK"),
    ),
    (
        191,
        "gpu/shim/bbport_toggles.h",
        ("bb_setjmp", "bb_longjmp"),
    ),
    (
        140,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
        (
            "AllocateImageWithFallback",
            "ImageAllocPolicy",
            "ImageAllocPath",
            "Reclaim(",
            "RelaxedBudget",
            "HostFallback",
        ),
    ),
    (
        140,
        "gpu/shadps4/video_core/buffer_cache/arena_probation.h",
        ("FreeArenaRun",),
    ),
    (
        140,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("BufferCache::DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
    ),
    (
        140,
        "crates/core/src/tune.rs",
        (),
    ),
    (
        112,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        ("vk_image_readback.h", "ReadbackImageToHost", "Presenter::PrepareFrame"),
    ),
    (
        112,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ("DrainDrawPipe", "scheduler.PopPendingOperations()"),
    ),
    (
        111,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        (
            "TextureCache::ProcessDownloadImages",
            "BB_GC_PRESSURE_PERCENT",
            "critical_gc_memory",
        ),
    ),
    (
        111,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ("NoteSmallWrittenBuffers", "BB_COPY64_EOP_READBACK"),
    ),
    (
        157,
        "gpu/shim/bbgpu.cpp",
        (
            "ActiveRenderSize",
            "BbRenderSizeParse::ParseResolution",
            "BB_GAME_RES",
            "BB_WINDOW_SIZE",
        ),
    ),
    (
        157,
        "crates/core/src/profile.rs",
        (
            "pub fn parse_cpu_model",
            "pub fn host_device_strings",
            "pub fn detect_host",
        ),
    ),
    (
        130,
        "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp",
        (
            "bbport_nan_guard.h",
            "BbNanGuard::ExportNanGuard()",
            "BbNanGuard::NanGuardMode()",
            "OpIsNan",
            "OpFClamp",
            "65504.0f",
        ),
    ),
    (
        130,
        "gpu/shim/bbport_nan_guard.h",
        ("BB_NAN_GUARD",),
    ),
    (
        130,
        "gpu/third_party/sirit/include/sirit/sirit.h",
        ("OpNClamp",),
    ),
)


def _add_finding(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    rel_path: str,
    message: str,
) -> None:
    """Append a normalized finding record to the findings list."""
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": rel_path,
            "message": message,
        }
    )


def _read_non_empty(
    root: Path,
    issue: int,
    rel_path: str,
    findings: list[dict[str, Any]],
    cache: dict[str, str | None],
) -> str | None:
    """Load a UTF-8 file once and record errors when missing or empty."""
    if rel_path in cache:
        cached = cache[rel_path]
        if cached is None:
            _add_finding(findings, issue, "error", rel_path, "required file is missing or empty")
        return cached

    full_path = root / rel_path
    if not full_path.is_file():
        cache[rel_path] = None
        _add_finding(findings, issue, "error", rel_path, "required file is missing")
        return None

    text = full_path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        cache[rel_path] = None
        _add_finding(findings, issue, "error", rel_path, "required file is empty")
        return None

    cache[rel_path] = text
    return text


def _check_tokens(
    issue: int,
    rel_path: str,
    text: str,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    """Verify every required token appears in the file text."""
    for token in tokens:
        if token not in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"missing required token: {token}",
            )


def _check_nan_guard_ordering(
    text: str,
    rel_path: str,
    findings: list[dict[str, Any]],
) -> None:
    """Verify OpIsNan appears strictly before OpFClamp for issue #130."""
    isnan_pos = text.find("OpIsNan")
    fclamp_pos = text.find("OpFClamp")
    if isnan_pos >= 0 and fclamp_pos >= 0 and not (isnan_pos < fclamp_pos):
        _add_finding(
            findings,
            130,
            "error",
            rel_path,
            "OpIsNan must appear strictly before OpFClamp",
        )


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 79 Wave 7 static checks against the given repository root."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    cache: dict[str, str | None] = {}

    for issue, rel_path, tokens in FILE_TOKEN_SPECS:
        text = _read_non_empty(repo_root, issue, rel_path, findings, cache)
        if text is None:
            continue
        _check_tokens(issue, rel_path, text, tokens, findings)
        if issue == 130 and rel_path.endswith("spirv_emit_context.cpp"):
            _check_nan_guard_ordering(text, rel_path, findings)

    by_issue = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
        if item["severity"] == "error":
            error_count += 1
        else:
            warning_count += 1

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


run_audit = audit_repo


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Wave 79 Wave 7 invariants across the repository."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path("."),
        help="Path to the repository root to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the audit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero when any finding (including warnings) is present.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 on clean pass and 1 on failure."""
    args = _parse_args(argv)
    report = audit_repo(args.root)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"wave={report['wave']} ok={report['ok']} clean={report['clean']} "
            f"errors={report['error_count']} warnings={report['warning_count']}"
        )
        for item in report["findings"]:
            print(
                f"  [#{item['issue']}] {item['severity']}: "
                f"{item['path']}: {item['message']}"
            )

    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
