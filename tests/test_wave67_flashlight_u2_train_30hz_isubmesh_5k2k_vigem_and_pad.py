# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 67 Neon Wave 3 static auditor (exact count: 24 tests)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = (
    REPO_ROOT / "tools" / "check_wave67_flashlight_u2_train_30hz_isubmesh_5k2k_vigem_and_pad.py"
)


def _load_tool():
    spec = importlib.util.spec_from_file_location("wave67_wave3_auditor", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()

SYNTHETIC_FILES: dict[str, str] = {
    "gpu/CMakeLists.txt": (
        "add_executable(image-sample-dref-grad-test EXCLUDE_FROM_ALL "
        "../tests/test_image_sample_dref_grad.cpp)\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": "class Rasterizer {};\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": (
        "PrepareVertexInputs\nBuildVertexInputDescriptors\n"
        "MergeAddressRanges\nFindAddressRangeIndex\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp": (
        "CreateAndRegisterGraphicsPipeline\nCreateAndRegisterComputePipeline\n"
        "EnsureWorkerPipeline\nPrepareComputePipeline\nSuspendFaultRecovery\n"
    ),
    "crates/core/src/launch_settings.rs": (
        'pub fn write_to_map() { let _ = "frame_rate"; }\n'
        "pub fn for_launch() {}\n"
        "pub fn load_for_launch() {}\n"
        "pub const BUTTON_PROMPT_CHOICES: [&str; 4] = [];\n"
    ),
    "crates/core/src/run_env.rs": "pub struct Settings;\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": (
        "BuildVertexInputDescriptors\nabort_on_unknown\n"
        "vk::Format::eUndefined\nAmdGpu::DataFormat::FormatInvalid\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": (
        "struct AddressRange {};\nMergeAddressRanges\nFindAddressRangeIndex\n"
    ),
    "gpu/shim/bbport_render_size.h": (
        "constexpr int kMinWidth = 640;\n"
        "constexpr int kMinHeight = 360;\n"
        "constexpr int kMaxWidth = 7680;\n"
        "constexpr int kMaxHeight = 4320;\n"
        "constexpr int kMaxExtent = 16384;\n"
        "ParseMode::RenderBounds\nParseMode::AlignedRender\nParseResolution\n"
    ),
    "app/src/vm/settings.rs": (
        "use uncharted_core::launch_settings::Display;\n"
        "pub struct Stored { pub display: Display }\n"
        "impl Stored { pub fn with_card(&self) {} }\n"
    ),
    "crates/core/src/render_size.rs": "pub fn parse_resolution() {}\n",
    "crates/core/src/launcher_input.rs": (
        "pub const STICK_THRESHOLD: f32 = 0.6;\n"
        "pub enum PromptStyle { Xbox, PlayStation, Nintendo }\n"
        "pub fn classify() { let _ = (0x054c, 0x057e, 0x045e); }\n"
        "pub fn from_android_device() {}\n"
    ),
    "crates/runtime/src/pad/host.rs": "pub fn poll() {}\n",
    "app/src/input.rs": (
        "use uncharted_core::launcher_input::STICK_THRESHOLD;\n"
        "Style::classify(vendor, mapped_name, os_name)\n"
    ),
    "gpu/shim/bbport_overlay.h": "#pragma once\n",
    "gpu/shim/bbport_overlay.cpp": "// overlay\n",
}


def _write_fixture(root: Path, overrides: dict[str, str] | None = None) -> None:
    files = dict(SYNTHETIC_FILES)
    if overrides:
        files.update(overrides)
    for rel_path, content in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave67Wave3AuditTests(unittest.TestCase):
    def test_01_live_repo_all_checks_clean(self) -> None:
        results = TOOL.run_all_checks(REPO_ROOT)
        self.assertEqual(
            list(results.keys()),
            ["#154", "#115", "#117", "#109", "#158", "#624", "#167"],
        )
        for issue, errs in results.items():
            self.assertEqual(errs, [], f"{issue} failed on live repo: {errs}")

    def test_02_live_repo_cli_json_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = TOOL.main(["--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(all(v == [] for v in payload.values()))

    def test_03_synthetic_fixture_all_checks_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            results = TOOL.run_all_checks(root)
            self.assertTrue(all(v == [] for v in results.values()), results)

    def test_04_issue_154_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_154(root), [])

    def test_05_issue_154_missing_dref_test_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root, {"gpu/CMakeLists.txt": "project(bbgpu)\n"})
            errs = TOOL.check_issue_154(root)
            self.assertTrue(any("image-sample-dref-grad-test" in e for e in errs), errs)

    def test_06_issue_154_missing_rasterizer_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            (root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp").unlink()
            errs = TOOL.check_issue_154(root)
            self.assertTrue(any("vk_rasterizer.cpp" in e for e in errs), errs)

    def test_07_issue_115_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_115(root), [])

    def test_08_issue_115_missing_merge_ranges_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": (
                        "PrepareVertexInputs\nBuildVertexInputDescriptors\n"
                    )
                },
            )
            errs = TOOL.check_issue_115(root)
            self.assertTrue(any("MergeAddressRanges" in e for e in errs), errs)

    def test_09_issue_115_missing_suspend_fault_recovery_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp": (
                        "CreateAndRegisterGraphicsPipeline\n"
                        "CreateAndRegisterComputePipeline\n"
                        "EnsureWorkerPipeline\nPrepareComputePipeline\n"
                    )
                },
            )
            errs = TOOL.check_issue_115(root)
            self.assertTrue(any("SuspendFaultRecovery" in e for e in errs), errs)

    def test_10_issue_117_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_117(root), [])

    def test_11_issue_117_missing_frame_rate_key_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "crates/core/src/launch_settings.rs": (
                        "pub fn write_to_map() {}\npub fn for_launch() {}\n"
                        "pub fn load_for_launch() {}\nBUTTON_PROMPT_CHOICES\n"
                    )
                },
            )
            errs = TOOL.check_issue_117(root)
            self.assertTrue(any("frame_rate" in e for e in errs), errs)

    def test_12_issue_117_missing_run_env_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            (root / "crates/core/src/run_env.rs").unlink()
            errs = TOOL.check_issue_117(root)
            self.assertTrue(any("run_env.rs" in e for e in errs), errs)

    def test_13_issue_109_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_109(root), [])

    def test_14_issue_109_missing_abort_on_unknown_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": (
                        "BuildVertexInputDescriptors\nvk::Format::eUndefined\n"
                        "AmdGpu::DataFormat::FormatInvalid\n"
                    )
                },
            )
            errs = TOOL.check_issue_109(root)
            self.assertTrue(any("abort_on_unknown" in e for e in errs), errs)

    def test_15_issue_109_missing_address_range_struct_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": (
                        "MergeAddressRanges\nFindAddressRangeIndex\n"
                    )
                },
            )
            errs = TOOL.check_issue_109(root)
            self.assertTrue(any("struct AddressRange" in e for e in errs), errs)

    def test_16_issue_158_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_158(root), [])

    def test_17_issue_158_missing_max_width_bound_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shim/bbport_render_size.h": (
                        "kMinWidth = 640\nkMinHeight = 360\nkMaxHeight = 4320\n"
                        "kMaxExtent = 16384\nParseMode::RenderBounds\n"
                        "ParseMode::AlignedRender\nParseResolution\n"
                    )
                },
            )
            errs = TOOL.check_issue_158(root)
            self.assertTrue(any("kMaxWidth = 7680" in e for e in errs), errs)

    def test_18_issue_624_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_624(root), [])

    def test_19_issue_624_missing_sony_vendor_id_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "crates/core/src/launcher_input.rs": (
                        "STICK_THRESHOLD\npub enum PromptStyle\npub fn classify\n"
                        "0x057e\n0x045e\nfrom_android_device\n"
                    )
                },
            )
            errs = TOOL.check_issue_624(root)
            self.assertTrue(any("0x054c" in e for e in errs), errs)

    def test_20_issue_167_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_167(root), [])

    def test_21_issue_167_missing_shared_stick_threshold_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "app/src/input.rs": (
                        "const STICK_THRESHOLD: f32 = 0.6;\n"
                        "Style::classify(vendor, mapped_name, os_name)\n"
                    )
                },
            )
            errs = TOOL.check_issue_167(root)
            self.assertTrue(any("launcher_input::STICK_THRESHOLD" in e for e in errs), errs)

    def test_22_cli_repo_root_failure_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = TOOL.main(["--repo-root", tmp, "--json"])
            self.assertEqual(code, 1)
            payload = json.loads(buf.getvalue())
            self.assertTrue(all(len(v) > 0 for v in payload.values()))

    def test_23_cli_text_mode_reports_pass_for_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = TOOL.main(["--repo-root", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("#154: PASS", buf.getvalue())
            self.assertIn("#167: PASS", buf.getvalue())

    def test_24_spdx_and_standing_rules_hygiene(self) -> None:
        forbidden_tokens = (
            "GPL" + "-3",
            "sub" + "process",
            "dvdroot" + "_ps4",
            "bloodborne" + "-native",
        )
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# SPDX-License-Identifier: GPL-2.0-only\n"))
            for token in forbidden_tokens:
                self.assertNotIn(token, text, f"forbidden token {token!r} in {path.name}")


if __name__ == "__main__":
    unittest.main()
