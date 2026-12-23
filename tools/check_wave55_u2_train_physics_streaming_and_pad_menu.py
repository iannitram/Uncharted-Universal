# Teaching guide — What it does: Audits U2 jungle train perf telemetry, 30 Hz Steam Deck jump velocity replays, iSubMesh streaming soaks, ViGEmBus installer hygiene, and the after-1.0 Game Mode pad menu contract.
# How it fits: Pure stdlib Wave 55 (Train 25, Neon Wave 2) deterministic contract and telemetry auditor covering issues #115, #117, #109, #624, and #167 under GPL-2.0-only.
# What to read next: tests/test_wave55_u2_train_physics_streaming_and_pad_menu.py and docs/wave55-u2-train-physics-rendering-and-videodec-plan.md.
"""Wave 55 Wave 2 auditor for #115, #117, #109, #624, and #167."""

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
ISSUES = [115, 117, 109, 624, 167]
CHECKER_ISSUES = ISSUES

_ALLOWED_TRAIN_COMPONENTS = frozenset(
    {
        "buffer_cache",
        "vk_rasterizer.cpp",
        "crates/runtime::thread",
        "crates/runtime/src/thread.rs",
    }
)
_ALLOWED_SOAK_ROOT_CAUSES = frozenset(
    {
        "runtime_memory.c",
        "crates/runtime::memory",
        "probe.c",
        "crates/runtime::loader",
        "buffer_cache.cpp",
    }
)
_ALLOWED_JUMP_TITLES = ("u1", "u2")
_ALLOWED_JUMP_SCENARIOS = ("rock_to_rope", "box_climb")
_REQUIRED_MENU_CAPABILITIES = (
    "resume_quit_switch_u1_u2_u3",
    "saves_relay_backup_ps4_import",
    "trophies_page",
    "live_quick_settings_three_cards",
    "sdl3_gyro_aim_u1_u2_u3",
    "opt_in_dualsense_triggers_haptics_lightbar",
)
_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
_SUBMESH_REMOVED_RE = re.compile(
    r"(?m)^-\s*.*iSubMesh\s*<\s*m_numSubMeshInstances|//\s*.*iSubMesh\s*<\s*m_numSubMeshInstances|/\*[^*]*iSubMesh\s*<\s*m_numSubMeshInstances"
)
_PIP_VGAMEPAD_RE = re.compile(r"\bpip\d*\s+install\b[^\n]*\bvgamepad\b", re.IGNORECASE)
_MSIEXEC_RE = re.compile(r"\bmsiexec(?:\.exe)?\b", re.IGNORECASE)
_SC_QUERY_VIGEM_RE = re.compile(r"\bsc(?:\.exe)?\s+query\s+ViGEmBus\b", re.IGNORECASE)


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


def audit_u2_jungle_train_perf(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #115 BB_FRAME_STATS=1 before/after replay for U2 jungle train at 1080p default settings."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(115, [_finding("U2_TRAIN_INVALID_RECORD", 115, "Record must be a dict.")], {})

    if record.get("resolution") != "1080p":
        findings.append(_finding("U2_TRAIN_WRONG_RESOLUTION", 115, "Replay must be captured at 1080p."))
    if record.get("default_settings") is not True:
        findings.append(_finding("U2_TRAIN_NON_DEFAULT_SETTINGS", 115, "Replay must use default_settings=True."))
    if record.get("frame_stats_env") != "BB_FRAME_STATS=1":
        findings.append(_finding("U2_TRAIN_MISSING_FRAME_STATS", 115, "Replay must capture BB_FRAME_STATS=1."))
    if record.get("same_machine") is not True:
        findings.append(_finding("U2_TRAIN_DIFFERENT_MACHINE", 115, "Before/after comparison must run on the same machine."))
    harness = str(record.get("harness", ""))
    if harness not in ("tools/soak.sh", "tools/ab.sh"):
        findings.append(_finding("U2_TRAIN_INVALID_HARNESS", 115, "Harness must be tools/soak.sh or tools/ab.sh."))

    numeric_fields = (
        "before_avg_fps",
        "after_avg_fps",
        "before_p1_low_fps",
        "after_p1_low_fps",
        "baseline_other_chapters_fps",
        "after_other_chapters_fps",
    )
    nums: dict[str, float] = {}
    for field in numeric_fields:
        val = record.get(field)
        if not _is_real_number(val) or float(val) <= 0.0:
            findings.append(_finding("U2_TRAIN_INVALID_METRIC", 115, f"{field} must be a finite number > 0."))
        else:
            nums[field] = float(val)

    bottleneck = record.get("bottleneck")
    if not isinstance(bottleneck, dict):
        findings.append(_finding("U2_TRAIN_MISSING_BOTTLENECK", 115, "bottleneck attribution dict is required."))
    else:
        for count_key in ("draw_count", "buffer_or_image_readbacks", "cpu_thread_waits"):
            cval = bottleneck.get(count_key)
            if not _is_int_not_bool(cval) or cval < 0:
                findings.append(
                    _finding("U2_TRAIN_INVALID_BOTTLENECK_METRIC", 115, f"bottleneck.{count_key} must be a non-negative int.")
                )
        comp = bottleneck.get("component")
        if comp not in _ALLOWED_TRAIN_COMPONENTS:
            findings.append(
                _finding(
                    "U2_TRAIN_INVALID_BOTTLENECK_COMPONENT",
                    115,
                    f"bottleneck.component {comp!r} must be one of {sorted(_ALLOWED_TRAIN_COMPONENTS)}.",
                )
            )

    gain_pct: float | None = None
    other_retention_pct: float | None = None
    if len(nums) == len(numeric_fields):
        gain_pct = ((nums["after_avg_fps"] - nums["before_avg_fps"]) / nums["before_avg_fps"]) * 100.0
        if nums["after_avg_fps"] < nums["before_avg_fps"] * 1.20 - 1e-9:
            findings.append(
                _finding(
                    "U2_TRAIN_AVG_FPS_GAIN_BELOW_20PCT",
                    115,
                    f"after_avg_fps ({nums['after_avg_fps']:.2f}) is below 20% gain over before_avg_fps ({nums['before_avg_fps']:.2f}).",
                )
            )
        if nums["after_p1_low_fps"] < nums["before_p1_low_fps"]:
            findings.append(
                _finding(
                    "U2_TRAIN_P1_LOW_REGRESSED",
                    115,
                    f"after_p1_low_fps ({nums['after_p1_low_fps']:.2f}) regressed below before_p1_low_fps ({nums['before_p1_low_fps']:.2f}).",
                )
            )
        other_retention_pct = (nums["after_other_chapters_fps"] / nums["baseline_other_chapters_fps"]) * 100.0
        if nums["after_other_chapters_fps"] < nums["baseline_other_chapters_fps"] * 0.98 - 1e-9:
            findings.append(
                _finding(
                    "U2_TRAIN_OTHER_CHAPTERS_REGRESSED",
                    115,
                    f"Non-train U2 chapters retained only {other_retention_pct:.2f}% (< 98.00%).",
                )
            )

    return _result(
        115,
        findings,
        {
            "gain_pct": gain_pct,
            "other_retention_pct": other_retention_pct,
        },
    )


def audit_steam_deck_jump_velocity(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #117 30 Hz Steam Deck Gaming Mode traversal replays across U1 and U2."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(117, [_finding("JUMP_INVALID_RECORD", 117, "Record must be a dict.")], {})

    if not _is_int_not_bool(record.get("vblank_hz")) or record.get("vblank_hz") != 30:
        findings.append(_finding("JUMP_WRONG_VBLANK_HZ", 117, "Steam Deck traversal replay requires vblank_hz == 30."))

    scenarios = record.get("scenarios")
    total_abnormal = 0
    if not isinstance(scenarios, dict):
        findings.append(_finding("JUMP_MISSING_SCENARIOS", 117, "scenarios dict covering u1 and u2 is required."))
    else:
        for title in _ALLOWED_JUMP_TITLES:
            t_data = scenarios.get(title)
            if not isinstance(t_data, dict):
                findings.append(_finding("JUMP_MISSING_TITLE", 117, f"Missing scenarios.{title} replay entries."))
                continue
            for scen in _ALLOWED_JUMP_SCENARIOS:
                s_data = t_data.get(scen)
                if not isinstance(s_data, dict):
                    findings.append(_finding("JUMP_MISSING_SCENARIO", 117, f"Missing scenarios.{title}.{scen}."))
                    continue
                attempts = s_data.get("attempts")
                abnormal = s_data.get("abnormal_launch_count")
                if not _is_int_not_bool(attempts) or attempts < 20:
                    findings.append(
                        _finding("JUMP_INSUFFICIENT_ATTEMPTS", 117, f"{title}.{scen} requires attempts >= 20.")
                    )
                if not _is_int_not_bool(abnormal) or abnormal < 0:
                    findings.append(
                        _finding("JUMP_INVALID_ABNORMAL_COUNT", 117, f"{title}.{scen}.abnormal_launch_count must be int >= 0.")
                    )
                else:
                    total_abnormal += abnormal

    aligned = record.get("alignment_verified") is True
    alignment_source = str(record.get("alignment_source", ""))
    valid_sources = ("BB_READBACKS", "crates/runtime::time", "buffer_cache.cpp")
    has_clean_alignment = total_abnormal == 0 and aligned and any(src in alignment_source for src in valid_sources)

    culprit = record.get("culprit_commit")
    followup = record.get("followup_fix_issue")
    bisect_ref = str(record.get("bisect_ref", ""))
    has_bisect_handoff = (
        isinstance(culprit, str)
        and bool(_HEX40_RE.match(culprit))
        and _is_int_not_bool(followup)
        and followup > 0
        and (("#87" in bisect_ref) or ("#133" in bisect_ref))
    )

    if not (has_clean_alignment or has_bisect_handoff):
        findings.append(
            _finding(
                "JUMP_NO_FIX_OR_BISECT",
                117,
                "Must either show abnormal_launch_count == 0 with aligned raycaster/time telemetry or cite a 40-hex culprit_commit (#87/#133) plus followup_fix_issue.",
            )
        )

    return _result(
        117,
        findings,
        {
            "total_abnormal_launches": total_abnormal,
            "has_clean_alignment": has_clean_alignment,
            "has_bisect_handoff": has_bisect_handoff,
        },
    )


def audit_u2_streaming_submesh_soak(
    record: dict[str, Any],
    diff_text: str | None = None,
) -> dict[str, Any]:
    """Audit #109 U2 iSubMesh < m_numSubMeshInstances 60 Hz cold and warm shader cache soak."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(109, [_finding("SOAK_INVALID_RECORD", 109, "Record must be a dict.")], {})

    if record.get("assert_suppressed") is True:
        findings.append(
            _finding("SOAK_ASSERT_SUPPRESSED", 109, "Suppressing iSubMesh < m_numSubMeshInstances is strictly forbidden.")
        )

    if diff_text is not None and _SUBMESH_REMOVED_RE.search(diff_text):
        findings.append(
            _finding(
                "SOAK_ASSERT_REMOVED_IN_DIFF",
                109,
                "Diff removes or comments out iSubMesh < m_numSubMeshInstances.",
            )
        )

    root_cause = record.get("root_cause_component")
    if root_cause not in _ALLOWED_SOAK_ROOT_CAUSES:
        findings.append(
            _finding(
                "SOAK_MISSING_ROOT_CAUSE",
                109,
                f"root_cause_component {root_cause!r} must be one of {sorted(_ALLOWED_SOAK_ROOT_CAUSES)}.",
            )
        )

    for cache_mode in ("cold_shader_cache", "warm_shader_cache"):
        run = record.get(cache_mode)
        if not isinstance(run, dict):
            findings.append(_finding("SOAK_MISSING_CACHE_RUN", 109, f"Missing {cache_mode} soak run."))
            continue
        if not _is_int_not_bool(run.get("vblank_hz")) or run.get("vblank_hz") != 60:
            findings.append(_finding("SOAK_WRONG_VBLANK_HZ", 109, f"{cache_mode} requires vblank_hz == 60."))
        dur = run.get("duration_seconds")
        if not _is_int_not_bool(dur) or dur < 1800:
            findings.append(_finding("SOAK_TOO_SHORT", 109, f"{cache_mode} requires duration_seconds >= 1800."))
        failures = run.get("assertion_failures")
        if not _is_int_not_bool(failures) or failures != 0:
            findings.append(_finding("SOAK_ASSERTION_FAILURE", 109, f"{cache_mode} must have assertion_failures == 0."))
        saves = run.get("save_load_cycles")
        if not _is_int_not_bool(saves) or saves < 1:
            findings.append(_finding("SOAK_MISSING_SAVE_LOAD", 109, f"{cache_mode} requires save_load_cycles >= 1."))
        regions = run.get("regional_revisions_checked")
        if not _is_int_not_bool(regions) or regions < 1:
            findings.append(
                _finding("SOAK_MISSING_REGIONAL_REVISION", 109, f"{cache_mode} requires regional_revisions_checked >= 1.")
            )

    return _result(109, findings, {"root_cause_component": root_cause})


def audit_vigembus_installer_hygiene(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #624 Windows live-controllers ViGEmBus installer hygiene."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(624, [_finding("VIGEM_INVALID_RECORD", 624, "Record must be a dict.")], {})

    commands = record.get("automated_commands", [])
    if not isinstance(commands, list):
        findings.append(_finding("VIGEM_INVALID_COMMANDS", 624, "automated_commands must be a list of strings."))
        commands = []

    joined = "\n".join(str(cmd) for cmd in commands)
    if _PIP_VGAMEPAD_RE.search(joined):
        findings.append(_finding("VIGEM_FORBIDDEN_PIP_VGAMEPAD", 624, "Automated step must not run pip install vgamepad."))
    if _MSIEXEC_RE.search(joined):
        findings.append(_finding("VIGEM_FORBIDDEN_MSIEXEC", 624, "Automated step must not launch msiexec."))
    if not _SC_QUERY_VIGEM_RE.search(joined):
        findings.append(_finding("VIGEM_MISSING_SC_QUERY", 624, "Pre-flight 'sc query ViGEmBus' check is required."))

    sc_exit = record.get("sc_query_exit_code")
    step_status = record.get("step_status")
    if sc_exit == 1060 and step_status != "blocked_missing_owner_driver":
        findings.append(
            _finding(
                "VIGEM_WRONG_MISSING_DRIVER_STATUS",
                624,
                "When sc query ViGEmBus returns 1060, step_status must be 'blocked_missing_owner_driver'.",
            )
        )

    ev_1040 = record.get("msi_event_1040_count")
    ev_1042 = record.get("msi_event_1042_count")
    if not (_is_int_not_bool(ev_1040) and ev_1040 >= 0 and _is_int_not_bool(ev_1042) and ev_1042 >= 0):
        findings.append(_finding("VIGEM_INVALID_MSI_EVENTS", 624, "msi_event_1040_count and msi_event_1042_count must be ints >= 0."))
    elif ev_1040 != ev_1042:
        findings.append(
            _finding(
                "VIGEM_UNMATCHED_MSI_TRANSACTION",
                624,
                f"MsiInstaller Event ID 1040 ({ev_1040}) does not match Event ID 1042 ({ev_1042}).",
            )
        )

    lingering_procs = record.get("lingering_processes", [])
    if not isinstance(lingering_procs, list):
        findings.append(_finding("VIGEM_INVALID_PROCESSES", 624, "lingering_processes must be a list."))
    else:
        bad_procs = [p for p in lingering_procs if str(p).lower() in ("msiexec.exe", "consent.exe")]
        if bad_procs:
            findings.append(
                _finding("VIGEM_LINGERING_INSTALLER_PROCESS", 624, f"Lingering installer processes found: {', '.join(str(p) for p in bad_procs)}.")
            )

    leftover_dirs = record.get("leftover_vigem_temp_dirs", [])
    if not isinstance(leftover_dirs, list):
        findings.append(_finding("VIGEM_INVALID_TEMP_DIRS", 624, "leftover_vigem_temp_dirs must be a list."))
    elif leftover_dirs:
        findings.append(
            _finding("VIGEM_LEFTOVER_TEMP_DIRS", 624, f"Leftover pip-install-* vigem temp dirs: {len(leftover_dirs)}.")
        )

    return _result(
        624,
        findings,
        {
            "msi_event_1040_count": ev_1040,
            "msi_event_1042_count": ev_1042,
        },
    )


def audit_game_mode_controller_menu_contract(record: dict[str, Any]) -> dict[str, Any]:
    """Audit #167 after-1.0 full-screen Game Mode controller menu contract."""
    findings: list[dict[str, Any]] = []
    if not isinstance(record, dict):
        return _result(167, [_finding("MENU_INVALID_RECORD", 167, "Record must be a dict.")], {})

    milestone = record.get("target_milestone")
    spec_amended = record.get("spec_amended_first") is True
    if milestone == "1.0" and not spec_amended:
        findings.append(
            _finding(
                "MENU_SPEC_WONT_SCOPE_VIOLATION",
                167,
                "SPEC.md lists full-screen Game Mode menu as Won't for 1.0; set target_milestone='After 1.0' or spec_amended_first=True.",
            )
        )
    elif milestone not in ("1.0", "After 1.0"):
        findings.append(
            _finding("MENU_INVALID_MILESTONE", 167, "target_milestone must be 'After 1.0' or '1.0'.")
        )

    modules = record.get("modules", [])
    required_modules = ("gpu/shim/bbport_overlay.cpp", "crates/runtime::pad", "crates/core::saves")
    if not isinstance(modules, list):
        findings.append(_finding("MENU_INVALID_MODULES", 167, "modules must be a list of strings."))
    else:
        mod_set = {str(m) for m in modules}
        missing_mods = [m for m in required_modules if m not in mod_set]
        if missing_mods:
            findings.append(
                _finding("MENU_MISSING_MODULES", 167, f"Missing contract modules: {', '.join(missing_mods)}.")
            )

    caps = record.get("capabilities", [])
    if not isinstance(caps, list):
        findings.append(_finding("MENU_INVALID_CAPABILITIES", 167, "capabilities must be a list of strings."))
        missing_caps = list(_REQUIRED_MENU_CAPABILITIES)
    else:
        cap_set = {str(c) for c in caps}
        missing_caps = [c for c in _REQUIRED_MENU_CAPABILITIES if c not in cap_set]
    if missing_caps:
        findings.append(
            _finding("MENU_MISSING_CAPABILITIES", 167, f"Missing required controller capabilities: {', '.join(missing_caps)}.")
        )

    return _result(
        167,
        findings,
        {
            "target_milestone": milestone,
            "spec_amended_first": spec_amended,
            "missing_capabilities": missing_caps,
        },
    )


def _sample_passing_payload() -> dict[str, Any]:
    return {
        "u2_train_perf": {
            "resolution": "1080p",
            "default_settings": True,
            "frame_stats_env": "BB_FRAME_STATS=1",
            "same_machine": True,
            "harness": "tools/ab.sh",
            "before_avg_fps": 23.0,
            "after_avg_fps": 28.0,
            "before_p1_low_fps": 16.5,
            "after_p1_low_fps": 20.0,
            "baseline_other_chapters_fps": 50.0,
            "after_other_chapters_fps": 49.5,
            "bottleneck": {
                "draw_count": 1200,
                "buffer_or_image_readbacks": 14,
                "cpu_thread_waits": 3,
                "component": "buffer_cache",
            },
        },
        "jump_velocity": {
            "vblank_hz": 30,
            "alignment_verified": True,
            "alignment_source": "BB_READBACKS + crates/runtime::time + buffer_cache.cpp",
            "scenarios": {
                "u1": {
                    "rock_to_rope": {"attempts": 20, "abnormal_launch_count": 0},
                    "box_climb": {"attempts": 20, "abnormal_launch_count": 0},
                },
                "u2": {
                    "rock_to_rope": {"attempts": 20, "abnormal_launch_count": 0},
                    "box_climb": {"attempts": 20, "abnormal_launch_count": 0},
                },
            },
        },
        "submesh_soak": {
            "assert_suppressed": False,
            "root_cause_component": "buffer_cache.cpp",
            "cold_shader_cache": {
                "vblank_hz": 60,
                "duration_seconds": 1800,
                "assertion_failures": 0,
                "save_load_cycles": 2,
                "regional_revisions_checked": 1,
            },
            "warm_shader_cache": {
                "vblank_hz": 60,
                "duration_seconds": 1800,
                "assertion_failures": 0,
                "save_load_cycles": 2,
                "regional_revisions_checked": 1,
            },
        },
        "vigembus_hygiene": {
            "automated_commands": ["sc query ViGEmBus"],
            "sc_query_exit_code": 1060,
            "step_status": "blocked_missing_owner_driver",
            "msi_event_1040_count": 0,
            "msi_event_1042_count": 0,
            "lingering_processes": [],
            "leftover_vigem_temp_dirs": [],
        },
        "controller_menu": {
            "target_milestone": "After 1.0",
            "spec_amended_first": False,
            "modules": [
                "gpu/shim/bbport_overlay.cpp",
                "crates/runtime::pad",
                "crates/core::saves",
            ],
            "capabilities": list(_REQUIRED_MENU_CAPABILITIES),
        },
    }


def audit_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Run all Wave 55 Wave 2 auditors on a structured payload dict."""
    results = [
        audit_u2_jungle_train_perf(payload.get("u2_train_perf", {})),
        audit_steam_deck_jump_velocity(payload.get("jump_velocity", {})),
        audit_u2_streaming_submesh_soak(payload.get("submesh_soak", {}), payload.get("submesh_diff")),
        audit_vigembus_installer_hygiene(payload.get("vigembus_hygiene", {})),
        audit_game_mode_controller_menu_contract(payload.get("controller_menu", {})),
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
    lines = [f"Wave {report['wave']} Neon Wave 2 checker (#{', #'.join(str(i) for i in report['issues'])}): {status}"]
    for item in report["findings"]:
        lines.append(f"- [{item['code']}] (#{item['issue']}) {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 55 Wave 2 U2 train perf, 30 Hz jump velocity, iSubMesh soak, ViGEmBus hygiene, and pad menu."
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
