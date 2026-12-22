# Teaching guide — What it does: Verifies Wave 54 Wave 3 M21b safe-area HUD rect math, M21e live resize/Pixel Fold transitions, 5120x2160 support, and 4-way settings.json checks.
# How it fits: Pure stdlib unittest suite for tools/check_wave54_m21_safe_area_resize_and_settings_json.py under GPL-2.0-only with zero subprocess calls.
# What to read next: tools/check_wave54_m21_safe_area_resize_and_settings_json.py and docs/wave54-benchmark-autotune-m21-and-settings-plan.md.
"""Unit tests for Wave 54 Wave 3 checker (issues #433, #436, #158, #921)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CHECKER_PATH = _REPO_ROOT / "tools" / "check_wave54_m21_safe_area_resize_and_settings_json.py"
_FORBIDDEN_LICENSE = "GPL-" + "3.0"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave54_m21_safe_area_resize_and_settings_json", _CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _populate_clean_repo(root: Path) -> None:
    files = {
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp": (
            "// hud_safe_rect anchored per aspect.rs; live ResizeMonitor rescale + restart prompt\n"
        ),
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h": (
            "// safe_area rectangle from aspect.rs\n"
        ),
        "crates/runtime/src/display.rs": (
            "// live resize: immediate rescale, prompt user to restart for full re-render\n"
        ),
        "app/src/vm/settings.rs": 'const RESOLUTIONS: &[&str] = &["1920x1080", "5120x2160"];\n',
        "crates/core/src/render_size.rs": "pub const MAX_WIDTH: u32 = 5120;\n",
        "gpu/shim/bbport_overlay.cpp": "// supports BB_RESOLUTION=5120x2160\n",
        "app/src/settings_file.rs": "pub fn save() { uncharted_core::launch_settings::write(); }\n",
        "app/src/settings_store.rs": "pub fn load() { /* delegates to launch_settings */ }\n",
        "crates/core/src/language.rs": "pub fn get_language() {}\n",
        "crates/cli/src/commands.rs": "let choice = prompts::Choice::from_id(button_prompts);\n",
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _codes(report: dict) -> set[str]:
    return {item["code"] for item in report["findings"]}


class TestWave54M21SafeAreaResizeAndSettingsJson(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_and_license_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 54)
        self.assertEqual(self.mod.ISSUES, [433, 436, 158, 921])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

        checker_text = _CHECKER_PATH.read_text(encoding="utf-8")
        test_text = Path(__file__).read_text(encoding="utf-8")
        self.assertNotIn(_FORBIDDEN_LICENSE, checker_text)
        self.assertNotIn(_FORBIDDEN_LICENSE, test_text)
        self.assertNotIn("import " + "subprocess", checker_text)
        self.assertNotIn("import " + "subprocess", test_text)

    def test_compute_safe_area_hud_rect_aspects(self) -> None:
        r_6_5 = self.mod.compute_safe_area_hud_rect(1920, 1600)
        self.assertEqual(r_6_5, {"surface_w": 1920, "surface_h": 1600, "x": 0, "y": 260, "width": 1920, "height": 1080, "mode": "letterbox"})

        r_3_2 = self.mod.compute_safe_area_hud_rect(2160, 1440)
        self.assertEqual(r_3_2, {"surface_w": 2160, "surface_h": 1440, "x": 0, "y": 112, "width": 2160, "height": 1215, "mode": "letterbox"})

        r_16_9 = self.mod.compute_safe_area_hud_rect(1920, 1080)
        self.assertEqual(r_16_9, {"surface_w": 1920, "surface_h": 1080, "x": 0, "y": 0, "width": 1920, "height": 1080, "mode": "exact"})

        r_16_10 = self.mod.compute_safe_area_hud_rect(1280, 800)
        self.assertEqual(r_16_10, {"surface_w": 1280, "surface_h": 800, "x": 0, "y": 40, "width": 1280, "height": 720, "mode": "letterbox"})

        r_5k2k = self.mod.compute_safe_area_hud_rect(5120, 2160)
        self.assertEqual(r_5k2k, {"surface_w": 5120, "surface_h": 2160, "x": 640, "y": 0, "width": 3840, "height": 2160, "mode": "pillarbox"})

    def test_compute_safe_area_hud_rect_rejects_invalid(self) -> None:
        for args in ((0, 1080), (1920, -1), (True, 1080), (1920, 1080, 0.0), (1920, 1080, True)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    self.mod.compute_safe_area_hud_rect(*args)

    def test_evaluate_live_resize_transition(self) -> None:
        fold = self.mod.evaluate_live_resize_transition(2092, 1080, 2208, 1840)
        self.assertTrue(fold["changed"])
        self.assertTrue(fold["is_pixel_fold_transition"])
        self.assertTrue(fold["presenter_rescale_immediate"])
        self.assertTrue(fold["offer_full_rerender_restart"])
        self.assertAlmostEqual(fold["aspect_delta"], abs((2208 / 1840) - (2092 / 1080)), places=6)

        noop = self.mod.evaluate_live_resize_transition(1920, 1080, 1920, 1080)
        self.assertFalse(noop["changed"])
        self.assertFalse(noop["is_pixel_fold_transition"])
        self.assertFalse(noop["presenter_rescale_immediate"])
        self.assertFalse(noop["offer_full_rerender_restart"])
        self.assertEqual(noop["aspect_delta"], 0.0)

        with self.assertRaises(ValueError):
            self.mod.evaluate_live_resize_transition(1920, 0, 1920, 1080)
        with self.assertRaises(ValueError):
            self.mod.evaluate_live_resize_transition(False, 1080, 1920, 1080)  # type: ignore[arg-type]

    def test_clean_synthetic_repo_and_cli_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            report = self.mod.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

    def test_each_finding_code_individually(self) -> None:
        with self.subTest(code="M21B_GPU_HUD_SAFE_AREA_ANCHOR_MISSING"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _populate_clean_repo(root)
                (root / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp").write_text("// ResizeMonitor restart\n", encoding="utf-8")
                (root / "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h").write_text("// none\n", encoding="utf-8")
                self.assertIn("M21B_GPU_HUD_SAFE_AREA_ANCHOR_MISSING", _codes(self.mod.audit_repo(root)))

        with self.subTest(code="M21E_RESIZE_RESTART_PROMPT_OR_RESCALE_MISSING"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _populate_clean_repo(root)
                (root / "crates/runtime/src/display.rs").write_text("// static size\n", encoding="utf-8")
                (root / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp").write_text("// safe_area only\n", encoding="utf-8")
                self.assertIn("M21E_RESIZE_RESTART_PROMPT_OR_RESCALE_MISSING", _codes(self.mod.audit_repo(root)))

        with self.subTest(code="DISPLAY_5120X2160_CAPPED_OR_MISSING"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _populate_clean_repo(root)
                (root / "crates/core/src/render_size.rs").write_text("pub const MAX_WIDTH: u32 = 3200;\n", encoding="utf-8")
                self.assertIn("DISPLAY_5120X2160_CAPPED_OR_MISSING", _codes(self.mod.audit_repo(root)))

        with self.subTest(code="SETTINGS_FILE_NON_ATOMIC_FS_WRITE"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _populate_clean_repo(root)
                (root / "app/src/settings_file.rs").write_text('std::fs::write("settings.json", data);\n', encoding="utf-8")
                self.assertIn("SETTINGS_FILE_NON_ATOMIC_FS_WRITE", _codes(self.mod.audit_repo(root)))

        with self.subTest(code="DUPLICATE_SETTINGS_JSON_WRITERS"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _populate_clean_repo(root)
                (root / "app/src/settings_store.rs").write_text('std::fs::rename("settings.json.tmp", "settings.json");\n', encoding="utf-8")
                (root / "crates/core/src/language.rs").write_text('std::fs::rename("settings.json.tmp", "settings.json");\n', encoding="utf-8")
                self.assertIn("DUPLICATE_SETTINGS_JSON_WRITERS", _codes(self.mod.audit_repo(root)))

        with self.subTest(code="CLI_DUPLICATE_BUTTON_PROMPTS_PARSER"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _populate_clean_repo(root)
                (root / "crates/cli/src/commands.rs").write_text("let mode = parse_local(button_prompts);\n", encoding="utf-8")
                self.assertIn("CLI_DUPLICATE_BUTTON_PROMPTS_PARSER", _codes(self.mod.audit_repo(root)))

    def test_cli_strict_failure_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "crates/cli/src/commands.rs").write_text("let mode = parse_local(button_prompts);\n", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["findings"][0]["code"], "CLI_DUPLICATE_BUTTON_PROMPTS_PARSER")


if __name__ == "__main__":
    unittest.main()
