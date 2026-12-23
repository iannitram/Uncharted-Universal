# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 75 Wave 8 auditor invariants.
# How it fits: Builds synthetic repos in TemporaryDirectory to test clean pass, mutations, and CLI exit codes.
# What to read next: tools/check_wave75_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py for audited rules.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

MOD_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave75_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location("wave75_w8_auditor", MOD_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUD = _load_auditor()

CLEAN_FILES = {
    "gpu/CMakeLists.txt": (
        "add_executable(image-sample-dref-grad-test ../tests/test_image_sample_dref_grad.cpp)\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": "void Rasterizer::Draw() {}\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": (
        "PrepareVertexInputs\nBuildVertexInputDescriptors\nMergeAddressRanges\nFindAddressRangeIndex\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp": (
        "CreateAndRegisterGraphicsPipeline\nCreateAndRegisterComputePipeline\n"
        "EnsureWorkerPipeline\nPrepareComputePipeline\nSuspendFaultRecovery\n"
    ),
    "crates/core/src/launch_settings.rs": (
        'pub fn write_to_map() {}\npub fn for_launch() {}\npub fn load_for_launch() {}\n'
        '"frame_rate"\nBUTTON_PROMPT_CHOICES\n'
    ),
    "crates/core/src/run_env.rs": "pub const MAX_BENCHMARK_SECONDS: u64 = 60;\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": (
        "BuildVertexInputDescriptors\nabort_on_unknown\n"
        "vk::Format::eUndefined\nAmdGpu::DataFormat::FormatInvalid\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": (
        "struct AddressRange\nMergeAddressRanges\nFindAddressRangeIndex\n"
    ),
    "gpu/shim/bbport_render_size.h": (
        "kMinWidth = 640\nkMinHeight = 360\nkMaxWidth = 7680\nkMaxHeight = 4320\n"
        "kMaxExtent = 16384\nParseMode::RenderBounds\nParseMode::AlignedRender\nParseResolution\n"
    ),
    "app/src/vm/settings.rs": (
        "pub struct Stored { pub display: Display }\n"
        "pub fn with_card() {}\nuncharted_core::launch_settings::Display\n"
    ),
    "crates/core/src/render_size.rs": "pub fn parse() {}\n",
    "crates/core/src/launcher_input.rs": (
        "STICK_THRESHOLD\npub enum PromptStyle {}\npub fn classify() {}\n"
        "0x054c\n0x057e\n0x045e\nfrom_android_device\n"
    ),
    "crates/runtime/src/pad/host.rs": "BUTTON_COUNT\nBUTTON_TOUCHPAD\n",
    "app/src/input.rs": (
        "use uncharted_core::launcher_input::STICK_THRESHOLD;\n"
        "Style::classify(vendor, mapped_name, os_name)\n"
    ),
    "gpu/shim/bbport_overlay.h": "SDL_Event\nSDL_Window\n",
    "gpu/shim/bbport_overlay.cpp": "BB_LANGUAGE\n",
}

P_CMAKE = "gpu/CMakeLists.txt"
P_RAST = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
P_DRAW = "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp"
P_PIPE = "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp"
P_LS = "crates/core/src/launch_settings.rs"
P_ENV = "crates/core/src/run_env.rs"
P_VTX = "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h"
P_RNG = "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h"
P_RSZ_H = "gpu/shim/bbport_render_size.h"
P_SET = "app/src/vm/settings.rs"
P_RSZ_RS = "crates/core/src/render_size.rs"
P_LIN = "crates/core/src/launcher_input.rs"
P_HOST = "crates/runtime/src/pad/host.rs"
P_INP = "app/src/input.rs"
P_OVH = "gpu/shim/bbport_overlay.h"
P_OVC = "gpu/shim/bbport_overlay.cpp"


def _make_clean_repo(root: Path) -> None:
    for rel, content in CLEAN_FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def _drop(root: Path, rel: str, token: str) -> None:
    p = root / rel
    p.write_text(p.read_text(encoding="utf-8").replace(token, ""), encoding="utf-8")


class Wave75Wave8AuditorTests(unittest.TestCase):
    def _audit(self, fn) -> dict:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_clean_repo(root)
            fn(root)
            return AUD.audit_repo(root)

    def test_01_clean_repo_passes(self) -> None:
        r = self._audit(lambda _p: None)
        self.assertEqual(r["wave"], 75)
        self.assertEqual(r["issues"], [154, 115, 117, 109, 158, 624, 167])
        self.assertTrue(r["clean"] and r["ok"])
        self.assertEqual((r["error_count"], r["warning_count"], r["total_findings"]), (0, 0, 0))
        self.assertEqual(set(r["by_issue"]), {"154", "115", "117", "109", "158", "624", "167"})

    def test_02_constants_match_contract(self) -> None:
        self.assertEqual(AUD.WAVE, 75)
        self.assertEqual(AUD.ISSUES, (154, 115, 117, 109, 158, 624, 167))

    def test_03_154_missing_cmake_target(self) -> None:
        tok = "image-sample-dref-grad-test"
        self.assertEqual(self._audit(lambda p: _drop(p, P_CMAKE, tok))["by_issue"]["154"], 1)

    def test_04_154_missing_rasterizer(self) -> None:
        self.assertEqual(self._audit(lambda p: (p / P_RAST).unlink())["by_issue"]["154"], 1)

    def test_05_115_missing_prepare_vertex_inputs(self) -> None:
        tok = "PrepareVertexInputs"
        self.assertEqual(self._audit(lambda p: _drop(p, P_DRAW, tok))["by_issue"]["115"], 1)

    def test_06_115_missing_suspend_fault_recovery(self) -> None:
        tok = "SuspendFaultRecovery"
        self.assertEqual(self._audit(lambda p: _drop(p, P_PIPE, tok))["by_issue"]["115"], 1)

    def test_07_117_missing_frame_rate_key(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_LS, '"frame_rate"'))["by_issue"]["117"], 1)

    def test_08_117_missing_max_benchmark_seconds(self) -> None:
        tok = "MAX_BENCHMARK_SECONDS"
        self.assertEqual(self._audit(lambda p: _drop(p, P_ENV, tok))["by_issue"]["117"], 1)

    def test_09_109_missing_abort_on_unknown(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_VTX, "abort_on_unknown"))["by_issue"]["109"], 1)

    def test_10_109_missing_address_range_struct(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_RNG, "struct AddressRange"))["by_issue"]["109"], 1)

    def test_11_158_missing_kmax_extent(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_RSZ_H, "kMaxExtent = 16384"))["by_issue"]["158"], 1)

    def test_12_158_missing_settings_with_card(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_SET, "pub fn with_card"))["by_issue"]["158"], 1)

    def test_13_158_empty_render_size_rs(self) -> None:
        r = self._audit(lambda p: (p / P_RSZ_RS).write_text("\n", encoding="utf-8"))
        self.assertEqual(r["by_issue"]["158"], 1)

    def test_14_624_missing_xbox_vid(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_LIN, "0x045e"))["by_issue"]["624"], 1)

    def test_15_624_missing_from_android_device(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_LIN, "from_android_device"))["by_issue"]["624"], 1)

    def test_16_624_missing_button_touchpad(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_HOST, "BUTTON_TOUCHPAD"))["by_issue"]["624"], 1)

    def test_17_167_missing_stick_threshold_import(self) -> None:
        tok = "use uncharted_core::launcher_input::STICK_THRESHOLD;"
        self.assertEqual(self._audit(lambda p: _drop(p, P_INP, tok))["by_issue"]["167"], 1)

    def test_18_167_missing_style_classify(self) -> None:
        tok = "Style::classify(vendor, mapped_name, os_name)"
        self.assertEqual(self._audit(lambda p: _drop(p, P_INP, tok))["by_issue"]["167"], 1)

    def test_19_167_missing_sdl_window(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_OVH, "SDL_Window"))["by_issue"]["167"], 1)

    def test_20_167_missing_bb_language(self) -> None:
        self.assertEqual(self._audit(lambda p: (p / P_OVC).unlink())["by_issue"]["167"], 1)

    def test_21_158_missing_display_import(self) -> None:
        tok = "uncharted_core::launch_settings::Display"
        self.assertEqual(self._audit(lambda p: _drop(p, P_SET, tok))["by_issue"]["158"], 1)

    def test_22_cli_clean_json_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _make_clean_repo(Path(td))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUD.main(["--root", td, "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["clean"])

    def test_23_cli_dirty_repo_returns_one_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_clean_repo(root)
            (root / P_OVC).unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUD.main(["--repo-root", td])
            self.assertEqual(rc, 1)
            self.assertIn("[#167]", buf.getvalue())

    def test_24_cli_dirty_json_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_clean_repo(root)
            (root / P_ENV).unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUD.main(["--root", td, "--json", "--strict"])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(buf.getvalue())["by_issue"]["117"], 1)


if __name__ == "__main__":
    unittest.main()
