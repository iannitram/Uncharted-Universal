# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 79 Wave 9 invariants for RU overlay, RDNA4 FSR4/DoF, U1 texture detiling, U3 geometry, VideoDec2 licensing, and TAA sharpen.
# How it fits: Runs standalone or under strict CI gates to verify guaranteed repository contracts across issues 70, 144, 129, 128, 63, 64, and 108 without mutating files.
# What to read next: tests/test_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py and docs/wave79-ru-overlay-rdna4-dof-videodec2-fsr31-and-handheld-plan.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 79
ISSUES: tuple[int, ...] = (70, 144, 129, 128, 63, 64, 108)
LOCALES: tuple[str, ...] = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")

# Declarative rule table: (issue_id, relative_path, required_substrings)
FILE_RULES: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    # Issue #70: Russian overlay language wiring
    (70, "gpu/shim/bbport_overlay.cpp", ("BB_LANGUAGE", '"8"')),
    # Issue #144: RDNA4 FSR4 shader assets and tuning interface
    (144, "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp", ("FSR4", "fsr4")),
    (
        144,
        "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp",
        ("fsr4", "vkCreate"),
    ),
    (144, "tools/fetch_fsr4_assets.sh", ("fsr4_shaders",)),
    (144, "crates/core/src/tune.rs", ("pub fn ", "pub struct ")),
    # Issue #129: Runtime readback env vars, resolution presets, and guest copy deferral
    (
        129,
        "crates/core/src/run_env.rs",
        ("BB_TINY_READBACK", "BB_READBACK_SMALL_BUFFERS", "BB_SCALAR_COPY64_DEFER"),
    ),
    (
        129,
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        ("kPresetScales", "PresetScale"),
    ),
    (
        129,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ("Draw", "Dispatch"),
    ),
    (
        129,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("DeferGuestCopy",),
    ),
    # Issue #128: U1 texture cache detiling and format mapping
    (
        128,
        "gpu/shadps4/video_core/texture_cache/tile_manager.cpp",
        ("TileManager", "Detile"),
    ),
    (
        128,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        ("TextureCache", "FindImage"),
    ),
    (
        128,
        "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h",
        ("LiverpoolToVK",),
    ),
    # Issue #63: U3 vertex input descriptors and draw prep
    (
        63,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        ("BuildVertexInputDescriptors", "abort_on_unknown"),
    ),
    (
        63,
        "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
        ("BuildVertexInputDescriptors", "VertexInput"),
    ),
    (63, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", ()),
    # Issue #64: VideoDec2 implementation and vendor/FFmpeg licensing metadata
    (64, "gpu/VENDOR.txt", ("shadPS4", "GPL-2.0")),
    (
        64,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        ("videodec2", "AVCodec"),
    ),
    (
        64,
        "packaging/licence_check.py",
        ("mingw-w64-clang-x86_64-", "short_name"),
    ),
    (64, "packaging/windows/build_ffmpeg.sh", ("LGPL-2.1",)),
    # Issue #108: TAA sharpen compute shader and temporal upscaler wiring
    (
        108,
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        ("local_size_x = 8", "65504.0"),
    ),
    (
        108,
        "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp",
        ("taa_sharpen", "RCAS", "TemporalUpscaler"),
    ),
)


def _add_finding(
    findings: list[dict[str, Any]],
    issue: int,
    severity: str,
    rel_path: str,
    message: str,
) -> None:
    """Append a normalized finding entry."""
    findings.append(
        {
            "issue": issue,
            "severity": severity,
            "path": rel_path,
            "message": message,
        }
    )


def _read_nonempty_text(
    root: Path,
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
) -> str | None:
    """Validate that a repository file exists, is a file, and is non-empty UTF-8 text."""
    target = root / rel_path
    if not target.exists():
        _add_finding(findings, issue, "error", rel_path, "missing required file")
        return None
    if not target.is_file():
        _add_finding(findings, issue, "error", rel_path, "expected regular file")
        return None
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError) as exc:
        _add_finding(findings, issue, "error", rel_path, f"unable to read file: {exc}")
        return None
    if not text.strip():
        _add_finding(findings, issue, "error", rel_path, "required file is empty")
        return None
    return text


def _check_file_tokens(
    root: Path,
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
    required_tokens: tuple[str, ...],
) -> None:
    """Ensure a file exists, is non-empty, and contains every required token."""
    text = _read_nonempty_text(root, findings, issue, rel_path)
    if text is None:
        return
    for token in required_tokens:
        if token not in text:
            _add_finding(
                findings,
                issue,
                "error",
                rel_path,
                f"missing required token: {token}",
            )


def _check_locale_catalogs(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify app/lang exists and each required locale PO file declares its Language header."""
    lang_dir = root / "app/lang"
    if not lang_dir.exists() or not lang_dir.is_dir():
        _add_finding(
            findings,
            70,
            "error",
            "app/lang",
            "missing required locale directory app/lang",
        )
        return
    for locale in LOCALES:
        rel_path = f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po"
        _check_file_tokens(root, findings, 70, rel_path, (f"Language: {locale}",))


def _build_report(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Assemble the shared Wave 79 audit report payload."""
    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    by_issue = {str(issue): 0 for issue in ISSUES}
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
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


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 79 Wave 9 checks against ``root`` without mutating files."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    for issue, rel_path, tokens in FILE_RULES:
        _check_file_tokens(repo_root, findings, issue, rel_path, tokens)
    _check_locale_catalogs(repo_root, findings)
    return _build_report(findings)


run_audit = audit_repo


def _format_text(report: dict[str, Any]) -> str:
    """Format an audit report as concise human-readable text."""
    lines = [
        (
            f"Wave {report['wave']} audit: "
            f"errors={report['error_count']} "
            f"warnings={report['warning_count']} "
            f"total={report['total_findings']} "
            f"clean={report['clean']}"
        )
    ]
    for finding in report["findings"]:
        lines.append(
            f"[{finding['severity']}] #{finding['issue']} "
            f"{finding['path']}: {finding['message']}"
        )
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments matching the shared Wave 79 contract."""
    parser = argparse.ArgumentParser(
        description=(
            "Audit Wave 79 Wave 9 invariants for RU overlay, RDNA4 FSR4/DoF, "
            "U1 texture detiling, U3 geometry, VideoDec2, and TAA sharpen."
        )
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path("."),
        help="Path to the repository root (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the audit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any finding (error or warning) is present.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 when passing or 1 on audit failure."""
    args = _parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
