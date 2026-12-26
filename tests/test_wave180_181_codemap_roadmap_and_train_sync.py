# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 180-181 codemap, roadmap, pipeline, wave-trains status, and Wave 179 runtime invariants.
# How it fits: Pure stdlib unittest suite run by tools/ci_unittest.py with zero skips.
# What to read next: tools/check_wave180_181_codemap_roadmap_and_train_sync.py.
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/check_wave180_181_codemap_roadmap_and_train_sync.py"
sys.path.insert(0, str(ROOT / "tools"))

import check_wave180_181_codemap_roadmap_and_train_sync as auditor


class TestWave180181CodemapRoadmapAndTrainSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = auditor.audit_repo(ROOT)
        cls.by_id = {c["id"]: c for c in cls.result["checks"]}

    def test_overall_ok(self) -> None:
        self.assertTrue(self.result["ok"], msg=f"Failed: {[c for c in self.result['checks'] if not c['ok']]}")

    def test_zero_failures(self) -> None:
        self.assertEqual(self.result["failed"], 0)

    def test_codemap_banner(self) -> None:
        self.assertTrue(self.by_id["w180.codemap.exists_with_banner"]["ok"])

    def test_codemap_legacy_tokens(self) -> None:
        self.assertTrue(self.by_id["w180.codemap.legacy_line3_tokens"]["ok"])

    def test_codemap_train70_71_tokens(self) -> None:
        self.assertTrue(self.by_id["w180.codemap.train70_71_line3_tokens"]["ok"])

    def test_codemap_body_helpers(self) -> None:
        self.assertTrue(self.by_id["w180.codemap.body_helpers_indexed"]["ok"])

    def test_roadmap_open_source_exact_6006_bytes(self) -> None:
        self.assertTrue(self.by_id["w180.roadmap.open_source_exact_6006_bytes"]["ok"])

    def test_roadmap_required_tokens(self) -> None:
        self.assertTrue(self.by_id["w180.roadmap.required_tokens"]["ok"])

    def test_pipeline_required_tokens(self) -> None:
        self.assertTrue(self.by_id["w180.pipeline.required_tokens"]["ok"])

    def test_wave_trains_status_required_tokens(self) -> None:
        self.assertTrue(self.by_id["w180.wave_trains_status.required_tokens"]["ok"])

    def test_blueprint_exists_and_size(self) -> None:
        self.assertTrue(self.by_id["w181.blueprint.exists_and_size"]["ok"])

    def test_blueprint_no_hr_or_br(self) -> None:
        self.assertTrue(self.by_id["w181.blueprint.no_hr_or_br"]["ok"])

    def test_blueprint_no_local_paths(self) -> None:
        self.assertTrue(self.by_id["w181.blueprint.no_local_paths"]["ok"])

    def test_savedata_store_atomic(self) -> None:
        self.assertTrue(self.by_id["w179.savedata_store_atomic"]["ok"])

    def test_file_rs_parse_hex_u32(self) -> None:
        self.assertTrue(self.by_id["w179.file_rs_parse_hex_u32"]["ok"])

    def test_memory_rs_atomic_toggle(self) -> None:
        self.assertTrue(self.by_id["w179.memory_rs_atomic_toggle"]["ok"])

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
        self.assertGreaterEqual(payload["passed"], 14)

    def test_roadmap_bytes_double_checked(self) -> None:
        raw = (ROOT / "ROADMAP.md").read_bytes()
        s = raw.find(b"## Open-source pieces and where they fit")
        e = raw.find(b"\n## ", s + 1)
        self.assertEqual(e - s, 6006)

    def test_memory_rs_apply_chapter_toggles_no_std_fs_write(self) -> None:
        mem = (ROOT / "crates/runtime/src/memory.rs").read_text(encoding="utf-8")
        start = mem.index("pub fn apply_chapter_toggles(")
        end = mem.index("/// `%p` as glibc prints it:", start)
        body = mem[start:end]
        self.assertIn("write_atomic_file", body)
        self.assertNotIn("std::fs::write", body)

    def test_store_rs_zero_fs_write_calls(self) -> None:
        store = (ROOT / "crates/runtime/src/savedata/store.rs").read_text(encoding="utf-8")
        self.assertGreaterEqual(store.count("write_atomic_file"), 2)
        self.assertNotIn("fs::write(", store)

    def test_file_rs_zero_from_str_radix(self) -> None:
        file_rs = (ROOT / "crates/runtime/src/file.rs").read_text(encoding="utf-8")
        self.assertIn("uncharted_core::game_download::parse_hex_u32(&hex)?", file_rs)
        self.assertNotIn("from_str_radix", file_rs)

    def test_codemap_quick_index_present(self) -> None:
        cm = (ROOT / "docs/code-map.md").read_text(encoding="utf-8")
        self.assertIn("Waves 162–171 Quick Index:", cm)
        self.assertIn("Waves 172–181 Quick Index:", cm)


if __name__ == "__main__":
    unittest.main()
