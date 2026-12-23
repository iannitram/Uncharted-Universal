# Teaching guide — What it does: Read-only auditor for Wave 63 Wave 3 issues (#144, #129, #128, #63, #64, #108, #160).
# How it fits: Verifies RDNA 4 weapon clamps, U2 DoF readbacks, U1 texture swizzle/barriers, U3 geometry coherency, videodec PTS, FSR 3.1 allow-list, and Sully vertex guards.
# What to read next: tests/test_wave63_rdna4_dof_u1_tex_u3_geom_videodec_fsr_and_sully.py and docs/wave63-u2-train-5k2k-overlay-ru-and-campaign-gpu-plan.md.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Callable, Iterable, Sequence

ISSUES: tuple[int, ...] = (144, 129, 128, 63, 64, 108, 160)

TITLE_ID_RE = re.compile("CU" + "SA" + r"\d{5}")
LEGACY_DUMP_ROOT_RE = re.compile("dvdroot_" + "ps4", re.IGNORECASE)
FORBIDDEN_LICENSE_RE = re.compile(
    r"(?:" + "GPL-" + "3.0" + "|" + "GPL" + "v3" + "|" + "AG" + "PL" + r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    code: str
    path: str
    message: str


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _strip_rust_or_cpp_comments_and_strings(text: str) -> str:
    """Return text with comments and string/char literals blanked, keeping Rust lifetimes intact."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                out.append("\n" if text[i] == "\n" else " ")
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            if i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    out.append(" " * (j - i + 1))
                    i = j + 1
                    continue
            elif i + 2 < n and text[i + 2] == "'":
                out.append("   ")
                i += 3
                continue
            out.append("'")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_brace_body(text: str, start_brace_idx: int) -> str | None:
    """Extract content inside balanced { ... } using a Rust-lifetime-safe scanner."""
    cleaned = _strip_rust_or_cpp_comments_and_strings(text)
    if start_brace_idx < 0 or start_brace_idx >= len(cleaned) or cleaned[start_brace_idx] != "{":
        return None
    depth = 0
    for idx in range(start_brace_idx, len(cleaned)):
        if cleaned[idx] == "{":
            depth += 1
        elif cleaned[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace_idx : idx + 1]
    return None


def _first_existing(repo_root: Path, rel_paths: Sequence[str]) -> Path | None:
    for rel in rel_paths:
        candidate = repo_root / rel
        if candidate.is_file():
            return candidate
    return None


def _first_existing_dir(repo_root: Path, rel_paths: Sequence[str]) -> Path | None:
    for rel in rel_paths:
        candidate = repo_root / rel
        if candidate.is_dir():
            return candidate
    return None


def _check_hygiene(issue: int, path: Path, repo_root: Path, findings: list[Finding]) -> None:
    text = _read_text(path)
    rel = path.relative_to(repo_root).as_posix()
    if TITLE_ID_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_TITLE_ID", rel, "Contains raw retail PS4 title ID."))
    if LEGACY_DUMP_ROOT_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_LEGACY_DUMP_ROOT", rel, "Contains legacy dump root directory name."))
    if FORBIDDEN_LICENSE_RE.search(text):
        findings.append(Finding(issue, "error", "HYGIENE_FORBIDDEN_LICENSE", rel, "Contains forbidden copyleft v3 reference."))


def audit_144_rdna4_weapons(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    shader_dir = _first_existing_dir(
        repo_root,
        (
            "gpu/shadps4/shader_recompiler/ir_opt",
            "gpu/shadps4/shader_recompiler/backend/spirv",
        ),
    )
    pipeline = repo_root / "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp"

    texts: list[str] = []
    if shader_dir is None:
        findings.append(
            Finding(
                144,
                "error",
                "RDNA4_WEAPON_FILE_MISSING",
                "gpu/shadps4/shader_recompiler/ir_opt",
                "Missing shader_recompiler ir_opt/ or backend/spirv/ directory.",
            )
        )
    else:
        for child in sorted(shader_dir.rglob("*")):
            if child.is_file():
                _check_hygiene(144, child, repo_root, findings)
                texts.append(_read_text(child))

    if not pipeline.is_file():
        findings.append(
            Finding(
                144,
                "error",
                "RDNA4_WEAPON_FILE_MISSING",
                "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
                "Missing vk_pipeline_common.cpp.",
            )
        )
    else:
        _check_hygiene(144, pipeline, repo_root, findings)
        texts.append(_read_text(pipeline))

    if texts:
        combined = "\n".join(texts)
        if not re.search(r"nan|denorm|specular|clamp", combined, re.IGNORECASE):
            findings.append(
                Finding(
                    144,
                    "error",
                    "RDNA4_CLAMP_GUARD_MISSING",
                    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
                    "Missing NaN/denorm/specular clamping guard for RDNA 2-4 weapons.",
                )
            )
        if "#130" not in combined and "U-BLACKPIX" not in combined:
            findings.append(
                Finding(
                    144,
                    "warning",
                    "RDNA4_ISSUE_130_REF_MISSING",
                    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
                    "Missing #130 / U-BLACKPIX cross-reference diagnostic marker.",
                )
            )
    return findings


def audit_129_u2_dof(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    run_env = repo_root / "crates/core/src/run_env.rs"
    bcache = repo_root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    tcache = repo_root / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"

    texts: list[str] = []
    for p, rel in (
        (run_env, "crates/core/src/run_env.rs"),
        (bcache, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"),
        (tcache, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"),
    ):
        if not p.is_file():
            findings.append(Finding(129, "error", "U2_DOF_FILE_MISSING", rel, f"Missing required DoF file {rel}."))
        else:
            _check_hygiene(129, p, repo_root, findings)
            texts.append(_read_text(p))

    if run_env.is_file():
        rtext = _read_text(run_env)
        if "BB_TINY_READBACK" not in rtext or "BB_READBACK_SMALL_BUFFERS" not in rtext:
            findings.append(
                Finding(
                    129,
                    "error",
                    "U2_DOF_ENV_MISSING",
                    "crates/core/src/run_env.rs",
                    "run_env.rs must wire BB_TINY_READBACK and BB_READBACK_SMALL_BUFFERS defaults.",
                )
            )

    if texts:
        combined = "\n".join(texts)
        if not re.search(r"\bCoC\b|circle_of_confusion|depth.*stale|stale.*depth", combined, re.IGNORECASE):
            findings.append(
                Finding(
                    129,
                    "warning",
                    "U2_DOF_COC_DIAG_MISSING",
                    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                    "Missing depth/CoC stale-input diagnostic guard for U2 ADS and U3 zoom blur.",
                )
            )
    return findings


def audit_128_u1_textures(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    tcache = _first_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
            "gpu/shadps4/video_core/texture_cache/image_view.cpp",
        ),
    )
    raster = repo_root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"

    texts: list[str] = []
    for p, rel in (
        (tcache, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"),
        (raster if raster.is_file() else None, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"),
    ):
        if p is None:
            findings.append(Finding(128, "error", "U1_TEX_FILE_MISSING", rel, f"Missing required U1-TEX file {rel}."))
        else:
            _check_hygiene(128, p, repo_root, findings)
            texts.append(_read_text(p))

    if texts:
        combined = "\n".join(texts)
        has_swizzle = bool(re.search(r"swizzle|component_mapping", combined, re.IGNORECASE))
        has_expand = bool(re.search(r"ExpandImage|barrier", combined, re.IGNORECASE))
        if not has_swizzle or not has_expand:
            findings.append(
                Finding(
                    128,
                    "error",
                    "U1_TEX_SWIZZLE_OR_BARRIER_MISSING",
                    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                    "Missing channel swizzle/format mapping or ExpandImage stale-copy barrier.",
                )
            )
        if not re.search(r"stripe|interlace|lower[-_ ]half|ch\.?\s*6", combined, re.IGNORECASE):
            findings.append(
                Finding(
                    128,
                    "warning",
                    "U1_TEX_STRIPE_CHECK_MISSING",
                    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                    "Missing separate Ch. 6 lower-half interlace-stripe post-process barrier check.",
                )
            )
    return findings


def audit_63_u3_geometry(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    tcache = repo_root / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
    vmem = repo_root / "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp"

    texts: list[str] = []
    for p, rel in (
        (tcache, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"),
        (vmem, "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp"),
    ):
        if not p.is_file():
            findings.append(Finding(63, "error", "U3_GEOM_FILE_MISSING", rel, f"Missing required U3 geometry file {rel}."))
        else:
            _check_hygiene(63, p, repo_root, findings)
            texts.append(_read_text(p))

    if texts:
        combined = "\n".join(texts)
        has_coherency = bool(re.search(r"BUFFER_WBINVL1|coheren|invalidat", combined, re.IGNORECASE))
        has_bounds = bool(re.search(r"bounds|range_check|clamp", combined, re.IGNORECASE))
        if not has_coherency or not has_bounds:
            findings.append(
                Finding(
                    63,
                    "error",
                    "U3_GEOM_COHERENCY_MISSING",
                    "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
                    "Missing BUFFER_WBINVL1 coherency invalidation or vector-memory bounds check.",
                )
            )
    return findings


def audit_64_u3_videodec(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    impl = repo_root / "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp"
    err_h = repo_root / "gpu/shadps4/core/libraries/videodec/videodec_error.h"

    for p, rel in (
        (impl, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp"),
        (err_h, "gpu/shadps4/core/libraries/videodec/videodec_error.h"),
    ):
        if not p.is_file():
            findings.append(Finding(64, "error", "U3_VIDEODEC_FILE_MISSING", rel, f"Missing required videodec file {rel}."))
        else:
            _check_hygiene(64, p, repo_root, findings)

    if impl.is_file():
        itext = _read_text(impl)
        has_pts = bool(re.search(r"\bPTS\b|presentation_timestamp", itext, re.IGNORECASE))
        has_flush = bool(re.search(r"flush|drain|reset", itext, re.IGNORECASE))
        if not has_pts or not has_flush:
            findings.append(
                Finding(
                    64,
                    "error",
                    "U3_VIDEODEC_PTS_INSTRUMENT_MISSING",
                    "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
                    "videodec2_impl.cpp must instrument PTS progress and flush/drain/reset handling.",
                )
            )

    if err_h.is_file():
        etext = _read_text(err_h)
        if not re.search(r"ORBIS_VIDEODEC|0x80|ERROR_", etext):
            findings.append(
                Finding(
                    64,
                    "error",
                    "U3_VIDEODEC_ERROR_PROP_MISSING",
                    "gpu/shadps4/core/libraries/videodec/videodec_error.h",
                    "videodec_error.h must define explicit guest error codes.",
                )
            )
    return findings


def audit_108_fsr_allowlist(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    shader = repo_root / "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp"
    driver = _first_existing(
        repo_root,
        (
            "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
            "crates/core/src/tune.rs",
        ),
    )
    triage = repo_root / "docs/shadps4-triage.md"

    texts: list[str] = []
    for p, rel in (
        (shader if shader.is_file() else None, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp"),
        (driver, "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp"),
        (triage if triage.is_file() else None, "docs/shadps4-triage.md"),
    ):
        if p is None:
            findings.append(Finding(108, "error", "FSR_FILE_MISSING", rel, f"Missing required FSR 3.1 file {rel}."))
        else:
            _check_hygiene(108, p, repo_root, findings)
            texts.append(_read_text(p))

    if texts:
        combined = "\n".join(texts)
        if "PHOENIX" not in combined or "STRIX_HALO" not in combined:
            findings.append(
                Finding(
                    108,
                    "error",
                    "FSR_ALLOWLIST_MISSING",
                    "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
                    "FSR 3.1 allow-list must explicitly include PHOENIX and STRIX_HALO.",
                )
            )
        has_aa_off = bool(re.search(r"aa[-_ ]?off|disable.*aa|#4", combined, re.IGNORECASE))
        has_ghost = bool(re.search(r"ghosting|taa", combined, re.IGNORECASE))
        if not has_aa_off or not has_ghost:
            findings.append(
                Finding(
                    108,
                    "warning",
                    "FSR_AA_OFF_DEFAULT_MISSING",
                    "docs/shadps4-triage.md",
                    "Missing unchecked-driver AA-off (#4) default or U3 TAA ghosting sweep marker.",
                )
            )
    return findings


def audit_160_sully_vertex_explosion(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bcache = repo_root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    fetch = _first_existing(
        repo_root,
        (
            "gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp",
            "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
        ),
    )

    texts: list[str] = []
    for p, rel in (
        (bcache if bcache.is_file() else None, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"),
        (fetch, "gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp"),
    ):
        if p is None:
            findings.append(Finding(160, "error", "U3_SULLY_FILE_MISSING", rel, f"Missing required Sully vertex file {rel}."))
        else:
            _check_hygiene(160, p, repo_root, findings)
            texts.append(_read_text(p))

    if texts:
        combined = "\n".join(texts)
        has_stride = bool(re.search(r"stride|vbo|vertex_fetch|stale", combined, re.IGNORECASE))
        has_nan = bool(re.search(r"nan|inf|isfinite|position.*guard|clamp", combined, re.IGNORECASE))
        if not has_stride or not has_nan:
            findings.append(
                Finding(
                    160,
                    "error",
                    "U3_SULLY_VTX_GUARD_MISSING",
                    "gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp",
                    "Missing vertex-fetch stride/VBO staleness or NaN/Inf position guard.",
                )
            )
        if "#356" not in combined and "#63" not in combined:
            findings.append(
                Finding(
                    160,
                    "warning",
                    "U3_SULLY_CROSS_REF_MISSING",
                    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                    "Missing upstream #356 / related #63 cross-reference marker.",
                )
            )
    return findings


AUDITORS: dict[int, Callable[[Path], list[Finding]]] = {
    144: audit_144_rdna4_weapons,
    129: audit_129_u2_dof,
    128: audit_128_u1_textures,
    63: audit_63_u3_geometry,
    64: audit_64_u3_videodec,
    108: audit_108_fsr_allowlist,
    160: audit_160_sully_vertex_explosion,
}


def run_audit(repo_root: Path, issue_filter: set[int] | None = None) -> list[Finding]:
    selected: Iterable[int] = ISSUES if issue_filter is None else [i for i in ISSUES if i in issue_filter]
    findings: list[Finding] = []
    for issue in selected:
        findings.extend(AUDITORS[issue](repo_root))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 63 Wave 3 read-only auditor.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Path to target repository root.")
    parser.add_argument("--issue", type=int, action="append", default=None, help="Audit only specified issue ID (repeatable).")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict-warnings", action="store_true", help="Fail if any warning is reported.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    issue_filter: set[int] | None = None
    if args.issue is not None:
        unknown = [i for i in args.issue if i not in ISSUES]
        if unknown:
            print(f"Unknown issue ID(s): {', '.join(map(str, unknown))}", file=sys.stderr)
            return 2
        issue_filter = set(args.issue)

    findings = run_audit(args.repo_root, issue_filter)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    ok = error_count == 0 and not (args.strict_warnings and warning_count > 0)

    if args.json:
        payload = {
            "issues": list(ISSUES if issue_filter is None else [i for i in ISSUES if i in issue_filter]),
            "ok": ok,
            "finding_count": len(findings),
            "error_count": error_count,
            "warning_count": warning_count,
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity.upper()}] #{f.issue} {f.code} ({f.path}): {f.message}")
        print(f"Summary: {error_count} error(s), {warning_count} warning(s).")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
