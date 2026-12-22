# Teaching guide — What it does: Audits Wave 59 Wave 3 contracts for RDNA4 black weapons, DOF blur, U1 textures, U3 geometry/videodec2, FSR 3.1/TAA, and stale run.py comments.
# How it fits: Invoked standalone or via ci_unittest.py to validate issues 144, 129, 128, 63, 64, 108, and 844 with JSON output and optional --strict gating.
# What to read next: tests/test_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py and docs/wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md
#
# License: GPL-2.0-only
"""Static Wave 59 Wave 3 checker for Uncharted-Universal."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 59
CHECKER_NAME = "check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments"
ISSUES = [144, 129, 128, 63, 64, 108, 844]
CHECKER_ISSUES = ISSUES

_VK_COMMENT_TARGETS = (
    ("gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", "BB_JITTER_PS"),
    ("gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "BB_COPY64_EOP_READBACK"),
    ("gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "BB_TINY_READBACK"),
)


def _read_text(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def _collect_dir_text(root: Path, rel_dir: str) -> str:
    base = root / rel_dir
    if not base.is_dir():
        return ""
    chunks: List[str] = []
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".cpp", ".cc", ".h", ".hpp", ".comp", ".rs", ".md"}:
            continue
        text = _read_text(path)
        if text is not None:
            chunks.append(text)
    return "\n".join(chunks)


def _finding(
    code: str,
    issue: int,
    message: str,
    path: str,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "code": code,
        "issue": issue,
        "message": message,
        "path": path,
    }
    if details is not None:
        item["details"] = details
    return item


def _audit_issue_144(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    sr_text = _collect_dir_text(repo_root, "gpu/shadps4/shader_recompiler")
    vc_text = _collect_dir_text(repo_root, "gpu/shadps4/video_core")
    combined = f"{sr_text}\n{vc_text}"
    low = combined.lower()

    has_arch = "gfx12" in low or "rdna4" in low
    has_clamp = any(
        tok in low for tok in ("nan_clamp", "denorm", "specular_clamp", "descriptor_binding_guard")
    )
    has_bypass = "disable_rdna4_material_guard" in low
    if not (has_arch and has_clamp) or has_bypass:
        findings.append(
            _finding(
                "RDNA4_WEAPON_MATERIAL_NAN_OR_SPECULAR_MISSING",
                144,
                "shader_recompiler/video_core must enforce gfx12/rdna4 weapon material NaN/denorm/specular clamping without disable_rdna4_material_guard.",
                "gpu/shadps4/shader_recompiler",
                {"has_arch": has_arch, "has_clamp": has_clamp, "has_bypass": has_bypass},
            )
        )

    has_trace = "weapon_material_trace" in low or "BB_DUMP_SHADERS" in combined
    has_dedup = "#130" in combined
    if not (has_trace and has_dedup):
        findings.append(
            _finding(
                "RDNA4_BLACKPIX_DEDUP_TRACE_MISSING",
                144,
                "shader_recompiler/video_core must expose weapon_material_trace or BB_DUMP_SHADERS cross-referenced with #130.",
                "gpu/shadps4/video_core",
                {"has_trace": has_trace, "has_dedup_130": has_dedup},
            )
        )
    return findings


def _audit_issue_129(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    run_env_rel = "crates/core/src/run_env.rs"
    buf_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    tex_rel = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"

    run_env_text = _read_text(repo_root / run_env_rel)
    if (
        run_env_text is None
        or "BB_TINY_READBACK" not in run_env_text
        or "BB_READBACK_SMALL_BUFFERS" not in run_env_text
        or "run.py" in run_env_text.lower()
    ):
        findings.append(
            _finding(
                "DOF_TINY_READBACK_DEFAULT_MISSING",
                129,
                "crates/core/src/run_env.rs must define BB_TINY_READBACK and BB_READBACK_SMALL_BUFFERS without referencing run.py.",
                run_env_rel,
            )
        )

    buf_text = _read_text(repo_root / buf_rel)
    tex_text = _read_text(repo_root / tex_rel)
    combined_low = f"{buf_text or ''}\n{tex_text or ''}".lower()
    has_barrier = "tiny_readback_barrier" in combined_low
    has_coc_or_dof = "coc" in combined_low or "dof_depth_resolve" in combined_low
    if buf_text is None or tex_text is None or not (has_barrier and has_coc_or_dof):
        findings.append(
            _finding(
                "DOF_STALE_DEPTH_OR_COC_INPUT_HAZARD",
                129,
                "buffer_cache.cpp and texture_cache.cpp must guard tiny_readback_barrier and coc/dof_depth_resolve inputs against stale views.",
                buf_rel if buf_text is None else tex_rel,
                {"has_barrier": has_barrier, "has_coc_or_dof": has_coc_or_dof},
            )
        )
    return findings


def _audit_issue_128(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    tex_rel = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
    rast_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"

    tex_text = _read_text(repo_root / tex_rel)
    rast_text = _read_text(repo_root / rast_rel)

    tex_low = (tex_text or "").lower()
    swizzle_ok = tex_text is not None and (
        "swizzle_guard" in tex_low
        or ("expandimage" in tex_low and "invalidate" in tex_low)
    )
    if not swizzle_ok:
        findings.append(
            _finding(
                "U1_BLUE_TEX_SWIZZLE_OR_EXPAND_MISSING",
                128,
                "texture_cache.cpp must validate BCn/sRGB swizzle_guard or ExpandImage stale-copy invalidation for U1 blue textures.",
                tex_rel,
            )
        )

    combined = f"{rast_text or ''}\n{tex_text or ''}"
    if not ("stripe_barrier_guard" in combined.lower() or "BUFFER_WBINVL1" in combined):
        findings.append(
            _finding(
                "U1_CH6_LOWER_HALF_STRIPE_BARRIER_MISSING",
                128,
                "vk_rasterizer.cpp / texture_cache.cpp must guard post-ch. 6 lower-half stripes via stripe_barrier_guard or BUFFER_WBINVL1.",
                rast_rel,
            )
        )
    return findings


def _audit_issue_63(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    vmem_rel = "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp"
    tex_rel = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"

    vmem_text = _read_text(repo_root / vmem_rel)
    if vmem_text is None or not (
        "vector_memory_bounds_guard" in vmem_text.lower() or "BUFFER_WBINVL1" in vmem_text
    ):
        findings.append(
            _finding(
                "U3_GEOM_VECTOR_MEMORY_TRANSLATE_MISSING",
                63,
                "vector_memory.cpp must enforce vector_memory_bounds_guard or BUFFER_WBINVL1 without silent truncation.",
                vmem_rel,
            )
        )

    tex_text = _read_text(repo_root / tex_rel)
    if tex_text is None or "u3_geometry_barrier_guard" not in tex_text.lower():
        findings.append(
            _finding(
                "U3_GEOM_CACHE_BARRIER_OR_TRACE_MISSING",
                63,
                "texture_cache.cpp must enforce u3_geometry_barrier_guard for U3 climbable geometry.",
                tex_rel,
            )
        )
    return findings


def _audit_issue_64(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    vdec_rel = "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp"
    text = _read_text(repo_root / vdec_rel)
    if text is None:
        findings.append(
            _finding(
                "U3_VIDEODEC2_PTS_OR_DRAIN_STALL",
                64,
                "videodec2_impl.cpp is missing; cannot verify PTS monotonicity or flush/drain/reset handling.",
                vdec_rel,
            )
        )
        return findings

    low = text.lower()
    has_pts_diag = "pts_monotonic_guard" in low or "decode_return_diag" in low
    has_drain = any(tok in low for tok in ("flush", "drain", "reset"))
    if not (has_pts_diag and has_drain):
        findings.append(
            _finding(
                "U3_VIDEODEC2_PTS_OR_DRAIN_STALL",
                64,
                "videodec2_impl.cpp must instrument pts_monotonic_guard/decode_return_diag and implement flush/drain/reset.",
                vdec_rel,
                {"has_pts_diag": has_pts_diag, "has_drain": has_drain},
            )
        )

    silent_error = "swallow_decode_error" in low or bool(
        re.search(r"decode_error[^\n]{0,80}return\s+0\s*;", low)
    )
    has_error_code = "ORBIS_VIDEODEC2_ERROR_" in text
    if silent_error or not has_error_code:
        findings.append(
            _finding(
                "U3_VIDEODEC2_SILENT_DECODE_ERROR",
                64,
                "videodec2_impl.cpp must propagate ORBIS_VIDEODEC2_ERROR_* instead of silently swallowing decode errors.",
                vdec_rel,
                {"silent_error": silent_error, "has_error_code": has_error_code},
            )
        )
    return findings


def _audit_issue_108(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    shim_text = _collect_dir_text(repo_root, "gpu/shim")
    tune_text = _read_text(repo_root / "crates/core/src/tune.rs") or ""
    combined_low = f"{shim_text}\n{tune_text}".lower()
    if not ("phoenix" in combined_low and "strix_halo" in combined_low):
        findings.append(
            _finding(
                "FSR31_RADV_ALLOWLIST_MISSING",
                108,
                "gpu/shim or crates/core/src/tune.rs must include PHOENIX and STRIX_HALO in the RADV FSR 3.1 allow-list.",
                "crates/core/src/tune.rs",
            )
        )

    shader_rel = "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp"
    shader_text = _read_text(repo_root / shader_rel)
    shader_low = (shader_text or "").lower()
    shader_ok = (
        shader_text is not None
        and "bbport:" in shader_low
        and ("history_clamp" in shader_low or "clamp" in shader_low)
        and ("rcas" in shader_low or "sharpen" in shader_low)
    )
    if not shader_ok:
        findings.append(
            _finding(
                "TAA_GHOSTING_SHARPEN_SHADER_MISSING",
                108,
                "taa_sharpen.comp must exist with bbport: marker, history-clamping, and RCAS/sharpen parameters.",
                shader_rel,
            )
        )
    return findings


def _audit_issue_844(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for rel, env_var in _VK_COMMENT_TARGETS:
        text = _read_text(repo_root / rel)
        if text is None:
            findings.append(
                _finding(
                    "VK_STALE_RUN_PY_ENV_COMMENT",
                    844,
                    f"{rel} is missing; cannot verify stale run.py comment removal.",
                    rel,
                )
            )
            continue
        if "run.py" in text.lower():
            findings.append(
                _finding(
                    "VK_STALE_RUN_PY_ENV_COMMENT",
                    844,
                    f"{rel} still references deleted run.py; cite crates/core/src/run_env.rs instead.",
                    rel,
                )
            )
        if "run_env" not in text or env_var not in text:
            findings.append(
                _finding(
                    "VK_MISSING_RUN_ENV_ATTRIBUTION",
                    844,
                    f"{rel} must attribute {env_var} defaults to run_env (crates/core/src/run_env.rs).",
                    rel,
                    {"required_env_var": env_var},
                )
            )
    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root)
    findings: List[Dict[str, Any]] = []
    findings.extend(_audit_issue_144(root))
    findings.extend(_audit_issue_129(root))
    findings.extend(_audit_issue_128(root))
    findings.extend(_audit_issue_63(root))
    findings.extend(_audit_issue_64(root))
    findings.extend(_audit_issue_108(root))
    findings.extend(_audit_issue_844(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": list(ISSUES),
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 59 Wave 3 contracts (RDNA4, DOF blur, U1 textures, U3 geometry/videodec2, FSR 3.1/TAA, VK run.py comments)."
    )
    parser.add_argument("--repo-root", default=".", help="Path to repository root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output (enabled by default).")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is reported.")
    args = parser.parse_args(argv)

    result = run_audit(Path(args.repo_root))
    print(json.dumps(result, indent=2, sort_keys=False))
    if args.strict and not result["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
