# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 174-176 GPU unsigned MiB/KiB and thread-count env hardening and provenance.
# How it fits: Pure stdlib unittest suite run by tools/ci_unittest.py with zero skips.
# What to read next: tools/check_wave174_176_gpu_mib_thread_env_and_provenance.py.
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/check_wave174_176_gpu_mib_thread_env_and_provenance.py"
sys.path.insert(0, str(ROOT / "tools"))

import check_wave174_176_gpu_mib_thread_env_and_provenance as auditor


class TestWave174176GpuMibThreadEnvAndProvenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = auditor.audit(ROOT, strict=True)
        cls.by_id = {c["id"]: c for c in cls.result["checks"]}

    def test_audit_overall_ok(self) -> None:
        self.assertTrue(self.result["ok"], msg=f"Failed checks: {[c for c in self.result['checks'] if not c['ok']]}")

    def test_audit_zero_failures(self) -> None:
        self.assertEqual(self.result["failed"], 0)

    def test_threads_h_exists(self) -> None:
        self.assertTrue(self.by_id["threads_h_exists"]["ok"])

    def test_threads_h_limits_include(self) -> None:
        self.assertTrue(self.by_id["threads_h_limits_include"]["ok"])

    def test_threads_h_parse_env_u64_bounded(self) -> None:
        self.assertTrue(self.by_id["threads_h_parse_env_u64_bounded"]["ok"])

    def test_threads_h_parse_env_mib_bytes(self) -> None:
        self.assertTrue(self.by_id["threads_h_parse_env_mib_bytes"]["ok"])

    def test_core_boundary_allows_threads(self) -> None:
        self.assertTrue(self.by_id["core_boundary_allows_threads"]["ok"])

    def test_vk_pipeline_serialization_bb_warm_threads(self) -> None:
        self.assertTrue(self.by_id["vk_pipeline_serialization_bb_warm_threads"]["ok"])

    def test_vk_draw_prep_bb_prep_workers(self) -> None:
        self.assertTrue(self.by_id["vk_draw_prep_bb_prep_workers"]["ok"])

    def test_vk_presenter_bb_frames_ahead(self) -> None:
        self.assertTrue(self.by_id["vk_presenter_bb_frames_ahead"]["ok"])

    def test_vk_temporal_upscaler_bb_dump_frames(self) -> None:
        self.assertTrue(self.by_id["vk_temporal_upscaler_bb_dump_frames"]["ok"])

    def test_vk_vram_env_mib_and_test_limit(self) -> None:
        self.assertTrue(self.by_id["vk_vram_env_mib_and_test_limit"]["ok"])

    def test_vk_staging_buffer_pool_keep_mb(self) -> None:
        self.assertTrue(self.by_id["vk_staging_buffer_pool_keep_mb"]["ok"])

    def test_texture_cache_gc_budget_caps(self) -> None:
        self.assertTrue(self.by_id["texture_cache_gc_budget_caps"]["ok"])

    def test_vk_shader_hle_copy_merge_kb(self) -> None:
        self.assertTrue(self.by_id["vk_shader_hle_copy_merge_kb"]["ok"])

    def test_test_wait_backoff_covers_u64_and_mib(self) -> None:
        self.assertTrue(self.by_id["test_wait_backoff_covers_u64_and_mib"]["ok"])

    def test_gpu_vendor_wave174(self) -> None:
        self.assertTrue(self.by_id["gpu_vendor_wave174"]["ok"])

    def test_shadps4_triage_wave174(self) -> None:
        self.assertTrue(self.by_id["shadps4_triage_wave174"]["ok"])

    def test_peers_md_wave174(self) -> None:
        self.assertTrue(self.by_id["peers_md_wave174"]["ok"])

    def test_wave172_176_doc_exists(self) -> None:
        self.assertTrue(self.by_id["wave172_176_doc_exists"]["ok"])

    def test_doc_size_and_no_hr(self) -> None:
        doc = (ROOT / "docs/wave172-176-imported-bbcpu-watch-bbrecomp-hex-and-gpu-env-mib.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(doc.encode("utf-8")), 4000)
        self.assertNotIn("\n---\n", doc)

    def test_script_header_spdx_and_teaching_guide(self) -> None:
        lines = SCRIPT.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
        self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
        self.assertTrue(lines[2].startswith("# How it fits:"))
        self.assertTrue(lines[3].startswith("# What to read next:"))

    def test_cli_strict_exit_zero(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo-root", str(ROOT), "--strict"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

    def test_cli_json_output_valid(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(ROOT), "--strict", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["failed"], 0)
        self.assertGreaterEqual(payload["total"], 17)

    def test_no_raw_atoi_or_strtoull_in_routed_files(self) -> None:
        routed_clean = [
            "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_serialization.cpp",
            "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp",
            "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
            "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
            "gpu/shadps4/video_core/renderer_vulkan/vk_staging_buffer_pool.cpp",
            "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
        ]
        for rel in routed_clean:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("std::atoi(", text, msg=f"std::atoi left in {rel}")
            self.assertNotIn("std::strtoull(", text, msg=f"std::strtoull left in {rel}")
        upscaler = (ROOT / "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp").read_text(encoding="utf-8")
        self.assertNotIn("remaining = frames ? std::max(1, std::atoi(frames)) : 8;", upscaler)
        tex_cache = (ROOT / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp").read_text(encoding="utf-8")
        self.assertNotIn("return env ? std::strtoull(env, nullptr, 10) << 20 : 0;", tex_cache)


if __name__ == "__main__":
    unittest.main()
