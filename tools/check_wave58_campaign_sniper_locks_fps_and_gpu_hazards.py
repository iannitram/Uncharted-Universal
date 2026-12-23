# Teaching guide — What it does: Audits Wave 58 Wave 4 campaign/GPU/pacing contracts for U2 monastery sniper gate hold (#430), GPU modified ranges and flip lock order (#112), M3 readback gates and U1 ch.3 frame pacing (#111), U2 jungle glitch-fix FPS scoping (#157), U-BLACKPIX particle blend and unfilled buffer guards (#130), U2 flashlight/torch projection (#154), and U3 Sully vertex NaN/fetch guards (#160).
# How it fits: Pure Python 3 stdlib auditor with CI-safe non-strict report mode and strict synthetic-fixture gate mode.
# What to read next: tests/test_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py and docs/wave58-campaign-soak-acceptance-and-platform-hygiene-plan.md.
#
# License: GPL-2.0-only
"""Wave 58 Wave 4 auditor for #430, #112, #111, #157, #130, #154, and #160."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 58
ISSUES = [430, 112, 111, 157, 130, 154, 160]
CHECKER_ISSUES = ISSUES

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile(r"CUSA\d{5}")
_PEER_430_COMMITS = ("e8d4a6b", "fc5be37", "f0458df", "76781d2")
_HARDCODED_BYTES_RE = re.compile(
    r"(?:0x[0-9a-fA-F]{2}\s*,\s*){4,}0x[0-9a-fA-F]{2}"
)
_FPS_DELTA_RE = re.compile(r"fps_delta_budget(?:\s*:\s*\w+)?\s*[:=]\s*(\d+)")
_READBACK_GATES = ("BB_READBACK_SMALL_GATE", "BB_COPY64_EOP_READBACK")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _read_dir_sources(directory: Path, suffixes: tuple[str, ...] = (".h", ".hpp", ".cpp", ".cc")) -> str:
    if not directory.is_dir():
        return ""
    parts: list[str] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix in suffixes:
            text = _read_text(path)
            if text:
                parts.append(text)
    return "\n".join(parts)


def _finding(
    code: str,
    issue: int,
    rel_path: str,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "severity": severity,
        "file": rel_path,
        "message": message,
    }


def _check_result(
    issue: int,
    findings: list[dict[str, Any]],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "issue": issue,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details or {},
    }


def check_430_u2_monastery_sniper_gate_hold_hook(root: Path) -> dict[str, Any]:
    """Audit #430 U2 monastery sniper gate-hold hook and GPL-2.0 peer adoption provenance."""
    findings: list[dict[str, Any]] = []

    peers_rel = "PEERS.md"
    hook_rel = "crates/runtime/src/hooks/u2_monastery_sniper.rs"
    peers = _read_text(root / peers_rel) or ""
    hook = _read_text(root / hook_rel) or ""

    missing_commits = [sha for sha in _PEER_430_COMMITS if sha not in peers]
    if not peers or missing_commits or "GPL-2.0" not in peers or _FORBIDDEN_LICENSE in peers:
        detail_parts: list[str] = []
        if not peers:
            detail_parts.append(f"missing {peers_rel}")
        if missing_commits:
            detail_parts.append(f"missing commit(s): {', '.join(missing_commits)}")
        if peers and "GPL-2.0" not in peers:
            detail_parts.append("missing GPL-2.0 license note")
        if _FORBIDDEN_LICENSE in peers:
            detail_parts.append("forbidden later GPL license marker present")
        findings.append(
            _finding(
                "U2_MONASTERY_PEER_PROVENANCE_MISSING",
                430,
                peers_rel,
                f"U2 monastery peer adoption record incomplete: {'; '.join(detail_parts)}.",
            )
        )

    has_npc_count = any(
        tok in hook for tok in ("live_npc_count", "LiveNpcCount", "count_live_npcs")
    )
    has_sniper_guard = any(
        tok in hook for tok in ("bridge_sniper_guard", "sniper_spawn_guard", "monastery_gate_hold")
    )
    if not hook or not has_npc_count or not has_sniper_guard:
        missing_parts: list[str] = []
        if not hook:
            missing_parts.append(f"missing {hook_rel}")
        else:
            if not has_npc_count:
                missing_parts.append("live-NPC count before tunnel gate close")
            if not has_sniper_guard:
                missing_parts.append("bridge-side sniper spawn guard")
        findings.append(
            _finding(
                "U2_MONASTERY_GATE_HOLD_HOOK_MISSING",
                430,
                hook_rel,
                f"U2 monastery gate-hold hook gap: {', '.join(missing_parts)}.",
            )
        )

    if hook and (
        "hardcoded_game_bytes" in hook
        or _HARDCODED_BYTES_RE.search(hook) is not None
        or _TITLE_ID_RE.search(hook) is not None
    ):
        findings.append(
            _finding(
                "U2_MONASTERY_HARDCODED_GAME_BYTES",
                430,
                hook_rel,
                "Hook contains hardcoded game byte sequence or literal title ID.",
            )
        )

    return _check_result(430, findings)


def check_112_u2_gpu_modified_ranges_and_flip_lock_order(root: Path) -> dict[str, Any]:
    """Audit #112 gpu_modified_ranges contract and flip-wait lock-order deadlock guards."""
    findings: list[dict[str, Any]] = []

    bc_h_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.h"
    bc_cpp_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    liv_rel = "gpu/shadps4/video_core/amdgpu/liverpool.cpp"
    gate_shim_rel = "gpu/shim/landing_gate.h"
    gate_vc_rel = "gpu/shadps4/video_core/landing_gate.h"

    bc_h = _read_text(root / bc_h_rel) or ""
    bc_cpp = _read_text(root / bc_cpp_rel) or ""
    liv = _read_text(root / liv_rel) or ""
    gate = _read_text(root / gate_shim_rel) or _read_text(root / gate_vc_rel) or ""

    bc_blob = bc_h + "\n" + bc_cpp
    missing_contract: list[str] = []
    if not bc_h:
        missing_contract.append(f"missing {bc_h_rel}")
    if not bc_cpp:
        missing_contract.append(f"missing {bc_cpp_rel}")
    if "gpu_modified_ranges" not in bc_blob:
        missing_contract.append("gpu_modified_ranges")
    if "IsRegionGpuModified" not in bc_blob:
        missing_contract.append("IsRegionGpuModified")
    if missing_contract:
        findings.append(
            _finding(
                "GPU_MODIFIED_RANGES_CONTRACT_MISSING",
                112,
                bc_cpp_rel,
                f"Buffer cache modified-range contract missing: {', '.join(missing_contract)}.",
            )
        )

    combined = "\n".join((bc_blob, liv, gate))
    has_deadlock_pattern = any(
        tok in combined
        for tok in (
            "lock_order_inversion",
            "wait_for_flip_under_cache_lock",
            "flip_mutex_before_cache_mutex",
        )
    )
    has_lock_order_guard = any(
        tok in combined
        for tok in (
            "lock_order",
            "std::scoped_lock",
            "release_before_wait",
            "flip_wait_timeout",
            "deferred_flip",
        )
    )
    if not liv or not gate or has_deadlock_pattern or not has_lock_order_guard:
        problems: list[str] = []
        if not liv:
            problems.append(f"missing {liv_rel}")
        if not gate:
            problems.append(f"missing {gate_shim_rel} (or {gate_vc_rel})")
        if has_deadlock_pattern:
            problems.append("unsafe lock-order inversion / flip-wait under cache lock")
        if not has_lock_order_guard:
            problems.append("missing explicit lock-order / flip-wait deadlock guard")
        findings.append(
            _finding(
                "GPU_FLIP_LOCK_ORDER_DEADLOCK_HAZARD",
                112,
                liv_rel,
                f"Flip/buffer-cache lock-order hazard: {'; '.join(problems)}.",
            )
        )

    return _check_result(112, findings)


def check_111_m3_readback_gates_and_u1_ch3_frame_pacing(root: Path) -> dict[str, Any]:
    """Audit #111 landed U3 readback gates (dca99bb) and U1 ch.3 / U3 ch.2-3 frame pacing."""
    findings: list[dict[str, Any]] = []

    run_env_rel = "crates/core/src/run_env.rs"
    rast_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    time_rel = "crates/runtime/src/time.rs"

    run_env = _read_text(root / run_env_rel) or ""
    rast = _read_text(root / rast_rel) or ""
    time_rs = _read_text(root / time_rel) or ""

    missing_gates: list[str] = []
    if not run_env:
        missing_gates.append(f"missing {run_env_rel}")
    if not rast:
        missing_gates.append(f"missing {rast_rel}")
    env_rast_blob = run_env + "\n" + rast
    for gate in _READBACK_GATES:
        if gate not in env_rast_blob:
            missing_gates.append(gate)
    if missing_gates:
        findings.append(
            _finding(
                "M3_READBACK_GATE_MISSING_OR_REGRESSED",
                111,
                run_env_rel,
                f"Landed readback gate(s) from dca99bb missing or regressed: {', '.join(missing_gates)}.",
            )
        )

    dup_gates: list[str] = []
    for gate in _READBACK_GATES:
        decl_hits = len(re.findall(rf"pub\s+const\s+\w*{gate}\w*\s*:", run_env))
        if decl_hits > 1:
            dup_gates.append(f"{gate} ({decl_hits} defs)")
    if dup_gates:
        findings.append(
            _finding(
                "M3_READBACK_GATE_DUPLICATED",
                111,
                run_env_rel,
                f"Duplicate readback gate definition(s): {', '.join(dup_gates)}.",
            )
        )

    pacing_blob = time_rs + "\n" + run_env + "\n" + rast
    has_mailbox = "Mailbox" in pacing_blob or "MAILBOX" in pacing_blob
    has_fifo = "FIFO" in pacing_blob or "Fifo" in pacing_blob
    has_hz = ("30" in pacing_blob and "60" in pacing_blob) or "timestep_pacing" in pacing_blob
    delta_match = _FPS_DELTA_RE.search(pacing_blob)
    budget_ok = delta_match is not None and int(delta_match.group(1)) <= 5
    if not time_rs or not has_mailbox or not has_fifo or not has_hz or not budget_ok:
        gaps: list[str] = []
        if not time_rs:
            gaps.append(f"missing {time_rel}")
        if not has_mailbox:
            gaps.append("Mailbox present mode guard")
        if not has_fifo:
            gaps.append("FIFO present mode guard")
        if not has_hz:
            gaps.append("30/60 Hz timestep guard")
        if delta_match is None:
            gaps.append("fps_delta_budget <= 5 declaration")
        elif int(delta_match.group(1)) > 5:
            gaps.append(f"fps_delta_budget={delta_match.group(1)} exceeds 5 FPS")
        findings.append(
            _finding(
                "U1_CH3_FRAME_PACING_GUARD_MISSING",
                111,
                time_rel,
                f"Frame pacing guard issue(s): {', '.join(gaps)}.",
            )
        )

    return _check_result(111, findings)


def check_157_u2_jungle_glitch_fix_fps_cost_and_scoping(root: Path) -> dict[str, Any]:
    """Audit #157 U2 jungle ch.2 glitch-fix location-scoped recipe gating and BB_FRAME_STATS."""
    findings: list[dict[str, Any]] = []

    run_env_rel = "crates/core/src/run_env.rs"
    recipe_rel = "crates/core/src/recipe.rs"
    run_env = _read_text(root / run_env_rel) or ""
    recipe = _read_text(root / recipe_rel) or ""
    vc_blob = _read_dir_sources(root / "gpu/shadps4/video_core")
    blob = "\n".join((run_env, recipe, vc_blob))

    unconditional_global = any(
        tok in blob
        for tok in (
            "u2_glitch_fix_global_default = true",
            "UNCONDITIONAL_U2_GLITCH_FIX",
            "BB_U2_GLITCH_FIX_DEFAULT=1",
        )
    )
    has_scoped_gate = any(
        tok in blob
        for tok in ("location_scope", "recipe_gate", "jungle_ch2", "chapter_2_scope")
    )
    if not recipe or unconditional_global or not has_scoped_gate:
        problems: list[str] = []
        if not recipe:
            problems.append(f"missing {recipe_rel}")
        if unconditional_global:
            problems.append("unconditional global glitch-fix enable risks 50%+ FPS loss")
        if not has_scoped_gate:
            problems.append("missing location-scoped recipe gating for jungle ch.2")
        findings.append(
            _finding(
                "U2_JUNGLE_GLITCH_FIX_GLOBAL_FPS_HAZARD",
                157,
                recipe_rel,
                f"U2 jungle glitch-fix scoping issue: {'; '.join(problems)}.",
            )
        )

    if "BB_FRAME_STATS" not in blob:
        findings.append(
            _finding(
                "U2_JUNGLE_GLITCH_FIX_MISSING_FRAME_STATS",
                157,
                run_env_rel,
                "Missing BB_FRAME_STATS profiling hook integration for U2 glitch-fix cost tracking.",
            )
        )

    return _check_result(157, findings)


def check_130_blackpix_particle_blend_and_unfilled_buffer_guard(root: Path) -> dict[str, Any]:
    """Audit #130 U-BLACKPIX particle blend format and unfilled post-process buffer guards."""
    findings: list[dict[str, Any]] = []

    vk_rel = "gpu/shadps4/video_core/renderer_vulkan"
    tex_rel = "gpu/shadps4/video_core/texture_cache"
    vk_blob = _read_dir_sources(root / vk_rel)
    tex_blob = _read_dir_sources(root / tex_rel)

    has_blend_guard = any(
        tok in vk_blob
        for tok in ("blend_format_guard", "particle_blend_guard", "attachment_format_check")
    )
    if not vk_blob or not has_blend_guard or "disable_particle_blend_guard" in vk_blob:
        findings.append(
            _finding(
                "BLACKPIX_PARTICLE_BLEND_GUARD_MISSING",
                130,
                vk_rel,
                "Missing or disabled particle blend / attachment format state guard for U-BLACKPIX.",
            )
        )

    has_buffer_guard = any(
        tok in tex_blob
        for tok in (
            "zero_init_unfilled",
            "clear_unfilled",
            "post_process_barrier",
            "readback_barrier",
        )
    )
    if not tex_blob or not has_buffer_guard or "skip_unfilled_barrier" in tex_blob:
        findings.append(
            _finding(
                "BLACKPIX_UNFILLED_BUFFER_GUARD_MISSING",
                130,
                tex_rel,
                "Missing or skipped unfilled post-process/readback buffer zero-init or barrier guard.",
            )
        )

    return _check_result(130, findings)


def check_154_u2_flashlight_and_torch_surface_projection(root: Path) -> dict[str, Any]:
    """Audit #154 U2 ch.2/ch.4 projective spotlight and torch shadow/cookie texture guards."""
    findings: list[dict[str, Any]] = []

    vc_rel = "gpu/shadps4/video_core"
    vc_blob = _read_dir_sources(root / vc_rel)

    has_projection_guard = any(
        tok in vc_blob
        for tok in (
            "cookie_texture_guard",
            "shadow_cookie_binding",
            "projective_light_guard",
            "torch_projection_guard",
        )
    )
    has_drop_hazard = any(
        tok in vc_blob for tok in ("drop_cookie_binding", "skip_torch_projection")
    )
    if not vc_blob or not has_projection_guard or has_drop_hazard:
        findings.append(
            _finding(
                "U2_FLASHLIGHT_PROJECTION_GUARD_MISSING",
                154,
                vc_rel,
                "Missing or bypassed flashlight/torch shadow-cookie projection binding guard.",
            )
        )

    return _check_result(154, findings)


def check_160_u3_sully_vertex_explosion_nan_and_fetch_guard(root: Path) -> dict[str, Any]:
    """Audit #160 U3 Sully follow mission vertex NaN/Inf sanitization and stale VB guards."""
    findings: list[dict[str, Any]] = []

    vc_rel = "gpu/shadps4/video_core"
    vc_blob = _read_dir_sources(root / vc_rel)

    has_nan_guard = any(
        tok in vc_blob
        for tok in ("sanitize_nan_position", "nan_position_guard", "clamp_inf_vertex")
    )
    if not vc_blob or not has_nan_guard or "disable_nan_sanitization" in vc_blob:
        findings.append(
            _finding(
                "U3_SULLY_VERTEX_NAN_SANITIZATION_MISSING",
                160,
                vc_rel,
                "Missing or disabled vertex-shader NaN/Inf position sanitization guard.",
            )
        )

    has_vb_guard = any(
        tok in vc_blob
        for tok in ("invalidate_stale_vb", "stale_vb_guard", "vertex_fetch_bounds_guard")
    )
    if not vc_blob or not has_vb_guard or "skip_stale_vb_invalidation" in vc_blob:
        findings.append(
            _finding(
                "U3_SULLY_STALE_VB_INVALIDATION_MISSING",
                160,
                vc_rel,
                "Missing or skipped stale vertex-buffer invalidation / fetch bounds guard.",
            )
        )

    return _check_result(160, findings)


def run_audit(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 58 Wave 4 checks against repo_root and return structured JSON report."""
    checks = [
        check_430_u2_monastery_sniper_gate_hold_hook(repo_root),
        check_112_u2_gpu_modified_ranges_and_flip_lock_order(repo_root),
        check_111_m3_readback_gates_and_u1_ch3_frame_pacing(repo_root),
        check_157_u2_jungle_glitch_fix_fps_cost_and_scoping(repo_root),
        check_130_blackpix_particle_blend_and_unfilled_buffer_guard(repo_root),
        check_154_u2_flashlight_and_torch_surface_projection(repo_root),
        check_160_u3_sully_vertex_explosion_nan_and_fetch_guard(repo_root),
    ]
    finding_count = sum(c["finding_count"] for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(repo_root),
        "passed": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} Wave 4 Audit ({report['repo_root']}): "
        f"{'PASS' if report['passed'] else 'FINDINGS'} ({report['finding_count']} finding(s))"
    ]
    for chk in report["checks"]:
        status = "OK" if chk["passed"] else f"{chk['finding_count']} finding(s)"
        lines.append(f"  #{chk['issue']}: {status}")
        for f in chk["findings"]:
            lines.append(f"    - [{f['code']}] {f['file']}: {f['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 58 Wave 4 auditor (#430, #112, #111, #157, #130, #154, #160)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict", action="store_true", help="Exit 1 when any finding is present."
    )
    args = parser.parse_args(argv)

    report = run_audit(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
