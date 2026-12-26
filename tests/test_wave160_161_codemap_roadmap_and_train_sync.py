# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests for tools/check_wave160_161_codemap_roadmap_and_train_sync.py.
# How it fits: Tests live repo sync and synthetic mutations across docs/code-map.md, ROADMAP.md, PIPELINE.md, wave-trains-status.md, and blueprint.
# What to read next: tools/check_wave160_161_codemap_roadmap_and_train_sync.py and docs/wave157-161-native-hex-exe-json-dedup-and-codemap-sync.md.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDITOR_PATH = REPO_ROOT / "tools" / "check_wave160_161_codemap_roadmap_and_train_sync.py"
SPEC = importlib.util.spec_from_file_location("check_wave160_161", AUDITOR_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

TRACKED_DOCS = (
    "docs/code-map.md",
    "ROADMAP.md",
    "PIPELINE.md",
    "docs/wave-trains-status.md",
    "docs/wave157-161-native-hex-exe-json-dedup-and-codemap-sync.md",
)


def _check_map(report: dict) -> dict[str, bool]:
    return {item["id"]: item["ok"] for item in report["checks"]}


class TestWave160To161CodemapRoadmapAndTrainSync(unittest.TestCase):
    def _clone_docs(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="w160-161-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for rel in TRACKED_DOCS:
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dst)
        return tmp

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"expected {old!r} in {rel}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def test_01_live_repo_passes_all_checks(self) -> None:
        report = MOD.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], 12)

    def test_02_cloned_fixture_passes_strict_main(self) -> None:
        tmp = self._clone_docs()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("12 passed, 0 failed", buf.getvalue())

    def test_03_json_cli_output_schema(self) -> None:
        tmp = self._clone_docs()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(tmp), "--json", "--strict"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["auditor"], "wave160_161_codemap_roadmap_and_train_sync")
        self.assertTrue(payload["ok"])

    def test_04_invalid_root_returns_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = MOD.main(["--root", "/nonexistent/wave160_161_missing", "--strict"])
        self.assertEqual(rc, 2)

    def test_05_non_strict_returns_0_on_failure(self) -> None:
        tmp = self._clone_docs()
        (tmp / "PIPELINE.md").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)
        self.assertIn("[FAIL]", buf.getvalue())

    def test_06_strict_returns_1_on_failure(self) -> None:
        tmp = self._clone_docs()
        (tmp / "PIPELINE.md").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 1)

    def test_07_codemap_missing_fails(self) -> None:
        tmp = self._clone_docs()
        (tmp / "docs/code-map.md").unlink()
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.exists_with_banner"])

    def test_08_codemap_missing_updated_prefix_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "docs/code-map.md", "Updated:", "Stale:")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.exists_with_banner"])

    def test_09_codemap_missing_legacy_token_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "docs/code-map.md", "3c44965871ed", "000000000000")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.legacy_line3_tokens"])

    def test_10_codemap_missing_train66_branch_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "docs/code-map.md", "train/wave152-156-imported-code", "train/missing")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.train66_67_line3_tokens"])

    def test_11_codemap_missing_train67_branch_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "docs/code-map.md", "train/wave157-161-native-codemap", "train/missing")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.train66_67_line3_tokens"])

    def test_12_codemap_missing_body_shader_env_row_fails(self) -> None:
        tmp = self._clone_docs()
        lines = (tmp / "docs/code-map.md").read_text(encoding="utf-8").splitlines()
        body = "\n".join(lines[3:]).replace("gpu/shim/bbport_shader_env.h", "gpu/shim/removed.h")
        (tmp / "docs/code-map.md").write_text("\n".join(lines[:3]) + "\n" + body + "\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.body_helpers_indexed"])

    def test_13_codemap_missing_body_beside_exe_for_os_fails(self) -> None:
        tmp = self._clone_docs()
        lines = (tmp / "docs/code-map.md").read_text(encoding="utf-8").splitlines()
        body = "\n".join(lines[3:]).replace("beside_exe_for_os", "removed_helper")
        (tmp / "docs/code-map.md").write_text("\n".join(lines[:3]) + "\n" + body + "\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.codemap.body_helpers_indexed"])

    def test_14_roadmap_open_source_byte_drift_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(
            tmp,
            "ROADMAP.md",
            "| iannitram/save-relay |",
            "| iannitram/save-relay-drift |",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.roadmap.open_source_exact_6006_bytes"])

    def test_15_roadmap_missing_open_source_header_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "ROADMAP.md", "## Open-source pieces and where they fit", "## Removed section")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.roadmap.open_source_exact_6006_bytes"])

    def test_16_roadmap_missing_auditor_token_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(
            tmp,
            "ROADMAP.md",
            "check_wave157_159_native_hex_exe_and_json_dedup.py",
            "check_wave157_159_missing.py",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.roadmap.required_tokens"])

    def test_17_pipeline_missing_train67_branch_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "PIPELINE.md", "train/wave157-161-native-codemap", "train/old")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.pipeline.required_tokens"])

    def test_18_pipeline_missing_pr1223_sha_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "PIPELINE.md", "1b2f54f64f9d", "000000000000")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.pipeline.required_tokens"])

    def test_19_wave_trains_status_missing_heading_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(tmp, "docs/wave-trains-status.md", "### Trains 66–67", "### Old Heading")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.wave_trains_status.required_tokens"])

    def test_20_wave_trains_status_missing_auditor_fails(self) -> None:
        tmp = self._clone_docs()
        self._mutate(
            tmp,
            "docs/wave-trains-status.md",
            "check_wave160_161_codemap_roadmap_and_train_sync.py",
            "check_removed.py",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w160.wave_trains_status.required_tokens"])

    def test_21_blueprint_oversize_fails(self) -> None:
        tmp = self._clone_docs()
        bp = tmp / MOD.BLUEPRINT_REL
        bp.write_text(bp.read_text(encoding="utf-8") + ("x" * 5000), encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w161.blueprint.exists_and_size"])

    def test_22_blueprint_horizontal_rule_fails(self) -> None:
        tmp = self._clone_docs()
        bp = tmp / MOD.BLUEPRINT_REL
        bp.write_text(bp.read_text(encoding="utf-8") + "\n---\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w161.blueprint.no_hr_or_br"])

    def test_23_blueprint_br_tag_fails(self) -> None:
        tmp = self._clone_docs()
        bp = tmp / MOD.BLUEPRINT_REL
        bp.write_text(bp.read_text(encoding="utf-8") + "\n<br>\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w161.blueprint.no_hr_or_br"])

    def test_24_blueprint_wide_table_fails(self) -> None:
        tmp = self._clone_docs()
        bp = tmp / MOD.BLUEPRINT_REL
        bp.write_text(bp.read_text(encoding="utf-8") + "\n| a | b | c | d | e | f |\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w161.blueprint.table_cols_le_5"])

    def test_25_blueprint_local_path_leak_fails(self) -> None:
        tmp = self._clone_docs()
        bp = tmp / MOD.BLUEPRINT_REL
        bp.write_text(bp.read_text(encoding="utf-8") + "\n/tmp/leak\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w161.blueprint.no_local_paths"])


if __name__ == "__main__":
    unittest.main()
