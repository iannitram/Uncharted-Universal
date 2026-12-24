# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave120_121_codemap_roadmap_and_train_sync.py covering live, synthetic, and negative mutation cases.
# How it fits: Ensures docs, licence table size, and blueprint formatting remain intact across Trains 58-59 using pure Python stdlib.
# What to read next: tools/check_wave120_121_codemap_roadmap_and_train_sync.py and docs/wave117-121-native-json-pad-backup-dedup-and-codemap-sync.md.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = ROOT / "tools" / "check_wave120_121_codemap_roadmap_and_train_sync.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("check_wave120_121_tool", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()


def _make_licence_section() -> str:
    prefix = "## Open-source pieces and where they fit\n\n"
    suffix = "\n"
    pad_len = TOOL.EXPECTED_LICENCE_BYTES - len((prefix + suffix).encode("utf-8"))
    return prefix + ("x" * pad_len) + suffix


def _write_synthetic(base: Path) -> None:
    files = {
        "docs/code-map.md": (
            "# Code map\n\n"
            "Updated: 2026-12-23 (#1212 #1213 Waves 112–121 train/wave112-116-imported-code train/wave117-121-native-codemap)\n\n"
            "CheckVkDeviceLost WaitFenceOrDeviceLost MacroblockAlignedExtent ActiveUvSpan vk_temporal_upscaler.h "
            "read_existing_json_object write_json_object PAD_BUTTON_TOKENS parse_pad_axis_token parse_pad_mouse_token "
            "game_backups_dir unique_stamp unique_update_stamp\n"
        ),
        "ROADMAP.md": (
            "# Roadmap\n\n"
            "Trains 58–59 train/wave112-116-imported-code train/wave117-121-native-codemap "
            "check_wave112_113_* check_wave114_116_* check_wave117_119_* check_wave120_121_*\n\n"
            + _make_licence_section()
            + "\n## Next\n"
        ),
        "PIPELINE.md": (
            "Waves 112–121 train/wave112-116-imported-code train/wave117-121-native-codemap "
            "backup::game_backups_dir language::read_existing_json_object parse_pad_axis_token\n"
        ),
        "docs/wave-trains-status.md": (
            "### Trains 58–59\n"
            "train/wave112-116-imported-code train/wave117-121-native-codemap "
            "check_wave112_113_* check_wave114_116_* check_wave117_119_* check_wave120_121_*\n"
        ),
        TOOL.BLUEPRINT_REL: (
            "# Blueprint\n\n"
            "| A | B | C | D | E |\n"
            "|---|---|---|---|---|\n"
            "| 1 | 2 | 3 | 4 | 5 |\n"
        ),
    }
    for rel, content in files.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class Wave120To121AuditTests(unittest.TestCase):
    def _mutate(self, rel: str, old: str, new: str) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_synthetic(base)
            path = base / rel
            path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            return TOOL.audit(base)

    def _assert_check_fails(self, report: dict[str, object], name: str) -> None:
        self.assertFalse(report["ok"])
        by_name = {c["name"]: c for c in report["checks"]}
        self.assertFalse(by_name[name]["passed"], f"expected {name} to fail")

    def test_01_live_repo_strict_passes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = TOOL.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0, buf.getvalue())

    def test_02_live_repo_json_passes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = TOOL.main(["--root", str(ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(data["check_count"], 7)

    def test_03_synthetic_valid_repo_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_synthetic(base)
            report = TOOL.audit(base)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["check_count"], 7)

    def test_04_codemap_banner_missing_1212_fails(self):
        report = self._mutate("docs/code-map.md", "#1212", "#1200")
        self._assert_check_fails(report, "codemap_banner")

    def test_05_codemap_banner_missing_1213_fails(self):
        report = self._mutate("docs/code-map.md", "#1213", "#1200")
        self._assert_check_fails(report, "codemap_banner")

    def test_06_codemap_banner_missing_train59_branch_fails(self):
        report = self._mutate("docs/code-map.md", "train/wave117-121-native-codemap", "train/old")
        self._assert_check_fails(report, "codemap_banner")

    def test_07_codemap_body_missing_device_lost_fails(self):
        report = self._mutate("docs/code-map.md", "CheckVkDeviceLost", "RemovedHelper")
        self._assert_check_fails(report, "codemap_body_helpers")

    def test_08_codemap_body_missing_json_helper_fails(self):
        report = self._mutate("docs/code-map.md", "read_existing_json_object", "old_json")
        self._assert_check_fails(report, "codemap_body_helpers")

    def test_09_codemap_body_missing_pad_helper_fails(self):
        report = self._mutate("docs/code-map.md", "parse_pad_mouse_token", "old_pad")
        self._assert_check_fails(report, "codemap_body_helpers")

    def test_10_codemap_body_missing_backup_helper_fails(self):
        report = self._mutate("docs/code-map.md", "unique_update_stamp", "old_stamp")
        self._assert_check_fails(report, "codemap_body_helpers")

    def test_11_roadmap_missing_trains_58_59_fails(self):
        report = self._mutate("ROADMAP.md", "Trains 58–59", "Trains 56–57")
        self._assert_check_fails(report, "roadmap_trains_58_59")

    def test_12_roadmap_collapsed_wildcard_112_116_fails(self):
        report = self._mutate("ROADMAP.md", "check_wave112_113_*", "check_wave112_116_*")
        self._assert_check_fails(report, "roadmap_trains_58_59")

    def test_13_roadmap_collapsed_wildcard_117_121_fails(self):
        report = self._mutate("ROADMAP.md", "check_wave117_119_*", "check_wave117_121_*")
        self._assert_check_fails(report, "roadmap_trains_58_59")

    def test_14_roadmap_licence_table_size_mismatch_fails(self):
        report = self._mutate("ROADMAP.md", "xxxxx", "xxxx")
        self._assert_check_fails(report, "roadmap_licence_table")

    def test_15_roadmap_licence_table_missing_fails(self):
        report = self._mutate("ROADMAP.md", "## Open-source pieces and where they fit", "## Removed")
        self._assert_check_fails(report, "roadmap_licence_table")

    def test_16_pipeline_missing_waves_112_121_fails(self):
        report = self._mutate("PIPELINE.md", "Waves 112–121", "Waves 102–111")
        self._assert_check_fails(report, "pipeline_sync")

    def test_17_pipeline_missing_backup_helper_fails(self):
        report = self._mutate("PIPELINE.md", "backup::game_backups_dir", "old")
        self._assert_check_fails(report, "pipeline_sync")

    def test_18_wave_trains_status_missing_heading_fails(self):
        report = self._mutate("docs/wave-trains-status.md", "### Trains 58–59", "### Old")
        self._assert_check_fails(report, "wave_trains_status")

    def test_19_wave_trains_status_collapsed_wildcard_fails(self):
        report = self._mutate("docs/wave-trains-status.md", "check_wave120_121_*", "check_wave117_121_*")
        self._assert_check_fails(report, "wave_trains_status")

    def test_20_blueprint_missing_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_synthetic(base)
            (base / TOOL.BLUEPRINT_REL).unlink()
            report = TOOL.audit(base)
            self._assert_check_fails(report, "blueprint_hygiene")

    def test_21_blueprint_oversized_fails(self):
        report = self._mutate(TOOL.BLUEPRINT_REL, "# Blueprint", "# Blueprint\n" + ("a" * 4500))
        self._assert_check_fails(report, "blueprint_hygiene")

    def test_22_blueprint_horizontal_rule_fails(self):
        report = self._mutate(TOOL.BLUEPRINT_REL, "# Blueprint", "# Blueprint\n\n---")
        self._assert_check_fails(report, "blueprint_hygiene")

    def test_23_blueprint_six_column_table_and_br_fail(self):
        report = self._mutate(TOOL.BLUEPRINT_REL, "| A | B | C | D | E |", "| A | B | C | D | E | F |")
        self._assert_check_fails(report, "blueprint_hygiene")
        report_br = self._mutate(TOOL.BLUEPRINT_REL, "| 1 | 2 | 3 | 4 | 5 |", "| 1<br>x | 2 | 3 | 4 | 5 |")
        self._assert_check_fails(report_br, "blueprint_hygiene")

    def test_24_cli_missing_root_exits_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = TOOL.main(["--root", str(ROOT / "does-not-exist-wave120-121")])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
