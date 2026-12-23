# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 75 (Wave 7) source invariants for issues #430, #191, #140, #112, #111, #157, and #130.
# How it fits: Runs offline against a repository root using Python stdlib only, producing text or JSON reports with optional --strict gating.
# What to read next: tests/test_wave75_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py for hermetic fixture checks.

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

WAVE = 75
ISSUES = (430, 191, 140, 112, 111, 157, 130)


def _finding(issue: int, severity: str, path: str, message: str) -> dict[str, Any]:
    return {
        "issue": issue,
        "severity": severity,
        "path": path,
        "message": message,
    }


def _read_text(root: Path, rel_path: str, issue: int, findings: list[dict[str, Any]]) -> str | None:
    target = root / rel_path
    if not target.is_file():
        findings.append(_finding(issue, "error", rel_path, f"Missing required file: {rel_path}"))
        return None
    text = target.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        findings.append(_finding(issue, "error", rel_path, f"Required file is empty: {rel_path}"))
        return None
    return text


def _require_tokens(
    root: Path,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> str | None:
    text = _read_text(root, rel_path, issue, findings)
    if text is None:
        return None
    for token in tokens:
        if token not in text:
            findings.append(_finding(issue, "error", rel_path, f"Missing required marker: {token}"))
    return text


def _check_430(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "crates/runtime/src/pad/hooks.rs",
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
    _require_tokens(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        430,
        ("GuestRegs", "OnceLock"),
        findings,
    )


def _check_191(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h",
        191,
        (
            "ReadbackImageToHost",
            "size == 0 || width == 0 || height == 0 || !on_complete",
            "scheduler.Record",
        ),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        191,
        ("TextureCache::TinyReadback", "BB_TINY_READBACK"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shim/bbport_toggles.h",
        191,
        ("bb_setjmp", "bb_longjmp"),
        findings,
    )


def _check_140(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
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
    _require_tokens(
        root,
        "gpu/shadps4/video_core/buffer_cache/arena_probation.h",
        140,
        ("FreeArenaRun",),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        140,
        ("BufferCache::DeferGuestCopy", "BB_SCALAR_COPY64_DEFER"),
        findings,
    )
    _read_text(root, "crates/core/src/tune.rs", 140, findings)


def _check_112(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        112,
        ("vk_image_readback.h", "ReadbackImageToHost", "Presenter::PrepareFrame"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        112,
        ("DrainDrawPipe", "scheduler.PopPendingOperations()"),
        findings,
    )


def _check_111(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        111,
        (
            "TextureCache::ProcessDownloadImages",
            "BB_GC_PRESSURE_PERCENT",
            "critical_gc_memory",
        ),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        111,
        ("NoteSmallWrittenBuffers", "BB_COPY64_EOP_READBACK"),
        findings,
    )


def _check_157(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shim/bbgpu.cpp",
        157,
        (
            "ActiveRenderSize",
            "BbRenderSizeParse::ParseResolution",
            "BB_GAME_RES",
            "BB_WINDOW_SIZE",
        ),
        findings,
    )
    _require_tokens(
        root,
        "crates/core/src/profile.rs",
        157,
        (
            "pub fn parse_cpu_model",
            "pub fn host_device_strings",
            "pub fn detect_host",
        ),
        findings,
    )


def _check_130(root: Path, findings: list[dict[str, Any]]) -> None:
    spirv_path = "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp"
    text = _require_tokens(
        root,
        spirv_path,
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
    if text is not None:
        isnan_idx = text.find("OpIsNan")
        clamp_idx = text.find("OpFClamp")
        if isnan_idx != -1 and clamp_idx != -1 and not (isnan_idx < clamp_idx):
            findings.append(
                _finding(
                    130,
                    "error",
                    spirv_path,
                    "OpIsNan must appear strictly before OpFClamp",
                )
            )
    _require_tokens(root, "gpu/shim/bbport_nan_guard.h", 130, ("BB_NAN_GUARD",), findings)
    _require_tokens(
        root,
        "gpu/third_party/sirit/include/sirit/sirit.h",
        130,
        ("OpNClamp",),
        findings,
    )


def audit_repo(root: Path) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_430(repo_root, findings)
    _check_191(repo_root, findings)
    _check_140(repo_root, findings)
    _check_112(repo_root, findings)
    _check_111(repo_root, findings)
    _check_157(repo_root, findings)
    _check_130(repo_root, findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    by_issue = {str(issue): 0 for issue in ISSUES}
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
        f"Wave {report['wave']} audit: "
        f"errors={report['error_count']} warnings={report['warning_count']} "
        f"total={report['total_findings']} clean={report['clean']}"
    ]
    for item in report["findings"]:
        lines.append(
            f"[#{item['issue']}] {item['severity'].upper()} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 75 (Wave 7) invariants for U2 sniper, readbacks, VRAM, and NaN guards."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        default=".",
        help="Path to the repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any finding (including warnings) is reported.",
    )
    args = parser.parse_args(argv)
    report = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
