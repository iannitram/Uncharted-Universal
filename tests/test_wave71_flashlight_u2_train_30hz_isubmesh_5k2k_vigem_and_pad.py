# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 71 Wave 3 static auditor behavior with 24 isolated unit tests.
# How it fits: Dynamically loads tools/check_wave71_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py and runs CLI in-process.
# What to read next: tools/check_wave71_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py and docs/wave71-u2-sniper-gpu-readbacks-vram-locks-and-train-perf-plan.md.
"""Unit tests for Wave 71 Wave 3 auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

LIVE_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = LIVE_ROOT / "tools" / "check_wave71_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py"

_SPEC = importlib.util.spec_from_file_location("wave71_w3_auditor", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = AUDITOR
_SPEC.loader.exec_module(AUDITOR)

FIXTURE = {
    "gpu/CMakeLists.txt": "image-sample-dref-grad-test ../tests/test_image_sample_dref_grad.cpp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": "void Draw() {}",
    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": (
        "PrepareVertexInputs BuildVertexInputDescriptors MergeAddressRanges FindAddressRangeIndex"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp": (
        "CreateAndRegisterGraphicsPipeline CreateAndRegisterComputePipeline "
        "EnsureWorkerPipeline PrepareComputePipeline SuspendFaultRecovery"
    ),
    "crates/core/src/launch_settings.rs": (
        'pub fn write_to_map pub fn for_launch pub fn load_for_launch "frame_rate" BUTTON_PROMPT_CHOICES'
    ),
    "crates/core/src/run_env.rs": "MAX_BENCHMARK_SECONDS",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": (
        "BuildVertexInputDescriptors abort_on_unknown vk::Format::eUndefined AmdGpu::DataFormat::FormatInvalid"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": (
        "struct AddressRange MergeAddressRanges FindAddressRangeIndex"
    ),
    "gpu/shim/bbport_render_size.h": (
        "kMinWidth = 640 kMinHeight = 360 kMaxWidth = 7680 kMaxHeight = 4320 kMaxExtent = 16384 "
        "ParseMode::RenderBounds ParseMode::AlignedRender ParseResolution"
    ),
    "app/src/vm/settings.rs": (
        "pub struct Stored pub display: Display pub fn with_card uncharted_core::launch_settings::Display"
    ),
    "crates/core/src/render_size.rs": "pub fn parse() {}",
    "crates/core/src/launcher_input.rs": (
        "STICK_THRESHOLD pub enum PromptStyle pub fn classify 0x054c 0x057e 0x045e from_android_device"
    ),
    "crates/runtime/src/pad/host.rs": "BUTTON_COUNT BUTTON_TOUCHPAD",
    "app/src/input.rs": (
        "use uncharted_core::launcher_input::STICK_THRESHOLD; "
        "Style::classify(vendor, mapped_name, os_name)"
    ),
    "gpu/shim/bbport_overlay.h": "SDL_Event SDL_Window",
    "gpu/shim/bbport_overlay.cpp": "BB_LANGUAGE",
}


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _make_clean(root: Path) -> None:
    for rel, text in FIXTURE.items():
        _write(root, rel, text + "\n")


class Wave71Wave3AuditorTests(unittest.TestCase):
    def _audit(self, rel: str | None = None, content: str | None = None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean(root)
            if rel is not None:
                if content is None:
                    (root / rel).unlink()
                else:
                    _write(root, rel, content)
            return AUDITOR.audit_repo(root)

    def _cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(argv)
        return code, buf.getvalue()

    def test_01_wave_and_issues_constants(self) -> None:
        self.assertEqual(AUDITOR.WAVE, 71)
        self.assertEqual(AUDITOR.ISSUES, (154, 115, 117, 109, 158, 624, 167))

    def test_02_teaching_header_contract(self) -> None:
        lines = TOOL_PATH.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
        self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
        self.assertTrue(lines[2].startswith("# How it fits:"))
        self.assertTrue(lines[3].startswith("# What to read next:"))

    def test_03_live_repo_clean_audit_when_present(self) -> None:
        if not (LIVE_ROOT / "Cargo.toml").is_file():
            self.skipTest("Standalone wave_train_41 run without repo root")
        rep = AUDITOR.audit_repo(LIVE_ROOT)
        self.assertTrue(rep["ok"] and rep["clean"])
        self.assertEqual((rep["error_count"], rep["warning_count"]), (0, 0))

    def test_04_synthetic_clean_fixture_passes(self) -> None:
        rep = self._audit()
        self.assertTrue(rep["ok"] and rep["clean"])
        self.assertEqual(rep["total_findings"], 0)
        self.assertEqual(rep["wave"], 71)
        self.assertEqual(rep["issues"], [154, 115, 117, 109, 158, 624, 167])

    def test_05_cli_json_clean_exit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean(root)
            code, out = self._cli(["--root", str(root), "--json"])
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertTrue(data["clean"])
            self.assertIn("by_issue", data)

    def test_06_cli_strict_repo_root_fail_exit_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean(root)
            (root / "crates/core/src/render_size.rs").unlink()
            code, out = self._cli(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(code, 1)
            self.assertGreaterEqual(json.loads(out)["by_issue"]["158"], 1)

    def test_07_154_missing_dref_test_target(self) -> None:
        rep = self._audit("gpu/CMakeLists.txt", "project(gpu)")
        self.assertEqual(rep["by_issue"]["154"], 2)

    def test_08_154_empty_rasterizer(self) -> None:
        rep = self._audit("gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "\n")
        self.assertEqual(rep["by_issue"]["154"], 1)

    def test_09_115_missing_draw_prep_helper(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
            "PrepareVertexInputs BuildVertexInputDescriptors MergeAddressRanges",
        )
        self.assertEqual(rep["by_issue"]["115"], 1)

    def test_10_115_missing_suspend_fault_recovery(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
            "CreateAndRegisterGraphicsPipeline CreateAndRegisterComputePipeline "
            "EnsureWorkerPipeline PrepareComputePipeline",
        )
        self.assertEqual(rep["by_issue"]["115"], 1)

    def test_11_117_missing_frame_rate_key(self) -> None:
        rep = self._audit(
            "crates/core/src/launch_settings.rs",
            "pub fn write_to_map pub fn for_launch pub fn load_for_launch BUTTON_PROMPT_CHOICES",
        )
        self.assertEqual(rep["by_issue"]["117"], 1)

    def test_12_117_missing_max_benchmark_seconds(self) -> None:
        rep = self._audit("crates/core/src/run_env.rs", "OTHER")
        self.assertEqual(rep["by_issue"]["117"], 1)

    def test_13_109_missing_abort_on_unknown(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
            "BuildVertexInputDescriptors vk::Format::eUndefined AmdGpu::DataFormat::FormatInvalid",
        )
        self.assertEqual(rep["by_issue"]["109"], 1)

    def test_14_109_missing_address_range_header(self) -> None:
        rep = self._audit("gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h", None)
        self.assertEqual(rep["by_issue"]["109"], 1)

    def test_15_158_missing_kmax_height_4320(self) -> None:
        rep = self._audit(
            "gpu/shim/bbport_render_size.h",
            "kMinWidth = 640 kMinHeight = 360 kMaxWidth = 7680 kMaxHeight = 2160 kMaxExtent = 16384 "
            "ParseMode::RenderBounds ParseMode::AlignedRender ParseResolution",
        )
        self.assertEqual(rep["by_issue"]["158"], 1)

    def test_16_158_missing_settings_with_card(self) -> None:
        rep = self._audit(
            "app/src/vm/settings.rs",
            "pub struct Stored pub display: Display uncharted_core::launch_settings::Display",
        )
        self.assertEqual(rep["by_issue"]["158"], 1)

    def test_17_158_empty_render_size_rs(self) -> None:
        rep = self._audit("crates/core/src/render_size.rs", "")
        self.assertEqual(rep["by_issue"]["158"], 1)

    def test_18_624_missing_vendor_id_0x054c(self) -> None:
        rep = self._audit(
            "crates/core/src/launcher_input.rs",
            "STICK_THRESHOLD pub enum PromptStyle pub fn classify 0x057e 0x045e from_android_device",
        )
        self.assertEqual(rep["by_issue"]["624"], 1)

    def test_19_624_missing_from_android_device(self) -> None:
        rep = self._audit(
            "crates/core/src/launcher_input.rs",
            "STICK_THRESHOLD pub enum PromptStyle pub fn classify 0x054c 0x057e 0x045e",
        )
        self.assertEqual(rep["by_issue"]["624"], 1)

    def test_20_624_missing_button_touchpad(self) -> None:
        rep = self._audit("crates/runtime/src/pad/host.rs", "BUTTON_COUNT")
        self.assertEqual(rep["by_issue"]["624"], 1)

    def test_21_167_missing_stick_threshold_import(self) -> None:
        rep = self._audit("app/src/input.rs", "Style::classify(vendor, mapped_name, os_name)")
        self.assertEqual(rep["by_issue"]["167"], 1)

    def test_22_167_missing_sdl_window_in_overlay_h(self) -> None:
        rep = self._audit("gpu/shim/bbport_overlay.h", "SDL_Event")
        self.assertEqual(rep["by_issue"]["167"], 1)

    def test_23_167_missing_bb_language_in_overlay_cpp(self) -> None:
        rep = self._audit("gpu/shim/bbport_overlay.cpp", "// empty")
        self.assertEqual(rep["by_issue"]["167"], 1)

    def test_24_167_missing_style_classify_call(self) -> None:
        rep = self._audit(
            "app/src/input.rs",
            "use uncharted_core::launcher_input::STICK_THRESHOLD;",
        )
        self.assertEqual(rep["by_issue"]["167"], 1)


if __name__ == "__main__":
    unittest.main()
