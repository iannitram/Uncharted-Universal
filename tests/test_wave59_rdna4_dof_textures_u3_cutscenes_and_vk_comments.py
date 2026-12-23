# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 59 Wave 3 checker contracts and repo hygiene.
# How it fits: Executed by ci_unittest.py to verify check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py across clean and mutated synthetic repos.
# What to read next: tools/check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py and docs/wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md
#
# License: GPL-2.0-only
"""Unit tests for Wave 59 Wave 3 checker."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments.py"
PLAN_PATH = REPO_ROOT / "docs" / "wave59-u2-train-5k2k-rendering-and-gpu-doc-hygiene-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
        "// rdna4 gfx12 nan_clamp specular_clamp weapon_material_trace #130 vector_memory_bounds_guard BUFFER_WBINVL1\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// tiny_readback_barrier dof_depth_resolve BB_DUMP_SHADERS #130\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// BB_TINY_READBACK (crates/core/src/run_env.rs run_env) coc swizzle_guard ExpandImage invalidate u3_geometry_barrier_guard\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// BB_COPY64_EOP_READBACK (crates/core/src/run_env.rs run_env) stripe_barrier_guard BUFFER_WBINVL1\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
        "// BB_JITTER_PS (crates/core/src/run_env.rs run_env)\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// BB_TINY_READBACK BB_READBACK_SMALL_BUFFERS\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "// pts_monotonic_guard decode_return_diag flush drain reset\nreturn ORBIS_VIDEODEC2_ERROR_INTERNAL;\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        "// RADV FSR 3.1 allow-list: PHOENIX, STRIX_HALO\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        "// bbport: TAA history_clamp and RCAS sharpen kernel\n",
    )


def _run_cli(args: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = CHECKER.main(args)
    return rc, json.loads(buf.getvalue())


def _codes(result: dict) -> set[str]:
    return {f["code"] for f in result["findings"]}


class Wave59Wave3CheckerTest(unittest.TestCase):
    def test_metadata_constants(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 59)
        self.assertEqual(CHECKER.CHECKER_NAME, "check_wave59_rdna4_dof_textures_u3_cutscenes_and_vk_comments")
        self.assertEqual(CHECKER.ISSUES, [144, 129, 128, 63, 64, 108, 844])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_teaching_header_and_hygiene(self) -> None:
        forbidden_literals = (
            "sub" + "process",
            "GPL-" + "3.0",
            "dvdroot_" + "ps4",
        )
        title_id_re = re.compile("CUSA" + r"\d{5}")
        targets = [CHECKER_PATH, Path(__file__).resolve()]
        if PLAN_PATH.is_file():
            targets.append(PLAN_PATH)
        for path in targets:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".py":
                lines = text.splitlines()
                self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"), path.name)
                self.assertTrue(lines[1].startswith("# How it fits:"), path.name)
                self.assertTrue(lines[2].startswith("# What to read next:"), path.name)
                self.assertEqual(lines[3], "#", path.name)
                self.assertEqual(lines[4], "# License: GPL-2.0-only", path.name)
            for token in forbidden_literals:
                self.assertNotIn(token, text, f"Forbidden token in {path.name}")
            self.assertIsNone(title_id_re.search(text), f"Literal title ID in {path.name}")

    def test_live_repo_non_strict_exits_zero(self) -> None:
        rc, payload = _run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(payload["wave"], 59)
        self.assertEqual(payload["issues"], CHECKER.ISSUES)

    def test_empty_repo_non_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, payload = _run_cli(["--repo-root", tmp])
            self.assertEqual(rc, 0)
            self.assertFalse(payload["passed"])
            self.assertGreater(payload["finding_count"], 0)

    def test_empty_repo_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, payload = _run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 1)
            self.assertFalse(payload["passed"])

    def test_clean_synthetic_repo_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rc, payload = _run_cli(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["finding_count"], 0)

    def test_rdna4_material_guard_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
                "// vector_memory_bounds_guard BUFFER_WBINVL1\n",
            )
            self.assertIn("RDNA4_WEAPON_MATERIAL_NAN_OR_SPECULAR_MISSING", _codes(CHECKER.run_audit(root)))

    def test_rdna4_material_guard_bypass_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
                "// rdna4 gfx12 nan_clamp disable_rdna4_material_guard vector_memory_bounds_guard\n",
            )
            self.assertIn("RDNA4_WEAPON_MATERIAL_NAN_OR_SPECULAR_MISSING", _codes(CHECKER.run_audit(root)))

    def test_rdna4_blackpix_dedup_trace_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
                "// rdna4 gfx12 nan_clamp vector_memory_bounds_guard\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "// tiny_readback_barrier dof_depth_resolve\n",
            )
            self.assertIn("RDNA4_BLACKPIX_DEDUP_TRACE_MISSING", _codes(CHECKER.run_audit(root)))

    def test_dof_tiny_readback_default_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", "// BB_TINY_READBACK run.py\n")
            self.assertIn("DOF_TINY_READBACK_DEFAULT_MISSING", _codes(CHECKER.run_audit(root)))

    def test_dof_stale_depth_or_coc_hazard_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "// plain buffer cache\n")
            self.assertIn("DOF_STALE_DEPTH_OR_COC_INPUT_HAZARD", _codes(CHECKER.run_audit(root)))

    def test_u1_blue_tex_swizzle_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// BB_TINY_READBACK run_env coc u3_geometry_barrier_guard\n",
            )
            self.assertIn("U1_BLUE_TEX_SWIZZLE_OR_EXPAND_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u1_ch6_stripe_barrier_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// BB_COPY64_EOP_READBACK run_env\n",
            )
            self.assertIn("U1_CH6_LOWER_HALF_STRIPE_BARRIER_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u3_geom_vector_memory_bounds_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
                "// rdna4 gfx12 nan_clamp weapon_material_trace #130\n",
            )
            self.assertIn("U3_GEOM_VECTOR_MEMORY_TRANSLATE_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u3_geom_cache_barrier_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// BB_TINY_READBACK run_env coc swizzle_guard\n",
            )
            self.assertIn("U3_GEOM_CACHE_BARRIER_OR_TRACE_MISSING", _codes(CHECKER.run_audit(root)))

    def test_u3_videodec2_pts_or_drain_stall_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
                "return ORBIS_VIDEODEC2_ERROR_INTERNAL;\n",
            )
            self.assertIn("U3_VIDEODEC2_PTS_OR_DRAIN_STALL", _codes(CHECKER.run_audit(root)))

    def test_u3_videodec2_silent_decode_error_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
                "// pts_monotonic_guard flush\nif (decode_error) { return 0; }\n",
            )
            self.assertIn("U3_VIDEODEC2_SILENT_DECODE_ERROR", _codes(CHECKER.run_audit(root)))

    def test_fsr31_radv_allowlist_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", "// RADV FSR 3.1 allow-list: PHOENIX only\n")
            self.assertIn("FSR31_RADV_ALLOWLIST_MISSING", _codes(CHECKER.run_audit(root)))

    def test_taa_ghosting_sharpen_shader_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", "// empty shader\n")
            self.assertIn("TAA_GHOSTING_SHARPEN_SHADER_MISSING", _codes(CHECKER.run_audit(root)))

    def test_vk_shader_hle_stale_run_py_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
                "// BB_JITTER_PS (run.py sets 2 for Uncharted 2) run_env\n",
            )
            findings = [f for f in CHECKER.run_audit(root)["findings"] if f["code"] == "VK_STALE_RUN_PY_ENV_COMMENT"]
            self.assertTrue(any(f["path"].endswith("vk_shader_hle.cpp") for f in findings))

    def test_vk_rasterizer_stale_run_py_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// BB_COPY64_EOP_READBACK (run.py, Uncharted) stripe_barrier_guard BUFFER_WBINVL1 run_env\n",
            )
            findings = [f for f in CHECKER.run_audit(root)["findings"] if f["code"] == "VK_STALE_RUN_PY_ENV_COMMENT"]
            self.assertTrue(any(f["path"].endswith("vk_rasterizer.cpp") for f in findings))

    def test_texture_cache_stale_run_py_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// BB_TINY_READBACK (run.py: on in Uncharted 3) coc swizzle_guard u3_geometry_barrier_guard run_env\n",
            )
            findings = [f for f in CHECKER.run_audit(root)["findings"] if f["code"] == "VK_STALE_RUN_PY_ENV_COMMENT"]
            self.assertTrue(any(f["path"].endswith("texture_cache.cpp") for f in findings))

    def test_vk_missing_run_env_attribution_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
                "// BB_JITTER_PS with no attribution\n",
            )
            self.assertIn("VK_MISSING_RUN_ENV_ATTRIBUTION", _codes(CHECKER.run_audit(root)))

    def test_vk_missing_env_var_in_single_file_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// run_env stripe_barrier_guard BUFFER_WBINVL1\n",
            )
            findings = [f for f in CHECKER.run_audit(root)["findings"] if f["code"] == "VK_MISSING_RUN_ENV_ATTRIBUTION"]
            self.assertTrue(any(f["path"].endswith("vk_rasterizer.cpp") for f in findings))


if __name__ == "__main__":
    unittest.main()
