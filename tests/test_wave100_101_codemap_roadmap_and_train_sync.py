# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 100-101 codemap, roadmap, pipeline, and wave-train ledger synchronization (#823, #824, #830).
# How it fits: Pure Python 3 stdlib unittest suite exercising tools/check_wave100_101_codemap_roadmap_and_train_sync.py on the live repo and synthetic fixtures.
# What to read next: tools/check_wave100_101_codemap_roadmap_and_train_sync.py and docs/wave97-101-native-runtime-core-dedup-and-codemap-sync.md.
"""24 unit tests for Waves 100-101 codemap, roadmap, pipeline, and wave-train status synchronization."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave100_101_codemap_roadmap_and_train_sync.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave100_101", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _seed(root: Path) -> None:
    _write(root, CHECKER.CODEMAP_REL, "\n".join(CHECKER.CODEMAP_REQUIRED) + "\n")
    _write(root, CHECKER.ROADMAP_REL, "\n".join(CHECKER.ROADMAP_LICENCE_REQUIRED + CHECKER.ROADMAP_STATUS_REQUIRED) + "\n")
    _write(root, CHECKER.PIPELINE_REL, "\n".join(CHECKER.PIPELINE_REQUIRED) + "\n")
    _write(root, CHECKER.STATUS_REL, "\n".join(CHECKER.STATUS_REQUIRED) + "\n")
    _write(root, CHECKER.DOC_REL, "Waves 97 98 99 100 101 #959 #942 #941\n")


class TestWave100To101CodemapAndRoadmapSync(unittest.TestCase):
    def test_01_live_repo_passes_strict_audit(self) -> None:
        res = CHECKER.audit_repo(REPO_ROOT)
        self.assertTrue(res["ok"], msg=json.dumps(res["failures"], indent=2))

    def test_02_live_cli_strict_json_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["ok"])

    def test_03_live_cli_human_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("[wave100-101] PASS", buf.getvalue())

    def test_04_live_codemap_preserves_wave91_and_adds_wave101(self) -> None:
        cm = (REPO_ROOT / CHECKER.CODEMAP_REL).read_text(encoding="utf-8")
        for tok in CHECKER.CODEMAP_REQUIRED:
            self.assertIn(tok, cm)

    def test_05_live_roadmap_preserves_licence_heading_and_rows(self) -> None:
        rm = (REPO_ROOT / CHECKER.ROADMAP_REL).read_text(encoding="utf-8")
        for tok in CHECKER.ROADMAP_LICENCE_REQUIRED:
            self.assertIn(tok, rm)

    def test_06_live_roadmap_records_waves_92_101(self) -> None:
        rm = (REPO_ROOT / CHECKER.ROADMAP_REL).read_text(encoding="utf-8")
        for tok in CHECKER.ROADMAP_STATUS_REQUIRED:
            self.assertIn(tok, rm)

    def test_07_live_pipeline_records_rulings_and_waves_92_101(self) -> None:
        pipe = (REPO_ROOT / CHECKER.PIPELINE_REL).read_text(encoding="utf-8")
        for tok in CHECKER.PIPELINE_REQUIRED:
            self.assertIn(tok, pipe)

    def test_08_live_wave_trains_status_lists_both_stacked_branches(self) -> None:
        st = (REPO_ROOT / CHECKER.STATUS_REL).read_text(encoding="utf-8")
        for tok in CHECKER.STATUS_REQUIRED:
            self.assertIn(tok, st)

    def test_09_synthetic_clean_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            self.assertTrue(CHECKER.audit_repo(root)["ok"])

    def test_10_codemap_missing_current_pad_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.CODEMAP_REL).read_text(encoding="utf-8").replace("current_pad()", "gone")
            _write(root, CHECKER.CODEMAP_REL, txt)
            self.assertIn("codemap_waves_92_101_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_11_codemap_missing_wave91_compat_token_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.CODEMAP_REL).read_text(encoding="utf-8").replace("Wave 71–91 verification suites", "old")
            _write(root, CHECKER.CODEMAP_REL, txt)
            self.assertIn("codemap_waves_92_101_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_12_roadmap_missing_licence_heading_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.ROADMAP_REL).read_text(encoding="utf-8").replace("## Open-source pieces and where they fit", "## Altered")
            _write(root, CHECKER.ROADMAP_REL, txt)
            self.assertIn("roadmap_licence_table_preserved", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_13_roadmap_missing_save_relay_row_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.ROADMAP_REL).read_text(encoding="utf-8").replace("| iannitram/save-relay |", "| gone |")
            _write(root, CHECKER.ROADMAP_REL, txt)
            self.assertIn("roadmap_licence_table_preserved", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_14_roadmap_missing_waves_92_101_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.ROADMAP_REL).read_text(encoding="utf-8").replace("Waves 92–101", "old")
            _write(root, CHECKER.ROADMAP_REL, txt)
            self.assertIn("roadmap_waves_92_101_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_15_pipeline_missing_2026_12_16_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.PIPELINE_REL).read_text(encoding="utf-8").replace("2026-12-16", "old")
            _write(root, CHECKER.PIPELINE_REL, txt)
            self.assertIn("pipeline_waves_92_101_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_16_pipeline_missing_2026_12_22_compat_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.PIPELINE_REL).read_text(encoding="utf-8").replace("2026-12-22", "old")
            _write(root, CHECKER.PIPELINE_REL, txt)
            self.assertIn("pipeline_waves_92_101_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_17_status_missing_train1_branch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.STATUS_REL).read_text(encoding="utf-8").replace("train/wave92-96-imported-code", "old")
            _write(root, CHECKER.STATUS_REL, txt)
            self.assertIn("wave_trains_status_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_18_status_missing_train2_branch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.STATUS_REL).read_text(encoding="utf-8").replace("train/wave97-101-native-codemap", "old")
            _write(root, CHECKER.STATUS_REL, txt)
            self.assertIn("wave_trains_status_synced", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_19_blueprint_too_large_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.DOC_REL, "Waves 97 98 99 100 101 #959 #942 #941 " + ("x" * 4600))
            self.assertIn("wave97_101_blueprint_complete", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_20_blueprint_missing_wave_number_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.DOC_REL, "Wave 97 only\n")
            self.assertIn("wave97_101_blueprint_complete", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_21_missing_doc_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            (root / CHECKER.DOC_REL).unlink()
            self.assertFalse(CHECKER.audit_repo(root)["ok"])

    def test_22_invalid_utf8_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            (root / CHECKER.PIPELINE_REL).write_bytes(b"\xff\xfe")
            self.assertIn("valid_utf8", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_23_non_strict_cli_returns_zero_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp])
            self.assertEqual(rc, 0)

    def test_24_strict_cli_returns_one_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp, "--strict"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
