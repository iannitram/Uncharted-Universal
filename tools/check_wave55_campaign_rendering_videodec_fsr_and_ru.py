# Teaching guide — What it does: Audits RDNA black weapons, U2/U3 aim DOF sweep, U1 blue textures/stripes, U3 missing geometry, videodec2 60 Hz cutscenes, FSR/TAA tracker, and bbport_overlay.cpp Russian T("en","ru")/###id hygiene.
# How it fits: Pure stdlib Wave 55 (Train 25, Neon Wave 3) deterministic contract and C++ source auditor covering issues #144, #129, #128, #63, #64, #108, and #70 under GPL-2.0-only.
# What to read next: tests/test_wave55_campaign_rendering_videodec_fsr_and_ru.py and docs/wave55-u2-train-physics-rendering-and-videodec-plan.md.
"""Wave 55 Wave 3 auditor for #144, #129, #128, #63, #64, #108, and #70."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 55
ISSUES = [144, 129, 128, 63, 64, 108, 70]
CHECKER_ISSUES = ISSUES

_REQUIRED_DOF_COMBOS = frozenset({(0, 0), (1, 0), (0, 1), (1, 1)})
_REQUIRED_U1_CHAPTERS = frozenset({2, 6, 14})
_REQUIRED_GEOM_VENDORS = frozenset({"amd", "nvidia"})
_REQUIRED_FSR_DEVICES = frozenset({"RADV PHOENIX", "RADV STRIX_HALO"})
_TRACKED_OVERLAY_LITERALS = (
    "FSR 4",
    "Preset",
    "TAA",
    "Sharpening (RCAS)",
    "Output resolution",
    "Live resolution changes",
    "Apply and restart the game",
    "Other",
    "FPS counter in the corner",
)
_WIDGET_NAMES = (
    "Checkbox",
    "BeginCombo",
    "Text",
    "TextWrapped",
    "Button",
    "SeparatorText",
    "SliderFloat",
    "RadioButton",
)
_STATEFUL_WIDGETS = ("Begin", "Checkbox", "BeginCombo", "SliderFloat", "Button")

_PRINTF_SPEC_RE = re.compile(r"%(?:%|[-+ #0]*\d*(?:\.\d+)?(?:ll|l|hh|h|z|t)?[diuoxXfFeEgGaAcsp])")
_T_CALL_RE = re.compile(r'\bT\(\s*"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\)')
_UNWRAPPED_WIDGET_RE = re.compile(
    r'\bImGui::(' + "|".join(_WIDGET_NAMES) + r')\s*\(\s*"((?:\\.|[^"\\])*)"'
)
_STATEFUL_WIDGET_RE = re.compile(
    r'\bImGui::('
    + "|".join(_STATEFUL_WIDGETS)
    + r')\s*\(\s*(?:T\(\s*"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\)|"((?:\\.|[^"\\])*)")'
)
_STABLE_ID_RE = re.compile(r"###[A-Za-z0-9_.-]+")


def _is_int_not_bool(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _finding(
    code: str,
    issue: int,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "severity": severity,
        "message": message,
    }


def _result(issue: int, findings: list[dict[str, Any]], details: dict[str, Any]) -> dict[str, Any]:
    return {
        "issue": issue,
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details,
    }


def _extract_printf_specs(text: str) -> list[str]:
    return [m.group(0) for m in _PRINTF_SPEC_RE.finditer(text) if m.group(0) != "%%"]


def _strip_stable_id(text: str) -> str:
    return text.split("###", 1)[0]


def audit_u2_rdna_black_weapons(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #144 U2 RDNA 2 / RDNA 4 black-weapon triage or duplicate #130 linkage."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(144, [_finding("RDNA_INVALID_RECORD", 144, "Record must be a dict.")], {})

    status = record.get("status")
    target_path = str(record.get("target_path", ""))
    if status == "fixed_verified":
        gpus = {str(g) for g in record.get("gpus_tested", [])}
        has_rdna2_plus = any(tok in gpus for tok in ("RX 6600", "RX 9070 XT", "RDNA 2", "RDNA 4"))
        if not has_rdna2_plus:
            findings.append(_finding("RDNA_MISSING_GPU_VERIFY", 144, "Verified fix requires RDNA 2 (RX 6600) or RDNA 4 (RX 9070 XT) verification."))
        if record.get("renderdoc_capture_verified") is not True:
            findings.append(_finding("RDNA_MISSING_RENDERDOC", 144, "Verified fix requires RenderDoc weapon-draw shader/material capture."))
        if not ("shader_recompiler/" in target_path or "video_core/" in target_path):
            findings.append(_finding("RDNA_INVALID_TARGET_PATH", 144, "Fix target_path must reference shader_recompiler/ or video_core/."))
    elif status == "duplicate_of_130":
        if record.get("duplicate_issue") != 130:
            findings.append(_finding("RDNA_BAD_DUPLICATE_ISSUE", 144, "duplicate_of_130 requires duplicate_issue == 130."))
        if "Supermedo/uncharted_pc#363" not in str(record.get("upstream_ref", "")):
            findings.append(_finding("RDNA_MISSING_UPSTREAM_REF", 144, "duplicate_of_130 must cross-reference Supermedo/uncharted_pc#363."))
    else:
        findings.append(_finding("RDNA_INVALID_STATUS", 144, "status must be 'fixed_verified' or 'duplicate_of_130'."))

    return _result(144, findings, {"status": status})


def audit_u2_u3_aim_dof_blur(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #129 4-combination readback knob sweep on Radeon 780M for U2/U3 aim DOF blur."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(129, [_finding("DOF_INVALID_RECORD", 129, "Record must be a dict.")], {})

    if "780M" not in str(record.get("gpu", "")):
        findings.append(_finding("DOF_WRONG_GPU", 129, "Sweep must be recorded on Radeon 780M Desktop Mode."))

    sweep = record.get("sweep_results", [])
    seen: set[tuple[int, int]] = set()
    if not isinstance(sweep, list):
        findings.append(_finding("DOF_INVALID_SWEEP", 129, "sweep_results must be a list."))
    else:
        for entry in sweep:
            if not isinstance(entry, dict):
                continue
            tiny = entry.get("BB_TINY_READBACK")
            small = entry.get("BB_READBACK_SMALL_BUFFERS")
            if tiny in (0, 1) and small in (0, 1):
                seen.add((int(tiny), int(small)))

    missing_combos = sorted(_REQUIRED_DOF_COMBOS - seen)
    if missing_combos:
        findings.append(
            _finding("DOF_INCOMPLETE_SWEEP", 129, f"Missing (BB_TINY_READBACK, BB_READBACK_SMALL_BUFFERS) combos: {missing_combos}.")
        )

    fix_mode = record.get("fix_mode")
    if fix_mode == "run_env_knob":
        if "crates/core::run_env" not in str(record.get("target_module", "")) and "crates/core/src/run_env.rs" not in str(record.get("target_module", "")):
            findings.append(_finding("DOF_MISSING_RUN_ENV_MODULE", 129, "run_env_knob fix must target crates/core::run_env."))
        if record.get("unit_test_added") is not True:
            findings.append(_finding("DOF_MISSING_UNIT_TEST", 129, "run_env_knob fix requires unit_test_added == True."))
    elif fix_mode == "stale_depth_fix":
        target = str(record.get("target_module", ""))
        if not ("buffer_cache.cpp" in target or "texture_cache/" in target):
            findings.append(_finding("DOF_INVALID_DEPTH_FIX_MODULE", 129, "stale_depth_fix must target buffer_cache.cpp or texture_cache/."))
        if record.get("frame_capture_verified") is not True:
            findings.append(_finding("DOF_MISSING_FRAME_CAPTURE", 129, "stale_depth_fix requires frame_capture_verified == True."))
    else:
        findings.append(_finding("DOF_INVALID_FIX_MODE", 129, "fix_mode must be 'run_env_knob' or 'stale_depth_fix'."))

    u3_disp = record.get("u3_disposition")
    if u3_disp == "split_followup_issue":
        f_issue = record.get("u3_followup_issue")
        if not _is_int_not_bool(f_issue) or f_issue <= 0:
            findings.append(_finding("DOF_MISSING_U3_FOLLOWUP", 129, "split_followup_issue requires positive int u3_followup_issue."))
    elif u3_disp != "shared_fix":
        findings.append(_finding("DOF_INVALID_U3_DISPOSITION", 129, "u3_disposition must be 'shared_fix' or 'split_followup_issue'."))

    return _result(129, findings, {"combos_seen": sorted(seen), "u3_disposition": u3_disp})


def audit_u1_blue_textures_and_stripes(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #128 Radeon 780M RADV U1 Ch. 2/6/14 blue textures and post-Ch. 6 motion stripes."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(128, [_finding("U1TEX_INVALID_RECORD", 128, "Record must be a dict.")], {})

    chapters = {int(c) for c in record.get("chapters_captured", []) if _is_int_not_bool(c)}
    missing_ch = sorted(_REQUIRED_U1_CHAPTERS - chapters)
    if missing_ch:
        findings.append(_finding("U1TEX_MISSING_CHAPTERS", 128, f"Missing chapter captures: {missing_ch}."))

    fields = {str(f) for f in record.get("capture_fields", [])}
    required_fields = {"image_format", "swizzle", "ExpandImage"}
    missing_fields = sorted(required_fields - fields)
    if missing_fields:
        findings.append(_finding("U1TEX_MISSING_CAPTURE_FIELDS", 128, f"Missing capture fields: {missing_fields}."))

    target_paths = " ".join(str(p) for p in record.get("target_paths", []))
    if "texture_cache/" not in target_paths or "vk_rasterizer.cpp" not in target_paths:
        findings.append(_finding("U1TEX_MISSING_TARGET_PATHS", 128, "target_paths must reference both texture_cache/ and vk_rasterizer.cpp."))

    new_warns = record.get("new_format_warnings")
    if not _is_int_not_bool(new_warns) or new_warns != 0:
        findings.append(_finding("U1TEX_NEW_FORMAT_WARNINGS", 128, "new_format_warnings must be 0."))
    if record.get("game_assets_committed") is not False:
        findings.append(_finding("U1TEX_GAME_ASSETS_COMMITTED", 128, "game_assets_committed must be False."))

    stripes_disp = record.get("stripes_disposition")
    if stripes_disp == "split_followup_issue":
        f_issue = record.get("stripes_followup_issue")
        if not _is_int_not_bool(f_issue) or f_issue <= 0:
            findings.append(_finding("U1TEX_MISSING_STRIPES_FOLLOWUP", 128, "split_followup_issue requires positive int stripes_followup_issue."))
    elif stripes_disp != "fixed_same_cause":
        findings.append(_finding("U1TEX_INVALID_STRIPES_DISPOSITION", 128, "stripes_disposition must be 'fixed_same_cause' or 'split_followup_issue'."))

    return _result(128, findings, {"chapters_captured": sorted(chapters), "stripes_disposition": stripes_disp})


def audit_u3_missing_geometry_cross_vendor(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #63 early-U3 climbable geometry across AMD and NVIDIA hardware traces (blocks #78)."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(63, [_finding("U3GEOM_INVALID_RECORD", 63, "Record must be a dict.")], {})

    if record.get("game_assets_committed") is not False:
        findings.append(_finding("U3GEOM_GAME_ASSETS_COMMITTED", 63, "game_assets_committed must be False."))

    target_paths = " ".join(str(p) for p in record.get("target_paths", []))
    if "texture_cache.cpp" not in target_paths or "vector_memory.cpp" not in target_paths:
        findings.append(_finding("U3GEOM_MISSING_TARGET_PATHS", 63, "target_paths must include texture_cache.cpp and vector_memory.cpp."))

    traces = record.get("vendor_traces", {})
    if not isinstance(traces, dict):
        findings.append(_finding("U3GEOM_INVALID_TRACES", 63, "vendor_traces must be a dict keyed by vendor."))
        traces = {}

    for vendor in sorted(_REQUIRED_GEOM_VENDORS):
        v_data = traces.get(vendor)
        if not isinstance(v_data, dict):
            findings.append(_finding("U3GEOM_MISSING_VENDOR", 63, f"Missing hardware trace for vendor '{vendor}'."))
            continue
        if v_data.get("aa_off_comparison") is not True:
            findings.append(_finding("U3GEOM_MISSING_AA_OFF", 63, f"Vendor '{vendor}' trace requires aa_off_comparison == True."))
        if not str(v_data.get("diagnostic_log_summary", "")).strip():
            findings.append(_finding("U3GEOM_MISSING_LOG_SUMMARY", 63, f"Vendor '{vendor}' trace requires non-empty diagnostic_log_summary."))

    return _result(63, findings, {"vendors_present": sorted(traces.keys())})


def audit_u3_videodec2_60hz_cutscenes(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #64 videodec2_impl.cpp 60 Hz cutscene playback and A/V sync (blocks #78)."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(64, [_finding("VIDEODEC_INVALID_RECORD", 64, "Record must be a dict.")], {})

    if "videodec2_impl.cpp" not in str(record.get("target_file", "")):
        findings.append(_finding("VIDEODEC_WRONG_TARGET_FILE", 64, "target_file must reference videodec2_impl.cpp."))

    cutscenes = record.get("cutscenes_tested")
    if not _is_int_not_bool(cutscenes) or cutscenes < 2:
        findings.append(_finding("VIDEODEC_TOO_FEW_CUTSCENES", 64, "cutscenes_tested must be >= 2."))
    if not _is_int_not_bool(record.get("vblank_hz")) or record.get("vblank_hz") != 60:
        findings.append(_finding("VIDEODEC_WRONG_VBLANK_HZ", 64, "vblank_hz must be 60."))
    if record.get("pause_resume_tested") is not True:
        findings.append(_finding("VIDEODEC_MISSING_PAUSE_RESUME", 64, "pause_resume_tested must be True."))
    if record.get("scene_change_tested") is not True:
        findings.append(_finding("VIDEODEC_MISSING_SCENE_CHANGE", 64, "scene_change_tested must be True."))

    drift = record.get("max_av_drift_ms")
    if not _is_real_number(drift) or float(drift) < 0.0 or float(drift) > 50.0:
        findings.append(_finding("VIDEODEC_EXCESS_AV_DRIFT", 64, "max_av_drift_ms must be a finite number in [0.0, 50.0]."))

    stalls = record.get("video_freeze_stalls")
    if not _is_int_not_bool(stalls) or stalls != 0:
        findings.append(_finding("VIDEODEC_FREEZE_STALL", 64, "video_freeze_stalls must be 0."))
    if record.get("explicit_guest_error_codes") is not True:
        findings.append(_finding("VIDEODEC_MISSING_ERROR_CODES", 64, "explicit_guest_error_codes must be True."))

    return _result(64, findings, {"cutscenes_tested": cutscenes, "max_av_drift_ms": drift})


def audit_oct19_fsr_taa_tracker(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #108 Oct 19 FSR 3.1 device allow-list and U3 TAA ghosting sweep."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(108, [_finding("FSRTAA_INVALID_RECORD", 108, "Record must be a dict.")], {})

    allowlist = {str(d) for d in record.get("fsr31_allowlist_verified", [])}
    missing_devs = sorted(_REQUIRED_FSR_DEVICES - allowlist)
    if missing_devs:
        findings.append(_finding("FSRTAA_MISSING_ALLOWLIST_DEVICE", 108, f"Missing FSR 3.1 allow-list verification for: {missing_devs}."))

    if record.get("u3_taa_sweep_fsr_enabled") is not False:
        findings.append(_finding("FSRTAA_SWEEP_FSR_MUST_BE_OFF", 108, "U3 TAA ghosting sweep must run with fsr_enabled == False."))
    if record.get("separation_sweep_methodology_matched") is not True:
        findings.append(_finding("FSRTAA_METHODOLOGY_MISMATCH", 108, "U3 TAA sweep must match separation-sweep methodology."))
    if not str(record.get("parked_outdoor_save_status", "")).strip():
        findings.append(_finding("FSRTAA_MISSING_PARKED_SAVE_STATUS", 108, "parked_outdoor_save_status must be non-empty."))
    if record.get("upstream_followup_pr") != 40:
        findings.append(_finding("FSRTAA_MISSING_UPSTREAM_PR_40", 108, "upstream_followup_pr must track #40."))

    return _result(108, findings, {"allowlist_verified": sorted(allowlist)})


def audit_bbport_overlay_russian_literals(cpp_source: str) -> dict[str, Any]:
    """Audit #70 bbport_overlay.cpp for unwrapped English literals, printf mismatch, and missing ###id."""
    findings: list[dict[str, Any]] = []
    if not isinstance(cpp_source, str):
        return _result(70, [_finding("RU_INVALID_SOURCE", 70, "cpp_source must be a string.")], {})

    unwrapped_hits: list[str] = []
    for match in _UNWRAPPED_WIDGET_RE.finditer(cpp_source):
        widget, literal = match.group(1), match.group(2)
        clean_lit = _strip_stable_id(literal)
        for tracked in _TRACKED_OVERLAY_LITERALS:
            if tracked in clean_lit:
                unwrapped_hits.append(f"ImGui::{widget}(\"{literal}\")")
                findings.append(
                    _finding(
                        "RU_UNWRAPPED_ENGLISH_LITERAL",
                        70,
                        f"ImGui::{widget} literal '{clean_lit}' must be wrapped in T(\"en\", \"ru\").",
                    )
                )
                break

    spec_mismatches = 0
    t_calls = 0
    for match in _T_CALL_RE.finditer(cpp_source):
        t_calls += 1
        en_str, ru_str = match.group(1), match.group(2)
        en_specs = _extract_printf_specs(en_str)
        ru_specs = _extract_printf_specs(ru_str)
        if en_specs != ru_specs:
            spec_mismatches += 1
            findings.append(
                _finding(
                    "RU_PRINTF_SPEC_MISMATCH",
                    70,
                    f"T() printf specifier mismatch: en={en_specs} vs ru={ru_specs} in '{en_str}'.",
                )
            )

    missing_ids: list[str] = []
    for match in _STATEFUL_WIDGET_RE.finditer(cpp_source):
        widget = match.group(1)
        t_en, t_ru, direct = match.group(2), match.group(3), match.group(4)
        if direct is not None:
            if not _STABLE_ID_RE.search(direct):
                missing_ids.append(f"ImGui::{widget}(\"{direct}\")")
                findings.append(
                    _finding(
                        "RU_MISSING_STABLE_ID",
                        70,
                        f"Stateful widget ImGui::{widget}(\"{direct}\") lacks stable ###id suffix.",
                    )
                )
        else:
            has_en_id = bool(_STABLE_ID_RE.search(t_en or ""))
            has_ru_id = bool(_STABLE_ID_RE.search(t_ru or ""))
            if not (has_en_id and has_ru_id):
                missing_ids.append(f"ImGui::{widget}(T(\"{t_en}\", \"{t_ru}\"))")
                findings.append(
                    _finding(
                        "RU_MISSING_STABLE_ID",
                        70,
                        f"Stateful widget ImGui::{widget}(T(...)) must include stable ###id in both en and ru strings.",
                    )
                )

    return _result(
        70,
        findings,
        {
            "t_calls_checked": t_calls,
            "unwrapped_hits": unwrapped_hits,
            "printf_spec_mismatches": spec_mismatches,
            "missing_stable_ids": missing_ids,
        },
    )


def _sample_passing_payload() -> dict[str, Any]:
    return {
        "rdna_black_weapons": {
            "status": "duplicate_of_130",
            "duplicate_issue": 130,
            "upstream_ref": "Supermedo/uncharted_pc#363",
        },
        "aim_dof_blur": {
            "gpu": "Radeon 780M Desktop Mode",
            "sweep_results": [
                {"BB_TINY_READBACK": 0, "BB_READBACK_SMALL_BUFFERS": 0},
                {"BB_TINY_READBACK": 1, "BB_READBACK_SMALL_BUFFERS": 0},
                {"BB_TINY_READBACK": 0, "BB_READBACK_SMALL_BUFFERS": 1},
                {"BB_TINY_READBACK": 1, "BB_READBACK_SMALL_BUFFERS": 1},
            ],
            "fix_mode": "run_env_knob",
            "target_module": "crates/core::run_env",
            "unit_test_added": True,
            "u3_disposition": "shared_fix",
        },
        "u1_blue_textures": {
            "chapters_captured": [2, 6, 14],
            "capture_fields": ["image_format", "swizzle", "ExpandImage"],
            "target_paths": ["gpu/shadps4/video_core/texture_cache/", "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"],
            "new_format_warnings": 0,
            "game_assets_committed": False,
            "stripes_disposition": "split_followup_issue",
            "stripes_followup_issue": 1201,
        },
        "u3_missing_geometry": {
            "game_assets_committed": False,
            "target_paths": [
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "gpu/shadps4/video_core/vector_memory.cpp",
            ],
            "vendor_traces": {
                "amd": {"aa_off_comparison": True, "diagnostic_log_summary": "Verified climbable ledge present on RADV."},
                "nvidia": {"aa_off_comparison": True, "diagnostic_log_summary": "Verified climbable ledge present on NV."},
            },
        },
        "u3_videodec2": {
            "target_file": "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
            "cutscenes_tested": 2,
            "vblank_hz": 60,
            "pause_resume_tested": True,
            "scene_change_tested": True,
            "max_av_drift_ms": 18.5,
            "video_freeze_stalls": 0,
            "explicit_guest_error_codes": True,
        },
        "fsr_taa_tracker": {
            "fsr31_allowlist_verified": ["RADV PHOENIX", "RADV STRIX_HALO"],
            "u3_taa_sweep_fsr_enabled": False,
            "separation_sweep_methodology_matched": True,
            "parked_outdoor_save_status": "parked_outdoor_save_verified",
            "upstream_followup_pr": 40,
        },
        "overlay_cpp": (
            'ImGui::Checkbox(T("FSR 4###fsr4", "FSR 4###fsr4"), &cfg.fsr4);\n'
            'ImGui::BeginCombo(T("Preset###preset", "Пресет###preset"), cur);\n'
            'ImGui::SliderFloat(T("Sharpening (RCAS)###rcas", "Резкость (RCAS)###rcas"), &cfg.rcas, 0.0f, 1.0f);\n'
            'ImGui::Text(T("FPS: %.1f (%d ms)", "FPS: %.1f (%d мс)"), fps, ms);\n'
            'ImGui::Button(T("Apply and restart the game###apply_restart", "Применить и перезапустить###apply_restart"));\n'
        ),
    }


def audit_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Run all Wave 55 Wave 3 auditors on a structured payload dict."""
    results = [
        audit_u2_rdna_black_weapons(payload.get("rdna_black_weapons", {})),
        audit_u2_u3_aim_dof_blur(payload.get("aim_dof_blur", {})),
        audit_u1_blue_textures_and_stripes(payload.get("u1_blue_textures", {})),
        audit_u3_missing_geometry_cross_vendor(payload.get("u3_missing_geometry", {})),
        audit_u3_videodec2_60hz_cutscenes(payload.get("u3_videodec2", {})),
        audit_oct19_fsr_taa_tracker(payload.get("fsr_taa_tracker", {})),
        audit_bbport_overlay_russian_literals(payload.get("overlay_cpp", "")),
    ]
    findings: list[dict[str, Any]] = []
    for res in results:
        findings.extend(res["findings"])
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "results": results,
    }


def _format_text_report(report: dict[str, Any]) -> str:
    status = "OK" if report["ok"] else f"{report['finding_count']} finding(s)"
    lines = [f"Wave {report['wave']} Neon Wave 3 checker (#{', #'.join(str(i) for i in report['issues'])}): {status}"]
    for item in report["findings"]:
        lines.append(f"- [{item['code']}] (#{item['issue']}) {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 55 Wave 3 campaign rendering, videodec2, FSR/TAA, and bbport_overlay.cpp Russian localization."
    )
    parser.add_argument("--input", type=Path, default=None, help="Path to JSON payload file.")
    parser.add_argument("--self-test", action="store_true", help="Run against built-in passing fixture.")
    parser.add_argument("--json", action="store_true", help="Emit report as JSON.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any findings are reported.")
    args = parser.parse_args(argv)

    if args.self_test or args.input is None:
        payload = _sample_passing_payload()
    else:
        payload = json.loads(args.input.read_text(encoding="utf-8"))

    report = audit_payload(payload)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text_report(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
