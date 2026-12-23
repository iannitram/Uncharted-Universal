# SPDX-License-Identifier: GPL-2.0-only
"""Static and synthetic-fixture auditor for Wave 67 Neon Wave 2 issues.

Covers:
  #430  U2 Ch. 22 Monastery sniper gate-hold hooks
  #191  U3 BB_TINY_READBACK & small-buffer readback gating
  #140  Small-card VRAM budget & buffer-arena reclaim
  #112  GPU flip / presenter / rasterizer lock & readback ordering
  #111  GPU readback pacing & GC pressure thresholds
  #157  U2 Ch. 2 FPS & device profile bounds
  #130  U-BLACKPIX NaN guard on float colour outputs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]


def _read_text(root: Path, rel_path: str, errors: list[str]) -> str | None:
    target = root / rel_path
    if not target.is_file():
        errors.append(f"missing file: {rel_path}")
        return None
    text = target.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        errors.append(f"empty file: {rel_path}")
        return None
    return text


def _require_tokens(
    root: Path, rel_path: str, tokens: tuple[str, ...], errors: list[str]
) -> None:
    text = _read_text(root, rel_path, errors)
    if text is None:
        return
    for token in tokens:
        if token not in text:
            errors.append(f"{rel_path}: missing expected token {token!r}")


def check_issue_430(root: Path) -> list[str]:
    """Audit #430: U2 Monastery sniper gate-hold hooks and runtime module."""
    errors: list[str] = []
    _require_tokens(
        root,
        "crates/runtime/src/pad/hooks.rs",
        (
            "super::u2sniper::gate_on_102",
            "super::u2sniper::gate_off_102",
            "super::u2sniper::gate_on_100",
            "super::u2sniper::gate_off_100",
            "super::u2sniper::animate_100",
        ),
        errors,
    )
    _read_text(root, "crates/runtime/src/pad/u2sniper.rs", errors)
    return errors


def check_issue_191(root: Path) -> list[str]:
    """Audit #191: U3 BB_TINY_READBACK helper and explicit env gating."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h",
        (
            "ReadbackImageToHost",
            "size == 0 || width == 0 || height == 0 || !on_complete",
            "scheduler.Record",
        ),
        errors,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        ("TextureCache::TinyReadback", "BB_TINY_READBACK"),
        errors,
    )
    _read_text(root, "gpu/shim/bbport_toggles.h", errors)
    return errors


def check_issue_140(root: Path) -> list[str]:
    """Audit #140: small-card VRAM budget fallback and buffer-arena probation."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
        (
            "AllocateImageWithFallback",
            "ImageAllocPolicy",
            "ImageAllocPath",
            "Reclaim(",
            "RelaxedBudget",
            "HostFallback",
        ),
        errors,
    )
    _read_text(root, "gpu/shadps4/video_core/buffer_cache/arena_probation.h", errors)
    _require_tokens(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("BufferCache::DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
        errors,
    )
    _read_text(root, "crates/core/src/tune.rs", errors)
    return errors


def check_issue_112(root: Path) -> list[str]:
    """Audit #112: presenter readback helper and rasterizer draw-pipe drain."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        ("vk_image_readback.h", "ReadbackImageToHost", "Presenter::PrepareFrame"),
        errors,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ("DrainDrawPipe", "scheduler.PopPendingOperations()"),
        errors,
    )
    return errors


def check_issue_111(root: Path) -> list[str]:
    """Audit #111: readback pacing, GC pressure, and EOP scalar copy tracking."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        ("TextureCache::ProcessDownloadImages", "BB_GC_PRESSURE_PERCENT", "critical_gc_memory"),
        errors,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ("NoteSmallWrittenBuffers", "BB_COPY64_EOP_READBACK"),
        errors,
    )
    return errors


def check_issue_157(root: Path) -> list[str]:
    """Audit #157: shared resolution parsing in bbgpu and Linux host profile."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shim/bbgpu.cpp",
        ("ActiveRenderSize", "BbRenderSizeParse::ParseResolution", "BB_GAME_RES", "BB_WINDOW_SIZE"),
        errors,
    )
    _require_tokens(
        root,
        "crates/core/src/profile.rs",
        ("pub fn parse_cpu_model", "pub fn host_device_strings", "pub fn detect_host"),
        errors,
    )
    return errors


def check_issue_130(root: Path) -> list[str]:
    """Audit #130: U-BLACKPIX NaN guard before clamp on float colour outputs."""
    errors: list[str] = []
    emit_path = "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp"
    text = _read_text(root, emit_path, errors)
    if text is not None:
        required = (
            "bbport_nan_guard.h",
            "BbNanGuard::ExportNanGuard()",
            "BbNanGuard::NanGuardMode()",
            "OpIsNan",
            "OpFClamp",
            "65504.0f",
        )
        for token in required:
            if token not in text:
                errors.append(f"{emit_path}: missing expected token {token!r}")
        nan_pos = text.find("OpIsNan")
        clamp_pos = text.find("OpFClamp")
        if nan_pos != -1 and clamp_pos != -1 and nan_pos > clamp_pos:
            errors.append(f"{emit_path}: OpIsNan guard must run before OpFClamp")
    _read_text(root, "gpu/shim/bbport_nan_guard.h", errors)
    _read_text(root, "gpu/third_party/sirit/include/sirit/sirit.h", errors)
    return errors


CHECKS: tuple[tuple[str, Callable[[Path], list[str]]], ...] = (
    ("#430", check_issue_430),
    ("#191", check_issue_191),
    ("#140", check_issue_140),
    ("#112", check_issue_112),
    ("#111", check_issue_111),
    ("#157", check_issue_157),
    ("#130", check_issue_130),
)


def run_all_checks(root: Path) -> dict[str, list[str]]:
    """Run all Wave 2 issue checks against `root`."""
    return {issue: fn(root) for issue, fn in CHECKS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 67 Neon Wave 2 static auditor.")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON results.",
    )
    args = parser.parse_args(argv)
    results = run_all_checks(args.repo_root.resolve())
    has_errors = any(results.values())
    if args.json:
        print(json.dumps(results, indent=2, sort_keys=True))
    else:
        for issue, errs in results.items():
            status = "PASS" if not errs else f"FAIL ({len(errs)})"
            print(f"{issue}: {status}")
            for err in errs:
                print(f"  - {err}")
    return 1 if has_errors else 0


if __name__ == "__main__":
    sys.exit(main())
