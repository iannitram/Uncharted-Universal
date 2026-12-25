# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (25 cases) for tools/check_wave150_151_codemap_roadmap_and_train_sync.py.
# How it fits: Verifies live repository pass plus 24 synthetic negative/hygiene mutations including the 6,006-byte ROADMAP lock.
# What to read next: tools/check_wave150_151_codemap_roadmap_and_train_sync.py.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools/check_wave150_151_codemap_roadmap_and_train_sync.py"

SPEC = importlib.util.spec_from_file_location("check_wave150_151", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

FIXTURE_FILES = (
    "docs/code-map.md",
    "ROADMAP.md",
    "PIPELINE.md",
    "docs/wave-trains-status.md",
    "docs/wave147-151-native-bom-hex-shortcut-pattern-dedup-and-codemap-sync.md",
)


class Wave150To151AuditorTests(unittest.TestCase):
    def _make_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="uu_w150_151_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for rel in FIXTURE_FILES:
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dst)
        return tmp

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        p = root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new), encoding="utf-8")

    def test_01_live_repo_passes_strict(self) -> None:
        report = MOD.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], 12)

    def test_02_cli_json_mode_passes(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_03_cli_repo_root_alias_passes(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("[PASS]", buf.getvalue())

    def test_04_invalid_root_returns_exit_code_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = MOD.main(["--root", str(REPO_ROOT / "missing_w150_dir"), "--strict"])
        self.assertEqual(rc, 2)

    def test_05_non_strict_mode_returns_zero_on_failure(self) -> None:
        tmp = self._make_tree()
        (tmp / MOD.BLUEPRINT_REL).unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)
        self.assertIn("[FAIL]", buf.getvalue())

    def test_06_codemap_missing_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / "docs/code-map.md").unlink()
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_07_codemap_missing_updated_banner_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/code-map.md", "Updated:", "Stale:")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_08_codemap_dropping_legacy_sha_token_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/code-map.md", "3c44965871ed", "000000000000")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_09_codemap_dropping_train64_token_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/code-map.md", "train/wave142-146-imported-code", "train/missing")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_10_codemap_dropping_train65_token_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/code-map.md", "train/wave147-151-native-codemap", "train/missing")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_11_codemap_missing_body_helper_strip_utf8_bom_fails(self) -> None:
        tmp = self._make_tree()
        lines = (tmp / "docs/code-map.md").read_text(encoding="utf-8").splitlines()
        body = "\n".join(lines[3:]).replace("strip_utf8_bom", "removed_helper")
        (tmp / "docs/code-map.md").write_text("\n".join(lines[:3]) + "\n" + body + "\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_12_codemap_missing_body_helper_orbis_u32_fails(self) -> None:
        tmp = self._make_tree()
        lines = (tmp / "docs/code-map.md").read_text(encoding="utf-8").splitlines()
        body = "\n".join(lines[3:]).replace("orbis_u32", "removed_orbis")
        (tmp / "docs/code-map.md").write_text("\n".join(lines[:3]) + "\n" + body + "\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_13_roadmap_open_source_section_byte_drift_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "ROADMAP.md",
            "## Open-source pieces and where they fit\n",
            "## Open-source pieces and where they fit\nX",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_14_roadmap_missing_open_source_header_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "ROADMAP.md", "## Open-source pieces and where they fit", "## Removed section")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_15_roadmap_missing_wave150_auditor_token_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(
            tmp,
            "ROADMAP.md",
            "check_wave150_151_codemap_roadmap_and_train_sync.py",
            "missing_auditor.py",
        )
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_16_pipeline_missing_train65_token_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "PIPELINE.md", "train/wave147-151-native-codemap", "train/old")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_17_pipeline_missing_merged_1218_sha_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "PIPELINE.md", "ac48750740df", "000000000000")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_18_wave_trains_status_missing_trains_64_65_heading_fails(self) -> None:
        tmp = self._make_tree()
        self._mutate(tmp, "docs/wave-trains-status.md", "### Trains 64–65", "### Old Heading")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_19_blueprint_missing_fails(self) -> None:
        tmp = self._make_tree()
        (tmp / MOD.BLUEPRINT_REL).unlink()
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_20_blueprint_oversized_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + ("x" * 4500), encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_21_blueprint_horizontal_rule_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n---\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_22_blueprint_br_tag_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\nrow<br>break\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_23_blueprint_six_column_table_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n| 1 | 2 | 3 | 4 | 5 | 6 |\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_24_blueprint_working_dir_leak_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n/working_dir/leak\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])

    def test_25_blueprint_tmp_path_leak_fails(self) -> None:
        tmp = self._make_tree()
        p = tmp / MOD.BLUEPRINT_REL
        p.write_text(p.read_text(encoding="utf-8") + "\n/tmp/leak\n", encoding="utf-8")
        self.assertFalse(MOD.audit_repo(tmp)["ok"])


if __name__ == "__main__":
    unittest.main()
