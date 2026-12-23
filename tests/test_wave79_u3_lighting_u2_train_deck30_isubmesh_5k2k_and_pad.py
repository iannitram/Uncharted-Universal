# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 79 Wave 8 static auditor across clean trees, missing/empty/missing-token/bound mutations, CLI modes, and header hygiene.
# How it fits: Runs 24 isolated unittest cases using TemporaryDirectory and in-process main() calls with zero external dependencies.
# What to read next: tools/check_wave79_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = (
    REPO_ROOT
    / "tools"
    / "check_wave79_u3_lighting_u2_train_deck30_isubmesh_5k2k_and_pad.py"
)


def _load_tool_module():
    spec = importlib.util.spec_from_file_location("wave79_wave8_checker", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool_module()

CLEAN_FILES: dict[str, str] = {
    "gpu/CMakeLists.txt": (
        "add_executable(image-sample-dref-grad-test ../tests/test_image_sample_dref_grad.cpp)\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": (
        "void Draw() {}\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": (
        "PrepareVertexInputs();\n"
        "BuildVertexInputDescriptors();\n"
        "MergeAddressRanges();\n"
        "FindAddressRangeIndex();\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp": (
        "CreateAndRegisterGraphicsPipeline();\n"
        "CreateAndRegisterComputePipeline();\n"
        "EnsureWorkerPipeline();\n"
        "PrepareComputePipeline();\n"
        "SuspendFaultRecovery();\n"
    ),
    "crates/core/src/launch_settings.rs": (
        "pub fn write_to_map() {}\n"
        "pub fn for_launch() {}\n"
        "pub fn load_for_launch() {}\n"
        'const KEY: &str = "frame_rate";\n'
        "pub const BUTTON_PROMPT_CHOICES: &[&str] = &[];\n"
    ),
    "crates/core/src/run_env.rs": "pub const MAX_BENCHMARK_SECONDS: u64 = 60;\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": (
        "void BuildVertexInputDescriptors(bool abort_on_unknown) {\n"
        "  auto fmt = vk::Format::eUndefined;\n"
        "  auto bad = AmdGpu::DataFormat::FormatInvalid;\n"
        "}\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": (
        "struct AddressRange {};\n"
        "void MergeAddressRanges() {}\n"
        "int FindAddressRangeIndex() { return 0; }\n"
    ),
    "gpu/shim/bbport_render_size.h": (
        "constexpr int kMinWidth = 640;\n"
        "constexpr int kMinHeight = 360;\n"
        "constexpr int kMaxWidth = 7680;\n"
        "constexpr int kMaxHeight = 4320;\n"
        "constexpr int kMaxExtent = 16384;\n"
        "// ParseMode::RenderBounds ParseMode::AlignedRender ParseResolution\n"
    ),
    "app/src/vm/settings.rs": (
        "pub struct Stored {\n"
        "    pub display: Display,\n"
        "}\n"
        "use uncharted_core::launch_settings::Display;\n"
        "impl Stored { pub fn with_card() {} }\n"
    ),
    "crates/core/src/render_size.rs": "pub struct RenderSize { pub width: u32, pub height: u32 }\n",
    "crates/core/src/launcher_input.rs": (
        "pub const STICK_THRESHOLD: f32 = 0.5;\n"
        "pub enum PromptStyle { Auto }\n"
        "pub fn classify(v: u16) -> u16 { match v { 0x054c | 0x057e | 0x045e => v, _ => 0 } }\n"
        "pub fn from_android_device() {}\n"
    ),
    "crates/runtime/src/pad/host.rs": (
        "pub const BUTTON_COUNT: usize = 16;\n"
        "pub const BUTTON_TOUCHPAD: usize = 15;\n"
    ),
    "app/src/input.rs": (
        "use uncharted_core::launcher_input::STICK_THRESHOLD;\n"
        "let _ = Style::classify(vendor, mapped_name, os_name);\n"
    ),
    "gpu/shim/bbport_overlay.h": "void Handle(SDL_Event* ev, SDL_Window* win);\n",
    "gpu/shim/bbport_overlay.cpp": 'const char* lang = getenv("BB_LANGUAGE");\n',
}


def _populate_clean(root: Path) -> None:
    for rel_path, content in CLEAN_FILES.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave79Wave8AuditTests(unittest.TestCase):
    def _with_temp_repo(self, mutator=None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean(root)
            if mutator is not None:
                mutator(root)
            return TOOL.audit_repo(root)

    def _assert_issue_flagged(self, report: dict, issue: int) -> None:
        self.assertFalse(report["ok"])
        self.assertFalse(report["clean"])
        self.assertGreaterEqual(report["by_issue"][str(issue)], 1)
        self.assertTrue(any(f["issue"] == issue for f in report["findings"]))

    def test_01_clean_repo_passes(self) -> None:
        report = self._with_temp_repo()
        self.assertEqual(report["wave"], 79)
        self.assertEqual(report["issues"], [154, 115, 117, 109, 158, 624, 167])
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_02_run_audit_alias_matches(self) -> None:
        self.assertIs(TOOL.run_audit, TOOL.audit_repo)

    def test_03_issue_154_missing_cmake(self) -> None:
        report = self._with_temp_repo(lambda r: (r / "gpu/CMakeLists.txt").unlink())
        self._assert_issue_flagged(report, 154)

    def test_04_issue_154_missing_dref_test_entry(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/CMakeLists.txt").write_text("project(gpu)\n", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 154)

    def test_05_issue_154_empty_rasterizer(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp").write_text(
                "   \n", encoding="utf-8"
            )
        )
        self._assert_issue_flagged(report, 154)

    def test_06_issue_115_missing_draw_prep(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp").unlink()
        )
        self._assert_issue_flagged(report, 115)

    def test_07_issue_115_missing_suspend_fault_recovery(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp"
            p.write_text(
                p.read_text(encoding="utf-8").replace("SuspendFaultRecovery", "Removed"),
                encoding="utf-8",
            )

        self._assert_issue_flagged(self._with_temp_repo(mutate), 115)

    def test_08_issue_117_missing_launch_settings(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "crates/core/src/launch_settings.rs").unlink()
        )
        self._assert_issue_flagged(report, 117)

    def test_09_issue_117_missing_frame_rate_key(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "crates/core/src/launch_settings.rs"
            p.write_text(p.read_text(encoding="utf-8").replace('"frame_rate"', '"fps"'), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 117)

    def test_10_issue_117_missing_max_benchmark_seconds(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "crates/core/src/run_env.rs").write_text("pub const X: u32 = 1;\n", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 117)

    def test_11_issue_109_missing_vertex_input_header(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h").unlink()
        )
        self._assert_issue_flagged(report, 109)

    def test_12_issue_109_missing_address_range_struct(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h"
            p.write_text(p.read_text(encoding="utf-8").replace("struct AddressRange", "struct Range"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 109)

    def test_13_issue_158_missing_render_size_header(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shim/bbport_render_size.h").unlink()
        )
        self._assert_issue_flagged(report, 158)

    def test_14_issue_158_invalid_width_bounds(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shim/bbport_render_size.h"
            p.write_text(
                "constexpr int kMinWidth = 640;\n"
                "constexpr int kMinHeight = 360;\n"
                "constexpr int kMaxWidth = 7680;\n"
                "constexpr int kMaxHeight = 4320;\n"
                "constexpr int kMaxExtent = 16384;\n"
                "constexpr int kMinWidth = 9000;\n"
                "ParseMode::RenderBounds ParseMode::AlignedRender ParseResolution\n",
                encoding="utf-8",
            )

        self._assert_issue_flagged(self._with_temp_repo(mutate), 158)

    def test_15_issue_158_empty_render_size_rs(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "crates/core/src/render_size.rs").write_text("", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 158)

    def test_16_issue_158_missing_vm_settings_with_card(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "app/src/vm/settings.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("pub fn with_card", "fn no_card"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 158)

    def test_17_issue_624_missing_vendor_id(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "crates/core/src/launcher_input.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("0x054c", "0x0000"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 624)

    def test_18_issue_624_missing_touchpad_constant(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "crates/runtime/src/pad/host.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("BUTTON_TOUCHPAD", "BTN_NONE"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 624)

    def test_19_issue_167_missing_input_rs_import(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "app/src/input.rs"
            p.write_text("let _ = Style::classify(vendor, mapped_name, os_name);\n", encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 167)

    def test_20_issue_167_missing_overlay_language_token(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shim/bbport_overlay.cpp").write_text("// none\n", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 167)

    def test_21_cli_strict_json_clean_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["error_count"], 0)

    def test_22_cli_repo_root_alias_error_returns_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean(root)
            (root / "gpu/shim/bbport_overlay.h").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertGreaterEqual(payload["by_issue"]["167"], 1)

    def test_23_cli_text_output_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--root", str(root)])
            self.assertEqual(rc, 0)
            self.assertIn("wave=79 ok=True clean=True", buf.getvalue())

    def test_24_own_file_header_and_hygiene(self) -> None:
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
            self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[2].startswith("# How it fits:"))
            self.assertTrue(lines[3].startswith("# What to read next:"))
            self.assertNotIn("sub" + "process", text)
            self.assertNotIn("GPL" + "-3", text)
            self.assertIsNone(re.search(r"CUSA\d{5}", text))


if __name__ == "__main__":
    unittest.main()
