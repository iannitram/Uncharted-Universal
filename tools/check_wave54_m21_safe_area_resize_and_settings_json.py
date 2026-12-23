# Teaching guide — What it does: Audits M21b GPU safe-area HUD anchoring, M21e live resize/Pixel Fold restart prompts, 5120x2160 5K2K support, and 4-way settings.json atomic consolidation.
# How it fits: Pure stdlib Wave 54 (Train 24, Wave 3) read-only checker covering issues #433, #436, #158, and #921 under GPL-2.0-only.
# What to read next: tests/test_wave54_m21_safe_area_resize_and_settings_json.py and docs/wave54-benchmark-autotune-m21-and-settings-plan.md.
"""Wave 54 checker for #433 (M21b safe area), #436 (M21e resize), #158 (5K2K), and #921 (settings.json)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 54
ISSUES = [433, 436, 158, 921]
CHECKER_ISSUES = ISSUES

_PIXEL_FOLD_SIZES = frozenset({(2092, 1080), (2208, 1840)})
_DEFAULT_TARGET_ASPECT = 16.0 / 9.0


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_positive_finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    val = float(value)
    return math.isfinite(val) and val > 0.0


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(
    code: str,
    issue: int,
    path: str,
    message: str,
    severity: str = "warn",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def compute_safe_area_hud_rect(
    surface_w: int,
    surface_h: int,
    target_aspect: float = _DEFAULT_TARGET_ASPECT,
) -> dict[str, Any]:
    """Compute centered integer HUD safe-area rect preserving target_aspect with zero stretch."""
    if not _is_positive_int(surface_w) or not _is_positive_int(surface_h):
        raise ValueError("surface_w and surface_h must be positive ints (not bool).")
    if not _is_positive_finite_number(target_aspect):
        raise ValueError("target_aspect must be a positive finite number (not bool).")

    target = float(target_aspect)
    surface_aspect = surface_w / surface_h
    if abs(surface_aspect - target) <= 1e-6:
        mode = "exact"
        safe_w, safe_h = surface_w, surface_h
        x, y = 0, 0
    elif surface_aspect > target:
        mode = "pillarbox"
        safe_h = surface_h
        safe_w = min(surface_w, max(1, round(surface_h * target)))
        x = (surface_w - safe_w) // 2
        y = 0
    else:
        mode = "letterbox"
        safe_w = surface_w
        safe_h = min(surface_h, max(1, round(surface_w / target)))
        x = 0
        y = (surface_h - safe_h) // 2

    return {
        "surface_w": surface_w,
        "surface_h": surface_h,
        "x": x,
        "y": y,
        "width": safe_w,
        "height": safe_h,
        "mode": mode,
    }


def evaluate_live_resize_transition(
    prev_w: int,
    prev_h: int,
    next_w: int,
    next_h: int,
) -> dict[str, Any]:
    """Evaluate a live resize or Pixel Fold cover/unfold transition."""
    if not (
        _is_positive_int(prev_w)
        and _is_positive_int(prev_h)
        and _is_positive_int(next_w)
        and _is_positive_int(next_h)
    ):
        raise ValueError("prev_w, prev_h, next_w, and next_h must be positive ints (not bool).")

    changed = (prev_w != next_w) or (prev_h != next_h)
    is_pixel_fold = frozenset({(prev_w, prev_h), (next_w, next_h)}) == _PIXEL_FOLD_SIZES
    aspect_delta = abs((next_w / next_h) - (prev_w / prev_h))
    return {
        "prev_w": prev_w,
        "prev_h": prev_h,
        "next_w": next_w,
        "next_h": next_h,
        "changed": changed,
        "is_pixel_fold_transition": is_pixel_fold,
        "aspect_delta": aspect_delta,
        "presenter_rescale_immediate": changed,
        "offer_full_rerender_restart": changed,
    }


def check_m21b_gpu_safe_area_hud_anchoring(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #433 safe_area / hud_safe_rect anchoring in Vulkan presenter or scene_resolution.h."""
    candidates = (
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
    )
    texts = [(rel, _read_text(repo_root / rel)) for rel in candidates]
    present = [(rel, txt) for rel, txt in texts if txt is not None]
    if not present or not any(
        ("safe_area" in txt or "hud_safe_rect" in txt) for _, txt in present
    ):
        return [
            _finding(
                "M21B_GPU_HUD_SAFE_AREA_ANCHOR_MISSING",
                433,
                present[0][0] if present else candidates[0],
                "GPU presenter / scene_resolution.h lacks safe_area or hud_safe_rect HUD anchoring (#433).",
            )
        ]
    return []


def check_m21e_live_resize_presenter_rescale_and_restart_prompt(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #436 live resize presenter rescale + restart prompt across display.rs and vk_presenter.cpp."""
    rel_paths = (
        "crates/runtime/src/display.rs",
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
    )
    combined_parts: list[str] = []
    present_rels: list[str] = []
    for rel in rel_paths:
        text = _read_text(repo_root / rel)
        if text is not None:
            combined_parts.append(text)
            present_rels.append(rel)

    if not present_rels:
        return [
            _finding(
                "M21E_RESIZE_RESTART_PROMPT_OR_RESCALE_MISSING",
                436,
                rel_paths[0],
                "Missing display.rs and vk_presenter.cpp; cannot verify live resize rescale and restart prompt.",
            )
        ]

    combined = "\n".join(combined_parts)
    combined_lower = combined.lower()
    has_restart = "restart" in combined_lower
    has_rescale = "rescale" in combined_lower or "ResizeMonitor" in combined
    if not (has_restart and has_rescale):
        return [
            _finding(
                "M21E_RESIZE_RESTART_PROMPT_OR_RESCALE_MISSING",
                436,
                present_rels[0],
                "Live resize handling must include both restart prompt and rescale/ResizeMonitor support (#436).",
            )
        ]
    return []


def check_5120x2160_5k2k_display_and_runtime_support(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #158 5120x2160 5K2K support in present display/runtime files without 3200 hard-cap."""
    findings: list[dict[str, Any]] = []
    targets = (
        "app/src/vm/settings.rs",
        "crates/core/src/render_size.rs",
        "gpu/shim/bbport_overlay.cpp",
    )
    for rel in targets:
        text = _read_text(repo_root / rel)
        if text is None:
            continue
        has_5120 = "5120x2160" in text or "5120" in text
        has_3200_cap = bool(re.search(r"\b3200\b", text)) and not has_5120
        if not has_5120 or has_3200_cap:
            findings.append(
                _finding(
                    "DISPLAY_5120X2160_CAPPED_OR_MISSING",
                    158,
                    rel,
                    f"{rel} does not support 5120x2160 (5K2K) or hard-caps width at 3200 (#158).",
                )
            )
    return findings


def check_settings_json_four_way_atomic_consolidation(repo_root: Path) -> list[dict[str, Any]]:
    """Audit #921 4-way settings.json atomic consolidation and Choice::from_id reuse."""
    findings: list[dict[str, Any]] = []

    settings_file_rel = "app/src/settings_file.rs"
    settings_file_text = _read_text(repo_root / settings_file_rel)
    if settings_file_text is not None and "fs::write(" in settings_file_text:
        has_atomic_or_delegation = (
            (".tmp" in settings_file_text and "rename" in settings_file_text)
            or "uncharted_core" in settings_file_text
        )
        if not has_atomic_or_delegation:
            findings.append(
                _finding(
                    "SETTINGS_FILE_NON_ATOMIC_FS_WRITE",
                    921,
                    settings_file_rel,
                    "app/src/settings_file.rs uses fs::write() without .tmp+rename or uncharted_core delegation (#921).",
                )
            )

    writer_candidates = (
        "app/src/settings_file.rs",
        "app/src/settings_store.rs",
        "crates/core/src/language.rs",
    )
    independent_writers: list[str] = []
    for rel in writer_candidates:
        text = _read_text(repo_root / rel)
        if text is None:
            continue
        if "settings.json" in text and ("fs::rename" in text or "fs::write" in text):
            independent_writers.append(rel)

    if len(independent_writers) >= 2:
        findings.append(
            _finding(
                "DUPLICATE_SETTINGS_JSON_WRITERS",
                921,
                independent_writers[0],
                f"Multiple independent settings.json writers found outside launch_settings.rs: {', '.join(independent_writers)} (#921).",
            )
        )

    cli_rel = "crates/cli/src/commands.rs"
    cli_text = _read_text(repo_root / cli_rel)
    if cli_text is not None and "button_prompts" in cli_text and "Choice::from_id" not in cli_text:
        findings.append(
            _finding(
                "CLI_DUPLICATE_BUTTON_PROMPTS_PARSER",
                921,
                cli_rel,
                "crates/cli/src/commands.rs references button_prompts without delegating to Choice::from_id (#921).",
            )
        )

    return findings


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 54 Wave 3 checks against repo_root and return structured report."""
    root = Path(repo_root)
    findings: list[dict[str, Any]] = []
    findings.extend(check_m21b_gpu_safe_area_hud_anchoring(root))
    findings.extend(check_m21e_live_resize_presenter_rescale_and_restart_prompt(root))
    findings.extend(check_5120x2160_5k2k_display_and_runtime_support(root))
    findings.extend(check_settings_json_four_way_atomic_consolidation(root))
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(root),
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _format_text_report(report: dict[str, Any]) -> str:
    status = "OK" if report["ok"] else f"{report['finding_count']} finding(s)"
    lines = [f"Wave {report['wave']} checker (#{', #'.join(str(i) for i in report['issues'])}): {status}"]
    for item in report["findings"]:
        lines.append(f"- [{item['code']}] (#{item['issue']}) {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 54 M21 safe area, live resize, 5120x2160 support, and settings.json consolidation."
    )
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Path to repository root.")
    parser.add_argument("--json", action="store_true", help="Emit report as JSON.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any findings are reported.")
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text_report(report))

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
