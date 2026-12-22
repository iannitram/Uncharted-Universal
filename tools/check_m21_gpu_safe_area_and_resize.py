# Teaching guide — What it does: Audits M21b GPU safe-area anchoring (#433), M21e live resize / Fold transitions (#436), and 5K2K 5120x2160 display support (#158).
# How it fits: Pure stdlib read-only Wave 4 checker for Wave Train 17; report mode exits 0 and --strict exits 1 when open gaps remain.
# What to read next: docs/m21-gpu-safe-area-and-live-resize-plan.md and tests/test_wave47_m21_gpu_safe_area_and_resize.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _make_check(
    check_id: str,
    issue: str,
    status: str,
    summary: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "status": status,  # "pass" | "gap" | "missing"
        "summary": summary,
        "evidence": evidence,
    }


def _classify_aspect(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "degenerate"
    # Match 1% tolerance around 16:9 (aspect::NATIVE_TOLERANCE_PERCENT).
    wide = width * 9
    tall = height * 16
    diff = abs(wide - tall)
    if diff * 100 <= tall:
        return "16:9"
    return "wide" if wide > tall else "narrow"


def compute_safe_area_rect(
    surface_w: int,
    surface_h: int,
    insets: tuple[int, int, int, int] = (0, 0, 0, 0),
) -> dict[str, Any]:
    """Center a 16:9 HUD safe area inside usable surface bounds after cutout insets.

    `insets` is `(left, top, right, bottom)` in pixels. Mirrors `aspect::safe_area` /
    `uncharted_runtime_safe_area` integer floor math with zero stretch.
    """
    left, top, right, bottom = insets
    if any(v < 0 for v in (surface_w, surface_h, left, top, right, bottom)):
        raise ValueError("surface dimensions and insets must be non-negative")

    usable_w = max(0, surface_w - left - right)
    usable_h = max(0, surface_h - top - bottom)
    if usable_w == 0 or usable_h == 0:
        return {
            "x": 0,
            "y": 0,
            "width": 0,
            "height": 0,
            "usable_w": usable_w,
            "usable_h": usable_h,
            "mode": "degenerate",
            "scale_x": 0.0,
            "scale_y": 0.0,
        }

    if usable_w * 9 >= usable_h * 16:
        width = (usable_h * 16) // 9
        height = usable_h
        mode = "exact" if width == usable_w else "pillarbox"
    else:
        width = usable_w
        height = (usable_w * 9) // 16
        mode = "letterbox"

    x = left + (usable_w - width) // 2
    y = top + (usable_h - height) // 2
    return {
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "usable_w": usable_w,
        "usable_h": usable_h,
        "mode": mode,
        "scale_x": width / 1920.0,
        "scale_y": height / 1080.0,
    }


def evaluate_live_resize_transition(
    prev_w: int,
    prev_h: int,
    next_w: int,
    next_h: int,
    pixel_budget_ratio_threshold: float = 1.25,
    aspect_delta_threshold: float = 0.05,
) -> dict[str, Any]:
    """Compute immediate presenter scale factors and restart requirement for a live resize."""
    if prev_w <= 0 or prev_h <= 0 or next_w <= 0 or next_h <= 0:
        raise ValueError("resize dimensions must be positive")
    if pixel_budget_ratio_threshold < 1.0:
        raise ValueError("pixel_budget_ratio_threshold must be >= 1.0")
    if aspect_delta_threshold < 0.0:
        raise ValueError("aspect_delta_threshold must be non-negative")

    prev_pixels = prev_w * prev_h
    next_pixels = next_w * next_h
    pixel_ratio = max(prev_pixels, next_pixels) / min(prev_pixels, next_pixels)

    prev_aspect = prev_w / prev_h
    next_aspect = next_w / next_h
    aspect_delta = abs(next_aspect - prev_aspect) / prev_aspect
    prev_class = _classify_aspect(prev_w, prev_h)
    next_class = _classify_aspect(next_w, next_h)

    aspect_changed = prev_class != next_class or aspect_delta > aspect_delta_threshold
    budget_crossed = pixel_ratio >= pixel_budget_ratio_threshold
    needs_restart = aspect_changed or budget_crossed

    return {
        "prev_size": [prev_w, prev_h],
        "next_size": [next_w, next_h],
        "presenter_scale_x": next_w / prev_w,
        "presenter_scale_y": next_h / prev_h,
        "aspect_class_prev": prev_class,
        "aspect_class_next": next_class,
        "aspect_delta_ratio": aspect_delta,
        "pixel_budget_ratio": pixel_ratio,
        "immediate_presenter_rescale": True,
        "needs_restart": needs_restart,
        "restart_reason": (
            "aspect_and_pixel_budget"
            if (aspect_changed and budget_crossed)
            else "aspect_class_change"
            if aspect_changed
            else "pixel_budget_threshold"
            if budget_crossed
            else "none"
        ),
        "safe_area": compute_safe_area_rect(next_w, next_h),
    }


def check_m21b_gpu_safe_area(root: Path) -> dict[str, Any]:
    """Audit #433: aspect.rs safe-area contract vs runtime display and GPU UI anchoring."""
    aspect_rs = _read_text(root / "crates/core/src/aspect.rs")
    display_rs = _read_text(root / "crates/runtime/src/display.rs")
    ui_comp_h = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/ui_composition.h")
    rasterizer_cpp = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp")

    if all(t is None for t in (aspect_rs, display_rs, ui_comp_h, rasterizer_cpp)):
        return _make_check(
            "m21b_gpu_safe_area_433",
            "#433",
            "missing",
            "M21b safe-area source files not found under root",
            {},
        )

    evidence: dict[str, Any] = {
        "aspect_rs_present": aspect_rs is not None,
        "display_rs_present": display_rs is not None,
        "ui_composition_h_present": ui_comp_h is not None,
        "vk_rasterizer_cpp_present": rasterizer_cpp is not None,
    }
    gaps: list[str] = []

    if aspect_rs is None or "fn safe_area" not in aspect_rs:
        gaps.append("crates/core/src/aspect.rs missing safe_area function")
        evidence["aspect_has_safe_area"] = False
    else:
        evidence["aspect_has_safe_area"] = True

    if display_rs is None or "uncharted_runtime_safe_area" not in display_rs:
        gaps.append("crates/runtime/src/display.rs missing uncharted_runtime_safe_area export")
        evidence["display_has_safe_area"] = False
    else:
        evidence["display_has_safe_area"] = True

    if ui_comp_h is None or not ("SafeRect" in ui_comp_h and "Anchor" in ui_comp_h):
        gaps.append("ui_composition.h missing SafeRect/Anchor helpers")
        evidence["ui_composition_has_anchor"] = False
    else:
        evidence["ui_composition_has_anchor"] = True

    if rasterizer_cpp is None or not (
        "bbgpu_safe_area" in rasterizer_cpp and "target_offset" in rasterizer_cpp
    ):
        gaps.append("vk_rasterizer.cpp missing bbgpu_safe_area / target_offset wiring")
        evidence["rasterizer_uses_safe_area"] = False
    else:
        evidence["rasterizer_uses_safe_area"] = True

    status = "gap" if gaps else "pass"
    summary = "; ".join(gaps) if gaps else "M21b 16:9 safe-area contract wired from aspect.rs to gpu/"
    return _make_check("m21b_gpu_safe_area_433", "#433", status, summary, evidence)


def check_m21e_live_resize(root: Path) -> dict[str, Any]:
    """Audit #436: live resize, Fold cover/unfold presenter rescale, and restart prompt."""
    display_rs = _read_text(root / "crates/runtime/src/display.rs")
    android_display_rs = _read_text(root / "android/apk/src/display.rs")
    presenter_cpp = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp")

    if all(t is None for t in (display_rs, android_display_rs, presenter_cpp)):
        return _make_check(
            "m21e_live_resize_and_fold_436",
            "#436",
            "missing",
            "M21e live-resize source files not found under root",
            {},
        )

    evidence: dict[str, Any] = {
        "display_rs_present": display_rs is not None,
        "android_display_rs_present": android_display_rs is not None,
        "vk_presenter_cpp_present": presenter_cpp is not None,
    }
    gaps: list[str] = []

    restart_pat = re.compile(r"needs_restart|restart_prompt|RestartRequired", re.IGNORECASE)
    resize_pat = re.compile(r"live_resize|on_resize|RecreateSwapchain|resize", re.IGNORECASE)

    if display_rs is None or not restart_pat.search(display_rs):
        gaps.append("crates/runtime/src/display.rs missing needs_restart / restart prompt state")
        evidence["display_has_restart_state"] = False
    else:
        evidence["display_has_restart_state"] = True

    if android_display_rs is None or not (
        resize_pat.search(android_display_rs) and restart_pat.search(android_display_rs)
    ):
        gaps.append("android/apk/src/display.rs missing live resize + restart prompt handling")
        evidence["android_display_has_live_resize"] = False
    else:
        evidence["android_display_has_live_resize"] = True

    if presenter_cpp is None or not (
        "RecreateSwapchain" in presenter_cpp or resize_pat.search(presenter_cpp)
    ):
        gaps.append("vk_presenter.cpp missing swapchain rescale / resize handler")
        evidence["presenter_has_rescale"] = False
    else:
        evidence["presenter_has_rescale"] = True

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "M21e live resize, presenter rescale, and restart prompt markers present"
    )
    return _make_check("m21e_live_resize_and_fold_436", "#436", status, summary, evidence)


def check_5k2k_ultrawide_display(root: Path) -> dict[str, Any]:
    """Audit #158: 5120x2160 (5K2K ultrawide) selection in settings, render_size, and overlay."""
    settings_rs = _read_text(root / "app/src/vm/settings.rs")
    render_size_rs = _read_text(root / "crates/core/src/render_size.rs")
    overlay_cpp = _read_text(root / "gpu/shim/bbport_overlay.cpp")
    resolution_md = _read_text(root / "docs/resolution.md")

    if all(t is None for t in (settings_rs, render_size_rs, overlay_cpp, resolution_md)):
        return _make_check(
            "ultrawide_5k2k_display_158",
            "#158",
            "missing",
            "5K2K display source files not found under root",
            {},
        )

    evidence: dict[str, Any] = {
        "settings_rs_present": settings_rs is not None,
        "render_size_rs_present": render_size_rs is not None,
        "overlay_cpp_present": overlay_cpp is not None,
        "resolution_md_present": resolution_md is not None,
    }
    gaps: list[str] = []

    if settings_rs is None or "5120x2160" not in settings_rs:
        gaps.append("app/src/vm/settings.rs missing 5120x2160 in RESOLUTIONS")
        evidence["settings_has_5120x2160"] = False
    else:
        evidence["settings_has_5120x2160"] = True

    if render_size_rs is None or not ("5120" in render_size_rs and "2160" in render_size_rs):
        gaps.append("crates/core/src/render_size.rs missing 5120x2160 validation coverage")
        evidence["render_size_has_5120x2160"] = False
    else:
        evidence["render_size_has_5120x2160"] = True

    if overlay_cpp is None or "5120x2160" not in overlay_cpp:
        gaps.append("gpu/shim/bbport_overlay.cpp missing 5120x2160 option")
        evidence["overlay_has_5120x2160"] = False
    else:
        evidence["overlay_has_5120x2160"] = True

    if resolution_md is None or "5120x2160" not in resolution_md:
        gaps.append("docs/resolution.md missing 5120x2160 ultrawide documentation")
        evidence["resolution_md_has_5120x2160"] = False
    else:
        evidence["resolution_md_has_5120x2160"] = True

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "5120x2160 5K2K ultrawide option present across settings, render_size, overlay, and docs"
    )
    return _make_check("ultrawide_5k2k_display_158", "#158", status, summary, evidence)


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        check_m21b_gpu_safe_area(root),
        check_m21e_live_resize(root),
        check_5k2k_ultrawide_display(root),
    ]
    open_gaps = sum(1 for c in checks if c["status"] != "pass")
    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(root),
        "checks": checks,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "open_gaps": open_gaps,
        },
    }


def _print_text_report(report: dict[str, Any]) -> None:
    print(f"M21 GPU safe-area / live-resize / 5K2K audit ({report['root']})")
    for chk in report["checks"]:
        print(f"  [{chk['status'].upper()}] {chk['id']} ({chk['issue']}): {chk['summary']}")
    s = report["summary"]
    print(f"Summary: {s['passed']}/{s['total']} passed, {s['open_gaps']} open gap(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit M21b safe-area anchoring (#433), M21e live resize (#436), and 5K2K 5120x2160 support (#158)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any open gap exists")
    args = parser.parse_args(argv)

    report = run_audit(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        _print_text_report(report)

    if args.strict and report["summary"]["open_gaps"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
