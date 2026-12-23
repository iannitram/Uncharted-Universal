# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 79 Wave 7 static auditor across clean trees, missing/empty/missing-token/ordering mutations, CLI modes, and header hygiene.
# How it fits: Runs 24 isolated unittest cases using TemporaryDirectory and in-process main() calls with zero external dependencies.
# What to read next: tools/check_wave79_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py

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
    / "check_wave79_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py"
)


def _load_tool_module():
    spec = importlib.util.spec_from_file_location("wave79_wave7_checker", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool_module()

CLEAN_FILES: dict[str, str] = {
    "crates/runtime/src/pad/hooks.rs": (
        "super::u2sniper::gate_on_102();\n"
        "gate_off_102();\n"
        "gate_on_100();\n"
        "gate_off_100();\n"
        "animate_100();\n"
    ),
    "crates/runtime/src/pad/u2sniper.rs": (
        "struct GuestRegs {}\n"
        "static STATE: OnceLock<u32> = OnceLock::new();\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h": (
        "void ReadbackImageToHost() {\n"
        "  if (size == 0 || width == 0 || height == 0 || !on_complete) return;\n"
        "  scheduler.Record();\n"
        "}\n"
    ),
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": (
        "void TextureCache::TinyReadback() { /* BB_TINY_READBACK */ }\n"
        "void TextureCache::ProcessDownloadImages() {\n"
        "  // BB_GC_PRESSURE_PERCENT critical_gc_memory\n"
        "}\n"
    ),
    "gpu/shim/bbport_toggles.h": (
        "#define bb_setjmp setjmp\n"
        "#define bb_longjmp longjmp\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h": (
        "enum ImageAllocPolicy { RelaxedBudget };\n"
        "enum ImageAllocPath { HostFallback };\n"
        "void AllocateImageWithFallback() { Reclaim(); }\n"
    ),
    "gpu/shadps4/video_core/buffer_cache/arena_probation.h": (
        "void FreeArenaRun() {}\n"
    ),
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
        "void BufferCache::DeferGuestCopy() { /* BB_SCALAR_COPY64_DEFER */ }\n"
    ),
    "crates/core/src/tune.rs": "pub const DEFAULT_TUNE: u32 = 1;\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp": (
        '#include "vk_image_readback.h"\n'
        "void Presenter::PrepareFrame() { ReadbackImageToHost(); }\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": (
        "void DrainDrawPipe() { scheduler.PopPendingOperations(); }\n"
        "void NoteSmallWrittenBuffers() { /* BB_COPY64_EOP_READBACK */ }\n"
    ),
    "gpu/shim/bbgpu.cpp": (
        "void ActiveRenderSize() {\n"
        "  BbRenderSizeParse::ParseResolution();\n"
        "  // BB_GAME_RES BB_WINDOW_SIZE\n"
        "}\n"
    ),
    "crates/core/src/profile.rs": (
        "pub fn parse_cpu_model() {}\n"
        "pub fn host_device_strings() {}\n"
        "pub fn detect_host() {}\n"
    ),
    "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp": (
        '#include "bbport_nan_guard.h"\n'
        "auto a = BbNanGuard::ExportNanGuard();\n"
        "auto b = BbNanGuard::NanGuardMode();\n"
        "auto c = OpIsNan(v);\n"
        "auto d = OpFClamp(v, -65504.0f, 65504.0f);\n"
    ),
    "gpu/shim/bbport_nan_guard.h": "// BB_NAN_GUARD\n",
    "gpu/third_party/sirit/include/sirit/sirit.h": "void OpNClamp() {}\n",
}


def _populate_clean(root: Path) -> None:
    for rel_path, content in CLEAN_FILES.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave79Wave7AuditTests(unittest.TestCase):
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
        self.assertEqual(report["issues"], [430, 191, 140, 112, 111, 157, 130])
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_02_run_audit_alias_matches(self) -> None:
        self.assertIs(TOOL.run_audit, TOOL.audit_repo)

    def test_03_issue_430_missing_hooks_rs(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "crates/runtime/src/pad/hooks.rs").unlink()
        )
        self._assert_issue_flagged(report, 430)

    def test_04_issue_430_missing_animate_token(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "crates/runtime/src/pad/hooks.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("animate_100", "gone"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 430)

    def test_05_issue_430_empty_u2sniper_rs(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "crates/runtime/src/pad/u2sniper.rs").write_text("   \n", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 430)

    def test_06_issue_191_missing_readback_header(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h").unlink()
        )
        self._assert_issue_flagged(report, 191)

    def test_07_issue_191_missing_tiny_readback_token(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("BB_TINY_READBACK", "REMOVED"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 191)

    def test_08_issue_191_missing_longjmp_toggle(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shim/bbport_toggles.h").write_text("#define bb_setjmp 1\n", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 191)

    def test_09_issue_140_missing_vram_header(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h").unlink()
        )
        self._assert_issue_flagged(report, 140)

    def test_10_issue_140_missing_host_fallback_token(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h"
            p.write_text(p.read_text(encoding="utf-8").replace("HostFallback", "NoFallback"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 140)

    def test_11_issue_140_empty_tune_rs(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "crates/core/src/tune.rs").write_text("", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 140)

    def test_12_issue_112_missing_presenter_readback(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("ReadbackImageToHost", "NoOp"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 112)

    def test_13_issue_112_missing_drain_draw_pipe(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("DrainDrawPipe", "Skip"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 112)

    def test_14_issue_111_missing_gc_pressure_percent(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("BB_GC_PRESSURE_PERCENT", "NONE"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 111)

    def test_15_issue_111_missing_copy64_eop_readback(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("BB_COPY64_EOP_READBACK", "NONE"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 111)

    def test_16_issue_157_missing_bbgpu_cpp(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shim/bbgpu.cpp").unlink()
        )
        self._assert_issue_flagged(report, 157)

    def test_17_issue_157_missing_detect_host_fn(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "crates/core/src/profile.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("pub fn detect_host", "fn hidden"), encoding="utf-8")

        self._assert_issue_flagged(self._with_temp_repo(mutate), 157)

    def test_18_issue_130_missing_nan_guard_header(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/shim/bbport_nan_guard.h").unlink()
        )
        self._assert_issue_flagged(report, 130)

    def test_19_issue_130_reversed_isnan_fclamp_order(self) -> None:
        def mutate(r: Path) -> None:
            p = r / "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp"
            p.write_text(
                '#include "bbport_nan_guard.h"\n'
                "BbNanGuard::ExportNanGuard();\n"
                "BbNanGuard::NanGuardMode();\n"
                "OpFClamp(v, -65504.0f, 65504.0f);\n"
                "OpIsNan(v);\n",
                encoding="utf-8",
            )

        report = self._with_temp_repo(mutate)
        self._assert_issue_flagged(report, 130)
        self.assertTrue(any("strictly before" in f["message"] for f in report["findings"]))

    def test_20_issue_130_missing_opnclamp(self) -> None:
        report = self._with_temp_repo(
            lambda r: (r / "gpu/third_party/sirit/include/sirit/sirit.h").write_text("// empty\n", encoding="utf-8")
        )
        self._assert_issue_flagged(report, 130)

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
            (root / "crates/core/src/tune.rs").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertGreaterEqual(payload["by_issue"]["140"], 1)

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
