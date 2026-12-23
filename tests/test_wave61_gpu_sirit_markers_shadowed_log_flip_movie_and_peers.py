# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 61 Wave 3 auditor.
# How it fits: Verifies clean baselines, drift mutations, CLI flags, headers, and zero forbidden tokens.
# What to read next: tools/check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py
#
# License: GPL-2.0-only
"""Unit tests for Wave 61 Wave 3 auditor."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

WAVE_DIR = Path(__file__).resolve().parents[1]
TOOLS_DIR = WAVE_DIR / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers as mod  # noqa: E402

FORBIDDEN_TITLE_ID_RE = re.compile(r"CU" + r"SA\d{5}")
FORBIDDEN_DUMP_ROOT_RE = re.compile(r"dvdroot_" + r"ps4")


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "gpu/third_party/sirit/include/sirit/sirit.h",
        "// bbport: OpNClamp patch (5bdb6e6c)\nId OpNClamp(Id type, Id x, Id min_val, Id max_val);\n",
    )
    _write(
        root,
        "gpu/third_party/sirit/src/instructions/extension.cpp",
        "// bbport: GLSLstd450NClamp lowering\nId Module::OpNClamp() { return {}; }\n",
    )
    for rel in mod.ISSUE_843_FILES:
        _write(root, rel, f"// bbport: local patch for {Path(rel).name}\n")
    for rel in mod.ISSUE_841_HEADERS:
        _write(root, rel, f"// bbport: local common header note for {Path(rel).name}\n")
    _write(root, "gpu/shim/common/logging/log.h", "#pragma once\n// active shim logger\n")
    _write(
        root,
        "gpu/VENDOR.txt",
        "\n".join(
            [
                "sirit OpNClamp 5bdb6e6c",
                "scene_resolution.h",
                "taa_sharpen.comp",
                "vk_pipeline_common.cpp",
                "pm4_cmds.h",
                "sampler.h",
                "sampler.cpp",
                "serdes.h",
                "log.h",
                "slot_vector.h",
                "lru_cache.h",
            ]
        )
        + "\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "\n".join(
            [
                "sirit OpNClamp",
                "scene_resolution.h",
                "taa_sharpen.comp",
                "vk_pipeline_common.cpp",
                "pm4_cmds.h",
                "sampler.h",
                "sampler.cpp",
                "serdes.h",
                "log.h",
                "slot_vector.h",
                "lru_cache.h",
            ]
        )
        + "\n",
    )
    _write(
        root,
        "docs/apple/metal-renderer-inventory.md",
        "Modified gpu/shadps4/common/ headers: 4\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        """void Presenter::PrepareFrame() {
    std::lock_guard lock(scheduler_mutex);
    draw_scheduler.Flush();
}
""",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
        """void Scheduler::EndCmd() {
    std::scoped_lock lock(mutex);
    current_cmdbuf.end();
}
""",
    )
    _write(
        root,
        "gpu/shim/video_core/videodec2_presenter.cpp",
        """void bbgpu_movie_fit_rect(int frame_width, int stride_width) {
    float uv_width = static_cast<float>(frame_width) / static_cast<float>(stride_width);
    (void)uv_width;
}
""",
    )
    _write(
        root,
        "PEERS.md",
        """# Peers

## Imported code
- Wozzardman/shadp2p
- IFreemz/shadPS4-Bloodborne-DLSS-FSR
""",
    )


class TestWave61Wave3Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _build_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clean_baseline_has_zero_findings(self) -> None:
        self.assertEqual(mod.audit_repo(self.root), [])

    def test_issues_tuple_matches_wave3_contract(self) -> None:
        self.assertEqual(mod.ISSUES, (845, 843, 842, 841, 592, 675, 847))

    def test_845_flags_missing_bbport_marker_in_sirit_h(self) -> None:
        _write(
            self.root,
            "gpu/third_party/sirit/include/sirit/sirit.h",
            "Id OpNClamp(Id type, Id x, Id min_val, Id max_val);\n",
        )
        findings = mod.audit_repo(self.root, (845,))
        self.assertTrue(any("sirit.h" in f.file for f in findings))

    def test_845_flags_missing_bbport_marker_in_extension_cpp(self) -> None:
        _write(
            self.root,
            "gpu/third_party/sirit/src/instructions/extension.cpp",
            "Id Module::OpNClamp() { return {}; }\n",
        )
        findings = mod.audit_repo(self.root, (845,))
        self.assertTrue(any("extension.cpp" in f.file for f in findings))

    def test_845_flags_missing_vendor_and_triage_entry(self) -> None:
        _write(self.root, "gpu/VENDOR.txt", "clean\n")
        _write(self.root, "docs/shadps4-triage.md", "clean\n")
        findings = mod.audit_repo(self.root, (845,))
        files = {f.file for f in findings}
        self.assertIn("gpu/VENDOR.txt", files)
        self.assertIn("docs/shadps4-triage.md", files)

    def test_843_flags_missing_bbport_marker_in_local_gpu_file(self) -> None:
        _write(
            self.root,
            "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
            "#version 450\nvoid main() {}\n",
        )
        findings = mod.audit_repo(self.root, (843,))
        self.assertTrue(any("taa_sharpen.comp" in f.file for f in findings))

    def test_843_flags_missing_triage_or_vendor_entry(self) -> None:
        _write(self.root, "gpu/VENDOR.txt", "only_other_stuff\n")
        findings = mod.audit_repo(self.root, (843,))
        self.assertTrue(any("gpu/VENDOR.txt" == f.file for f in findings))

    def test_843_flags_when_no_target_files_exist(self) -> None:
        for rel in mod.ISSUE_843_FILES:
            (self.root / rel).unlink()
        findings = mod.audit_repo(self.root, (843,))
        self.assertEqual(len(findings), 1)

    def test_842_flags_spdlog_include_in_shadowed_log_h(self) -> None:
        _write(
            self.root,
            "gpu/shadps4/common/logging/log.h",
            "// bbport: shadowed\n#include <spdlog/spdlog.h>\n",
        )
        findings = mod.audit_repo(self.root, (842,))
        self.assertTrue(any("spdlog" in f.message for f in findings))

    def test_842_flags_missing_shim_log_h(self) -> None:
        (self.root / "gpu/shim/common/logging/log.h").unlink()
        findings = mod.audit_repo(self.root, (842,))
        self.assertTrue(any("shim" in f.message for f in findings))

    def test_842_flags_missing_bbport_note_in_log_h(self) -> None:
        _write(self.root, "gpu/shadps4/common/logging/log.h", "#pragma once\n")
        findings = mod.audit_repo(self.root, (842,))
        self.assertTrue(any("bbport:" in f.message for f in findings))

    def test_841_flags_missing_bbport_marker_in_common_headers(self) -> None:
        _write(self.root, "gpu/shadps4/common/serdes.h", "#pragma once\n")
        findings = mod.audit_repo(self.root, (841,))
        self.assertTrue(any("serdes.h" in f.file for f in findings))

    def test_841_flags_missing_doc_entries_and_inventory_count(self) -> None:
        _write(self.root, "docs/apple/metal-renderer-inventory.md", "No count yet\n")
        findings = mod.audit_repo(self.root, (841,))
        self.assertTrue(any("metal-renderer-inventory.md" in f.file for f in findings))

    def test_592_flags_unsynchronized_prepare_frame_flush(self) -> None:
        _write(
            self.root,
            "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
            "void Presenter::PrepareFrame() { draw_scheduler.Flush(); }\n",
        )
        findings = mod.audit_repo(self.root, (592,))
        self.assertTrue(any("draw_scheduler.Flush" in f.message for f in findings))

    def test_592_flags_unsynchronized_current_cmdbuf_end(self) -> None:
        _write(
            self.root,
            "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
            "void Scheduler::EndCmd() { current_cmdbuf.end(); }\n",
        )
        findings = mod.audit_repo(self.root, (592,))
        self.assertTrue(any("current_cmdbuf.end" in f.message for f in findings))

    def test_592_accepts_mutex_or_command_thread_marshaling(self) -> None:
        _write(
            self.root,
            "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
            "void Presenter::PrepareFrame() { marshal_to_command_thread([&]{ draw_scheduler.Flush(); }); }\n",
        )
        self.assertEqual(mod.audit_repo(self.root, (592,)), [])

    def test_675_flags_unclipped_aligned_stride_1840(self) -> None:
        _write(
            self.root,
            "gpu/shim/video_core/videodec2_presenter.cpp",
            "void bbgpu_movie_fit_rect() { int w = 1840; (void)w; }\n",
        )
        findings = mod.audit_repo(self.root, (675,))
        self.assertTrue(any("1840" in f.message for f in findings))

    def test_675_flags_full_uv_width_without_frame_width(self) -> None:
        _write(
            self.root,
            "gpu/shim/video_core/videodec2_presenter.cpp",
            "void bbgpu_movie_fit_rect() { float uv_width = 1.0f; (void)uv_width; }\n",
        )
        findings = mod.audit_repo(self.root, (675,))
        self.assertTrue(any("uv_width" in f.message for f in findings))

    def test_847_flags_stale_427_partial_heading(self) -> None:
        _write(
            self.root,
            "PEERS.md",
            "### Peer sync (#427, partial)\n\n## Imported code\n- Wozzardman/shadp2p\n- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
        )
        findings = mod.audit_repo(self.root, (847,))
        self.assertTrue(any("#427, partial" in f.message for f in findings))

    def test_847_flags_missing_imported_code_peers(self) -> None:
        _write(self.root, "PEERS.md", "# Peers\n\n## Imported code\n- Wozzardman/shadp2p\n")
        findings = mod.audit_repo(self.root, (847,))
        self.assertTrue(any("shadPS4-Bloodborne-DLSS-FSR" in f.message for f in findings))

    def test_847_fallback_checks_wave_trains_status_when_peers_absent(self) -> None:
        (self.root / "PEERS.md").unlink()
        _write(self.root, "docs/wave-trains-status.md", "nothing here\n")
        findings = mod.audit_repo(self.root, (847,))
        self.assertEqual(len(findings), 1)
        _write(
            self.root,
            "docs/wave-trains-status.md",
            "Wozzardman/shadp2p and IFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
        )
        self.assertEqual(mod.audit_repo(self.root, (847,)), [])

    def test_cli_json_strict_and_issues_filter(self) -> None:
        _write(self.root, "PEERS.md", "### stale (#427, partial)\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--repo-root", str(self.root), "--issues", "845", "--json", "--strict"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["findings"], [])

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = mod.main(["--repo-root", str(self.root), "--issues", "847", "--json", "--strict"])
        self.assertEqual(rc2, 1)
        self.assertGreaterEqual(len(json.loads(buf2.getvalue())["findings"]), 1)

    def test_teaching_guide_header_present_on_wave3_files(self) -> None:
        for rel in (
            "tools/check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py",
            "tests/test_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py",
        ):
            lines = (WAVE_DIR / rel).read_text(encoding="utf-8").splitlines()[:5]
            self.assertEqual(len(lines), 5)
            self.assertTrue(lines[0].startswith("# Teaching guide"))
            self.assertEqual(lines[4], "# License: GPL-2.0-only")

    def test_plan_doc_coverage_and_zero_forbidden_tokens(self) -> None:
        plan_path = WAVE_DIR / "docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md"
        plan = plan_path.read_text(encoding="utf-8")
        for issue in mod.ISSUES:
            self.assertIn(f"#{issue}", plan)
        for rel in (
            "docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md",
            "tools/check_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py",
            "tests/test_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py",
        ):
            text = (WAVE_DIR / rel).read_text(encoding="utf-8")
            self.assertIsNone(FORBIDDEN_TITLE_ID_RE.search(text), rel)
            self.assertIsNone(FORBIDDEN_DUMP_ROOT_RE.search(text), rel)


if __name__ == "__main__":
    unittest.main()
