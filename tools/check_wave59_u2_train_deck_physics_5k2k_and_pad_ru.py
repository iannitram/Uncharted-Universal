# Teaching guide — What it does: Audits Wave 59 Wave 2 contracts for U2 train perf, Deck 30 Hz physics, iSubMesh soak, 5K2K parity, ViGEmBus hygiene, Game Mode menu boundary, and Russian overlay.
# How it fits: Invoked standalone or via ci_unittest.py to validate issues 115, 117, 109, 158, 624, 167, and 70 with JSON output and optional --strict gating.
# What to read next: tests/test_wave59_u2_train_deck_physics_5k2k_and_pad_ru.py and docs/wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md
#
# License: GPL-2.0-only
"""Static Wave 59 Wave 2 checker for Uncharted-Universal."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
WAVE = 59
CHECKER_NAME = "check_wave59_u2_train_deck_physics_5k2k_and_pad_ru"
ISSUES = [115, 117, 109, 158, 624, 167, 70]
CHECKER_ISSUES = ISSUES

_FORMAT_SPEC_RE = re.compile(r"%(?:[-+ #0]*\d*(?:\.\d+)?[diuoxXfFeEgGcsp])")
_RU_TARGET_LITERALS = (
    "Sharpening (RCAS)",
    "Live resolution changes",
    "Apply and restart the game",
    "FPS counter in the corner",
    "Output resolution",
)
_BARE_WIDGET_RE = re.compile(
    r'ImGui::(?:Checkbox|Text|Button|BeginCombo)\s*\(\s*"((?:\\.|[^"\\])*)"'
)
_T_CALL_RE = re.compile(
    r'\bT\s*\(\s*"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\)'
)
_ID_WIDGET_T_RE = re.compile(
    r'ImGui::(?:Checkbox|BeginCombo)\s*\(\s*T\s*\(\s*"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\)'
)
_SUPPRESS_ISUBMESH_TOKENS = (
    "suppress_isubmesh_assert",
    "ignore_submesh_assert",
    "skip_isubmesh_check",
)
_VIGEMBUS_HAZARD_RE = re.compile(
    r"pip\s+install\s+vgamepad|msiexec[^\n]*vigembus|vigembus_[^\s\"']*\.msi",
    re.IGNORECASE,
)


def _read_text(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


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


def _audit_issue_115(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    soak_path = "tools/soak.sh"
    ab_path = "tools/ab.sh"
    soak_text = _read_text(repo_root / soak_path)
    ab_text = _read_text(repo_root / ab_path)

    metric_tokens = ("1%_low", "p99", "avg_fps")
    soak_ok = (
        soak_text is not None
        and "BB_FRAME_STATS" in soak_text
        and any(tok in soak_text.lower() for tok in metric_tokens)
    )
    ab_ok = (
        ab_text is not None
        and "BB_FRAME_STATS" in ab_text
        and any(tok in ab_text.lower() for tok in metric_tokens)
    )
    if not (soak_ok and ab_ok):
        missing: List[str] = []
        if not soak_ok:
            missing.append(soak_path)
        if not ab_ok:
            missing.append(ab_path)
        findings.append(
            _finding(
                "U2_TRAIN_SOAK_OR_AB_HARNESS_MISSING",
                115,
                "tools/soak.sh and tools/ab.sh must exist and reference BB_FRAME_STATS plus 1%_low/p99/avg_fps metrics.",
                missing[0],
                {"missing_or_incomplete": missing},
            )
        )

    prof_targets = (
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "crates/runtime/src/thread.rs",
    )
    prof_markers = ("train_perf", "bb_frame_stats", "draw_stall", "readback_stall", "cpu_wait")
    bad_prof: List[str] = []
    legacy_refs: List[str] = []
    for rel in prof_targets:
        text = _read_text(repo_root / rel)
        if text is None:
            bad_prof.append(rel)
            continue
        low = text.lower()
        if not any(m in low for m in prof_markers):
            bad_prof.append(rel)
        if "src/runtime_thread.c" in text:
            legacy_refs.append(rel)
    if bad_prof or legacy_refs:
        findings.append(
            _finding(
                "U2_TRAIN_DRAW_READBACK_PROFILING_MISSING",
                115,
                "buffer_cache.cpp, vk_rasterizer.cpp, and thread.rs must expose draw/readback/CPU-wait profiling without referencing src/runtime_thread.c.",
                (bad_prof or legacy_refs)[0],
                {"missing_instrumentation": bad_prof, "legacy_thread_refs": legacy_refs},
            )
        )

    combined_harness = f"{soak_text or ''}\n{ab_text or ''}"
    if not re.search(r"(?:>=\s*20%|\b20%|\b1\.20\b)", combined_harness):
        findings.append(
            _finding(
                "U2_TRAIN_REGRESSION_BUDGET_MISSING",
                115,
                "U2 train soak/AB harness must document or enforce the >= 20% (1.20) average FPS gain gate over baseline.",
                soak_path,
            )
        )
    return findings


def _audit_issue_117(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    time_rel = "crates/runtime/src/time.rs"
    run_env_rel = "crates/core/src/run_env.rs"
    buf_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    rast_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"

    time_text = _read_text(repo_root / time_rel)
    time_low = (time_text or "").lower()
    has_30hz = any(tok in time_low for tok in ("30hz", "30_hz", "vblank_30"))
    has_clamp = any(tok in time_low for tok in ("clamp", "fixed_step", "delta_time"))
    if time_text is None or not (has_30hz and has_clamp):
        findings.append(
            _finding(
                "DECK30_PHYSICS_TIMESTEP_CLAMP_MISSING",
                117,
                "crates/runtime/src/time.rs must include a 30 Hz jump/climb delta-time clamp or fixed-step guard.",
                time_rel,
            )
        )

    run_env_text = _read_text(repo_root / run_env_rel)
    buf_text = _read_text(repo_root / buf_rel) or ""
    rast_text = _read_text(repo_root / rast_rel) or ""
    gpu_low = f"{buf_text}\n{rast_text}".lower()

    has_run_env_rb = run_env_text is not None and "BB_READBACKS" in run_env_text
    has_raycaster = "raycaster" in gpu_low or "raycast" in gpu_low
    has_rb_sync = "bb_readbacks" in gpu_low or "readback_sync" in gpu_low
    legacy_time = (
        "src/runtime_time.c" in (time_text or "")
        or "src/runtime_time.c" in (run_env_text or "")
    )
    if not (has_run_env_rb and has_raycaster and has_rb_sync) or legacy_time:
        findings.append(
            _finding(
                "DECK30_RAYCASTER_READBACK_SYNC_MISSING",
                117,
                "run_env.rs and buffer_cache/vk_rasterizer must coordinate BB_READBACKS raycaster ordering at 30 Hz without src/runtime_time.c.",
                run_env_rel,
                {
                    "has_run_env_bb_readbacks": has_run_env_rb,
                    "has_raycaster_marker": has_raycaster,
                    "has_readback_sync": has_rb_sync,
                    "legacy_runtime_time_ref": legacy_time,
                },
            )
        )
    return findings


def _audit_issue_109(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    mem_rel = "crates/runtime/src/memory.rs"
    loader_rel = "crates/runtime/src/loader.rs"
    buf_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"

    mem_text = _read_text(repo_root / mem_rel)
    loader_text = _read_text(repo_root / loader_rel)
    buf_text = _read_text(repo_root / buf_rel)

    suppressed: List[str] = []
    for rel, text in ((mem_rel, mem_text), (loader_rel, loader_text), (buf_rel, buf_text)):
        if text is None:
            continue
        low = text.lower()
        if any(tok in low for tok in _SUPPRESS_ISUBMESH_TOKENS):
            suppressed.append(rel)
    if suppressed:
        findings.append(
            _finding(
                "U2_ISUBMESH_ASSERT_SUPPRESSED",
                109,
                "iSubMesh assertion suppression tokens are forbidden; fix the underlying ownership/sync violation instead.",
                suppressed[0],
                {"files": suppressed},
            )
        )

    combined = f"{mem_text or ''}\n{buf_text or ''}".lower()
    has_files = mem_text is not None and buf_text is not None
    has_eop = "eop" in combined
    has_lifetime = "lifetime" in combined
    has_sync = "raycaster" in combined or "copy_sync" in combined
    has_soak = any(tok in combined for tok in ("30m_soak", "30_min_soak", "cold_warm_shader_cache"))
    if not (has_files and has_eop and has_lifetime and has_sync and has_soak):
        findings.append(
            _finding(
                "U2_STREAMING_EOP_LIFETIME_DIAG_MISSING",
                109,
                "memory.rs and buffer_cache.cpp must carry bounded lifetime, EOP timing, raycaster copy sync, and 30m_soak/cold_warm_shader_cache markers.",
                mem_rel,
                {
                    "has_files": has_files,
                    "has_eop": has_eop,
                    "has_lifetime": has_lifetime,
                    "has_sync": has_sync,
                    "has_soak": has_soak,
                },
            )
        )
    return findings


def _audit_issue_158(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    settings_rel = "app/src/vm/settings.rs"
    render_rel = "crates/core/src/render_size.rs"
    overlay_rel = "gpu/shim/bbport_overlay.cpp"

    settings_text = _read_text(repo_root / settings_rel)
    render_text = _read_text(repo_root / render_rel)
    overlay_text = _read_text(repo_root / overlay_rel)

    settings_ok = (
        settings_text is not None
        and "RESOLUTIONS" in settings_text
        and "5120x2160" in settings_text
    )
    cap_re = re.compile(r"cap_3200x1800|max_width\s*=\s*3200|min\s*\(\s*width\s*,\s*3200\s*\)", re.IGNORECASE)
    render_ok = (
        render_text is not None
        and "5120x2160" in render_text
        and ("BB_RESOLUTION" in render_text or "BB_GAME_RES" in render_text)
        and cap_re.search(render_text) is None
    )
    if not (settings_ok and render_ok):
        findings.append(
            _finding(
                "ULTRAWIDE_5K2K_UI_OR_CORE_MISSING",
                158,
                "app/src/vm/settings.rs (RESOLUTIONS) and crates/core/src/render_size.rs must support 5120x2160 without capping at 3200x1800.",
                settings_rel if not settings_ok else render_rel,
                {"settings_ok": settings_ok, "render_size_ok": render_ok},
            )
        )

    if overlay_text is None or "5120x2160" not in overlay_text:
        findings.append(
            _finding(
                "ULTRAWIDE_5K2K_OVERLAY_MISMATCH",
                158,
                "gpu/shim/bbport_overlay.cpp must include 5120x2160 in its in-game resolution table.",
                overlay_rel,
            )
        )
    return findings


def _audit_issue_624(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    scan_dirs = ("tools", "scripts", "crates")
    hazards: List[str] = []
    for sub in scan_dirs:
        base = repo_root / sub
        if not base.is_dir():
            continue
        for file_path in sorted(base.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.name.startswith("check_wave59_"):
                continue
            if file_path.suffix.lower() not in {".py", ".ps1", ".sh", ".rs", ".cmd", ".bat", ".toml"}:
                continue
            text = _read_text(file_path)
            if text is None:
                continue
            if _VIGEMBUS_HAZARD_RE.search(text):
                hazards.append(file_path.relative_to(repo_root).as_posix())
    if hazards:
        findings.append(
            _finding(
                "VIGEMBUS_AUTO_DRIVER_INSTALL_HAZARD",
                624,
                "Controller test harnesses must not auto-run pip install vgamepad or unattended ViGEmBus MSI installers.",
                hazards[0],
                {"files": hazards},
            )
        )

    doc_rel = "docs/windows-testing.md"
    ps1_rel = "tools/check_vigembus_hygiene.ps1"
    doc_text = _read_text(repo_root / doc_rel)
    ps1_text = _read_text(repo_root / ps1_rel)
    combined = f"{doc_text or ''}\n{ps1_text or ''}"
    required_tokens = (
        "sc query ViGEmBus",
        "1060",
        "MsiInstaller",
        "1040",
        "1042",
        "consent.exe",
        "msiexec.exe",
    )
    missing_tokens = [tok for tok in required_tokens if tok not in combined]
    if (doc_text is None and ps1_text is None) or missing_tokens:
        findings.append(
            _finding(
                "VIGEMBUS_PRECHECK_OR_MSI_AUDIT_MISSING",
                624,
                "docs/windows-testing.md or tools/check_vigembus_hygiene.ps1 must enforce sc query ViGEmBus (1060) and MsiInstaller 1040/1042 + consent.exe/msiexec.exe checks.",
                doc_rel,
                {"missing_tokens": missing_tokens},
            )
        )
    return findings


def _audit_issue_167(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    spec_rel = "SPEC.md"
    overlay_rel = "gpu/shim/bbport_overlay.cpp"
    pad_rel = "crates/runtime/src/pad.rs"
    saves_rel = "crates/core/src/saves.rs"

    spec_text = _read_text(repo_root / spec_rel)
    overlay_text = _read_text(repo_root / overlay_rel)
    spec_ok = (
        spec_text is not None
        and "after-1.0" in spec_text.lower()
        and "game mode" in spec_text.lower()
    )
    nav_ok = overlay_text is not None and "ImGuiConfigFlags_NavEnableGamepad" in overlay_text
    if not (spec_ok and nav_ok):
        findings.append(
            _finding(
                "GAMEMODE_MENU_SPEC_BOUNDARY_DRIFT",
                167,
                "SPEC.md must document the after-1.0 Game Mode menu boundary and bbport_overlay.cpp must keep ImGuiConfigFlags_NavEnableGamepad enabled.",
                spec_rel if not spec_ok else overlay_rel,
                {"spec_ok": spec_ok, "nav_enable_gamepad_ok": nav_ok},
            )
        )

    pad_text = _read_text(repo_root / pad_rel)
    saves_text = _read_text(repo_root / saves_rel)
    pad_ok = pad_text is not None and any(
        tok in pad_text.lower() for tok in ("gyro", "dualsense", "l3+r3")
    )
    saves_ok = saves_text is not None and any(
        tok in saves_text.lower() for tok in ("save_relay", "game_switch", "exit_code")
    )
    if not (pad_ok and saves_ok):
        findings.append(
            _finding(
                "GAMEMODE_SWITCH_EXIT_CONTRACT_MISSING",
                167,
                "pad.rs and saves.rs must document/expose the gyro/DualSense/L3+R3 and save_relay/game_switch/exit_code hook boundary.",
                pad_rel if not pad_ok else saves_rel,
                {"pad_ok": pad_ok, "saves_ok": saves_ok},
            )
        )
    return findings


def _audit_issue_70(repo_root: Path) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    overlay_rel = "gpu/shim/bbport_overlay.cpp"
    text = _read_text(repo_root / overlay_rel)
    if text is None:
        findings.append(
            _finding(
                "OVERLAY_RU_WRAPPER_MISSING",
                70,
                "gpu/shim/bbport_overlay.cpp is missing; cannot verify Russian BB_LANGUAGE=8 overlay wrapper.",
                overlay_rel,
            )
        )
        return findings

    has_wrapper = bool(
        re.search(r"\bT\s*\(\s*const\s+char\s*\*\s*en\s*,\s*const\s+char\s*\*\s*ru\s*\)", text)
    )
    has_lang_8 = "BB_LANGUAGE" in text and '"8"' in text
    has_cyrillic = "GetGlyphRangesCyrillic" in text or "cyrillic" in text.lower()
    if not (has_wrapper and has_lang_8 and has_cyrillic):
        findings.append(
            _finding(
                "OVERLAY_RU_WRAPPER_MISSING",
                70,
                "bbport_overlay.cpp must define T(const char* en, const char* ru) checking BB_LANGUAGE == \"8\" with Cyrillic glyph range loaded.",
                overlay_rel,
                {
                    "has_wrapper": has_wrapper,
                    "has_lang_8": has_lang_8,
                    "has_cyrillic": has_cyrillic,
                },
            )
        )

    bare_hits: List[str] = []
    for match in _BARE_WIDGET_RE.finditer(text):
        lit = match.group(1)
        if lit in _RU_TARGET_LITERALS:
            bare_hits.append(lit)

    missing_widget_ids: List[str] = []
    for match in _ID_WIDGET_T_RE.finditer(text):
        en_text, ru_text = match.group(1), match.group(2)
        if "###" not in en_text or "###" not in ru_text:
            missing_widget_ids.append(en_text)

    spec_mismatches: List[Dict[str, Any]] = []
    for match in _T_CALL_RE.finditer(text):
        en_text, ru_text = match.group(1), match.group(2)
        en_specs = _FORMAT_SPEC_RE.findall(en_text)
        ru_specs = _FORMAT_SPEC_RE.findall(ru_text)
        if en_specs != ru_specs:
            spec_mismatches.append({"en": en_specs, "ru": ru_specs})

    if bare_hits or missing_widget_ids or spec_mismatches:
        findings.append(
            _finding(
                "OVERLAY_RU_UNTRANSLATED_LITERALS",
                70,
                "Found untranslated ImGui literals, missing ### widget IDs, or mismatched % format specifiers in T(en, ru) calls.",
                overlay_rel,
                {
                    "bare_literals": bare_hits,
                    "missing_widget_ids": missing_widget_ids,
                    "format_spec_mismatches": spec_mismatches,
                },
            )
        )
    return findings


def run_audit(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root)
    findings: List[Dict[str, Any]] = []
    findings.extend(_audit_issue_115(root))
    findings.extend(_audit_issue_117(root))
    findings.extend(_audit_issue_109(root))
    findings.extend(_audit_issue_158(root))
    findings.extend(_audit_issue_624(root))
    findings.extend(_audit_issue_167(root))
    findings.extend(_audit_issue_70(root))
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
        description="Audit Wave 59 Wave 2 contracts (U2 train, Deck 30 Hz, iSubMesh, 5K2K, ViGEmBus, Game Mode, RU overlay)."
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
