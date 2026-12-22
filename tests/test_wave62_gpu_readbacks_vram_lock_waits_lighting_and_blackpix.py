# Teaching guide — What it does: Unit tests for the Wave 62 Wave 5 GPU auditor CLI across all 7 issues.
# How it fits: Verifies clean fixtures, regression traps, Rust/C++ brace scanning, hygiene, and CLI flags in-process.
# What to read next: tools/check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py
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

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave62_gpu_readbacks_vram_lock_waits_lighting_and_blackpix.py"
)
_SPEC = importlib.util.spec_from_file_location("check_wave62_wave5", _AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
mod = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = mod
_SPEC.loader.exec_module(mod)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/core/src/run_env.rs",
        'env.insert("BB_TINY_READBACK", "0");\n'
        'env.insert("BB_READBACK_SMALL_BUFFERS", "0");\n'
        'env.insert("BB_READBACK_SMALL_GATE", "1");\n'
        'env.insert("BB_COPY64_EOP_READBACK", "1");\n'
        'env.insert("BB_FRAME_STATS", "1");\n',
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "pub struct U2GlitchFix { pub chapter_scoped: bool, pub ab_toggle: bool }\n",
    )
    _write(
        root,
        "crates/runtime/src/time.rs",
        "// 30 Hz and 60 Hz pacing under Mailbox and FIFO; U1 ch3 vine-swing readback\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "void NoteSmallWrittenBuffers() { /* BB_FRAME_STATS=1; projected cubemap light pass */ }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
        "// VRAM budget pressure eviction for Radeon 780M\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// buffer-arena probation awaiting GPU fence completion\n"
        "bool IsRegionGpuModified() { return gpu_modified_ranges.any(); }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// VRAM budget eviction; clear/init post-process render targets\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "// flip label signal lock ordering\n",
    )
    _write(
        root,
        "gpu/shim/landing_gate.h",
        "// non-deadlock landing gate\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
        "// particle blend NaN guard\n",
    )


class Wave62Wave5Tests(unittest.TestCase):
    def test_issues_tuple_exact(self) -> None:
        self.assertEqual(mod.ISSUES, (191, 140, 112, 111, 157, 130, 154))

    def test_rust_lifetime_scanner_handles_cpp_and_rust(self) -> None:
        rs = "fn g<'a>(s: &'a str) -> &'a str { s }"
        body = mod.extract_brace_body(rs, rs.index("{"), rust_mode=True)
        self.assertIsNotNone(body)
        cpp = "void f() { /* } */ const char* s = \"}\"; }"
        cbody = mod.extract_brace_body(cpp, cpp.index("{"), rust_mode=False)
        self.assertIsNotNone(cbody)

    def test_191_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_191(root), [])

    def test_191_unset_is_on_trap_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", 'env.insert("BB_TINY_READBACK", "0");\n')
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "void NoteSmallWrittenBuffers() { bool on = BB_READBACK_SMALL_BUFFERS != '0'; }\n",
            )
            codes = {f.code for f in mod.audit_191(root)}
            self.assertIn("READBACK_SMALL_UNSET_IS_ON_TRAP", codes)

    def test_191_missing_tiny_readback_default_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", 'env.insert("BB_READBACK_SMALL_BUFFERS", "0");\n')
            codes = {f.code for f in mod.audit_191(root)}
            self.assertIn("TINY_READBACK_DEFAULT_MISSING", codes)

    def test_140_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_140(root), [])

    def test_140_missing_vram_budget_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h", "// placeholder\n")
            codes = {f.code for f in mod.audit_140(root)}
            self.assertIn("VRAM_BUDGET_MISSING", codes)

    def test_140_immediate_unmap_before_gpu_completion_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "// immediate_unmap\n")
            codes = {f.code for f in mod.audit_140(root)}
            self.assertIn("IMMEDIATE_UNMAP_BEFORE_GPU_COMPLETE", codes)

    def test_112_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_112(root), [])

    def test_112_missing_lock_order_or_flip_guard_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "// empty\n")
            _write(root, "gpu/shadps4/video_core/amdgpu/liverpool.cpp", "// empty\n")
            codes = {f.code for f in mod.audit_112(root)}
            self.assertIn("GPU_MODIFIED_RANGES_MISSING", codes)
            self.assertIn("FLIP_LOCK_ORDER_MISSING", codes)

    def test_112_circular_flip_wait_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/amdgpu/liverpool.cpp", "// circular_flip_wait lock flip\n")
            codes = {f.code for f in mod.audit_112(root)}
            self.assertIn("CIRCULAR_FLIP_WAIT", codes)

    def test_111_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_111(root), [])

    def test_111_missing_u3_readback_gates_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "crates/core/src/run_env.rs", "// empty\n")
            codes = {f.code for f in mod.audit_111(root)}
            self.assertIn("U3_READBACK_GATE_MISSING", codes)
            self.assertIn("FRAME_STATS_MISSING", codes)

    def test_111_missing_u1_ch3_or_frame_stats_pacing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "crates/runtime/src/time.rs", "// plain clock\n")
            codes = {f.code for f in mod.audit_111(root)}
            self.assertIn("PACING_MODES_MISSING", codes)
            self.assertIn("U1_CH3_VINE_COVERAGE_MISSING", codes)

    def test_157_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_157(root), [])

    def test_157_unconditional_u2_glitch_fix_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "crates/core/src/recipe.rs", "pub fn u2_fix() {}\n")
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "void draw() {}\n")
            codes = {f.code for f in mod.audit_157(root)}
            self.assertIn("UNCONDITIONAL_GLITCH_FIX", codes)
            self.assertIn("RASTERIZER_FRAME_STATS_MISSING", codes)

    def test_130_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_130(root), [])

    def test_130_missing_particle_nan_or_init_guard_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp", "void p() {}\n")
            _write(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "void t() {}\n")
            codes = {f.code for f in mod.audit_130(root)}
            self.assertIn("PARTICLE_NAN_GUARD_MISSING", codes)
            self.assertIn("POST_PROCESS_INIT_GUARD_MISSING", codes)

    def test_154_clean_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            self.assertEqual(mod.audit_154(root), [])

    def test_154_dropped_projected_light_or_clamped_cookie_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// drop_projected_light clamp_light_cookie\n",
            )
            codes = {f.code for f in mod.audit_154(root)}
            self.assertIn("DROPPED_PROJECTED_LIGHT_BINDING", codes)
            self.assertIn("CLAMPED_LIGHT_COOKIE_SAMPLER", codes)

    def test_cli_json_non_strict_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--repo-root", td, "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], list(mod.ISSUES))
            self.assertGreater(len(payload["findings"]), 0)

    def test_cli_strict_returns_one_on_findings_and_zero_when_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = mod.main(["--repo-root", td, "--strict"])
            self.assertEqual(rc_fail, 1)

            _seed_clean_repo(Path(td))
            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                rc_ok = mod.main(["--repo-root", td, "--strict"])
            self.assertEqual(rc_ok, 0)

    def test_cli_issues_filter_limits_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--repo-root", td, "--issues", "191,154", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], [191, 154])
            self.assertTrue(all(f["issue"] in (191, 154) for f in payload["findings"]))

    def test_forbidden_token_hygiene_detected_with_split_regex(self) -> None:
        bad_title = "CU" + "SA" + "54321"
        bad_root = "dvdroot_" + "ps4"
        bad_lic = "AG" + "PL"
        findings = mod.scan_forbidden_tokens("sample.cpp", f"{bad_title} {bad_root} {bad_lic}", 191)
        codes = {f.code for f in findings}
        self.assertEqual(
            codes,
            {"HYGIENE_TITLE_ID_TOKEN", "HYGIENE_LEGACY_DUMP_ROOT", "HYGIENE_FORBIDDEN_LICENSE_V3"},
        )


if __name__ == "__main__":
    unittest.main()
