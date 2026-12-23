# Teaching guide — What it does: Audits U2/U3 DOF & RDNA 4 black weapons (#129, #144), U1 blue textures & U3 climbable geometry (#128, #63), and U3 videodec2 freeze & FSR allow-list (#64, #108).
# How it fits: Pure stdlib read-only Wave 3 checker for Wave Train 19; report mode exits 0 and --strict exits 1 when findings remain.
# What to read next: tests/test_wave49_campaign_gpu_rendering_and_videodec.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
REQUIRED_ISSUES = [144, 129, 128, 63, 64, 108]


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _make_check(
    check_id: str,
    issues: list[int],
    status: str,
    summary: str,
    findings: list[str],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issues": issues,
        "status": status,  # "pass" | "gap" | "missing"
        "summary": summary,
        "findings": findings,
        "evidence": evidence,
    }


def _scan_dir_regex(base: Path, pattern: re.Pattern[str], suffixes: tuple[str, ...]) -> bool:
    if not base.is_dir():
        return False
    for path in base.rglob("*"):
        if path.is_file() and path.suffix in suffixes:
            text = _read_text(path)
            if text and pattern.search(text):
                return True
    return False


def check_u2_u3_dof_and_rdna4_weapons_129_144(root: Path) -> dict[str, Any]:
    """Audit #129 (U2/U3 DOF readback matrix) and #144 (RDNA 4 black-weapon tracking)."""
    run_env = _read_text(root / "crates/core/src/run_env.rs")
    known_issues = _read_text(root / "crates/core/data/known_issues.json")

    shader_has_144 = _scan_dir_regex(
        root / "gpu/shadps4/shader_recompiler",
        re.compile(r"#144"),
        (".cpp", ".cc", ".c", ".h", ".hpp"),
    )
    video_has_144 = _scan_dir_regex(
        root / "gpu/shadps4/video_core",
        re.compile(r"#144"),
        (".cpp", ".cc", ".c", ".h", ".hpp"),
    )
    gpu_has_144 = shader_has_144 or video_has_144

    findings: list[str] = []
    if run_env is None:
        findings.append("missing_run_env_rs_129")
    else:
        has_tiny = "BB_TINY_READBACK" in run_env
        has_dof_matrix = bool(
            re.search(r"#129", run_env)
            and ("BB_READBACK_SMALL_BUFFERS" in run_env or re.search(r"depth", run_env, re.IGNORECASE))
        )
        if not has_tiny:
            findings.append("missing_bb_tiny_readback_wiring_129")
        if not has_dof_matrix:
            findings.append("missing_dof_second_input_marker_129")

    if known_issues is None:
        findings.append("missing_known_issues_json_144")
    else:
        has_144_entry = bool(re.search(r"#144|9070\s*XT|RX\s*6600", known_issues, re.IGNORECASE))
        has_130_xref = "#130" in known_issues
        if not has_144_entry:
            findings.append("missing_rdna4_weapon_entry_in_known_issues_144")
        if not has_130_xref:
            findings.append("missing_130_xref_in_known_issues_144")

    if not gpu_has_144:
        findings.append("missing_rdna4_weapon_marker_in_gpu_144")

    if run_env is None and known_issues is None and not gpu_has_144:
        status = "missing"
    elif not findings:
        status = "pass"
    else:
        status = "gap"

    summary = (
        "U2/U3 DOF readback matrix (#129) and RDNA 4 black-weapon tracking (#144) markers present."
        if status == "pass"
        else f"Found {len(findings)} gap(s) for #129/#144 DOF and RDNA 4 weapon rendering."
    )
    return _make_check(
        "u2_u3_dof_and_rdna4_weapons_129_144",
        [129, 144],
        status,
        summary,
        findings,
        {
            "run_env_present": run_env is not None,
            "known_issues_present": known_issues is not None,
            "gpu_has_144_marker": gpu_has_144,
        },
    )


def check_u1_blue_textures_and_u3_geometry_128_63(root: Path) -> dict[str, Any]:
    """Audit #128 (U1 blue textures) and #63 (U3 missing climbable geometry)."""
    tex_cache = _read_text(root / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp")
    vec_mem = _read_text(
        root / "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp"
    )

    findings: list[str] = []
    if tex_cache is None:
        findings.append("missing_texture_cache_cpp_128")
    else:
        if "ExpandImage" not in tex_cache:
            findings.append("missing_expand_image_128")
        if "#128" not in tex_cache:
            findings.append("missing_u1_blue_texture_marker_128")

    vec_has_63 = bool(vec_mem and "#63" in vec_mem)
    tex_has_63 = bool(tex_cache and "#63" in tex_cache)
    if vec_mem is None and tex_cache is None:
        findings.append("missing_u3_geometry_targets_63")
    elif not (vec_has_63 or tex_has_63):
        findings.append("missing_u3_geometry_marker_63")

    if tex_cache is None and vec_mem is None:
        status = "missing"
    elif not findings:
        status = "pass"
    else:
        status = "gap"

    summary = (
        "U1 blue-texture ExpandImage diagnostic (#128) and U3 geometry barrier marker (#63) present."
        if status == "pass"
        else f"Found {len(findings)} gap(s) for #128/#63 textures and climbable geometry."
    )
    return _make_check(
        "u1_blue_textures_and_u3_geometry_128_63",
        [128, 63],
        status,
        summary,
        findings,
        {
            "texture_cache_present": tex_cache is not None,
            "vector_memory_present": vec_mem is not None,
            "vec_mem_has_63": vec_has_63,
            "tex_cache_has_63": tex_has_63,
        },
    )


def check_u3_videodec2_freeze_and_fsr_allowlist_64_108(root: Path) -> dict[str, Any]:
    """Audit #64 (U3 60 Hz videodec2 freeze) and #108 (RADV FSR 3.1 allow-list & TAA ghosting)."""
    videodec = _read_text(root / "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp")
    tune_rs = _read_text(root / "crates/core/src/tune.rs")

    gpu_has_phoenix = _scan_dir_regex(
        root / "gpu",
        re.compile(r"PHOENIX"),
        (".cpp", ".cc", ".c", ".h", ".hpp"),
    )
    gpu_has_strix = _scan_dir_regex(
        root / "gpu",
        re.compile(r"STRIX_HALO"),
        (".cpp", ".cc", ".c", ".h", ".hpp"),
    )
    gpu_has_taa_108 = _scan_dir_regex(
        root / "gpu",
        re.compile(r"#108"),
        (".cpp", ".cc", ".c", ".h", ".hpp", ".comp", ".glsl"),
    )

    findings: list[str] = []
    if videodec is None:
        findings.append("missing_videodec2_impl_cpp_64")
    else:
        has_64_marker = "#64" in videodec
        has_stall_instr = bool(
            re.search(r"pts|flush|drain", videodec, re.IGNORECASE)
        )
        if not has_64_marker:
            findings.append("missing_videodec2_marker_64")
        if not has_stall_instr:
            findings.append("missing_videodec2_stall_instrumentation_64")

    has_phoenix = bool((tune_rs and "PHOENIX" in tune_rs) or gpu_has_phoenix)
    has_strix = bool((tune_rs and "STRIX_HALO" in tune_rs) or gpu_has_strix)
    has_108_marker = bool((tune_rs and "#108" in tune_rs) or gpu_has_taa_108)
    if tune_rs is None and not (gpu_has_phoenix or gpu_has_strix or gpu_has_taa_108):
        findings.append("missing_fsr_allowlist_targets_108")
    else:
        if not has_phoenix:
            findings.append("missing_phoenix_fsr_allowlist_108")
        if not has_strix:
            findings.append("missing_strix_halo_fsr_allowlist_108")
        if not has_108_marker:
            findings.append("missing_taa_ghosting_sweep_marker_108")

    if videodec is None and tune_rs is None and not (gpu_has_phoenix or gpu_has_strix):
        status = "missing"
    elif not findings:
        status = "pass"
    else:
        status = "gap"

    summary = (
        "videodec2 freeze instrumentation (#64) and PHOENIX/STRIX_HALO FSR 3.1 + TAA sweep markers (#108) present."
        if status == "pass"
        else f"Found {len(findings)} gap(s) for #64/#108 videodec2 and FSR/TAA rendering."
    )
    return _make_check(
        "u3_videodec2_freeze_and_fsr_allowlist_64_108",
        [64, 108],
        status,
        summary,
        findings,
        {
            "videodec2_present": videodec is not None,
            "tune_rs_present": tune_rs is not None,
            "has_phoenix": has_phoenix,
            "has_strix_halo": has_strix,
            "has_108_marker": has_108_marker,
        },
    )


def audit_repo(root: Path) -> dict[str, Any]:
    checks = [
        check_u2_u3_dof_and_rdna4_weapons_129_144(root),
        check_u1_blue_textures_and_u3_geometry_128_63(root),
        check_u3_videodec2_freeze_and_fsr_allowlist_64_108(root),
    ]
    finding_count = sum(len(c["findings"]) for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": 49,
        "issues": list(REQUIRED_ISSUES),
        "root": str(root),
        "checks": checks,
        "finding_count": finding_count,
        "ok": finding_count == 0,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Wave Train 19 Wave 3 (#144, #129, #128, #63, #64, #108) GPU rendering and videodec2."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root directory to inspect (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding or missing target is reported.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Wave 49 Wave 3 audit ({report['root']}): {report['finding_count']} finding(s)")
        for check in report["checks"]:
            print(f"  [{check['status']}] {check['id']}: {check['summary']}")
            for finding in check["findings"]:
                print(f"    - {finding}")
    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
