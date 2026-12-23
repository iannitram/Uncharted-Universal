# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 71 Wave 4 invariants for Russian overlay, RDNA 4/FSR 4, DOF readbacks, U1 textures, U3 geometry, videodec2, and FSR 3.1/RCAS.
# How it fits: Upgrades Wave 67 Wave 4 checks to the #23 JSON auditor contract using only Python standard library modules.
# What to read next: tests/test_wave71_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py and docs/wave71-russian-overlay-rdna4-dof-videodec2-fsr31-and-acceptance-plan.md.
"""Static repository auditor for Wave 71 Wave 4 (#70, #144, #129, #128, #63, #64, #108)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

WAVE = 71
ISSUES = (70, 144, 129, 128, 63, 64, 108)
EXPECTED_LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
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


def _require_tokens(
    root: Path,
    issue: int,
    rel_path: str,
    tokens: Sequence[str],
    findings: list[dict[str, Any]],
) -> None:
    text = _read_text(root / rel_path)
    if text is None:
        _add(findings, issue, "error", rel_path, f"Missing required file: {rel_path}")
        return
    if not text.strip():
        _add(findings, issue, "error", rel_path, f"File is empty: {rel_path}")
        return
    for token in tokens:
        if token not in text:
            _add(
                findings,
                issue,
                "error",
                rel_path,
                f"Missing required token {token!r} in {rel_path}",
            )


def _require_nonempty(
    root: Path,
    issue: int,
    rel_path: str,
    findings: list[dict[str, Any]],
) -> None:
    _require_tokens(root, issue, rel_path, (), findings)


def check_70_russian_overlay_and_locales(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #70: BB_LANGUAGE=8 overlay rule and 7 launcher .po catalogs."""
    _require_tokens(
        root,
        70,
        "gpu/shim/bbport_overlay.cpp",
        ("BB_LANGUAGE", '"8"'),
        findings,
    )
    lang_dir = root / "app/lang"
    if not lang_dir.is_dir():
        _add(findings, 70, "error", "app/lang", "Missing localization directory: app/lang")
        return
    for locale in EXPECTED_LOCALES:
        rel_po = f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po"
        _require_tokens(root, 70, rel_po, (f"Language: {locale}",), findings)


def check_144_rdna4_fsr4(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #144: AMD RDNA 4 / FSR 4 renderer files, fetcher, and tune module."""
    _require_tokens(
        root,
        144,
        "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp",
        ("FSR4", "fsr4"),
        findings,
    )
    _require_tokens(
        root,
        144,
        "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp",
        ("fsr4", "vkCreate"),
        findings,
    )
    _require_tokens(
        root,
        144,
        "tools/fetch_fsr4_assets.sh",
        ("fsr4_shaders",),
        findings,
    )
    _require_tokens(
        root,
        144,
        "crates/core/src/tune.rs",
        ("pub fn ", "pub struct "),
        findings,
    )


def check_129_dof_readbacks(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #129: U2/U3 DOF aiming/zoom blur readback env and scene resolution."""
    _require_tokens(
        root,
        129,
        "crates/core/src/run_env.rs",
        ("BB_TINY_READBACK", "BB_READBACK_SMALL_BUFFERS", "BB_SCALAR_COPY64_DEFER"),
        findings,
    )
    _require_tokens(
        root,
        129,
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        ("kPresetScales", "PresetScale"),
        findings,
    )
    _require_tokens(
        root,
        129,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        ("Draw", "Dispatch"),
        findings,
    )
    _require_tokens(
        root,
        129,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        ("DeferGuestCopy",),
        findings,
    )


def check_128_u1_textures(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #128: U1 blue textures & lower-half stripes tiling/cache anchors."""
    _require_tokens(
        root,
        128,
        "gpu/shadps4/video_core/texture_cache/tile_manager.cpp",
        ("TileManager", "Detile"),
        findings,
    )
    _require_tokens(
        root,
        128,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        ("TextureCache", "FindImage"),
        findings,
    )
    _require_tokens(
        root,
        128,
        "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h",
        ("LiverpoolToVK",),
        findings,
    )


def check_63_u3_geometry(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #63: U3 missing geometry vertex-input helper and draw-prep sources."""
    _require_tokens(
        root,
        63,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        ("BuildVertexInputDescriptors", "abort_on_unknown"),
        findings,
    )
    _require_tokens(
        root,
        63,
        "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
        ("BuildVertexInputDescriptors", "VertexInput"),
        findings,
    )
    _require_nonempty(
        root,
        63,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        findings,
    )


def check_64_videodec2_and_licenses(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #64: videodec2 pacing/decoder, vendor notice, license check, FFmpeg."""
    _require_tokens(
        root,
        64,
        "gpu/VENDOR.txt",
        ("shadPS4", "GPL-2.0"),
        findings,
    )
    _require_tokens(
        root,
        64,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        ("videodec2", "AVCodec"),
        findings,
    )
    _require_tokens(
        root,
        64,
        "packaging/licence_check.py",
        ("mingw-w64-clang-x86_64-", "short_name"),
        findings,
    )
    _require_tokens(
        root,
        64,
        "packaging/windows/build_ffmpeg.sh",
        ("LGPL-2.1",),
        findings,
    )


def check_108_fsr31_and_rcas(root: Path, findings: list[dict[str, Any]]) -> None:
    """Verify #108: FSR 3.1 allow-list, TAA ghosting, and RCAS +Inf FP16 clamp."""
    _require_tokens(
        root,
        108,
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        ("local_size_x = 8", "65504.0"),
        findings,
    )
    _require_tokens(
        root,
        108,
        "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp",
        ("taa_sharpen", "RCAS", "TemporalUpscaler"),
        findings,
    )


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 71 Wave 4 checks and return the structured JSON report."""
    findings: list[dict[str, Any]] = []
    check_70_russian_overlay_and_locales(root, findings)
    check_144_rdna4_fsr4(root, findings)
    check_129_dof_readbacks(root, findings)
    check_128_u1_textures(root, findings)
    check_63_u3_geometry(root, findings)
    check_64_videodec2_and_licenses(root, findings)
    check_108_fsr31_and_rcas(root, findings)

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


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint supporting --root/--repo-root, --json, and --strict."""
    parser = argparse.ArgumentParser(
        description="Wave 71 Wave 4 static repository auditor."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        default=".",
        help="Repository root path to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit audit report as JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding (error or warning) is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit: "
            f"{report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(
                f"[{item['severity'].upper()}] #{item['issue']} "
                f"{item['path']}: {item['message']}"
            )

    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
