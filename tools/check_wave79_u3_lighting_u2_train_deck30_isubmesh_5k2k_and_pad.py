# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 79 Wave 8 invariants for U3 lighting tests, draw prep, launch settings, vertex inputs, render-size bounds, launcher input, and overlay plumbing.
# How it fits: Pure stdlib read-only static auditor emitting structured JSON findings compatible with --strict CI checks.
# What to read next: tests/test_wave79_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

WAVE = 79
ISSUES = (154, 115, 117, 109, 158, 624, 167)

FILE_TOKEN_SPECS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (
        154,
        "gpu/CMakeLists.txt",
        ("image-sample-dref-grad-test", "../tests/test_image_sample_dref_grad.cpp"),
    ),
    (
        154,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        (),
    ),
    (
        115,
        "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
        (
            "PrepareVertexInputs",
            "BuildVertexInputDescriptors",
            "MergeAddressRanges",
            "FindAddressRangeIndex",
        ),
    ),
    (
        115,
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
        (
            "CreateAndRegisterGraphicsPipeline",
            "CreateAndRegisterComputePipeline",
            "EnsureWorkerPipeline",
            "PrepareComputePipeline",
            "SuspendFaultRecovery",
        ),
    ),
    (
        117,
        "crates/core/src/launch_settings.rs",
        (
            "pub fn write_to_map",
            "pub fn for_launch",
            "pub fn load_for_launch",
            '"frame_rate"',
            "BUTTON_PROMPT_CHOICES",
        ),
    ),
    (
        117,
        "crates/core/src/run_env.rs",
        ("MAX_BENCHMARK_SECONDS",),
    ),
    (
        109,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        (
            "BuildVertexInputDescriptors",
            "abort_on_unknown",
            "vk::Format::eUndefined",
            "AmdGpu::DataFormat::FormatInvalid",
        ),
    ),
    (
        109,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        ("struct AddressRange", "MergeAddressRanges", "FindAddressRangeIndex"),
    ),
    (
        158,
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
    ),
    (
        158,
        "app/src/vm/settings.rs",
        (
            "pub struct Stored",
            "pub display: Display",
            "pub fn with_card",
            "uncharted_core::launch_settings::Display",
        ),
    ),
    (
        158,
        "crates/core/src/render_size.rs",
        (),
    ),
    (
        624,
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
    ),
    (
        624,
        "crates/runtime/src/pad/host.rs",
        ("BUTTON_COUNT", "BUTTON_TOUCHPAD"),
    ),
    (
        167,
        "app/src/input.rs",
        (
            "use uncharted_core::launcher_input::STICK_THRESHOLD;",
            "Style::classify(vendor, mapped_name, os_name)",
        ),
    ),
    (
        167,
        "gpu/shim/bbport_overlay.h",
        ("SDL_Event", "SDL_Window"),
    ),
    (
        167,
        "gpu/shim/bbport_overlay.cpp",
        ("BB_LANGUAGE",),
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


def _extract_ints(text: str, name: str) -> list[int]:
    return [int(m) for m in re.findall(rf"\b{re.escape(name)}\s*=\s*(\d+)", text)]


def _check_render_size_bounds(
    text: str,
    rel_path: str,
    findings: list[dict[str, Any]],
) -> None:
    """Verify parsed render-size integer bounds satisfy min < max <= max_ext."""
    min_ws = _extract_ints(text, "kMinWidth")
    max_ws = _extract_ints(text, "kMaxWidth")
    min_hs = _extract_ints(text, "kMinHeight")
    max_hs = _extract_ints(text, "kMaxHeight")
    max_exts = _extract_ints(text, "kMaxExtent")

    if not max_exts:
        return

    for max_ext in max_exts:
        for min_w in min_ws:
            for max_w in max_ws:
                if not (0 < min_w < max_w <= max_ext):
                    _add_finding(
                        findings,
                        158,
                        "error",
                        rel_path,
                        f"invalid width bounds: min={min_w} max={max_w} max_extent={max_ext}",
                    )
        for min_h in min_hs:
            for max_h in max_hs:
                if not (0 < min_h < max_h <= max_ext):
                    _add_finding(
                        findings,
                        158,
                        "error",
                        rel_path,
                        f"invalid height bounds: min={min_h} max={max_h} max_extent={max_ext}",
                    )


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 79 Wave 8 static checks against the given repository root."""
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    cache: dict[str, str | None] = {}

    for issue, rel_path, tokens in FILE_TOKEN_SPECS:
        text = _read_non_empty(repo_root, issue, rel_path, findings, cache)
        if text is None:
            continue
        _check_tokens(issue, rel_path, text, tokens, findings)
        if issue == 158 and rel_path.endswith("bbport_render_size.h"):
            _check_render_size_bounds(text, rel_path, findings)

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
        description="Audit Wave 79 Wave 8 invariants across the repository."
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
