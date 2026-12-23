# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 67 Neon Wave 2 static auditor (exact count: 24 tests)."""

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
TOOL_PATH = REPO_ROOT / "tools" / "check_wave67_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("wave67_wave2_auditor", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()

SYNTHETIC_FILES: dict[str, str] = {
    "crates/runtime/src/pad/hooks.rs": "\n".join(
        [
            "super::u2sniper::gate_on_102",
            "super::u2sniper::gate_off_102",
            "super::u2sniper::gate_on_100",
            "super::u2sniper::gate_off_100",
            "super::u2sniper::animate_100",
        ]
    ),
    "crates/runtime/src/pad/u2sniper.rs": "pub fn animate_100() {}\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h": (
        "ReadbackImageToHost\n"
        "size == 0 || width == 0 || height == 0 || !on_complete\n"
        "scheduler.Record\n"
    ),
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": (
        "TextureCache::TinyReadback\n"
        "BB_TINY_READBACK\n"
        "TextureCache::ProcessDownloadImages\n"
        "BB_GC_PRESSURE_PERCENT\n"
        "critical_gc_memory\n"
    ),
    "gpu/shim/bbport_toggles.h": "#pragma once\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h": (
        "AllocateImageWithFallback\nImageAllocPolicy\nImageAllocPath\n"
        "Reclaim(\nRelaxedBudget\nHostFallback\n"
    ),
    "gpu/shadps4/video_core/buffer_cache/arena_probation.h": "#pragma once\n",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
        "BufferCache::DeferGuestCopy\nBB_SCALAR_COPY64_DEFER\n"
    ),
    "crates/core/src/tune.rs": "pub struct Tune;\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp": (
        '#include "vk_image_readback.h"\nReadbackImageToHost\nPresenter::PrepareFrame\n'
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": (
        "DrainDrawPipe\nscheduler.PopPendingOperations()\n"
        "NoteSmallWrittenBuffers\nBB_COPY64_EOP_READBACK\n"
    ),
    "gpu/shim/bbgpu.cpp": (
        "ActiveRenderSize\nBbRenderSizeParse::ParseResolution\nBB_GAME_RES\nBB_WINDOW_SIZE\n"
    ),
    "crates/core/src/profile.rs": (
        "pub fn parse_cpu_model() {}\npub fn host_device_strings() {}\npub fn detect_host() {}\n"
    ),
    "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp": (
        '#include "bbport_nan_guard.h"\n'
        "BbNanGuard::ExportNanGuard()\n"
        "BbNanGuard::NanGuardMode()\n"
        "value = ctx.OpSelect(ctx.F32[1], ctx.OpIsNan(ctx.U1[1], value), z, value);\n"
        "value = ctx.OpFClamp(ctx.F32[1], value, neg, 65504.0f);\n"
    ),
    "gpu/shim/bbport_nan_guard.h": "#pragma once\n",
    "gpu/third_party/sirit/include/sirit/sirit.h": "#pragma once\n",
}


def _write_fixture(root: Path, overrides: dict[str, str] | None = None) -> None:
    files = dict(SYNTHETIC_FILES)
    if overrides:
        files.update(overrides)
    for rel_path, content in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave67Wave2AuditTests(unittest.TestCase):
    def test_01_live_repo_all_checks_clean(self) -> None:
        results = TOOL.run_all_checks(REPO_ROOT)
        self.assertEqual(
            list(results.keys()),
            ["#430", "#191", "#140", "#112", "#111", "#157", "#130"],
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

    def test_04_issue_430_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_430(root), [])

    def test_05_issue_430_missing_gate_hook_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "crates/runtime/src/pad/hooks.rs": (
                        "super::u2sniper::gate_on_102\nsuper::u2sniper::gate_off_102\n"
                    )
                },
            )
            errs = TOOL.check_issue_430(root)
            self.assertTrue(any("gate_on_100" in e for e in errs), errs)

    def test_06_issue_430_missing_u2sniper_module_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            (root / "crates/runtime/src/pad/u2sniper.rs").unlink()
            errs = TOOL.check_issue_430(root)
            self.assertTrue(any("u2sniper.rs" in e for e in errs), errs)

    def test_07_issue_191_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_191(root), [])

    def test_08_issue_191_missing_zero_guard_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h": (
                        "ReadbackImageToHost\nscheduler.Record\n"
                    )
                },
            )
            errs = TOOL.check_issue_191(root)
            self.assertTrue(any("size == 0" in e for e in errs), errs)

    def test_09_issue_191_missing_tiny_readback_env_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": (
                        "TextureCache::TinyReadback\n"
                    )
                },
            )
            errs = TOOL.check_issue_191(root)
            self.assertTrue(any("BB_TINY_READBACK" in e for e in errs), errs)

    def test_10_issue_140_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_140(root), [])

    def test_11_issue_140_missing_host_fallback_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h": (
                        "AllocateImageWithFallback\nImageAllocPolicy\nImageAllocPath\n"
                        "Reclaim(\nRelaxedBudget\n"
                    )
                },
            )
            errs = TOOL.check_issue_140(root)
            self.assertTrue(any("HostFallback" in e for e in errs), errs)

    def test_12_issue_140_missing_arena_probation_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            (root / "gpu/shadps4/video_core/buffer_cache/arena_probation.h").unlink()
            errs = TOOL.check_issue_140(root)
            self.assertTrue(any("arena_probation.h" in e for e in errs), errs)

    def test_13_issue_112_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_112(root), [])

    def test_14_issue_112_missing_presenter_helper_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp": (
                        "Presenter::PrepareFrame\n"
                    )
                },
            )
            errs = TOOL.check_issue_112(root)
            self.assertTrue(any("ReadbackImageToHost" in e for e in errs), errs)

    def test_15_issue_112_missing_drain_draw_pipe_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": (
                        "scheduler.PopPendingOperations()\n"
                    )
                },
            )
            errs = TOOL.check_issue_112(root)
            self.assertTrue(any("DrainDrawPipe" in e for e in errs), errs)

    def test_16_issue_111_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_111(root), [])

    def test_17_issue_111_missing_gc_pressure_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": (
                        "TextureCache::ProcessDownloadImages\ncritical_gc_memory\n"
                    )
                },
            )
            errs = TOOL.check_issue_111(root)
            self.assertTrue(any("BB_GC_PRESSURE_PERCENT" in e for e in errs), errs)

    def test_18_issue_157_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_157(root), [])

    def test_19_issue_157_missing_parse_resolution_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {"gpu/shim/bbgpu.cpp": "ActiveRenderSize\nBB_GAME_RES\nBB_WINDOW_SIZE\n"},
            )
            errs = TOOL.check_issue_157(root)
            self.assertTrue(any("ParseResolution" in e for e in errs), errs)

    def test_20_issue_130_positive_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(root)
            self.assertEqual(TOOL.check_issue_130(root), [])

    def test_21_issue_130_inverted_nan_clamp_order_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                {
                    "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp": (
                        '#include "bbport_nan_guard.h"\n'
                        "BbNanGuard::ExportNanGuard()\n"
                        "BbNanGuard::NanGuardMode()\n"
                        "value = ctx.OpFClamp(ctx.F32[1], value, neg, 65504.0f);\n"
                        "value = ctx.OpSelect(ctx.F32[1], ctx.OpIsNan(ctx.U1[1], value), z, value);\n"
                    )
                },
            )
            errs = TOOL.check_issue_130(root)
            self.assertTrue(any("before OpFClamp" in e for e in errs), errs)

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
            self.assertIn("#430: PASS", buf.getvalue())
            self.assertIn("#130: PASS", buf.getvalue())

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
