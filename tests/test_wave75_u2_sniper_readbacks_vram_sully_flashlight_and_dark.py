# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 75 Wave 7 auditor invariants.
# How it fits: Builds synthetic repos in TemporaryDirectory to test clean pass, mutations, NaN order, and CLI exit codes.
# What to read next: tools/check_wave75_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py for audited rules.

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
    / "check_wave75_u2_sniper_readbacks_vram_sully_flashlight_and_dark.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location("wave75_w7_auditor", MOD_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUD = _load_auditor()

CLEAN_FILES = {
    "crates/runtime/src/pad/hooks.rs": (
        "super::u2sniper::gate_on_102\ngate_off_102\ngate_on_100\ngate_off_100\nanimate_100\n"
    ),
    "crates/runtime/src/pad/u2sniper.rs": "GuestRegs\nOnceLock\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h": (
        "ReadbackImageToHost\nsize == 0 || width == 0 || height == 0 || !on_complete\nscheduler.Record\n"
    ),
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": (
        "TextureCache::TinyReadback\nBB_TINY_READBACK\n"
        "TextureCache::ProcessDownloadImages\nBB_GC_PRESSURE_PERCENT\ncritical_gc_memory\n"
    ),
    "gpu/shim/bbport_toggles.h": "bb_setjmp\nbb_longjmp\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h": (
        "AllocateImageWithFallback\nImageAllocPolicy\nImageAllocPath\nReclaim(\nRelaxedBudget\nHostFallback\n"
    ),
    "gpu/shadps4/video_core/buffer_cache/arena_probation.h": "FreeArenaRun\n",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
        "BufferCache::DeferGuestCopy\nBB_SCALAR_COPY64_DEFER\n"
    ),
    "crates/core/src/tune.rs": "pub fn default_tune() {}\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp": (
        "vk_image_readback.h\nReadbackImageToHost\nPresenter::PrepareFrame\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": (
        "DrainDrawPipe\nscheduler.PopPendingOperations()\nNoteSmallWrittenBuffers\nBB_COPY64_EOP_READBACK\n"
    ),
    "gpu/shim/bbgpu.cpp": (
        "ActiveRenderSize\nBbRenderSizeParse::ParseResolution\nBB_GAME_RES\nBB_WINDOW_SIZE\n"
    ),
    "crates/core/src/profile.rs": (
        "pub fn parse_cpu_model() {}\npub fn host_device_strings() {}\npub fn detect_host() {}\n"
    ),
    "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp": (
        "bbport_nan_guard.h\nBbNanGuard::ExportNanGuard()\nBbNanGuard::NanGuardMode()\n"
        "OpIsNan\nOpFClamp\n65504.0f\n"
    ),
    "gpu/shim/bbport_nan_guard.h": "BB_NAN_GUARD\n",
    "gpu/third_party/sirit/include/sirit/sirit.h": "OpNClamp\n",
}

P_HOOKS = "crates/runtime/src/pad/hooks.rs"
P_SNIPER = "crates/runtime/src/pad/u2sniper.rs"
P_READBACK = "gpu/shadps4/video_core/renderer_vulkan/vk_image_readback.h"
P_TEX = "gpu/shadps4/video_core/texture_cache/texture_cache.cpp"
P_TOG = "gpu/shim/bbport_toggles.h"
P_VRAM = "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h"
P_ARENA = "gpu/shadps4/video_core/buffer_cache/arena_probation.h"
P_BUF = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
P_TUNE = "crates/core/src/tune.rs"
P_PRES = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
P_RAST = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
P_BBGPU = "gpu/shim/bbgpu.cpp"
P_PROF = "crates/core/src/profile.rs"
P_SPIRV = "gpu/shadps4/shader_recompiler/backend/spirv/spirv_emit_context.cpp"
P_NANG = "gpu/shim/bbport_nan_guard.h"
P_SIRIT = "gpu/third_party/sirit/include/sirit/sirit.h"


def _make_clean_repo(root: Path) -> None:
    for rel, content in CLEAN_FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def _drop(root: Path, rel: str, token: str) -> None:
    p = root / rel
    p.write_text(p.read_text(encoding="utf-8").replace(token, ""), encoding="utf-8")


class Wave75Wave7AuditorTests(unittest.TestCase):
    def _audit(self, fn) -> dict:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_clean_repo(root)
            fn(root)
            return AUD.audit_repo(root)

    def test_01_clean_repo_passes(self) -> None:
        r = self._audit(lambda _p: None)
        self.assertEqual(r["wave"], 75)
        self.assertEqual(r["issues"], [430, 191, 140, 112, 111, 157, 130])
        self.assertTrue(r["clean"] and r["ok"])
        self.assertEqual((r["error_count"], r["warning_count"], r["total_findings"]), (0, 0, 0))
        self.assertEqual(set(r["by_issue"]), {"430", "191", "140", "112", "111", "157", "130"})

    def test_02_constants_match_contract(self) -> None:
        self.assertEqual(AUD.WAVE, 75)
        self.assertEqual(AUD.ISSUES, (430, 191, 140, 112, 111, 157, 130))

    def test_03_430_missing_hooks_rs(self) -> None:
        r = self._audit(lambda p: (p / P_HOOKS).unlink())
        self.assertEqual(r["by_issue"]["430"], 1)
        self.assertFalse(r["ok"])

    def test_04_430_missing_animate_100(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_HOOKS, "animate_100"))["by_issue"]["430"], 1)

    def test_05_430_missing_u2sniper_oncelock(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_SNIPER, "OnceLock"))["by_issue"]["430"], 1)

    def test_06_191_missing_readback_guard(self) -> None:
        tok = "size == 0 || width == 0 || height == 0 || !on_complete"
        self.assertEqual(self._audit(lambda p: _drop(p, P_READBACK, tok))["by_issue"]["191"], 1)

    def test_07_191_missing_tiny_readback_toggle(self) -> None:
        r = self._audit(lambda p: _drop(p, P_TEX, "BB_TINY_READBACK"))
        self.assertEqual((r["by_issue"]["191"], r["by_issue"]["111"]), (1, 0))

    def test_08_191_missing_bb_longjmp(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_TOG, "bb_longjmp"))["by_issue"]["191"], 1)

    def test_09_140_missing_vram_host_fallback(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_VRAM, "HostFallback"))["by_issue"]["140"], 1)

    def test_10_140_missing_arena_probation(self) -> None:
        self.assertEqual(self._audit(lambda p: (p / P_ARENA).unlink())["by_issue"]["140"], 1)

    def test_11_140_missing_defer_guest_copy(self) -> None:
        tok = "BufferCache::DeferGuestCopy"
        self.assertEqual(self._audit(lambda p: _drop(p, P_BUF, tok))["by_issue"]["140"], 1)

    def test_12_140_empty_tune_rs(self) -> None:
        r = self._audit(lambda p: (p / P_TUNE).write_text("  \n", encoding="utf-8"))
        self.assertEqual(r["by_issue"]["140"], 1)

    def test_13_112_missing_presenter_prepare_frame(self) -> None:
        tok = "Presenter::PrepareFrame"
        self.assertEqual(self._audit(lambda p: _drop(p, P_PRES, tok))["by_issue"]["112"], 1)

    def test_14_112_missing_drain_draw_pipe(self) -> None:
        r = self._audit(lambda p: _drop(p, P_RAST, "DrainDrawPipe"))
        self.assertEqual((r["by_issue"]["112"], r["by_issue"]["111"]), (1, 0))

    def test_15_111_missing_gc_pressure_percent(self) -> None:
        tok = "BB_GC_PRESSURE_PERCENT"
        self.assertEqual(self._audit(lambda p: _drop(p, P_TEX, tok))["by_issue"]["111"], 1)

    def test_16_111_missing_eop_readback(self) -> None:
        tok = "BB_COPY64_EOP_READBACK"
        self.assertEqual(self._audit(lambda p: _drop(p, P_RAST, tok))["by_issue"]["111"], 1)

    def test_17_157_missing_bb_window_size(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_BBGPU, "BB_WINDOW_SIZE"))["by_issue"]["157"], 1)

    def test_18_157_missing_detect_host(self) -> None:
        tok = "pub fn detect_host"
        self.assertEqual(self._audit(lambda p: _drop(p, P_PROF, tok))["by_issue"]["157"], 1)

    def test_19_130_clamp_before_isnan_fails(self) -> None:
        bad = CLEAN_FILES[P_SPIRV].replace("OpIsNan\nOpFClamp", "OpFClamp\nOpIsNan")
        r = self._audit(lambda p: (p / P_SPIRV).write_text(bad, encoding="utf-8"))
        self.assertEqual(r["by_issue"]["130"], 1)
        self.assertIn("strictly before", r["findings"][0]["message"])

    def test_20_130_missing_nan_guard_header_token(self) -> None:
        r = self._audit(lambda p: (p / P_NANG).write_text("// empty\n", encoding="utf-8"))
        self.assertEqual(r["by_issue"]["130"], 1)

    def test_21_130_missing_sirit_op_nclamp(self) -> None:
        self.assertEqual(self._audit(lambda p: _drop(p, P_SIRIT, "OpNClamp"))["by_issue"]["130"], 1)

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
            (root / P_NANG).unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUD.main(["--repo-root", td])
            self.assertEqual(rc, 1)
            self.assertIn("[#130]", buf.getvalue())

    def test_24_cli_dirty_json_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_clean_repo(root)
            (root / P_SNIPER).unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUD.main(["--root", td, "--json", "--strict"])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(buf.getvalue())["by_issue"]["430"], 1)


if __name__ == "__main__":
    unittest.main()
