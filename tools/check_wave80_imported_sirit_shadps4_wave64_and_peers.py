# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 80 imported sirit/shadps4 C++ fixes, 16/32-lane wave64 lowering, and peer/vendor metadata.
# How it fits: Pure-stdlib gate invoked by unit tests and CI for issues #845, #841, #842, #843, #895, #847, and #144.
# What to read next: docs/wave80-imported-gpu-sirit-shadps4-and-bbcpu-plan.md and tests/test_wave80_imported_sirit_shadps4_wave64_and_peers.py.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WAVE = 80
ISSUES = (845, 841, 842, 843, 895, 847, 144)

SIRIT_EXTENSION = "gpu/third_party/sirit/src/instructions/extension.cpp"
LRU_CACHE = "gpu/shadps4/common/lru_cache.h"
LOG_HEADER = "gpu/shadps4/common/logging/log.h"
VK_PIPELINE_COMMON = "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp"
SAMPLER_HEADER = "gpu/shadps4/video_core/texture_cache/sampler.h"
LOWER_WAVE64 = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"
PEERS_MD = "PEERS.md"
VENDOR_TXT = "gpu/VENDOR.txt"


def _read_text(root: Path, rel_path: str, errors: list[dict[str, Any]]) -> str | None:
    target = root / rel_path
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(
            {
                "issue": None,
                "path": rel_path,
                "message": f"failed to read {rel_path}: {exc}",
            }
        )
        return None


def _require_substring(
    text: str,
    needle: str,
    issue: int,
    path: str,
    errors: list[dict[str, Any]],
) -> None:
    if needle not in text:
        errors.append(
            {
                "issue": issue,
                "path": path,
                "message": f"missing required marker: {needle}",
            }
        )


def _forbid_substring(
    text: str,
    needle: str,
    issue: int,
    path: str,
    errors: list[dict[str, Any]],
) -> None:
    if needle in text:
        errors.append(
            {
                "issue": issue,
                "path": path,
                "message": f"forbidden marker present: {needle}",
            }
        )


def _check_sirit_extension(root: Path, errors: list[dict[str, Any]]) -> None:
    text = _read_text(root, SIRIT_EXTENSION, errors)
    if text is None:
        return
    marker = "// bbport: local OpNClamp / GLSLstd450NClamp support"
    target = "DEFINE_TRINARY(GetGLSLstd450(), OpNClamp, GLSLstd450NClamp)"
    _require_substring(text, marker, 845, SIRIT_EXTENSION, errors)
    _require_substring(text, target, 845, SIRIT_EXTENSION, errors)
    if marker in text and target in text and text.index(marker) > text.index(target):
        errors.append(
            {
                "issue": 845,
                "path": SIRIT_EXTENSION,
                "message": "bbport OpNClamp comment must appear above DEFINE_TRINARY",
            }
        )


def _check_lru_cache(root: Path, errors: list[dict[str, Any]]) -> None:
    text = _read_text(root, LRU_CACHE, errors)
    if text is None:
        return
    marker = "// bbport: std::invoke_result_t fix in ForEachItemBelow"
    target = "ForEachItemBelow"
    _require_substring(text, marker, 841, LRU_CACHE, errors)
    _require_substring(text, "std::invoke_result_t", 841, LRU_CACHE, errors)
    if marker in text and target in text and text.index(marker) > text.index("void ForEachItemBelow"):
        errors.append(
            {
                "issue": 841,
                "path": LRU_CACHE,
                "message": "bbport comment must appear above ForEachItemBelow",
            }
        )


def _check_log_header(root: Path, errors: list[dict[str, Any]]) -> None:
    text = _read_text(root, LOG_HEADER, errors)
    if text is None:
        return
    _require_substring(text, "// bbport:", 841, LOG_HEADER, errors)
    _require_substring(text, "basename", 841, LOG_HEADER, errors)
    _require_substring(text, "LOG_GENERIC", 841, LOG_HEADER, errors)
    _require_substring(text, "gpu/shim/common/logging/log.h", 842, LOG_HEADER, errors)
    _require_substring(text, "shadow", 842, LOG_HEADER, errors)


def _check_vk_pipeline_common(root: Path, errors: list[dict[str, Any]]) -> None:
    text = _read_text(root, VK_PIPELINE_COMMON, errors)
    if text is None:
        return
    marker = "// bbport: deferred recording chunk layout for push descriptors"
    target = "if (uses_push_descriptors)"
    _require_substring(text, marker, 843, VK_PIPELINE_COMMON, errors)
    _require_substring(text, "IsRecordingDeferred", 843, VK_PIPELINE_COMMON, errors)
    _require_substring(text, "ReserveRecordData", 843, VK_PIPELINE_COMMON, errors)
    _require_substring(text, "RecordData", 843, VK_PIPELINE_COMMON, errors)
    _require_substring(text, "U-BLACKPIX", 144, VK_PIPELINE_COMMON, errors)
    _require_substring(text, "#144", 144, VK_PIPELINE_COMMON, errors)
    _require_substring(text, target, 843, VK_PIPELINE_COMMON, errors)
    if marker in text and target in text and text.index(marker) > text.index(target):
        errors.append(
            {
                "issue": 843,
                "path": VK_PIPELINE_COMMON,
                "message": "bbport push-descriptor comment must appear above if (uses_push_descriptors)",
            }
        )


def _check_sampler_header(root: Path, errors: list[dict[str, Any]]) -> None:
    text = _read_text(root, SAMPLER_HEADER, errors)
    if text is None:
        return
    marker = "// bbport: custom border color helpers, deterministic SamplerKey, and extra_lod_bias support"
    target = "UsesCustomBorderColor"
    _require_substring(text, marker, 843, SAMPLER_HEADER, errors)
    _require_substring(text, target, 843, SAMPLER_HEADER, errors)
    if marker in text and target in text and text.index(marker) > text.index(target):
        errors.append(
            {
                "issue": 843,
                "path": SAMPLER_HEADER,
                "message": "bbport sampler comment must appear above UsesCustomBorderColor",
            }
        )


def _check_lower_wave64(root: Path, errors: list[dict[str, Any]]) -> None:
    text = _read_text(root, LOWER_WAVE64, errors)
    if text is None:
        return
    required = (
        "#include <bit>",
        "const u32 sg_size = profile.subgroup_size;",
        "if (sg_size != 16 && sg_size != 32)",
        "if (num_threads <= sg_size)",
        "std::countr_zero(sg_size)",
        "const u32 lane_mask = sg_size - 1u;",
        "const u32 words_per_wave = 64u / sg_size;",
        "const u32 wave_stride_mask = ~(words_per_wave * 4u - 1u);",
        "ir.ShiftRightLogical(invocation_index, ir.Imm32(sg_shift))",
        "0xFFFFu",
        "ir.PackUint2x32(ir.CompositeConstruct(lo32, hi32))",
        "ir.Imm32(lane_mask)",
        "ir.Imm32(sg_shift)",
        "ir.Imm32(wave_stride_mask)",
    )
    for token in required:
        _require_substring(text, token, 895, LOWER_WAVE64, errors)
    _forbid_substring(text, "ir.Imm32(31)", 895, LOWER_WAVE64, errors)
    _forbid_substring(text, "ir.Imm32(5u)", 895, LOWER_WAVE64, errors)


def _check_peers_and_vendor(root: Path, errors: list[dict[str, Any]]) -> None:
    peers_text = _read_text(root, PEERS_MD, errors)
    if peers_text is not None:
        _require_substring(peers_text, "Wozzardman/shadp2p", 847, PEERS_MD, errors)
        _require_substring(peers_text, "IFreemz/shadPS4-Bloodborne-DLSS-FSR", 847, PEERS_MD, errors)
        _forbid_substring(peers_text, "(#427, partial)", 847, PEERS_MD, errors)
    vendor_text = _read_text(root, VENDOR_TXT, errors)
    if vendor_text is not None:
        _require_substring(vendor_text, "OpNClamp", 847, VENDOR_TXT, errors)
        _require_substring(vendor_text, "lower_wave64_pass.cpp", 847, VENDOR_TXT, errors)


def audit_repo(root: Path) -> dict[str, Any]:
    root_path = Path(root)
    errors: list[dict[str, Any]] = []
    _check_sirit_extension(root_path, errors)
    _check_lru_cache(root_path, errors)
    _check_log_header(root_path, errors)
    _check_vk_pipeline_common(root_path, errors)
    _check_sampler_header(root_path, errors)
    _check_lower_wave64(root_path, errors)
    _check_peers_and_vendor(root_path, errors)
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
    }


run_audit = audit_repo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 80 imported GPU/sirit/shadps4 audit")
    parser.add_argument("--root", "--repo-root", dest="root", default=".", help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--strict", action="store_true", help="Return non-zero on any error")
    args = parser.parse_args(argv)

    result = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        status = "OK" if result["ok"] else "FAIL"
        print(f"wave{WAVE} audit: {status} ({result['error_count']} errors)")
        for err in result["errors"]:
            print(f"  - [{err['issue']}] {err['path']}: {err['message']}")

    if args.strict and not result["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
