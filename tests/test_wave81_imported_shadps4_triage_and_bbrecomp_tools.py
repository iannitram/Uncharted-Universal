# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: unit tests for Wave 81 imported shadPS4 triage, common/sampler comments, and bbcpu/bbrecomp consumers.
# How it fits: loads tools/check_wave81_imported_shadps4_triage_and_bbrecomp_tools.py via importlib and exercises 24 test cases.
# What to read next: tools/check_wave81_imported_shadps4_triage_and_bbrecomp_tools.py and docs/shadps4-triage.md.
"""Unit tests for tools/check_wave81_imported_shadps4_triage_and_bbrecomp_tools.py."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = ROOT / "tools" / "check_wave81_imported_shadps4_triage_and_bbrecomp_tools.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave81_mod", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(base: Path, rel: str, text: str) -> None:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _make_valid_tree(base: Path) -> None:
    _write(
        base,
        "docs/shadps4-triage.md",
        "serdes.h taa_sharpen.comp scene_resolution.h lower_wave64_pass.cpp "
        "OpNClamp BbOverlay::Render logging/log.h vk_pipeline_common.cpp pm4_cmds.h sampler.cpp\n",
    )
    _write(base, "gpu/shadps4/common/path_util.cpp", "void BuildUserPaths() { /* BB_GPU_USER_DIR */ }\n")
    _write(base, "gpu/CMakeLists.txt", "target_link_libraries(bbnet PRIVATE miniu)\n")
    _write(base, "docs/code-map.md", "# Code map\n")
    _write(base, "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", "MultiCopy ScalarCopy\n")
    _write(base, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "BB_STALE_CHECK\n")
    _write(base, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "FindDepthTarget ResolveOverlap\n")
    _write(base, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "DownloadOnSideQueue DeferGuestCopy\n")
    _write(base, "gpu/shadps4/core/libraries/videoout/driver.cpp", "NoteMovieFrame\n")
    _write(base, "gpu/shim/bbport_movie.h", "#define BB_MOVIE_SIZE 1\n")
    _write(
        base,
        "gpu/shadps4/common/serdes.h",
        "// Refs #841 Archive::Remaining() Reader::CanRead() Reader::TryRead()\n",
    )
    _write(
        base,
        "gpu/shadps4/common/slot_vector.h",
        "// Refs #841 SlotVectorReservePages AddChunk()\n",
    )
    _write(
        base,
        "gpu/shadps4/video_core/texture_cache/sampler.cpp",
        "// Refs #843 TryReadHostRangeNoFault maxLod >= minLod\n",
    )
    _write(
        base,
        "apple/vendor/bbcpu/src/cpu/record.c",
        '#include "x86_sem.h"\nint f(void){return bb_x86_is_string_mnemonic(0,0)+bb_x86_string_width(0);}\n',
    )
    _write(
        base,
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        '#include "../../include/bbrecomp_elf64.h"\n',
    )
    _write(
        base,
        "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
        "extern uint64_t bb_image_base;\n",
    )


class Wave81Tests(unittest.TestCase):
    def test_wave_and_issues_constants(self) -> None:
        self.assertEqual(CHECKER.WAVE, 81)
        self.assertEqual(CHECKER.ISSUES, (838, 840, 839, 844, 967, 592, 675))

    def test_live_repo_passes_audit(self) -> None:
        code, errors = CHECKER.run_audit(ROOT)
        self.assertEqual(code, 0, "\n".join(errors))
        self.assertEqual(errors, [])

    def test_main_returns_zero_on_valid_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _make_valid_tree(Path(tmp))
            self.assertEqual(CHECKER.main(["--root", tmp]), 0)

    def test_main_returns_one_on_empty_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(CHECKER.main(["--root", tmp]), 1)

    def test_triage_missing_file_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            (base / "docs/shadps4-triage.md").unlink()
            res = CHECKER.audit_repo(base)
            self.assertTrue(res["838"])

    def test_triage_missing_serdes_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            p = base / "docs/shadps4-triage.md"
            p.write_text(p.read_text(encoding="utf-8").replace("serdes.h", ""), encoding="utf-8")
            self.assertTrue(CHECKER.audit_repo(base)["838"])

    def test_triage_missing_opnclamp_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            p = base / "docs/shadps4-triage.md"
            p.write_text(p.read_text(encoding="utf-8").replace("OpNClamp", ""), encoding="utf-8")
            self.assertTrue(CHECKER.audit_repo(base)["838"])

    def test_triage_missing_lower_wave64_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            p = base / "docs/shadps4-triage.md"
            p.write_text(p.read_text(encoding="utf-8").replace("lower_wave64_pass.cpp", ""), encoding="utf-8")
            self.assertTrue(CHECKER.audit_repo(base)["838"])

    def test_path_util_missing_env_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/common/path_util.cpp", "void BuildUserPaths() {}\n")
            self.assertTrue(CHECKER.audit_repo(base)["840"])

    def test_path_util_forbidden_run_py_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/common/path_util.cpp", 'BuildUserPaths BB_GPU_USER_DIR "run.py"\n')
            self.assertTrue(CHECKER.audit_repo(base)["840"])

    def test_cmake_empty_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/CMakeLists.txt", "")
            self.assertTrue(CHECKER.audit_repo(base)["839"])

    def test_codemap_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            (base / "docs/code-map.md").unlink()
            self.assertTrue(CHECKER.audit_repo(base)["839"])

    def test_shader_hle_missing_token_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", "MultiCopy\n")
            self.assertTrue(CHECKER.audit_repo(base)["844"])

    def test_rasterizer_missing_stale_check_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "empty\n")
            self.assertTrue(CHECKER.audit_repo(base)["844"])

    def test_texture_cache_missing_overlap_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "FindDepthTarget\n")
            self.assertTrue(CHECKER.audit_repo(base)["844"])

    def test_buffer_cache_missing_side_queue_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "DeferGuestCopy\n")
            self.assertTrue(CHECKER.audit_repo(base)["967"])

    def test_videoout_driver_empty_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/core/libraries/videoout/driver.cpp", "")
            self.assertTrue(CHECKER.audit_repo(base)["592"])

    def test_bbport_movie_empty_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shim/bbport_movie.h", "")
            self.assertTrue(CHECKER.audit_repo(base)["675"])

    def test_serdes_missing_comment_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/common/serdes.h", "struct Reader {};\n")
            self.assertTrue(CHECKER.audit_repo(base)["wave81_edits"])

    def test_slot_vector_missing_comment_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/common/slot_vector.h", "class SlotVector {};\n")
            self.assertTrue(CHECKER.audit_repo(base)["wave81_edits"])

    def test_sampler_missing_comment_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "gpu/shadps4/video_core/texture_cache/sampler.cpp", "class Sampler {};\n")
            self.assertTrue(CHECKER.audit_repo(base)["wave81_edits"])

    def test_record_missing_x86_sem_include_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(base, "apple/vendor/bbcpu/src/cpu/record.c", "int f(void){return 0;}\n")
            self.assertTrue(CHECKER.audit_repo(base)["wave81_edits"])

    def test_scan_inline_elf_struct_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(
                base,
                "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
                '#include "../../include/bbrecomp_elf64.h"\n'
                "typedef struct { unsigned char e_ident[16]; } Elf64_Ehdr;\n",
            )
            self.assertTrue(CHECKER.audit_repo(base)["wave81_edits"])

    def test_fuzz_recomp_duplicate_runtime_low_map_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _make_valid_tree(base)
            _write(
                base,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                "extern uint64_t bb_image_base;\nvoid *runtime_low_map(size_t size, int prot) { return 0; }\n",
            )
            self.assertTrue(CHECKER.audit_repo(base)["wave81_edits"])


if __name__ == "__main__":
    unittest.main()
