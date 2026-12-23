# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 hermetic and live-repo unit tests for tools/check_wave90_91_codemap_roadmap_and_pipeline_sync.py.
# How it fits: Executed by tools/ci_unittest.py under Python unittest discovery with zero subprocesses or skips.
# What to read next: tools/check_wave90_91_codemap_roadmap_and_pipeline_sync.py.
"""Unit tests for Waves 90-91 codemap, roadmap, and pipeline synchronization auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave90_91_codemap_roadmap_and_pipeline_sync.py"

_SPEC = importlib.util.spec_from_file_location("check_wave90_91_sync", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = MOD
_SPEC.loader.exec_module(MOD)


def _write(base: Path, rel: str, content: str) -> None:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _seed_clean_fixture(base: Path) -> None:
    _write(base, "docs/code-map.md", "\n".join(MOD.CODEMAP_TOKENS) + "\n")
    _write(
        base,
        "ROADMAP.md",
        "\n".join((*MOD.ROADMAP_LICENCE_ROWS, *MOD.ROADMAP_STATUS_TOKENS)) + "\n",
    )
    _write(base, "PIPELINE.md", "\n".join(MOD.PIPELINE_TOKENS) + "\n")
    _write(base, "docs/wave-trains-status.md", "\n".join(MOD.STATUS_LEDGER_TOKENS) + "\n")
    _write(base, MOD.BLUEPRINT_REL, "\n".join(MOD.BLUEPRINT_TOKENS) + "\n")


class Wave90To91SyncAuditorTests(unittest.TestCase):
    def _fixture(self) -> Path:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        _seed_clean_fixture(root)
        return root

    def test_01_live_repository_passes_strict_audit(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--json", "--strict"])
        self.assertEqual(rc, 0, buf.getvalue())
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["total_findings"], 0)

    def test_02_module_metadata_and_alias(self) -> None:
        self.assertEqual(MOD.WAVE, 91)
        self.assertEqual(MOD.ISSUES, (823, 824, 830, 928, 929, 967, 946))
        self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_03_clean_fixture_passes(self) -> None:
        report = MOD.audit_repo(self._fixture())
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)

    def test_04_codemap_missing_api_version_entry_detected(self) -> None:
        root = self._fixture()
        txt = (root / "docs/code-map.md").read_text(encoding="utf-8")
        _write(root, "docs/code-map.md", txt.replace("crates/recomp/src/api_version.rs", "removed"))
        report = MOD.audit_repo(root)
        self.assertEqual(report["by_issue"]["823"], 1)

    def test_05_codemap_missing_errno_entry_detected(self) -> None:
        root = self._fixture()
        txt = (root / "docs/code-map.md").read_text(encoding="utf-8")
        _write(root, "docs/code-map.md", txt.replace("crates/runtime/src/errno.rs", "removed"))
        self.assertFalse(MOD.audit_repo(root)["clean"])

    def test_06_codemap_missing_sidequeue_submit_copy_detected(self) -> None:
        root = self._fixture()
        txt = (root / "docs/code-map.md").read_text(encoding="utf-8")
        _write(root, "docs/code-map.md", txt.replace("SideQueue::SubmitCopy", "removed"))
        self.assertFalse(MOD.audit_repo(root)["clean"])

    def test_07_codemap_missing_wave91_suites_note_detected(self) -> None:
        root = self._fixture()
        txt = (root / "docs/code-map.md").read_text(encoding="utf-8")
        _write(root, "docs/code-map.md", txt.replace("Wave 71–91 verification suites", "old"))
        self.assertFalse(MOD.audit_repo(root)["clean"])

    def test_08_codemap_missing_file_detected(self) -> None:
        root = self._fixture()
        (root / "docs/code-map.md").unlink()
        report = MOD.audit_repo(root)
        self.assertIn("missing_file", {f["code"] for f in report["findings"]})

    def test_09_roadmap_licence_heading_required(self) -> None:
        root = self._fixture()
        txt = (root / "ROADMAP.md").read_text(encoding="utf-8")
        _write(
            root,
            "ROADMAP.md",
            txt.replace("## Open-source pieces and where they fit", "## Changed heading"),
        )
        report = MOD.audit_repo(root)
        self.assertIn("roadmap_licence_missing_token", {f["code"] for f in report["findings"]})

    def test_10_roadmap_licence_rows_required(self) -> None:
        root = self._fixture()
        txt = (root / "ROADMAP.md").read_text(encoding="utf-8")
        _write(root, "ROADMAP.md", txt.replace("| iannitram/save-relay |", "| missing |"))
        report = MOD.audit_repo(root)
        self.assertIn("roadmap_licence_missing_token", {f["code"] for f in report["findings"]})

    def test_11_roadmap_status_pr_1207_required(self) -> None:
        root = self._fixture()
        txt = (root / "ROADMAP.md").read_text(encoding="utf-8")
        _write(root, "ROADMAP.md", txt.replace("#1207", "#0000"))
        report = MOD.audit_repo(root)
        self.assertIn("roadmap_status_missing_token", {f["code"] for f in report["findings"]})

    def test_12_pipeline_missing_file_detected(self) -> None:
        root = self._fixture()
        (root / "PIPELINE.md").unlink()
        report = MOD.audit_repo(root)
        self.assertEqual(report["by_issue"]["824"], 1)

    def test_13_pipeline_missing_2026_12_16_ruling_detected(self) -> None:
        root = self._fixture()
        _write(root, "PIPELINE.md", "2026-12-22 91\n")
        report = MOD.audit_repo(root)
        self.assertIn("pipeline_missing_token", {f["code"] for f in report["findings"]})

    def test_14_status_ledger_missing_merge_sha_detected(self) -> None:
        root = self._fixture()
        _write(root, "docs/wave-trains-status.md", "#1207 91\n")
        report = MOD.audit_repo(root)
        self.assertIn("wave_status_missing_token", {f["code"] for f in report["findings"]})

    def test_15_blueprint_missing_file_detected(self) -> None:
        root = self._fixture()
        (root / MOD.BLUEPRINT_REL).unlink()
        report = MOD.audit_repo(root)
        self.assertIn("missing_file", {f["code"] for f in report["findings"]})

    def test_16_blueprint_size_cap_enforced(self) -> None:
        root = self._fixture()
        _write(root, MOD.BLUEPRINT_REL, "\n".join(MOD.BLUEPRINT_TOKENS) + (" " * 4600))
        report = MOD.audit_repo(root)
        self.assertIn("blueprint_too_large", {f["code"] for f in report["findings"]})

    def test_17_blueprint_missing_wave_heading_detected(self) -> None:
        root = self._fixture()
        _write(root, MOD.BLUEPRINT_REL, "Wave 87\nWave 88\nWave 89\nWave 90\n")
        report = MOD.audit_repo(root)
        self.assertIn("blueprint_missing_wave", {f["code"] for f in report["findings"]})

    def test_18_blueprint_empty_file_detected(self) -> None:
        root = self._fixture()
        _write(root, MOD.BLUEPRINT_REL, "   \n")
        report = MOD.audit_repo(root)
        self.assertIn("empty_file", {f["code"] for f in report["findings"]})

    def test_19_blueprint_invalid_utf8_detected(self) -> None:
        root = self._fixture()
        (root / MOD.BLUEPRINT_REL).write_bytes(b"\xff\xfe\xfd")
        report = MOD.audit_repo(root)
        self.assertIn("unreadable_file", {f["code"] for f in report["findings"]})

    def test_20_retired_docs_maps_overview_rejected(self) -> None:
        root = self._fixture()
        _write(root, "docs/maps/overview.md", "retired\n")
        report = MOD.audit_repo(root)
        self.assertIn("retired_overview_map_present", {f["code"] for f in report["findings"]})

    def test_21_empty_codemap_detected(self) -> None:
        root = self._fixture()
        _write(root, "docs/code-map.md", "\n\n")
        report = MOD.audit_repo(root)
        self.assertIn("empty_file", {f["code"] for f in report["findings"]})

    def test_22_cli_strict_failure_exit_code(self) -> None:
        root = self._fixture()
        (root / "PIPELINE.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(root), "--strict"])
        self.assertEqual(rc, 1)
        self.assertIn("PIPELINE.md", buf.getvalue())

    def test_23_cli_json_non_strict_exit_zero(self) -> None:
        root = self._fixture()
        (root / "PIPELINE.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main([str(root), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["error_count"], 1)

    def test_24_crlf_line_endings_normalized(self) -> None:
        root = self._fixture()
        p = root / "ROADMAP.md"
        p.write_bytes(p.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
        self.assertTrue(MOD.audit_repo(root)["clean"])


if __name__ == "__main__":
    unittest.main()
