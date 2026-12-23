# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Runs 24 unit tests against check_wave110_111_codemap_roadmap_and_train_sync.py.
# How it fits: Covers live repo pass, synthetic negative mutations for every doc check, and CLI flags (--strict, --json).
# What to read next: tools/check_wave110_111_codemap_roadmap_and_train_sync.py and docs/wave107-111-native-display-core-dedup-and-codemap-sync.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_wave110_111_codemap_roadmap_and_train_sync.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave110_111", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

VALID_CODEMAP = (
    "# Code map\n"
    "\n"
    "Updated: #1209 e889b8b9c7f4 #1210 36d66cabd176 #1211 64e79dc6c440 Waves 102–111 "
    "train/wave102-106-imported-code train/wave107-111-native-codemap\n"
    "\n"
    "## Table\n"
    "\n"
    "bb_x86_f2i32 bb_x86_fcompare bb_x86_carry_flags BBCPU_HOOKED_MAX BB_ENABLE_RECOMP_ANNOTATIONS\n"
    "option(BB_ONLINE ... OFF) bbnet_configure\n"
    "ResizeMonitor::observe_extent env_dump_folder ChildRunner::build_command sha256_bytes_hex encode_bbpatch2\n"
)

VALID_ROADMAP = (
    "# Roadmap\n"
    "#1209 e889b8b9c7f4 #1210 36d66cabd176 #1211 64e79dc6c440 Waves 102–111 "
    "train/wave102-106-imported-code train/wave107-111-native-codemap sha256_bytes_hex encode_bbpatch2\n"
    "\n"
    "## Open-source pieces and where they fit\n"
    "| Piece | Licence | Fit |\n"
    "|---|---|---|\n"
    "| a | MIT | ok |\n"
    "| b | GPL-2.0 | ok |\n"
    "| c | Apache-2.0 | ok |\n"
    "| d | BSD-3 | ok |\n"
    "| e | ISC | ok |\n"
)

VALID_PIPELINE = (
    "Waves 102–111 #1209 #1210 #1211 train/wave102-106-imported-code "
    "train/wave107-111-native-codemap prepare::env_dump_folder patches::encode_bbpatch2\n"
)

VALID_TRAINS = (
    "### Trains 56–57\n"
    "#1209 #1210 #1211 train/wave102-106-imported-code train/wave107-111-native-codemap\n"
    "check_wave107_109_* check_wave110_111_*\n"
)

VALID_BLUEPRINT = (
    "# Waves 107–111\n\n"
    "| Wave | Owner | Scope |\n"
    "| 111 | Carbon | Catch 1 fixed |\n"
)

VALID_FILES = {
    "docs/code-map.md": VALID_CODEMAP,
    "ROADMAP.md": VALID_ROADMAP,
    "PIPELINE.md": VALID_PIPELINE,
    "docs/wave-trains-status.md": VALID_TRAINS,
    "docs/wave107-111-native-display-core-dedup-and-codemap-sync.md": VALID_BLUEPRINT,
}


def _make_repo(tmpdir: str, overrides: dict[str, str] | None = None, drop: set[str] | None = None) -> Path:
    root = Path(tmpdir)
    data = dict(VALID_FILES)
    if overrides:
        data.update(overrides)
    for rel, content in data.items():
        if drop and rel in drop:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


class Wave110To111AuditorTests(unittest.TestCase):
    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS (7/7 checks)", buf.getvalue())

    def test_02_live_repo_json_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["passed"], 7)
        self.assertEqual(payload["total"], 7)

    def test_03_synthetic_valid_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = AUDITOR.run_audit(_make_repo(td))
            self.assertTrue(report["clean"])

    def test_04_codemap_banner_missing_pr_1209(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("#1209", "")})
            self.assertFalse(AUDITOR._check_codemap_banner(root)[0])

    def test_05_codemap_banner_missing_sha_1210(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("36d66cabd176", "")})
            self.assertFalse(AUDITOR._check_codemap_banner(root)[0])

    def test_06_codemap_banner_missing_train57_branch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("train/wave107-111-native-codemap", "")})
            self.assertFalse(AUDITOR._check_codemap_banner(root)[0])

    def test_07_codemap_body_missing_bb_x86_f2i32(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("bb_x86_f2i32", "")})
            self.assertFalse(AUDITOR._check_codemap_body_helpers(root)[0])

    def test_08_codemap_body_missing_bb_online_option(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("option(BB_ONLINE ... OFF)", "")})
            self.assertFalse(AUDITOR._check_codemap_body_helpers(root)[0])

    def test_09_codemap_body_missing_observe_extent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("ResizeMonitor::observe_extent", "")})
            self.assertFalse(AUDITOR._check_codemap_body_helpers(root)[0])

    def test_10_codemap_body_missing_encode_bbpatch2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/code-map.md": VALID_CODEMAP.replace("encode_bbpatch2", "")})
            self.assertFalse(AUDITOR._check_codemap_body_helpers(root)[0])

    def test_11_roadmap_missing_pr_1211(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"ROADMAP.md": VALID_ROADMAP.replace("#1211", "")})
            self.assertFalse(AUDITOR._check_roadmap_trains_and_prs(root)[0])

    def test_12_roadmap_missing_sha256_bytes_hex(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"ROADMAP.md": VALID_ROADMAP.replace("sha256_bytes_hex", "")})
            self.assertFalse(AUDITOR._check_roadmap_trains_and_prs(root)[0])

    def test_13_roadmap_missing_licence_section(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"ROADMAP.md": VALID_ROADMAP.replace("## Open-source pieces and where they fit", "## Other")})
            self.assertFalse(AUDITOR._check_roadmap_licence_table(root)[0])

    def test_14_roadmap_truncated_licence_table(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            short = "# R\n## Open-source pieces and where they fit\n| P | L |\n|---|---|\n| a | MIT |\n"
            root = _make_repo(td, {"ROADMAP.md": short})
            self.assertFalse(AUDITOR._check_roadmap_licence_table(root)[0])

    def test_15_pipeline_missing_waves_marker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"PIPELINE.md": VALID_PIPELINE.replace("Waves 102–111", "")})
            self.assertFalse(AUDITOR._check_pipeline_sync(root)[0])

    def test_16_pipeline_missing_env_dump_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"PIPELINE.md": VALID_PIPELINE.replace("prepare::env_dump_folder", "")})
            self.assertFalse(AUDITOR._check_pipeline_sync(root)[0])

    def test_17_wave_trains_missing_heading(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave-trains-status.md": VALID_TRAINS.replace("### Trains 56–57", "")})
            self.assertFalse(AUDITOR._check_wave_trains_status(root)[0])

    def test_18_wave_trains_missing_auditor_wildcard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave-trains-status.md": VALID_TRAINS.replace("check_wave110_111_*", "")})
            self.assertFalse(AUDITOR._check_wave_trains_status(root)[0])

    def test_19_blueprint_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"docs/wave107-111-native-display-core-dedup-and-codemap-sync.md"})
            self.assertFalse(AUDITOR._check_wave107_111_blueprint(root)[0])

    def test_20_blueprint_oversized_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave107-111-native-display-core-dedup-and-codemap-sync.md": VALID_BLUEPRINT + ("x" * 4600)})
            self.assertFalse(AUDITOR._check_wave107_111_blueprint(root)[0])

    def test_21_blueprint_br_tag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave107-111-native-display-core-dedup-and-codemap-sync.md": VALID_BLUEPRINT + "<br>\n"})
            self.assertFalse(AUDITOR._check_wave107_111_blueprint(root)[0])

    def test_22_blueprint_six_column_table_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave107-111-native-display-core-dedup-and-codemap-sync.md": VALID_BLUEPRINT + "|1|2|3|4|5|6|\n"})
            self.assertFalse(AUDITOR._check_wave107_111_blueprint(root)[0])

    def test_23_blueprint_missing_catch_note_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave107-111-native-display-core-dedup-and-codemap-sync.md": "# W\n"})
            self.assertFalse(AUDITOR._check_wave107_111_blueprint(root)[0])

    def test_24_json_reports_failure_on_missing_doc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"PIPELINE.md"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])
            self.assertLess(payload["passed"], payload["total"])


if __name__ == "__main__":
    unittest.main()
