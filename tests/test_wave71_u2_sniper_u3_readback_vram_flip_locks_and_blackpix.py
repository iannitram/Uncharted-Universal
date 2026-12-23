# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 71 Wave 2 static auditor behavior with 24 isolated unit tests.
# How it fits: Dynamically loads tools/check_wave71_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py and runs CLI in-process.
# What to read next: tools/check_wave71_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py and docs/wave71-u2-sniper-gpu-readbacks-vram-locks-and-train-perf-plan.md.
"""Unit tests for Wave 71 Wave 2 auditor (24 test methods)."""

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
TOOL_PATH = LIVE_ROOT / "tools" / "check_wave71_u2_sniper_u3_readback_vram_flip_locks_and_blackpix.py"

_SPEC = importlib.util.spec_from_file_location("wave71_w2_auditor", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = AUDITOR
_SPEC.loader.exec_module(AUDITOR)

FIXTURE = {
    "crates/runtime/src/pad/hooks.rs": (
        "super::u2sniper::gate_on_102 gate_off_102 gate_on_100 gate_off_100 animate_100"
    ),
    "crates/runtime/src/pad/u2sniper.rs": "GuestRegs OnceLock",
    "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h": (
        "ReadbackImageToHost size == 0 || width == 0 || height == 0 || !on_complete scheduler.Record"
    ),
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": (
        "TextureCache::TinyReadback BB_TINY_READBACK "
        "TextureCache::ProcessDownloadImages BB_GC_PRESSURE_PERCENT critical_gc_memory"
    ),
    "gpu/shim/bbport_toggles.h": "bb_setjmp bb_longjmp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h": (
        "AllocateImageWithFallback ImageAllocPolicy ImageAllocPath Reclaim( RelaxedBudget HostFallback"
    ),
    "gpu/shadps4/video_core/buffer_cache/arena_probation.h": "FreeArenaRun",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
        "BufferCache::DeferGuestCopy BB_SCALAR_COPY64_DEFER"
    ),
    "crates/core/src/tune.rs": "pub fn tune() {}",
    "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp": (
        "vk_image_readback.h ReadbackImageToHost Presenter::PrepareFrame"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": (
        "DrainDrawPipe scheduler.PopPendingOperations() NoteSmallWrittenBuffers BB_COPY64_EOP_READBACK"
    ),
    "gpu/shim/bbgpu.cpp": (
        "ActiveRenderSize BbRenderSizeParse::ParseResolution BB_GAME_RES BB_WINDOW_SIZE"
    ),
    "crates/core/src/profile.rs": (
        "pub fn parse_cpu_model pub fn host_device_strings pub fn detect_host"
    ),
    "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp": (
        "bbport_nan_guard.h BbNanGuard::ExportNanGuard() BbNanGuard::NanGuardMode() "
        "OpIsNan OpFClamp 65504.0f"
    ),
    "gpu/shim/bbport_nan_guard.h": "BB_NAN_GUARD",
    "gpu/third_party/sirit/include/sirit/sirit.h": "OpNClamp",
}


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _make_clean(root: Path) -> None:
    for rel, text in FIXTURE.items():
        _write(root, rel, text + "\n")


class Wave71Wave2AuditorTests(unittest.TestCase):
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
        self.assertEqual(AUDITOR.ISSUES, (430, 191, 140, 112, 111, 157, 130))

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
        self.assertEqual(rep["issues"], [430, 191, 140, 112, 111, 157, 130])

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
            (root / "crates/core/src/tune.rs").unlink()
            code, out = self._cli(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(code, 1)
            self.assertGreaterEqual(json.loads(out)["by_issue"]["140"], 1)

    def test_07_430_missing_gate_hook(self) -> None:
        rep = self._audit("crates/runtime/src/pad/hooks.rs", "super::u2sniper::gate_on_102")
        self.assertGreaterEqual(rep["by_issue"]["430"], 1)

    def test_08_430_empty_u2sniper_rs(self) -> None:
        rep = self._audit("crates/runtime/src/pad/u2sniper.rs", "  \n")
        self.assertGreaterEqual(rep["by_issue"]["430"], 1)

    def test_09_430_missing_oncelock(self) -> None:
        rep = self._audit("crates/runtime/src/pad/u2sniper.rs", "GuestRegs")
        self.assertEqual(rep["by_issue"]["430"], 1)

    def test_10_191_missing_zero_size_guard(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h",
            "ReadbackImageToHost scheduler.Record",
        )
        self.assertEqual(rep["by_issue"]["191"], 1)

    def test_11_191_missing_tiny_readback_toggle(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
            "TextureCache::ProcessDownloadImages BB_GC_PRESSURE_PERCENT critical_gc_memory",
        )
        self.assertEqual(rep["by_issue"]["191"], 2)

    def test_12_191_missing_bb_longjmp(self) -> None:
        rep = self._audit("gpu/shim/bbport_toggles.h", "bb_setjmp")
        self.assertEqual(rep["by_issue"]["191"], 1)

    def test_13_140_missing_vram_fallback_token(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
            "AllocateImageWithFallback ImageAllocPolicy ImageAllocPath Reclaim( RelaxedBudget",
        )
        self.assertEqual(rep["by_issue"]["140"], 1)

    def test_14_140_missing_arena_probation(self) -> None:
        rep = self._audit("gpu/shadps4/video_core/buffer_cache/arena_probation.h", None)
        self.assertEqual(rep["by_issue"]["140"], 1)

    def test_15_140_missing_defer_guest_copy(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
            "BB_SCALAR_COPY64_DEFER",
        )
        self.assertEqual(rep["by_issue"]["140"], 1)

    def test_16_112_missing_presenter_readback(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
            "Presenter::PrepareFrame",
        )
        self.assertEqual(rep["by_issue"]["112"], 2)

    def test_17_112_missing_drain_draw_pipe(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
            "scheduler.PopPendingOperations() NoteSmallWrittenBuffers BB_COPY64_EOP_READBACK",
        )
        self.assertEqual(rep["by_issue"]["112"], 1)

    def test_18_111_missing_gc_pressure_percent(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
            "TextureCache::TinyReadback BB_TINY_READBACK "
            "TextureCache::ProcessDownloadImages critical_gc_memory",
        )
        self.assertEqual(rep["by_issue"]["111"], 1)

    def test_19_111_missing_eop_readback(self) -> None:
        rep = self._audit(
            "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
            "DrainDrawPipe scheduler.PopPendingOperations() NoteSmallWrittenBuffers",
        )
        self.assertEqual(rep["by_issue"]["111"], 1)

    def test_20_157_missing_parse_resolution_call(self) -> None:
        rep = self._audit("gpu/shim/bbgpu.cpp", "ActiveRenderSize BB_GAME_RES BB_WINDOW_SIZE")
        self.assertEqual(rep["by_issue"]["157"], 1)

    def test_21_157_missing_detect_host(self) -> None:
        rep = self._audit(
            "crates/core/src/profile.rs",
            "pub fn parse_cpu_model pub fn host_device_strings",
        )
        self.assertEqual(rep["by_issue"]["157"], 1)

    def test_22_130_opfclamp_before_opisnan_fails(self) -> None:
        rep = self._audit(
            "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp",
            "bbport_nan_guard.h BbNanGuard::ExportNanGuard() BbNanGuard::NanGuardMode() "
            "OpFClamp OpIsNan 65504.0f",
        )
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["by_issue"]["130"], 1)
        self.assertIn("BEFORE", rep["findings"][0]["message"])

    def test_23_130_missing_bb_nan_guard(self) -> None:
        rep = self._audit("gpu/shim/bbport_nan_guard.h", "// empty")
        self.assertEqual(rep["by_issue"]["130"], 1)

    def test_24_130_missing_opnclamp_in_sirit(self) -> None:
        rep = self._audit("gpu/third_party/sirit/include/sirit/sirit.h", "OpIsNan")
        self.assertEqual(rep["by_issue"]["130"], 1)


if __name__ == "__main__":
    unittest.main()
