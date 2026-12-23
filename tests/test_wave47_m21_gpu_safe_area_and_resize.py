# Teaching guide — What it does: Unit tests for tools/check_m21_gpu_safe_area_and_resize.py and docs/m21-gpu-safe-area-and-live-resize-plan.md.
# How it fits: Verifies plan tokens, safe-area and live-resize geometry math, report mode exit 0, and --strict exit codes (1 vs 0).
# What to read next: tools/check_m21_gpu_safe_area_and_resize.py and docs/m21-gpu-safe-area-and-live-resize-plan.md.
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "check_m21_gpu_safe_area_and_resize.py"
PLAN_DOC = REPO_ROOT / "docs" / "m21-gpu-safe-area-and-live-resize-plan.md"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_m21_gpu_safe_area_and_resize", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_clean_fixture(root: Path) -> None:
    _write(root, "crates/core/src/aspect.rs", "pub fn safe_area(w: u32, h: u32) {}\n")
    _write(
        root,
        "crates/runtime/src/display.rs",
        "pub fn uncharted_runtime_safe_area() {}\npub struct ResizeState { pub needs_restart: bool }\n",
    )
    _write(
        root,
        "android/apk/src/display.rs",
        "pub fn on_resize(w: u32, h: u32) { let needs_restart = true; let _ = (w, h, needs_restart); }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/ui_composition.h",
        "struct SafeRect {}; inline void Anchor() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "auto safe = bbgpu_safe_area(w, h); target_offset = {0.f, 0.f};\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "void Presenter::RecreateSwapchain() {}\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'pub const RESOLUTIONS: &[&str] = &["1920x1080", "5120x2160"];\n',
    )
    _write(
        root,
        "crates/core/src/render_size.rs",
        "pub const MAX_5K2K_W: u32 = 5120;\npub const MAX_5K2K_H: u32 = 2160;\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        'const char* kRes[] = {"1920x1080", "5120x2160"};\n',
    )
    _write(root, "docs/resolution.md", "Supports 5120x2160 ultrawide.\n")


def _populate_defective_fixture(root: Path) -> None:
    _write(root, "crates/core/src/aspect.rs", "pub fn noop() {}\n")
    _write(root, "crates/runtime/src/display.rs", "pub fn init() {}\n")
    _write(root, "android/apk/src/display.rs", "pub fn setup() {}\n")
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/ui_composition.h",
        "// missing safe-area anchor\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// unanchored UI pass\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "// static swapchain only\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'pub const RESOLUTIONS: &[&str] = &["1920x1080", "3200x1800"];\n',
    )
    _write(
        root,
        "crates/core/src/render_size.rs",
        "pub const MAX_W: u32 = 3200;\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        'const char* kRes[] = {"1920x1080"};\n',
    )
    _write(root, "docs/resolution.md", "Caps at 3200x1800.\n")


class TestM21GpuSafeAreaAndResize(unittest.TestCase):
    def test_plan_doc_contains_required_tokens(self) -> None:
        text = PLAN_DOC.read_text(encoding="utf-8")
        for token in (
            "#433",
            "#436",
            "#158",
            "aspect.rs",
            "2092x1080",
            "2208x1840",
            "5120x2160",
            "BB_RESOLUTION=5120x2160",
            "needs_restart",
            "vk_presenter.cpp",
            "bbport_overlay.cpp",
            "6:5",
            "3:2",
            "16:9",
            "16:10",
            "21:9",
        ):
            self.assertIn(token, text, msg=f"missing plan token: {token}")

    def test_safe_area_rect_math_all_aspects_and_insets(self) -> None:
        mod = _load_module()
        cases = [
            # (w, h, insets, expected_x, expected_y, expected_w, expected_h, expected_mode)
            (2208, 1840, (0, 0, 0, 0), 0, 299, 2208, 1242, "letterbox"),  # 6:5 Fold unfolded
            (2160, 1440, (0, 0, 0, 0), 0, 112, 2160, 1215, "letterbox"),  # exact 3:2
            (2266, 1488, (0, 0, 0, 0), 0, 107, 2266, 1274, "letterbox"),  # ~3:2 iPad mini
            (1920, 1080, (0, 0, 0, 0), 0, 0, 1920, 1080, "exact"),        # 16:9
            (2560, 1600, (0, 0, 0, 0), 0, 80, 2560, 1440, "letterbox"),   # 16:10
            (2092, 1080, (0, 0, 0, 0), 86, 0, 1920, 1080, "pillarbox"),   # Fold cover
            (5120, 2160, (0, 0, 0, 0), 640, 0, 3840, 2160, "pillarbox"),  # 5K2K 21:9
            (2092, 1080, (92, 0, 0, 0), 132, 0, 1920, 1080, "pillarbox"), # asymmetric cutout
        ]
        for w, h, insets, ex, ey, ew, eh, mode in cases:
            rect = mod.compute_safe_area_rect(w, h, insets=insets)
            self.assertEqual((rect["x"], rect["y"], rect["width"], rect["height"]), (ex, ey, ew, eh))
            self.assertEqual(rect["mode"], mode)
            # Zero-stretch check: scale_x and scale_y stay within 1 px rounding tolerance.
            self.assertAlmostEqual(rect["scale_x"], rect["scale_y"], delta=0.002)

        zero_rect = mod.compute_safe_area_rect(0, 1080)
        self.assertEqual(zero_rect["mode"], "degenerate")
        self.assertEqual(zero_rect["width"], 0)
        self.assertEqual(zero_rect["height"], 0)

    def test_live_resize_transition_pixel_fold(self) -> None:
        mod = _load_module()
        tr = mod.evaluate_live_resize_transition(2092, 1080, 2208, 1840)
        self.assertTrue(tr["immediate_presenter_rescale"])
        self.assertTrue(tr["needs_restart"])
        self.assertEqual(tr["restart_reason"], "aspect_and_pixel_budget")
        self.assertAlmostEqual(tr["presenter_scale_x"], 2208 / 2092, places=5)
        self.assertAlmostEqual(tr["presenter_scale_y"], 1840 / 1080, places=5)
        self.assertEqual(tr["safe_area"]["width"], 2208)
        self.assertEqual(tr["safe_area"]["height"], 1242)
        self.assertEqual(tr["safe_area"]["y"], 299)

        minor = mod.evaluate_live_resize_transition(1920, 1080, 1984, 1116)
        self.assertTrue(minor["immediate_presenter_rescale"])
        self.assertFalse(minor["needs_restart"])
        self.assertEqual(minor["restart_reason"], "none")

    def test_report_mode_exits_zero_and_valid_schema(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(REPO_ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema_version"], 1)
        ids = {chk["id"] for chk in data["checks"]}
        self.assertEqual(
            ids,
            {
                "m21b_gpu_safe_area_433",
                "m21e_live_resize_and_fold_436",
                "ultrawide_5k2k_display_158",
            },
        )
        self.assertEqual(data["summary"]["total"], 3)

    def test_clean_synthetic_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 0)
            self.assertEqual(data["summary"]["passed"], 3)

    def test_defective_synthetic_fixture_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 3)
            self.assertEqual(data["summary"]["passed"], 0)


if __name__ == "__main__":
    unittest.main()
