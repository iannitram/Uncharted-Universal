# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (24 cases) for tools/check_wave130_131_codemap_roadmap_and_train_sync.py.
# How it fits: Verifies live repo doc sync, licence table byte parity, blueprint hygiene, and negative mutations.
# What to read next: tools/check_wave130_131_codemap_roadmap_and_train_sync.py.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "tools" / "check_wave130_131_codemap_roadmap_and_train_sync.py"

SPEC = importlib.util.spec_from_file_location("check_wave130_131", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)


def _write_synthetic(root: Path) -> None:
    banner = (
        "Updated: 2026-12-23 (Waves 71–101 #1212 3c44965871ed #1213 eb28ed5ab32c "
        "#1214 d6dab534068c #1215 cb8227e83ad6 Train 60 train/wave122-126-imported-code "
        "Train 61 train/wave127-131-native-codemap)"
    )
    helpers = " ".join(
        (
            "BBCPU_HOOKED_MAX",
            "bb_x86_tsc_scale_factors",
            "bb_x86_tsc_from_timespec",
            "bbrecomp_elf64_valid_eh_frame_segment",
            "bbrecomp_elf64_parse_eh_frame_hdr",
            "bbrecomp_elf64_eh_frame_entry",
            "IsRangeWithinArena",
            "ComputeSideReadbackWindow",
            "CollectPageSideCopies",
            "FlushIfCurrentLandingTick",
            "ParseMode::MovieBounds",
            "bbport_render_size.h",
            "read_patch_selection",
            "beside_exe",
            "resolve_runtime_program",
            "resolve_user_dir_with_override",
        )
    )
    marker = "## Open-source pieces and where they fit\n"
    padding = "x" * (MOD.EXPECTED_LICENCE_BYTES - len(marker.encode("utf-8")))
    files = {
        "docs/code-map.md": f"# Code map\n\n{banner}\n\n{helpers}\n",
        "ROADMAP.md": (
            "# Roadmap\n"
            "Trains 60–61 train/wave122-126-imported-code train/wave127-131-native-codemap "
            "check_wave122_123_imported_rc_sem_and_ehframe.py "
            "check_wave124_126_shadps4_sidewindow_and_movie_parse.py "
            "check_wave127_129_native_patches_runtime_and_userdir_dedup.py "
            "check_wave130_131_codemap_roadmap_and_train_sync.py\n"
            f"{marker}{padding}\n## Next\n"
        ),
        "PIPELINE.md": (
            "eb28ed5ab32c #1214 #1215 Train 60 train/wave122-126-imported-code "
            "Train 61 train/wave127-131-native-codemap "
            "setup::read_patch_selection launch::resolve_runtime_program "
            "saves::resolve_user_dir_with_override\n"
        ),
        "docs/wave-trains-status.md": (
            "### Trains 60–61\n"
            "train/wave122-126-imported-code train/wave127-131-native-codemap\n"
            "check_wave122_123_imported_rc_sem_and_ehframe.py\n"
            "check_wave124_126_shadps4_sidewindow_and_movie_parse.py\n"
            "check_wave127_129_native_patches_runtime_and_userdir_dedup.py\n"
            "check_wave130_131_codemap_roadmap_and_train_sync.py\n"
        ),
        MOD.BLUEPRINT_REL: "# Blueprint\n\n| A | B | C |\n| --- | --- | --- |\n| 1 | 2 | 3 |\n",
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class TestWave130131Auditor(unittest.TestCase):
    def _with_synth(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        _write_synthetic(root)
        return tmp, root

    def _result_map(self, root: Path) -> dict[str, bool]:
        report = MOD.audit(root)
        return {item["name"]: item["passed"] for item in report["checks"]}

    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = MOD.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(code, 0, buf.getvalue())
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(data["check_count"], 7)

    def test_02_synthetic_clean_repo_passes(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            self.assertTrue(MOD.audit(root)["ok"])

    def test_03_codemap_banner_missing_waves_71_101_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/code-map.md"
            p.write_text(p.read_text(encoding="utf-8").replace("Waves 71–101", "Waves 71–111"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["codemap_banner"])

    def test_04_codemap_banner_missing_pr_1215_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/code-map.md"
            p.write_text(p.read_text(encoding="utf-8").replace("#1215", "#1999"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["codemap_banner"])

    def test_05_codemap_banner_missing_train_61_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/code-map.md"
            p.write_text(p.read_text(encoding="utf-8").replace("Train 61", "Train XX"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["codemap_banner"])

    def test_06_codemap_body_missing_read_patch_selection_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/code-map.md"
            p.write_text(p.read_text(encoding="utf-8").replace("read_patch_selection", "old_fn"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["codemap_body_helpers"])

    def test_07_codemap_body_missing_resolve_runtime_program_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/code-map.md"
            p.write_text(p.read_text(encoding="utf-8").replace("resolve_runtime_program", "old_fn"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["codemap_body_helpers"])

    def test_08_codemap_body_missing_resolve_user_dir_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/code-map.md"
            p.write_text(p.read_text(encoding="utf-8").replace("resolve_user_dir_with_override", "old_fn"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["codemap_body_helpers"])

    def test_09_roadmap_missing_trains_60_61_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "ROADMAP.md"
            p.write_text(p.read_text(encoding="utf-8").replace("Trains 60–61", "Trains 58–59"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["roadmap_trains_60_61"])

    def test_10_roadmap_missing_auditor_name_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "ROADMAP.md"
            p.write_text(p.read_text(encoding="utf-8").replace("check_wave130_131_codemap_roadmap_and_train_sync.py", "other.py"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["roadmap_trains_60_61"])

    def test_11_roadmap_licence_table_wrong_bytes_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "ROADMAP.md"
            p.write_text(p.read_text(encoding="utf-8").replace("\n## Next", "extra\n## Next"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["roadmap_licence_table"])

    def test_12_roadmap_licence_table_missing_section_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            (root / "ROADMAP.md").write_text("# Roadmap\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["roadmap_licence_table"])

    def test_13_pipeline_missing_sha_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "PIPELINE.md"
            p.write_text(p.read_text(encoding="utf-8").replace("eb28ed5ab32c", "000000000000"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["pipeline_sync"])

    def test_14_pipeline_missing_pr_1214_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "PIPELINE.md"
            p.write_text(p.read_text(encoding="utf-8").replace("#1214", "#0000"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["pipeline_sync"])

    def test_15_pipeline_missing_helper_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "PIPELINE.md"
            p.write_text(p.read_text(encoding="utf-8").replace("saves::resolve_user_dir_with_override", "old"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["pipeline_sync"])

    def test_16_wave_trains_status_missing_heading_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/wave-trains-status.md"
            p.write_text(p.read_text(encoding="utf-8").replace("### Trains 60–61", "### Other"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["wave_trains_status"])

    def test_17_wave_trains_status_missing_auditor_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "docs/wave-trains-status.md"
            p.write_text(p.read_text(encoding="utf-8").replace("check_wave127_129_native_patches_runtime_and_userdir_dedup.py", "other.py"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["wave_trains_status"])

    def test_18_blueprint_missing_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            (root / MOD.BLUEPRINT_REL).unlink()
            self.assertFalse(self._result_map(root)["blueprint_hygiene"])

    def test_19_blueprint_oversize_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            (root / MOD.BLUEPRINT_REL).write_text("a" * (MOD.MAX_BLUEPRINT_BYTES + 1), encoding="utf-8")
            self.assertFalse(self._result_map(root)["blueprint_hygiene"])

    def test_20_blueprint_horizontal_rule_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / MOD.BLUEPRINT_REL
            p.write_text(p.read_text(encoding="utf-8") + "\n---\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["blueprint_hygiene"])

    def test_21_blueprint_br_tag_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / MOD.BLUEPRINT_REL
            p.write_text(p.read_text(encoding="utf-8") + "\nhello<br>world\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["blueprint_hygiene"])

    def test_22_blueprint_wide_table_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / MOD.BLUEPRINT_REL
            p.write_text(p.read_text(encoding="utf-8") + "\n| 1 | 2 | 3 | 4 | 5 | 6 |\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["blueprint_hygiene"])

    def test_23_blueprint_sandbox_path_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / MOD.BLUEPRINT_REL
            p.write_text(p.read_text(encoding="utf-8") + "\n/working_dir/leak\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["blueprint_hygiene"])

    def test_24_cli_repo_root_and_strict_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = MOD.main(["--repo-root", tmp, "--strict", "--json"])
            self.assertEqual(code, 1)
            self.assertFalse(json.loads(buf.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
