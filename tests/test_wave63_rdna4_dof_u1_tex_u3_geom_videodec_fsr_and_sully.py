# Teaching guide — What it does: Unit tests for the Wave 63 Wave 3 auditor (24 tests, stdlib only, in-process CLI).
# How it fits: Verifies clean fixtures, targeted failure modes for GPU/videodec/FSR issues, lifetime safety, hygiene gates, and CLI flags.
# What to read next: tools/check_wave63_rdna4_dof_u1_tex_u3_geom_videodec_fsr_and_sully.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
AUDITOR_PATH = TOOLS_DIR / "check_wave63_rdna4_dof_u1_tex_u3_geom_videodec_fsr_and_sully.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave63_wave3", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


AUDITOR = _load_auditor()


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _populate_clean_repo(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir_opt/nan_clamp.cpp",
        "// #144 rel #130 U-BLACKPIX: clamp denorm/NaN specular values on RDNA 2-4\nvoid clamp_specular() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
        "void build_pipeline() { /* denorm clamp */ }\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "pub fn defaults() -> (&'static str, &'static str) { (\"BB_TINY_READBACK=1\", \"BB_READBACK_SMALL_BUFFERS=1\") }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        """
        // #160 upstream #356 rel #63: stride & VBO staleness + NaN/Inf position guard
        void validate_vertex_buffer() {
            // isfinite clamp on vertex positions
        }
        """,
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        """
        // #129 CoC depth stale input diagnostic
        // #128 swizzle component_mapping + ExpandImage barrier
        // #63 BUFFER_WBINVL1 coherency invalidation and bounds check
        void expand_image_with_barrier() {}
        """,
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// #128 Ch. 6 lower-half interlace stripe post-process barrier\nvoid raster_barrier() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp",
        "void emit_vmem() { /* BUFFER_WBINVL1 coherency + bounds clamp */ }\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp",
        "void check_fetch_stride() { /* VBO stride + isfinite guard */ }\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "void decode_frame() { /* PTS progress tracking + flush/drain/reset on seek */ }\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec_error.h",
        "#pragma once\nconstexpr int ORBIS_VIDEODEC_ERROR_STALL = 0x80500001;\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        "// #108 U3 TAA ghosting sharpen pass\nvoid main() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
        "// FSR 3.1 allow-list: RADV PHOENIX and RADV STRIX_HALO\nbool fsr_default_on() { return false; }\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "# Triage\n- Allow-list: PHOENIX, STRIX_HALO; unchecked drivers AA-off (#4).\n- U3 TAA ghosting sweep.\n",
    )


class Wave63Wave3AuditorTests(unittest.TestCase):
    def test_01_clean_fixture_has_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            self.assertEqual(AUDITOR.run_audit(root), [])

    def test_02_144_missing_pipeline_or_shader_recompiler_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {144})}
            self.assertIn("RDNA4_WEAPON_FILE_MISSING", codes)

    def test_03_144_missing_nan_denorm_clamp_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/shader_recompiler/ir_opt/nan_clamp.cpp", "void noop() {} // #130\n")
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp", "void noop() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {144})}
            self.assertIn("RDNA4_CLAMP_GUARD_MISSING", codes)

    def test_04_144_missing_issue_130_ref_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/shader_recompiler/ir_opt/nan_clamp.cpp", "void clamp_nan() {}\n")
            findings = AUDITOR.run_audit(root, {144})
            self.assertTrue(any(f.code == "RDNA4_ISSUE_130_REF_MISSING" and f.severity == "warning" for f in findings))

    def test_05_129_missing_dof_files_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "crates/core/src/run_env.rs").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {129})}
            self.assertIn("U2_DOF_FILE_MISSING", codes)

    def test_06_129_missing_tiny_readback_env_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", "pub fn defaults() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {129})}
            self.assertIn("U2_DOF_ENV_MISSING", codes)

    def test_07_129_missing_coc_diag_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "void noop() {}\n")
            findings = AUDITOR.run_audit(root, {129})
            self.assertTrue(any(f.code == "U2_DOF_COC_DIAG_MISSING" and f.severity == "warning" for f in findings))

    def test_08_128_missing_texture_cache_or_rasterizer_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {128})}
            self.assertIn("U1_TEX_FILE_MISSING", codes)

    def test_09_128_missing_swizzle_or_expand_image_barrier_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "void noop() {}\n")
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "void noop() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {128})}
            self.assertIn("U1_TEX_SWIZZLE_OR_BARRIER_MISSING", codes)

    def test_10_128_missing_ch6_stripe_check_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "void noop() {}\n")
            findings = AUDITOR.run_audit(root, {128})
            self.assertTrue(any(f.code == "U1_TEX_STRIPE_CHECK_MISSING" and f.severity == "warning" for f in findings))

    def test_11_63_missing_texture_cache_or_vector_memory_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {63})}
            self.assertIn("U3_GEOM_FILE_MISSING", codes)

    def test_12_63_missing_buffer_wbinvl1_coherency_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "void noop() {}\n")
            _write(root, "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp", "void noop() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {63})}
            self.assertIn("U3_GEOM_COHERENCY_MISSING", codes)

    def test_13_64_missing_videodec_files_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {64})}
            self.assertIn("U3_VIDEODEC_FILE_MISSING", codes)

    def test_14_64_missing_pts_or_flush_instrumentation_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp", "void decode() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {64})}
            self.assertIn("U3_VIDEODEC_PTS_INSTRUMENT_MISSING", codes)

    def test_15_64_missing_guest_error_codes_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/core/libraries/videodec/videodec_error.h", "#pragma once\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {64})}
            self.assertIn("U3_VIDEODEC_ERROR_PROP_MISSING", codes)

    def test_16_108_missing_fsr_files_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {108})}
            self.assertIn("FSR_FILE_MISSING", codes)

    def test_17_108_missing_phoenix_or_strix_halo_allowlist_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp", "bool fsr() { return false; }\n")
            _write(root, "docs/shadps4-triage.md", "# Triage\nAA-off (#4) ghosting.\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {108})}
            self.assertIn("FSR_ALLOWLIST_MISSING", codes)

    def test_18_108_missing_aa_off_or_ghosting_sweep_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", "void main() {}\n")
            _write(root, "docs/shadps4-triage.md", "# Triage\nPHOENIX STRIX_HALO\n")
            findings = AUDITOR.run_audit(root, {108})
            self.assertTrue(any(f.code == "FSR_AA_OFF_DEFAULT_MISSING" and f.severity == "warning" for f in findings))

    def test_19_160_missing_vertex_guard_files_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            (root / "gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp").unlink()
            (root / "gpu/shadps4/shader_recompiler/frontend/translate/vector_memory.cpp").unlink()
            codes = {f.code for f in AUDITOR.run_audit(root, {160})}
            self.assertIn("U3_SULLY_FILE_MISSING", codes)

    def test_20_160_missing_stride_or_nan_position_guard_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "void noop() {} // #356\n")
            _write(root, "gpu/shadps4/shader_recompiler/frontend/fetch_shader.cpp", "void noop() {}\n")
            codes = {f.code for f in AUDITOR.run_audit(root, {160})}
            self.assertIn("U3_SULLY_VTX_GUARD_MISSING", codes)

    def test_21_160_missing_upstream_cross_ref_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "void f() { /* stride isfinite */ }\n")
            findings = AUDITOR.run_audit(root, {160})
            self.assertTrue(any(f.code == "U3_SULLY_CROSS_REF_MISSING" and f.severity == "warning" for f in findings))

    def test_22_rust_and_cpp_lifetime_safe_stripper(self) -> None:
        sample = "fn g<'a>(buf: &'a mut [u8]) -> &'static str { let q = '}'; \"}\" }"
        body = AUDITOR.extract_brace_body(sample, sample.index("{"))
        self.assertEqual(body, "{ let q = '}'; \"}\" }")

    def test_23_hygiene_flags_title_id_dump_root_and_license(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            bad_id = "CU" + "SA" + "54321"
            bad_root = "dvdroot_" + "ps4"
            bad_lic = "AG" + "PL"
            _write(
                root,
                "docs/shadps4-triage.md",
                f"# Triage\nPHOENIX STRIX_HALO AA-off ghosting {bad_id} {bad_root} {bad_lic}\n",
            )
            codes = {f.code for f in AUDITOR.run_audit(root, {108})}
            self.assertIn("HYGIENE_TITLE_ID", codes)
            self.assertIn("HYGIENE_LEGACY_DUMP_ROOT", codes)
            self.assertIn("HYGIENE_FORBIDDEN_LICENSE", codes)

    def test_24_cli_issue_filter_unknown_exit2_json_and_strict_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--issue", "144", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["issues"], [144])
            self.assertEqual(payload["finding_count"], 0)

            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_unknown = AUDITOR.main(["--repo-root", str(root), "--issue", "999999"])
            self.assertEqual(rc_unknown, 2)

            _write(root, "gpu/shadps4/shader_recompiler/ir_opt/nan_clamp.cpp", "void clamp_nan() {}\n")
            rc_warn = AUDITOR.main(["--repo-root", str(root), "--issue", "144", "--strict-warnings"])
            self.assertEqual(rc_warn, 1)


if __name__ == "__main__":
    unittest.main()
