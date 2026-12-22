# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 71 Wave 3 invariants for flashlight tests, U2 train perf, 30 Hz settings, iSubMesh, 5K2K, ViGEmBus, and overlay.
# How it fits: Implements the repo #23 static JSON auditor contract alongside Wave 71 Wave 2 checks without external dependencies.
# What to read next: tests/test_wave71_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py and docs/wave71-u2-sniper-gpu-readbacks-vram-locks-and-train-perf-plan.md.
"""Static auditor for Wave 71 Wave 3 (#154, #115, #117, #109, #158, #624, #167)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 71
ISSUES = (154, 115, 117, 109, 158, 624, 167)


def _read_text(path: Path) -> str:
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


def _require_file(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
    *,
    non_empty: bool = False,
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        _add(findings, issue, "error", rel_path, f"Missing required file: {rel_path}.")
        return None
    text = _read_text(target)
    if non_empty and not text.strip():
        _add(findings, issue, "error", rel_path, f"Required file is empty: {rel_path}.")
        return None
    return text


def _require_tokens(
    text: str | None,
    rel_path: str,
    issue: int,
    tokens: tuple[str, ...],
    findings: list[dict[str, Any]],
) -> None:
    if text is None:
        return
    for token in tokens:
        if token not in text:
            _add(
                findings,
                issue,
                "error",
                rel_path,
                f"Missing required token '{token}' in {rel_path}.",
            )


def check_issue_154(root: Path, findings: list[dict[str, Any]]) -> None:
    """#154: U2 flashlight/spotlight depth-compare regression target wiring."""
    cmake_rel = "gpu/CMakeLists.txt"
    cmake_text = _require_file(root, cmake_rel, 154, findings)
    _require_tokens(
        cmake_text,
        cmake_rel,
        154,
        ("image-sample-dref-grad-test", "../tests/test_image_sample_dref_grad.cpp"),
        findings,
    )

    _require_file(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        154,
        findings,
        non_empty=True,
    )


def check_issue_115(root: Path, findings: list[dict[str, Any]]) -> None:
    """#115: U2 jungle train draw-prep and pipeline-cache hot paths."""
    prep_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp"
    prep_text = _require_file(root, prep_rel, 115, findings)
    _require_tokens(
        prep_text,
        prep_rel,
        115,
        (
            "PrepareVertexInputs",
            "BuildVertexInputDescriptors",
            "MergeAddressRanges",
            "FindAddressRangeIndex",
        ),
        findings,
    )

    pc_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp"
    pc_text = _require_file(root, pc_rel, 115, findings)
    _require_tokens(
        pc_text,
        pc_rel,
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


def check_issue_117(root: Path, findings: list[dict[str, Any]]) -> None:
    """#117: Steam Deck 30 Hz frame-rate persistence and launch settings."""
    ls_rel = "crates/core/src/launch_settings.rs"
    ls_text = _require_file(root, ls_rel, 117, findings)
    _require_tokens(
        ls_text,
        ls_rel,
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

    env_rel = "crates/core/src/run_env.rs"
    env_text = _require_file(root, env_rel, 117, findings)
    _require_tokens(env_text, env_rel, 117, ("MAX_BENCHMARK_SECONDS",), findings)


def check_issue_109(root: Path, findings: list[dict[str, Any]]) -> None:
    """#109: U2 iSubMesh streaming vertex-input and address-range bounds."""
    vi_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h"
    vi_text = _require_file(root, vi_rel, 109, findings)
    _require_tokens(
        vi_text,
        vi_rel,
        109,
        (
            "BuildVertexInputDescriptors",
            "abort_on_unknown",
            "vk::Format::eUndefined",
            "AmdGpu::DataFormat::FormatInvalid",
        ),
        findings,
    )

    ar_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h"
    ar_text = _require_file(root, ar_rel, 109, findings)
    _require_tokens(
        ar_text,
        ar_rel,
        109,
        ("struct AddressRange", "MergeAddressRanges", "FindAddressRangeIndex"),
        findings,
    )


def check_issue_158(root: Path, findings: list[dict[str, Any]]) -> None:
    """#158: 5120x2160 (5K2K) ultrawide preset and render-size parser bounds."""
    rs_rel = "gpu/shim/bbport_render_size.h"
    rs_text = _require_file(root, rs_rel, 158, findings)
    _require_tokens(
        rs_text,
        rs_rel,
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

    settings_rel = "app/src/vm/settings.rs"
    settings_text = _require_file(root, settings_rel, 158, findings)
    _require_tokens(
        settings_text,
        settings_rel,
        158,
        (
            "pub struct Stored",
            "pub display: Display",
            "pub fn with_card",
            "uncharted_core::launch_settings::Display",
        ),
        findings,
    )

    _require_file(root, "crates/core/src/render_size.rs", 158, findings, non_empty=True)


def check_issue_624(root: Path, findings: list[dict[str, Any]]) -> None:
    """#624: Windows ViGEmBus hygiene and shared controller classification."""
    li_rel = "crates/core/src/launcher_input.rs"
    li_text = _require_file(root, li_rel, 624, findings)
    _require_tokens(
        li_text,
        li_rel,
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

    host_rel = "crates/runtime/src/pad/host.rs"
    host_text = _require_file(root, host_rel, 624, findings)
    _require_tokens(host_text, host_rel, 624, ("BUTTON_COUNT", "BUTTON_TOUCHPAD"), findings)


def check_issue_167(root: Path, findings: list[dict[str, Any]]) -> None:
    """#167: Game Mode controller overlay and launcher pad navigation."""
    inp_rel = "app/src/input.rs"
    inp_text = _require_file(root, inp_rel, 167, findings)
    _require_tokens(
        inp_text,
        inp_rel,
        167,
        (
            "use uncharted_core::launcher_input::STICK_THRESHOLD;",
            "Style::classify(vendor, mapped_name, os_name)",
        ),
        findings,
    )

    ovh_rel = "gpu/shim/bbport_overlay.h"
    ovh_text = _require_file(root, ovh_rel, 167, findings)
    _require_tokens(ovh_text, ovh_rel, 167, ("SDL_Event", "SDL_Window"), findings)

    ovc_rel = "gpu/shim/bbport_overlay.cpp"
    ovc_text = _require_file(root, ovc_rel, 167, findings)
    _require_tokens(ovc_text, ovc_rel, 167, ("BB_LANGUAGE",), findings)


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 71 Wave 3 static checks against ``root``."""
    resolved = root.resolve()
    findings: list[dict[str, Any]] = []

    check_issue_154(resolved, findings)
    check_issue_115(resolved, findings)
    check_issue_117(resolved, findings)
    check_issue_109(resolved, findings)
    check_issue_158(resolved, findings)
    check_issue_624(resolved, findings)
    check_issue_167(resolved, findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    by_issue: dict[str, int] = {str(issue): 0 for issue in ISSUES}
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
        f"Wave {report['wave']} Wave 3 audit: "
        f"errors={report['error_count']} warnings={report['warning_count']} "
        f"clean={report['clean']}",
    ]
    for item in report["findings"]:
        lines.append(
            f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 71 Wave 3 invariants (#154, #115, #117, #109, #158, #624, #167)."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        default=".",
        help="Repository root directory to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any warning or error is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(_format_text(report))

    if report["error_count"] > 0 or (args.strict and not report["clean"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
