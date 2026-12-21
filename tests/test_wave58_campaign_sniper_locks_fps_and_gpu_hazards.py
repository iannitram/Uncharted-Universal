# Teaching guide — What it does: Verifies Wave 58 Wave 4 campaign/GPU/pacing auditor across synthetic passing/failing fixtures, CLI modes, and source hygiene.
# How it fits: Pure stdlib unittest suite (24 tests) for tools/check_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py.
# What to read next: tools/check_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py and docs/wave58-campaign-soak-acceptance-and-platform-hygiene-plan.md.
#
# License: GPL-2.0-only
"""Unit tests for Wave 58 Wave 4 auditor (#430, #112, #111, #157, #130, #154, #160)."""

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

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave58_campaign_sniper_locks_fps_and_gpu_hazards.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave58-campaign-soak-acceptance-and-platform-hygiene-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot_" + "ps4"
_FORBIDDEN_PROC_TOKEN = "sub" + "process"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave58_campaign_sniper_locks_fps_and_gpu_hazards", CHECKER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


def _build_clean_repo(root: Path) -> None:
    # #430
    _write(
        root,
        "PEERS.md",
        "# Peers\n- #430 adopted under GPL-2.0: e8d4a6b, fc5be37, f0458df, 76781d2\n",
    )
    _write(
        root,
        "crates/runtime/src/hooks/u2_monastery_sniper.rs",
        "pub fn monastery_gate_hold(live_npc_count: u32) -> bool {\n"
        "    bridge_sniper_guard(live_npc_count)\n"
        "}\n",
    )

    # #112
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
        "class BufferCache { bool IsRegionGpuModified(); /* gpu_modified_ranges */ };\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// gpu_modified_ranges, IsRegionGpuModified, invalidate_stale_vb\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "// lock_order enforced via std::scoped_lock; deferred_flip\n",
    )
    _write(
        root,
        "gpu/shim/landing_gate.h",
        "#pragma once\n// flip_wait_timeout release_before_wait\n",
    )

    # #111 & #157
    _write(
        root,
        "crates/core/src/run_env.rs",
        'pub const BB_READBACK_SMALL_GATE: &str = "BB_READBACK_SMALL_GATE";\n'
        'pub const BB_COPY64_EOP_READBACK: &str = "BB_COPY64_EOP_READBACK";\n'
        'pub const BB_FRAME_STATS: &str = "BB_FRAME_STATS";\n',
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "// location_scope recipe_gate for jungle_ch2\n",
    )
    _write(
        root,
        "crates/runtime/src/time.rs",
        "// Mailbox and FIFO timestep pacing 30/60 Hz\n"
        "pub const fps_delta_budget: u32 = 5;\n",
    )

    # #130, #154, #160
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// BB_READBACK_SMALL_GATE BB_COPY64_EOP_READBACK\n"
        "// blend_format_guard cookie_texture_guard sanitize_nan_position\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// zero_init_unfilled post_process_barrier shadow_cookie_binding\n",
    )


class TestWave58CampaignSniperLocksFpsAndGpuHazards(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_constants(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 58)
        self.assertEqual(self.mod.ISSUES, [430, 112, 111, 157, 130, 154, 160])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

    def test_source_hygiene_and_teaching_headers(self) -> None:
        for path in (CHECKER_PATH, Path(__file__)):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))
            self.assertEqual(lines[3], "#")
            self.assertEqual(lines[4], "# License: GPL-2.0-only")
            text = "\n".join(lines)
            self.assertNotIn(_FORBIDDEN_PROC_TOKEN, text)
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
            self.assertIsNone(_TITLE_ID_RE.search(text))
            self.assertNotIn(_DVDROOT_TOKEN, text)
        plan_text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        self.assertNotIn(_FORBIDDEN_LICENSE, plan_text)
        self.assertIsNone(_TITLE_ID_RE.search(plan_text))
        self.assertNotIn(_DVDROOT_TOKEN, plan_text)

    def test_live_repo_non_strict_report_mode(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["wave"], 58)
        self.assertEqual(report["issues"], [430, 112, 111, 157, 130, 154, 160])

    def test_empty_repo_non_strict_zero_and_strict_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_report = self.mod.main(["--repo-root", tmp, "--json"])
            self.assertEqual(rc_report, 0)
            rep = json.loads(buf.getvalue())
            self.assertFalse(rep["passed"])
            self.assertGreater(rep["finding_count"], 0)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_strict = self.mod.main(["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_passing_synthetic_repo_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["finding_count"], 0)

    def test_430_flags_missing_peer_provenance_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "PEERS.md", "# Peers\n- #430 GPL-2.0 e8d4a6b\n")
            res = self.mod.check_430_u2_monastery_sniper_gate_hold_hook(root)
            self.assertIn("U2_MONASTERY_PEER_PROVENANCE_MISSING", _codes(res))

    def test_430_flags_missing_gate_hold_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/hooks/u2_monastery_sniper.rs",
                "pub fn stub() {}\n",
            )
            res = self.mod.check_430_u2_monastery_sniper_gate_hold_hook(root)
            self.assertIn("U2_MONASTERY_GATE_HOLD_HOOK_MISSING", _codes(res))

    def test_430_flags_hardcoded_game_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/hooks/u2_monastery_sniper.rs",
                "pub fn monastery_gate_hold(live_npc_count: u32) -> bool {\n"
                "    let _sig = [0x48, 0x8b, 0x05, 0x11, 0x22, 0x33];\n"
                "    bridge_sniper_guard(live_npc_count)\n"
                "}\n",
            )
            res = self.mod.check_430_u2_monastery_sniper_gate_hold_hook(root)
            self.assertIn("U2_MONASTERY_HARDCODED_GAME_BYTES", _codes(res))

    def test_112_flags_missing_gpu_modified_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.h", "#pragma once\n")
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "// empty\n")
            res = self.mod.check_112_u2_gpu_modified_ranges_and_flip_lock_order(root)
            self.assertIn("GPU_MODIFIED_RANGES_CONTRACT_MISSING", _codes(res))

    def test_112_flags_flip_lock_order_deadlock_hazard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
                "// wait_for_flip_under_cache_lock\n",
            )
            res = self.mod.check_112_u2_gpu_modified_ranges_and_flip_lock_order(root)
            self.assertIn("GPU_FLIP_LOCK_ORDER_DEADLOCK_HAZARD", _codes(res))

    def test_111_flags_missing_readback_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", "// empty\n")
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "// empty\n")
            res = self.mod.check_111_m3_readback_gates_and_u1_ch3_frame_pacing(root)
            self.assertIn("M3_READBACK_GATE_MISSING_OR_REGRESSED", _codes(res))

    def test_111_flags_duplicate_readback_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/run_env.rs",
                'pub const BB_READBACK_SMALL_GATE: &str = "a";\n'
                'pub const BB_READBACK_SMALL_GATE: &str = "b";\n'
                'pub const BB_COPY64_EOP_READBACK: &str = "c";\n',
            )
            res = self.mod.check_111_m3_readback_gates_and_u1_ch3_frame_pacing(root)
            self.assertIn("M3_READBACK_GATE_DUPLICATED", _codes(res))

    def test_111_flags_missing_frame_pacing_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/time.rs", "// no pacing\n")
            res = self.mod.check_111_m3_readback_gates_and_u1_ch3_frame_pacing(root)
            self.assertIn("U1_CH3_FRAME_PACING_GUARD_MISSING", _codes(res))

    def test_111_flags_excessive_fps_delta_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/time.rs",
                "// Mailbox and FIFO 30/60 Hz\npub const fps_delta_budget: u32 = 12;\n",
            )
            res = self.mod.check_111_m3_readback_gates_and_u1_ch3_frame_pacing(root)
            self.assertIn("U1_CH3_FRAME_PACING_GUARD_MISSING", _codes(res))

    def test_157_flags_unconditional_global_glitch_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/recipe.rs",
                "// UNCONDITIONAL_U2_GLITCH_FIX BB_FRAME_STATS\n",
            )
            res = self.mod.check_157_u2_jungle_glitch_fix_fps_cost_and_scoping(root)
            self.assertIn("U2_JUNGLE_GLITCH_FIX_GLOBAL_FPS_HAZARD", _codes(res))

    def test_157_flags_missing_frame_stats_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", "// removed stats\n")
            res = self.mod.check_157_u2_jungle_glitch_fix_fps_cost_and_scoping(root)
            self.assertIn("U2_JUNGLE_GLITCH_FIX_MISSING_FRAME_STATS", _codes(res))

    def test_130_flags_missing_particle_blend_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// disable_particle_blend_guard\n",
            )
            res = self.mod.check_130_blackpix_particle_blend_and_unfilled_buffer_guard(root)
            self.assertIn("BLACKPIX_PARTICLE_BLEND_GUARD_MISSING", _codes(res))

    def test_130_flags_missing_unfilled_buffer_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// skip_unfilled_barrier\n",
            )
            res = self.mod.check_130_blackpix_particle_blend_and_unfilled_buffer_guard(root)
            self.assertIn("BLACKPIX_UNFILLED_BUFFER_GUARD_MISSING", _codes(res))

    def test_154_flags_missing_flashlight_projection_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "// none\n")
            _write(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "// none\n")
            res = self.mod.check_154_u2_flashlight_and_torch_surface_projection(root)
            self.assertIn("U2_FLASHLIGHT_PROJECTION_GUARD_MISSING", _codes(res))

    def test_154_flags_dropped_cookie_binding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// cookie_texture_guard drop_cookie_binding\n",
            )
            res = self.mod.check_154_u2_flashlight_and_torch_surface_projection(root)
            self.assertIn("U2_FLASHLIGHT_PROJECTION_GUARD_MISSING", _codes(res))

    def test_160_flags_missing_nan_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// disable_nan_sanitization\n",
            )
            res = self.mod.check_160_u3_sully_vertex_explosion_nan_and_fetch_guard(root)
            self.assertIn("U3_SULLY_VERTEX_NAN_SANITIZATION_MISSING", _codes(res))

    def test_160_flags_missing_stale_vb_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "// skip_stale_vb_invalidation\n",
            )
            res = self.mod.check_160_u3_sully_vertex_explosion_nan_and_fetch_guard(root)
            self.assertIn("U3_SULLY_STALE_VB_INVALIDATION_MISSING", _codes(res))

    def test_json_report_schema_structure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rep = self.mod.run_audit(root)
            self.assertEqual(rep["schema_version"], 1)
            self.assertEqual(rep["wave"], 58)
            self.assertEqual(len(rep["checks"]), 7)
            for chk in rep["checks"]:
                self.assertIn("issue", chk)
                self.assertIn("passed", chk)
                self.assertIn("finding_count", chk)
                self.assertIn("findings", chk)

    def test_format_text_output_lists_all_wave4_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root)])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            for issue in (430, 112, 111, 157, 130, 154, 160):
                self.assertIn(f"#{issue}", out)


if __name__ == "__main__":
    unittest.main()
