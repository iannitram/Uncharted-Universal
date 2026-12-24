# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for tools/check_wave140_141_codemap_roadmap_and_train_sync.py.
# How it fits: Verifies real-repo pass, ROADMAP 6,006-byte licence table guard, legacy banner preservation, and CLI flags.
# What to read next: tools/check_wave140_141_codemap_roadmap_and_train_sync.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools/check_wave140_141_codemap_roadmap_and_train_sync.py"

SPEC = importlib.util.spec_from_file_location("check_wave140_141", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

FILES = [
    "docs/code-map.md",
    "ROADMAP.md",
    "PIPELINE.md",
    "docs/wave-trains-status.md",
    "docs/wave137-141-native-hex-tree-self-dedup-and-codemap-sync.md",
]


def _clone_subset(dst: Path) -> None:
    for rel in FILES:
        src = REPO_ROOT / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def _check_map(res: dict) -> dict[str, bool]:
    return {c["id"]: c["ok"] for c in res["checks"]}


class Wave140141AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _clone_subset(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mutate(self, rel: str, old: str, new: str) -> None:
        p = self.root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new, 1), encoding="utf-8")

    def test_01_real_repo_passes(self) -> None:
        res = MOD.audit_repo(REPO_ROOT)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["failed"], 0)

    def test_02_strict_cli_passes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Summary:", buf.getvalue())

    def test_03_json_cli_with_repo_root_alias(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_04_non_strict_vs_strict_exit_codes(self) -> None:
        (self.root / FILES[4]).unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(MOD.main(["--root", str(self.root)]), 0)
            self.assertEqual(MOD.main(["--root", str(self.root), "--strict"]), 1)

    def test_05_missing_codemap_fails(self) -> None:
        (self.root / FILES[0]).unlink()
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.exists_with_banner"])

    def test_06_codemap_banner_missing_updated_prefix_fails(self) -> None:
        self._mutate(FILES[0], "Updated: 2026-12-24", "Refreshed: 2026-12-24")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.exists_with_banner"])

    def test_07_codemap_legacy_waves_71_101_token_removed_fails(self) -> None:
        self._mutate(FILES[0], "Waves 71–101", "Waves 71-101")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.legacy_line3_tokens"])

    def test_08_codemap_legacy_train60_token_removed_fails(self) -> None:
        self._mutate(FILES[0], "train/wave122-126-imported-code", "removed-branch")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.legacy_line3_tokens"])

    def test_09_codemap_train62_token_removed_fails(self) -> None:
        self._mutate(FILES[0], "train/wave132-136-imported-code", "removed-branch")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.train62_63_line3_tokens"])

    def test_10_codemap_train63_token_removed_fails(self) -> None:
        self._mutate(FILES[0], "train/wave137-141-native-codemap", "removed-branch")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.train62_63_line3_tokens"])

    def test_11_codemap_merged_1215_sha_removed_fails(self) -> None:
        self._mutate(FILES[0], "963704c4b67d", "000000000000")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.train62_63_line3_tokens"])

    def test_12_codemap_body_missing_verify_regular_file_in_tree_fails(self) -> None:
        p = self.root / FILES[0]
        lines = p.read_text(encoding="utf-8").splitlines()
        body = "\n".join(lines[3:]).replace("verify_regular_file_in_tree", "removed_tree_fn")
        p.write_text("\n".join(lines[:3]) + "\n" + body + "\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.body_helpers_indexed"])

    def test_13_codemap_body_missing_self_entry_is_plain_fails(self) -> None:
        p = self.root / FILES[0]
        lines = p.read_text(encoding="utf-8").splitlines()
        body = "\n".join(lines[3:]).replace("self_entry_is_plain", "removed_self_fn")
        p.write_text("\n".join(lines[:3]) + "\n" + body + "\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.codemap.body_helpers_indexed"])

    def test_14_roadmap_licence_table_byte_drift_fails(self) -> None:
        self._mutate(FILES[1], "## Open-source pieces and where they fit", "## Open-source pieces and where they fit ")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.roadmap.open_source_exact_6006_bytes"])

    def test_15_roadmap_missing_auditor_name_fails(self) -> None:
        self._mutate(FILES[1], "check_wave137_139_native_hex_tree_and_self_dedup.py", "removed_auditor.py")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.roadmap.required_tokens"])

    def test_16_roadmap_missing_prior_auditor_name_fails(self) -> None:
        self._mutate(FILES[1], "check_wave130_131_codemap_roadmap_and_train_sync.py", "removed_prior.py")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.roadmap.required_tokens"])

    def test_17_pipeline_missing_train63_fails(self) -> None:
        self._mutate(FILES[2], "train/wave137-141-native-codemap", "removed-branch")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.pipeline.required_tokens"])

    def test_18_pipeline_missing_merged_1214_sha_fails(self) -> None:
        self._mutate(FILES[2], "8408954a63bd", "000000000000")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.pipeline.required_tokens"])

    def test_19_wave_trains_status_missing_heading_fails(self) -> None:
        self._mutate(FILES[3], "### Trains 62–63", "### Removed Heading")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.wave_trains_status.required_tokens"])

    def test_20_wave_trains_status_missing_auditor_fails(self) -> None:
        self._mutate(FILES[3], "check_wave140_141_codemap_roadmap_and_train_sync.py", "removed.py")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w140.wave_trains_status.required_tokens"])

    def test_21_blueprint_oversize_fails(self) -> None:
        bp = self.root / FILES[4]
        bp.write_text(bp.read_text(encoding="utf-8") + ("x" * 4500), encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w141.blueprint.exists_and_size"])

    def test_22_blueprint_horizontal_rule_fails(self) -> None:
        bp = self.root / FILES[4]
        bp.write_text(bp.read_text(encoding="utf-8") + "\n---\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w141.blueprint.no_hr_or_br"])

    def test_23_blueprint_wide_table_fails(self) -> None:
        bp = self.root / FILES[4]
        bp.write_text(bp.read_text(encoding="utf-8") + "\n| 1 | 2 | 3 | 4 | 5 | 6 |\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w141.blueprint.table_cols_le_5"])

    def test_24_blueprint_sandbox_path_fails(self) -> None:
        bp = self.root / FILES[4]
        bp.write_text(bp.read_text(encoding="utf-8") + "\n" + "/tmp/" + "leak\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w141.blueprint.no_local_paths"])


if __name__ == "__main__":
    unittest.main()
