# SPDX-License-Identifier: GPL-2.0-only
"""Static and synthetic-fixture auditor for Wave 67 Neon Wave 3 issues.

Covers:
  #154  U2 flashlight / torch shadow-map depth-compare tests
  #115  U2 jungle train draw-prep & pipeline-cache hot paths
  #117  Steam Deck 30 Hz timing & launch settings persistence
  #109  U2 iSubMesh streaming / vertex-input & address-range bounds
  #158  5120x2160 (5K2K) ultrawide preset & resolution parser bounds
  #624  Windows ViGEmBus hygiene & shared controller classification
  #167  Controller overlay & launcher pad menu navigation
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


def check_issue_154(root: Path) -> list[str]:
    """Audit #154: flashlight/spotlight depth-compare regression target."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/CMakeLists.txt",
        ("image-sample-dref-grad-test", "../tests/test_image_sample_dref_grad.cpp"),
        errors,
    )
    _read_text(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", errors)
    return errors


def check_issue_115(root: Path) -> list[str]:
    """Audit #115: U2 jungle train draw-prep & pipeline-cache deduplication."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
        (
            "PrepareVertexInputs",
            "BuildVertexInputDescriptors",
            "MergeAddressRanges",
            "FindAddressRangeIndex",
        ),
        errors,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
        (
            "CreateAndRegisterGraphicsPipeline",
            "CreateAndRegisterComputePipeline",
            "EnsureWorkerPipeline",
            "PrepareComputePipeline",
            "SuspendFaultRecovery",
        ),
        errors,
    )
    return errors


def check_issue_117(root: Path) -> list[str]:
    """Audit #117: 30 Hz Steam Deck frame-rate persistence & launch settings."""
    errors: list[str] = []
    _require_tokens(
        root,
        "crates/core/src/launch_settings.rs",
        (
            "pub fn write_to_map",
            "pub fn for_launch",
            "pub fn load_for_launch",
            '"frame_rate"',
            "BUTTON_PROMPT_CHOICES",
        ),
        errors,
    )
    _read_text(root, "crates/core/src/run_env.rs", errors)
    return errors


def check_issue_109(root: Path) -> list[str]:
    """Audit #109: iSubMesh streaming / speculative vertex-input & range bounds."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        (
            "BuildVertexInputDescriptors",
            "abort_on_unknown",
            "vk::Format::eUndefined",
            "AmdGpu::DataFormat::FormatInvalid",
        ),
        errors,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        ("struct AddressRange", "MergeAddressRanges", "FindAddressRangeIndex"),
        errors,
    )
    return errors


def check_issue_158(root: Path) -> list[str]:
    """Audit #158: 5120x2160 (5K2K) bounds in parser and Display store."""
    errors: list[str] = []
    _require_tokens(
        root,
        "gpu/shim/bbport_render_size.h",
        (
            "kMinWidth = 640",
            "kMinHeight = 360",
            "kMaxWidth = 7680",
            "kMaxHeight = 4320",
            "kMaxExtent = 16384",
            "ParseMode::RenderBounds",
            "ParseMode::AlignedRender",
            "ParseResolution",
        ),
        errors,
    )
    _require_tokens(
        root,
        "app/src/vm/settings.rs",
        (
            "pub struct Stored",
            "pub display: Display",
            "pub fn with_card",
            "uncharted_core::launch_settings::Display",
        ),
        errors,
    )
    _read_text(root, "crates/core/src/render_size.rs", errors)
    return errors


def check_issue_624(root: Path) -> list[str]:
    """Audit #624: shared controller classification & Windows pad host."""
    errors: list[str] = []
    _require_tokens(
        root,
        "crates/core/src/launcher_input.rs",
        (
            "STICK_THRESHOLD",
            "pub enum PromptStyle",
            "pub fn classify",
            "0x054c",
            "0x057e",
            "0x045e",
            "from_android_device",
        ),
        errors,
    )
    _read_text(root, "crates/runtime/src/pad/host.rs", errors)
    return errors


def check_issue_167(root: Path) -> list[str]:
    """Audit #167: controller overlay & launcher pad menu navigation."""
    errors: list[str] = []
    _require_tokens(
        root,
        "app/src/input.rs",
        (
            "use uncharted_core::launcher_input::STICK_THRESHOLD;",
            "Style::classify(vendor, mapped_name, os_name)",
        ),
        errors,
    )
    _read_text(root, "gpu/shim/bbport_overlay.h", errors)
    _read_text(root, "gpu/shim/bbport_overlay.cpp", errors)
    return errors


CHECKS: tuple[tuple[str, Callable[[Path], list[str]]], ...] = (
    ("#154", check_issue_154),
    ("#115", check_issue_115),
    ("#117", check_issue_117),
    ("#109", check_issue_109),
    ("#158", check_issue_158),
    ("#624", check_issue_624),
    ("#167", check_issue_167),
)


def run_all_checks(root: Path) -> dict[str, list[str]]:
    """Run all Wave 3 issue checks against `root`."""
    return {issue: fn(root) for issue, fn in CHECKS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 67 Neon Wave 3 static auditor.")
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
