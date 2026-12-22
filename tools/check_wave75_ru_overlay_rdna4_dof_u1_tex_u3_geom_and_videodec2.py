# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 75 Wave 9 graphics, localization, and videodec2 invariants.
# How it fits: Verifies issues #70, #144, #129, #128, #63, #64, and #108 with stdlib-only repo checks.
# What to read next: tests/test_wave75_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

WAVE = 75
ISSUES = (70, 144, 129, 128, 63, 64, 108)
LANG_LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")


def _finding(issue: int, severity: str, path: str, message: str) -> dict[str, Any]:
    return {"issue": issue, "severity": severity, "path": path, "message": message}


def _read_text(root: Path, rel_path: str, issue: int, findings: list[dict[str, Any]]) -> str | None:
    target = root / rel_path
    if not target.is_file():
        findings.append(_finding(issue, "error", rel_path, f"Missing required file: {rel_path}"))
        return None
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        findings.append(_finding(issue, "error", rel_path, f"Unable to read file: {exc}"))
        return None


def _require_tokens(
    root: Path,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    text = _read_text(root, rel_path, issue, findings)
    if text is None:
        return
    for token in tokens:
        if token not in text:
            findings.append(
                _finding(issue, "error", rel_path, f"Missing required token {token!r} in {rel_path}")
            )


def _require_nonempty(root: Path, rel_path: str, issue: int, findings: list[dict[str, Any]]) -> None:
    text = _read_text(root, rel_path, issue, findings)
    if text is None:
        return
    if not text.strip():
        findings.append(_finding(issue, "error", rel_path, f"Required file is empty: {rel_path}"))


def _check_issue_70(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(root, "gpu/shim/bbport_overlay.cpp", 70, ("BB_LANGUAGE", '"8"'), findings)
    lang_dir = root / "app/lang"
    if not lang_dir.is_dir():
        findings.append(_finding(70, "error", "app/lang", "Missing required directory: app/lang"))
        return
    for locale in LANG_LOCALES:
        rel_path = f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po"
        _require_tokens(root, rel_path, 70, (f"Language: {locale}",), findings)


def _check_issue_144(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp",
        144,
        ("FSR4", "fsr4"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp",
        144,
        ("fsr4", "vkCreate"),
        findings,
    )
    _require_tokens(root, "tools/fetch_fsr4_assets.sh", 144, ("fsr4_shaders",), findings)
    _require_tokens(root, "crates/core/src/tune.rs", 144, ("pub fn ", "pub struct "), findings)


def _check_issue_129(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "crates/core/src/run_env.rs",
        129,
        ("BB_TINY_READBACK", "BB_READBACK_SMALL_BUFFERS", "BB_SCALAR_COPY64_DEFER"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        129,
        ("kPresetScales", "PresetScale"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        129,
        ("Draw", "Dispatch"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        129,
        ("DeferGuestCopy",),
        findings,
    )


def _check_issue_128(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/texture_cache/tile_manager.cpp",
        128,
        ("TileManager", "Detile"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        128,
        ("TextureCache", "FindImage"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h",
        128,
        ("LiverpoolToVK",),
        findings,
    )


def _check_issue_63(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        63,
        ("BuildVertexInputDescriptors", "abort_on_unknown"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
        63,
        ("BuildVertexInputDescriptors", "VertexInput"),
        findings,
    )
    _require_nonempty(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        63,
        findings,
    )


def _check_issue_64(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(root, "gpu/VENDOR.txt", 64, ("shadPS4", "GPL-2.0"), findings)
    _require_tokens(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        64,
        ("videodec2", "AVCodec"),
        findings,
    )
    _require_tokens(
        root,
        "packaging/licence_check.py",
        64,
        ("mingw-w64-clang-x86_64-", "short_name"),
        findings,
    )
    _require_tokens(root, "packaging/windows/build_ffmpeg.sh", 64, ("LGPL-2.1",), findings)


def _check_issue_108(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        108,
        ("local_size_x = 8", "65504.0"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp",
        108,
        ("taa_sharpen", "RCAS", "TemporalUpscaler"),
        findings,
    )


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 75 Wave 9 invariant checks against the given repository root."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_issue_70(repo_root, findings)
    _check_issue_144(repo_root, findings)
    _check_issue_129(repo_root, findings)
    _check_issue_128(repo_root, findings)
    _check_issue_63(repo_root, findings)
    _check_issue_64(repo_root, findings)
    _check_issue_108(repo_root, findings)

    by_issue = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1
        if item["severity"] == "error":
            error_count += 1
        elif item["severity"] == "warning":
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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Wave 75 Wave 9 RU overlay, RDNA 4, DoF, texture, geometry, videodec2, and FSR 3.1 invariants."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path("."),
        help="Path to repository root directory.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any finding (error or warning) is present.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "CLEAN" if report["clean"] else ("OK_WITH_WARNINGS" if report["ok"] else "FAILED")
        print(
            f"Wave {report['wave']} audit [{status}]: "
            f"{report['error_count']} error(s), {report['warning_count']} warning(s)"
        )
        for item in report["findings"]:
            print(f"  [#{item['issue']}][{item['severity']}] {item['path']}: {item['message']}")
    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
