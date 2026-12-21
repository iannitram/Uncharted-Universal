# Teaching guide — What it does: Verifies Wave 57 Wave 5 GPU/vendor/doc auditor across synthetic passing/failing fixtures, CLI modes, and source hygiene.
# How it fits: Pure stdlib unittest suite for tools/check_wave57_gpu_flip_movie_vram_and_vendor_deltas.py under GPL-2.0-only.
# What to read next: tools/check_wave57_gpu_flip_movie_vram_and_vendor_deltas.py and docs/wave57-android-3app-full-boot-and-gpu-flip-vram-plan.md.
"""Unit tests for Wave 57 Wave 5 auditor (#592, #675, #191, #140, #841, #847, #850)."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave57_gpu_flip_movie_vram_and_vendor_deltas.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave57-android-3app-full-boot-and-gpu-flip-vram-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot" + "_ps4"
_FORBIDDEN_PROC_TOKEN = "sub" + "process"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave57_gpu_flip_movie_vram_and_vendor_deltas", CHECKER_PATH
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


def _seed_passing_repo(root: Path) -> None:
    # #592
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "// EnqueueDeferredFlip to GPU command_thread\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
        "// record_mutex guards command-buffer recording ownership\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "// active_width 1920x1080 crop_rect from 1920x1088 videodec2 buffer\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/landing_gate.h",
        "struct LandingGate { static bool Active() { return false; } };\n",
    )

    # #191
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "void NoteSmallWrittenBuffers() { /* BB_READBACK_SMALL_BUFFERS */ }\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        'pub const U3_ENV: &str = "BB_READBACK_SMALL_BUFFERS=0";\n',
    )

    # #140
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
        "// vk_vram budget pressure_evict\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
        "#pragma once\n// vram_budget\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// arena_probation deferred_unmap after GPU fence\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "// evict_for_budget\n",
    )

    # #841
    for rel in (
        "gpu/shadps4/common/serdes.h",
        "gpu/shadps4/common/logging/log.h",
        "gpu/shadps4/common/slot_vector.h",
        "gpu/shadps4/common/lru_cache.h",
    ):
        _write(root, rel, "// bbport: local modification\n")
    _write(
        root,
        "gpu/VENDOR.txt",
        "serdes.h\nlog.h\nslot_vector.h\nlru_cache.h\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "- serdes.h: TryRead / CanRead\n- logging/log.h\n",
    )
    _write(root, "docs/shadps4-core-delta.md", "# Core delta\n")

    # #847
    _write(
        root,
        "PEERS.md",
        "- Wozzardman/shadp2p\n- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
    )

    # #850
    _write(
        root,
        "SPEC.md",
        "Host runtime lives in crates/runtime.\n"
        "Windows build order: CMake then Cargo.\n"
        "Networking vendors Wozzardman/shadp2p (np_tus.cpp).\n",
    )
    _write(root, "PIPELINE.md", "# Pipeline\nAll core CLI commands implemented.\n")
    _write(root, "crates/core/src/trophies.rs", "// Trophy metadata helpers.\n")


class TestWave57GpuFlipMovieVramAndVendorDeltas(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_constants(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 57)
        self.assertEqual(self.mod.ISSUES, [592, 675, 191, 140, 841, 847, 850])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

    def test_source_hygiene_and_teaching_headers(self) -> None:
        for path in (CHECKER_PATH, Path(__file__)):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))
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
        self.assertEqual(report["wave"], 57)
        self.assertEqual(report["issues"], [592, 675, 191, 140, 841, 847, 850])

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
            _seed_passing_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["finding_count"], 0)

    def test_592_flags_cross_thread_flush_without_ownership_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
                "if (LandingGate::Active()) { draw_scheduler.Flush(); }\n",
            )
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp", "// submit_mutex only\n")
            res = self.mod.check_592_gpu_deferred_flip_scheduler_ownership(root)
            self.assertIn("GPU_DEFERRED_FLIP_CROSS_THREAD_FLUSH_RACE", _codes(res))

    def test_592_flags_missing_landing_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            (root / "gpu/shadps4/video_core/landing_gate.h").unlink()
            res = self.mod.check_592_gpu_deferred_flip_scheduler_ownership(root)
            self.assertIn("GPU_DEFERRED_FLIP_CROSS_THREAD_FLUSH_RACE", _codes(res))

    def test_675_flags_dark_column_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
                "// draws 1840x1032 into 1835x1032 window\n",
            )
            res = self.mod.check_675_u1_movie_crop_and_pitch_alignment(root)
            self.assertIn("GPU_MOVIE_CROP_DARK_COLUMN_DRIFT", _codes(res))

    def test_675_flags_missing_crop_logic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
                "void Present() {}\n",
            )
            res = self.mod.check_675_u1_movie_crop_and_pitch_alignment(root)
            self.assertIn("GPU_MOVIE_CROP_DARK_COLUMN_DRIFT", _codes(res))

    def test_191_flags_unset_implicitly_enabled_readback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "void NoteSmallWrittenBuffers() { bool on = true; // BB_READBACK_SMALL_BUFFERS unset default_on\n}\n",
            )
            _write(root, "crates/core/src/run_env.rs", "pub const EMPTY: &str = \"\";\n")
            res = self.mod.check_191_u3_readback_default_and_measurement_gate(root)
            self.assertIn("U3_READBACK_UNSET_IMPLICITLY_ENABLED", _codes(res))

    def test_191_passes_when_cartagena_measurement_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "crates/core/src/run_env.rs",
                "// Measured Cartagena square frame times\n",
            )
            res = self.mod.check_191_u3_readback_default_and_measurement_gate(root)
            self.assertTrue(res["passed"])

    def test_140_flags_missing_vram_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp", "// none\n")
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h", "// empty\n")
            _write(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "// empty\n")
            res = self.mod.check_140_small_card_vram_budget_and_arena_probation(root)
            self.assertIn("GPU_VRAM_BUDGET_OR_ARENA_PROBATION_MISSING", _codes(res))

    def test_140_flags_missing_arena_probation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "// immediate unmap\n")
            res = self.mod.check_140_small_card_vram_budget_and_arena_probation(root)
            self.assertIn("GPU_VRAM_BUDGET_OR_ARENA_PROBATION_MISSING", _codes(res))

    def test_841_flags_missing_bbport_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "gpu/shadps4/common/serdes.h", "#pragma once\n")
            res = self.mod.check_841_common_headers_bbport_markers_and_vendor_txt(root)
            self.assertIn("COMMON_HEADER_MISSING_BBPORT_MARKER", _codes(res))

    def test_841_flags_vendor_txt_missing_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "gpu/VENDOR.txt", "serdes.h\n")
            res = self.mod.check_841_common_headers_bbport_markers_and_vendor_txt(root)
            self.assertIn("VENDOR_TXT_MISSING_COMMON_HEADER", _codes(res))

    def test_841_flags_triage_doc_missing_serdes_or_log_h(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "docs/shadps4-triage.md", "# Triage\n")
            res = self.mod.check_841_common_headers_bbport_markers_and_vendor_txt(root)
            self.assertIn("TRIAGE_DOC_MISSING_SERDES_OR_LOG_H", _codes(res))

    def test_847_flags_stale_427_partial_heading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "PEERS.md",
                "## Peers (#427, partial)\n- Wozzardman/shadp2p\n- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
            )
            res = self.mod.check_847_peers_md_427_and_vendored_forks(root)
            self.assertIn("PEERS_MD_STALE_427_PARTIAL", _codes(res))

    def test_847_flags_missing_vendored_forks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "PEERS.md", "# Peers\n")
            res = self.mod.check_847_peers_md_427_and_vendored_forks(root)
            self.assertIn("PEERS_MD_MISSING_SHADP2P_OR_IFREEMZ", _codes(res))

    def test_850_flags_stale_spec_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "SPEC.md",
                "host runtime (`src/`)\n"
                "packaging/windows/make_uncharted_art.py\n"
                "bbnet stays as upstream has it\n"
                "trophies to the launcher (#12)\n"
                "5120x2160 (#158)\n",
            )
            res = self.mod.check_850_spec_pipeline_and_trophies_delta(root)
            self.assertIn("SPEC_MD_STALE_M20_OR_WONTS_CLAIMS", _codes(res))

    def test_850_flags_stale_pipeline_skeleton_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "PIPELINE.md", "skeleton CLI (every command still says not built)\n")
            res = self.mod.check_850_spec_pipeline_and_trophies_delta(root)
            self.assertIn("PIPELINE_MD_STALE_SKELETON_CLI", _codes(res))

    def test_850_flags_stale_trophies_rs_comments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "crates/core/src/trophies.rs",
                "// showing trophies in the launcher is after 1.0\n// see src/runtime_trophy.c\n",
            )
            res = self.mod.check_850_spec_pipeline_and_trophies_delta(root)
            self.assertIn("TROPHIES_RS_STALE_WONT_OR_C_COMMENT", _codes(res))

    def test_format_text_output_lists_all_wave5_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root)])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            for issue in (592, 675, 191, 140, 841, 847, 850):
                self.assertIn(f"#{issue}", out)


if __name__ == "__main__":
    unittest.main()
