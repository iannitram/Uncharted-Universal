# SPDX-License-Identifier: GPL-2.0-only
"""Static and synthetic-fixture auditor for Wave 67 Wave 4 (7 issues).

Covers:
  - #70:  Russian (BB_LANGUAGE=8) overlay wrapper and launcher localization catalogs
  - #144: AMD RDNA 4 / FSR 4 renderer files, asset fetcher, and tuning anchor
  - #129: U2/U3 DOF readback environment defaults and scene-resolution sources
  - #128: U1 texture-cache tiling, cache manager, and Liverpool-to-Vulkan mapping
  - #63:  U3 geometry vertex-input helper and draw-prep sources
  - #64:  videodec2 pacing/decoder implementation, vendor manifest, and license check
  - #108: FSR 3.1 / TAA temporal upscaler and sharpen shader sources
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _require_tokens(root: Path, rel_path: str, tokens: Sequence[str], label: str) -> list[str]:
    text = _read_text(root / rel_path)
    if text is None:
        return [f"[{label}] missing file: {rel_path}"]
    errors: list[str] = []
    if not text.strip():
        errors.append(f"[{label}] empty file: {rel_path}")
    for token in tokens:
        if token not in text:
            errors.append(f"[{label}] missing token {token!r} in {rel_path}")
    return errors


def _require_nonempty(root: Path, rel_path: str, label: str) -> list[str]:
    return _require_tokens(root, rel_path, (), label)


def check_issue_70(root: Path) -> list[str]:
    """Verify #70: Russian overlay BB_LANGUAGE=8 rule and launcher .po catalogs."""
    errors = _require_tokens(
        root,
        "gpu/shim/bbport_overlay.cpp",
        ("BB_LANGUAGE", '"8"'),
        "#70",
    )
    lang_dir = root / "app/lang"
    if not lang_dir.is_dir():
        errors.append("[#70] missing directory: app/lang")
        return errors
    for locale in EXPECTED_LOCALES:
        rel_po = f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po"
        errors.extend(_require_tokens(root, rel_po, (f"Language: {locale}",), "#70"))
    return errors


def check_issue_144(root: Path) -> list[str]:
    """Verify #144: AMD RDNA 4 / FSR 4 source files, asset fetcher, and tune module."""
    errors: list[str] = []
    for rel_path in (
        "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp",
        "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp",
        "tools/fetch_fsr4_assets.sh",
        "crates/core/src/tune.rs",
    ):
        errors.extend(_require_nonempty(root, rel_path, "#144"))
    return errors


def check_issue_129(root: Path) -> list[str]:
    """Verify #129: U2/U3 DOF readback env defaults and scene resolution anchors."""
    errors = _require_tokens(
        root,
        "crates/core/src/run_env.rs",
        ("BB_TINY_READBACK", "BB_READBACK_SMALL_BUFFERS", "BB_SCALAR_COPY64_DEFER"),
        "#129",
    )
    for rel_path in (
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
    ):
        errors.extend(_require_nonempty(root, rel_path, "#129"))
    return errors


def check_issue_128(root: Path) -> list[str]:
    """Verify #128: U1 texture-cache tiling, cache, and format-mapping files."""
    errors: list[str] = []
    for rel_path in (
        "gpu/shadps4/video_core/texture_cache/tile_manager.cpp",
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h",
    ):
        errors.extend(_require_nonempty(root, rel_path, "#128"))
    return errors


def check_issue_63(root: Path) -> list[str]:
    """Verify #63: U3 vertex-input descriptor helper and draw-prep module."""
    errors = _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        ("BuildVertexInputDescriptors", "abort_on_unknown"),
        "#63",
    )
    errors.extend(
        _require_nonempty(root, "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp", "#63")
    )
    return errors


def check_issue_64(root: Path) -> list[str]:
    """Verify #64: videodec2 implementation, vendor manifest, and license checker."""
    errors: list[str] = []
    errors.extend(_require_nonempty(root, "gpu/VENDOR.txt", "#64"))
    errors.extend(
        _require_nonempty(
            root, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp", "#64"
        )
    )
    errors.extend(
        _require_tokens(
            root,
            "packaging/licence_check.py",
            ("mingw-w64-clang-x86_64-", "short_name"),
            "#64",
        )
    )
    return errors


def check_issue_108(root: Path) -> list[str]:
    """Verify #108: FSR 3.1 / TAA temporal upscaler and sharpen shader sources."""
    errors: list[str] = []
    errors.extend(
        _require_nonempty(root, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", "#108")
    )
    errors.extend(
        _require_nonempty(
            root, "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp", "#108"
        )
    )
    return errors


def run_all_checks(root: Path) -> dict[str, list[str]]:
    """Run all Wave 4 issue checks against `root`."""
    return {
        "#70": check_issue_70(root),
        "#144": check_issue_144(root),
        "#129": check_issue_129(root),
        "#128": check_issue_128(root),
        "#63": check_issue_63(root),
        "#64": check_issue_64(root),
        "#108": check_issue_108(root),
    }


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Wave 67 Wave 4 repository invariants (#70, #144, #129, #128, #63, #64, #108)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory to audit (defaults to live repo).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report mapping issue IDs to lists of errors.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    results = run_all_checks(args.repo_root)
    error_count = sum(len(items) for items in results.values())
    if args.json:
        print(json.dumps({"ok": error_count == 0, "issues": results}, indent=2, sort_keys=True))
    else:
        for issue_id, items in results.items():
            status = "PASS" if not items else f"FAIL ({len(items)})"
            print(f"{issue_id}: {status}")
            for item in items:
                print(f"  - {item}")
    return 0 if error_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
