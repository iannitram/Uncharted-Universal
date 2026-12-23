# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 75 (Wave 8) source invariants for issues #154, #115, #117, #109, #158, #624, and #167.
# How it fits: Runs offline against a repository root using Python stdlib only, producing text or JSON reports with optional --strict gating.
# What to read next: tests/test_wave75_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py for hermetic fixture checks.

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

WAVE = 75
ISSUES = (154, 115, 117, 109, 158, 624, 167)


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


def _check_154(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/CMakeLists.txt",
        154,
        ("image-sample-dref-grad-test", "../tests/test_image_sample_dref_grad.cpp"),
        findings,
    )
    _read_text(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        154,
        findings,
    )


def _check_115(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
        115,
        (
            "PrepareVertexInputs",
            "BuildVertexInputDescriptors",
            "MergeAddressRanges",
            "FindAddressRangeIndex",
        ),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
        115,
        (
            "CreateAndRegisterGraphicsPipeline",
            "CreateAndRegisterComputePipeline",
            "EnsureWorkerPipeline",
            "PrepareComputePipeline",
            "SuspendFaultRecovery",
        ),
        findings,
    )


def _check_117(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "crates/core/src/launch_settings.rs",
        117,
        (
            "pub fn write_to_map",
            "pub fn for_launch",
            "pub fn load_for_launch",
            '"frame_rate"',
            "BUTTON_PROMPT_CHOICES",
        ),
        findings,
    )
    _require_tokens(
        root,
        "crates/core/src/run_env.rs",
        117,
        ("MAX_BENCHMARK_SECONDS",),
        findings,
    )


def _check_109(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        109,
        (
            "BuildVertexInputDescriptors",
            "abort_on_unknown",
            "vk::Format::eUndefined",
            "AmdGpu::DataFormat::FormatInvalid",
        ),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        109,
        ("struct AddressRange", "MergeAddressRanges", "FindAddressRangeIndex"),
        findings,
    )


def _check_158(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "gpu/shim/bbport_render_size.h",
        158,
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
        findings,
    )
    _require_tokens(
        root,
        "app/src/vm/settings.rs",
        158,
        (
            "pub struct Stored",
            "pub display: Display",
            "pub fn with_card",
            "uncharted_core::launch_settings::Display",
        ),
        findings,
    )
    _read_text(root, "crates/core/src/render_size.rs", 158, findings)


def _check_624(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "crates/core/src/launcher_input.rs",
        624,
        (
            "STICK_THRESHOLD",
            "pub enum PromptStyle",
            "pub fn classify",
            "0x054c",
            "0x057e",
            "0x045e",
            "from_android_device",
        ),
        findings,
    )
    _require_tokens(
        root,
        "crates/runtime/src/pad/host.rs",
        624,
        ("BUTTON_COUNT", "BUTTON_TOUCHPAD"),
        findings,
    )


def _check_167(root: Path, findings: list[dict[str, Any]]) -> None:
    _require_tokens(
        root,
        "app/src/input.rs",
        167,
        (
            "use uncharted_core::launcher_input::STICK_THRESHOLD;",
            "Style::classify(vendor, mapped_name, os_name)",
        ),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shim/bbport_overlay.h",
        167,
        ("SDL_Event", "SDL_Window"),
        findings,
    )
    _require_tokens(
        root,
        "gpu/shim/bbport_overlay.cpp",
        167,
        ("BB_LANGUAGE",),
        findings,
    )


def audit_repo(root: Path) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_154(repo_root, findings)
    _check_115(repo_root, findings)
    _check_117(repo_root, findings)
    _check_109(repo_root, findings)
    _check_158(repo_root, findings)
    _check_624(repo_root, findings)
    _check_167(repo_root, findings)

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
        description="Audit Wave 75 (Wave 8) invariants for lighting, train draw-prep, Deck 30Hz, 5K2K, and pad."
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
