# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24-test unittest suite verifying Waves 85-86 shadps4 SideQueue/UploadCopies, bbnet trophy pruning, and bbport_movie.h sync (#967, #839, #675, #844).
# How it fits: Exercises tools/check_wave85_86_imported_shadps4_sidequeue_and_bbnet.py and tools/check_gpu_sidequeue_and_wave64.py against live and synthetic trees.
# What to read next: tools/check_wave85_86_imported_shadps4_sidequeue_and_bbnet.py and gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp.

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_gpu_sidequeue_and_wave64 as wave44_gpu  # noqa: E402
import check_wave85_86_imported_shadps4_sidequeue_and_bbnet as auditor  # noqa: E402


def _write_clean_fixture(root: Path) -> None:
    files = {
        auditor.BUFFER_CACHE_CPP: (
            "// bbport: unified SideQueue transfer helper (#967)\n"
            "struct SideQueue {\n"
            "    bool SubmitCopy(int src) {\n"
            "        auto r = queue.submit(src, fence);\n"
            "        if (r == vk::Result::eErrorDeviceLost) Vulkan::DeviceLost(device);\n"
            "        return true;\n"
            "    }\n"
            "};\n"
            "void DownloadOnSideQueue(SideQueue& side) { side.SubmitCopy(1); }\n"
            "void ReadBackOnFaultThread(SideQueue& side) { side.SubmitCopy(2); }\n"
            "void ExecuteLanding(SideQueue& side) { side.SubmitCopy(3); }\n"
            "const Buffer* BufferCache::UploadCopies(const Buffer* arena, std::span<vk::BufferCopy> copies, size_t total_size_bytes) {\n"
            "    if (!BbToggle::Disabled(BbToggle::DeferredUploads)) {\n"
            "        if (total_size_bytes < 1048576) { return nullptr; }\n"
            "    }\n"
            "    return arena;\n"
            "}\n"
        ),
        auditor.GPU_CMAKELISTS: (
            "# System dialogs and trophies stay in crates/runtime (src/services.rs, src/trophy.rs);\n"
            "list(FILTER BBNET_SOURCES EXCLUDE REGEX\n"
            '    "np_sns_facebook_dialog|np_profile_dialog/|np_commerce/")\n'
        ),
        auditor.BBPORT_MOVIE_H: (
            "#pragma once\n"
            "// Render resolution patch (crates/core/src/render_size.rs).\n"
            "// BB_MOVIE_SIZE (crates/core/src/run_env.rs, crates/core/src/render_size.rs).\n"
            "constexpr unsigned FrameCropOffset(unsigned c, unsigned a) { return c >= a ? c - a : 0u; }\n"
        ),
        auditor.WAVE_DOC: "# Waves 82-86\nCovers #967, #839, #675, #844.\n",
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave85To86ImportedShadps4AndBbnetTests(unittest.TestCase):
    def test_01_live_repo_strict_audit_passes(self) -> None:
        report = auditor.audit_repo(REPO_ROOT)
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["finding_count"], 0, report)
        self.assertEqual(report["missing_files"], [])

    def test_02_live_repo_cli_strict_returns_zero(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            rc = auditor.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["waves"], [85, 86])

    def test_03_live_repo_clears_wave44_sidequeue_submit_duplication(self) -> None:
        report = wave44_gpu.audit_repo(REPO_ROOT)
        rules = {f["rule"] for f in report["findings"]}
        self.assertNotIn("sidequeue_submit_duplication", rules)

    def test_04_live_repo_clears_wave44_redundant_deferred_uploads_check(self) -> None:
        report = wave44_gpu.audit_repo(REPO_ROOT)
        rules = {f["rule"] for f in report["findings"]}
        self.assertNotIn("redundant_deferred_uploads_check", rules)

    def test_05_live_buffer_cache_preserves_bbport_markers(self) -> None:
        src = (REPO_ROOT / auditor.BUFFER_CACHE_CPP).read_text(encoding="utf-8")
        self.assertGreaterEqual(src.count("bbport:"), 5)

    def test_06_live_buffer_cache_routes_all_three_sidequeue_paths(self) -> None:
        src = (REPO_ROOT / auditor.BUFFER_CACHE_CPP).read_text(encoding="utf-8")
        self.assertGreaterEqual(src.count("side.SubmitCopy("), 3)

    def test_07_live_cmake_excludes_dialogs_and_has_no_dead_trophy_tokens(self) -> None:
        src = (REPO_ROOT / auditor.GPU_CMAKELISTS).read_text(encoding="utf-8")
        self.assertIn("np_sns_facebook_dialog|np_profile_dialog/|np_commerce/", src)
        self.assertNotIn("np_trophy", src)
        self.assertNotIn("trophy_ui", src)
        self.assertNotIn("System dialogs stay in the C runtime", src)

    def test_08_live_bbport_movie_references_rust_core_modules(self) -> None:
        src = (REPO_ROOT / auditor.BBPORT_MOVIE_H).read_text(encoding="utf-8")
        self.assertIn("crates/core/src/render_size.rs", src)
        self.assertIn("crates/core/src/run_env.rs", src)
        self.assertNotIn("scripts/render_res.py", src)

    def test_09_live_bbport_movie_preserves_frame_crop_offset(self) -> None:
        src = (REPO_ROOT / auditor.BBPORT_MOVIE_H).read_text(encoding="utf-8")
        self.assertIn("FrameCropOffset(", src)

    def test_10_clean_synthetic_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            report = auditor.audit_repo(root)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["finding_count"], 0)

    def test_11_detects_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            (root / auditor.WAVE_DOC).unlink()
            report = auditor.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            self.assertIn(auditor.WAVE_DOC, report["missing_files"])

    def test_12_detects_missing_submit_copy_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8").replace("SubmitCopy", "LegacyCopy"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_missing_submit_copy_helper", rules)

    def test_13_detects_duplicate_queue_submit_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8") + "\nvoid Extra() { side.queue.submit(0, fence); }\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_sidequeue_submit_duplication", rules)

    def test_14_detects_missing_device_lost_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8").replace("eErrorDeviceLost", "eSuccess"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_missing_device_lost_handling", rules)

    def test_15_detects_unrouted_sidequeue_callers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8").replace("side.SubmitCopy(3);", ""), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_unrouted_sidequeue_callers", rules)

    def test_16_detects_missing_upload_copies_method(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8").replace("BufferCache::UploadCopies", "BufferCache::Other"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_missing_upload_copies", rules)

    def test_17_detects_redundant_deferred_uploads_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            extra = "    if (!BbToggle::Disabled(BbToggle::DeferredUploads)) { return; }\n}\n"
            text = p.read_text(encoding="utf-8")
            p.write_text(text[:-2] + extra, encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_redundant_deferred_uploads_check", rules)

    def test_18_detects_missing_bbport_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8").replace("bbport:", "note:"), encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("buffer_cache_missing_bbport_markers", rules)

    def test_19_detects_cmake_dead_trophy_token_and_missing_dialog_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.GPU_CMAKELISTS
            p.write_text(
                p.read_text(encoding="utf-8").replace(
                    "np_sns_facebook_dialog|np_profile_dialog/|np_commerce/",
                    "np_trophy|trophy_ui",
                ),
                encoding="utf-8",
            )
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("cmake_bbnet_missing_dialog_exclusion", rules)
            self.assertIn("cmake_bbnet_dead_trophy_token", rules)

    def test_20_detects_cmake_stale_c_runtime_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.GPU_CMAKELISTS
            p.write_text(
                '# System dialogs stay in the C runtime;\nlist(FILTER BBNET_SOURCES EXCLUDE REGEX "np_sns_facebook_dialog|np_profile_dialog/|np_commerce/")\n',
                encoding="utf-8",
            )
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("cmake_bbnet_stale_c_runtime_comment", rules)

    def test_21_detects_bbport_movie_stale_render_res_py(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBPORT_MOVIE_H
            p.write_text(p.read_text(encoding="utf-8") + "// scripts/render_res.py\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbport_movie_stale_python_script_refs", rules)

    def test_22_detects_bbport_movie_missing_rust_core_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BBPORT_MOVIE_H
            p.write_text("#pragma once\n// movie header\n", encoding="utf-8")
            rules = {f["rule"] for f in auditor.audit_repo(root)["findings"]}
            self.assertIn("bbport_movie_missing_rust_core_refs", rules)

    def test_23_comment_stripper_ignores_commented_out_queue_submit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            p = root / auditor.BUFFER_CACHE_CPP
            p.write_text(p.read_text(encoding="utf-8") + "// queue.submit(old, fence);\n/* queue.submit(old2, fence); */\n", encoding="utf-8")
            report = auditor.audit_repo(root)
            self.assertEqual(report["status"], "ok")

    def test_24_cli_strict_returns_nonzero_on_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_fixture(root)
            (root / auditor.BBPORT_MOVIE_H).unlink()
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = auditor.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
