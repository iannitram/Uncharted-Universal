# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 66 Wave 3 auditor (24 tests)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = (
    REPO_ROOT / "tools" / "check_wave66_rules23_at3_autotune_crash_saves_and_m21_resize.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("wave66_w3", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["wave66_w3"] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "ROADMAP.md", "# Roadmap\nLicense: GPL-2.0 only.\nPower target: 20 W.\n")
    _write(root, "tools/sample.py", "# SPDX-License-Identifier: GPL-2.0-only\n")
    _write(root, "crates/runtime/src/pad.rs", "pub fn check_env() { let _ = \"BB_BENCHMARK\"; }\n")
    _write(root, "gpu/shim/bbport_benchmark.cpp", "// writes benchmark.json\n")
    _write(
        root,
        "crates/core/src/tune.rs",
        "// Handheld 30 | Balanced 60 | Max quality | 6144 MB VRAM gate\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        "// writes where.json and Crash: line\npub struct KnownIssue {}\n",
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "// Parity with 590d9cdd / 3e8d574b\npub fn per_game_dir() {}\n",
    )
    _write(
        root,
        "crates/core/src/aspect.rs",
        "// covers 6:5, 3:2, 16:9, 16:10\npub fn safe_area() {}\n",
    )
    _write(
        root,
        "gpu/shim/bbport_presenter.cpp",
        "void OnResize() { /* Pixel Fold 2092x1080 <-> 2208x1840 */ }\n",
    )


class Wave66Wave3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_23_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_23(self.root), [])

    def test_23_missing_gpl2_or_power_target_fails(self) -> None:
        _write(self.root, "ROADMAP.md", "# Roadmap\n")
        findings = MOD.check_issue_23(self.root)
        self.assertTrue(any("GPL-2.0" in f.message for f in findings))
        self.assertTrue(any("20 W" in f.message for f in findings))

    def test_23_forbidden_license_header_fails(self) -> None:
        _write(self.root, "tools/bad.py", "# SPDX-License-Identifier: " + "MIT" + "\n")
        findings = MOD.check_issue_23(self.root)
        self.assertTrue(any("Forbidden SPDX" in f.message for f in findings))

    def test_173_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_173(self.root), [])

    def test_173_missing_bb_benchmark_flag_fails(self) -> None:
        _write(self.root, "crates/runtime/src/pad.rs", "pub fn check_env() {}\n")
        findings = MOD.check_issue_173(self.root)
        self.assertTrue(any("BB_BENCHMARK" in f.message for f in findings))

    def test_173_missing_benchmark_json_output_fails(self) -> None:
        _write(self.root, "gpu/shim/bbport_benchmark.cpp", "// empty\n")
        findings = MOD.check_issue_173(self.root)
        self.assertTrue(any("benchmark.json" in f.message for f in findings))

    def test_166_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_166(self.root), [])

    def test_166_missing_three_profile_cards_fails(self) -> None:
        _write(self.root, "crates/core/src/tune.rs", "// 6144 MB\n")
        findings = MOD.check_issue_166(self.root)
        self.assertTrue(any("Handheld 30" in f.message for f in findings))

    def test_166_missing_vram_gate_warns(self) -> None:
        _write(self.root, "crates/core/src/tune.rs", "// Handheld 30 | Balanced 60 | Max quality\n")
        findings = MOD.check_issue_166(self.root)
        self.assertTrue(any(f.severity == "warning" and "VRAM" in f.message for f in findings))

    def test_165_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_165(self.root), [])

    def test_165_missing_where_json_or_crash_line_fails(self) -> None:
        _write(self.root, "crates/core/src/logs.rs", "pub struct KnownIssue {}\n")
        findings = MOD.check_issue_165(self.root)
        self.assertTrue(any("where.json" in f.message for f in findings))
        self.assertTrue(any("Crash:" in f.message for f in findings))

    def test_165_missing_known_issues_stub_warns(self) -> None:
        _write(self.root, "crates/core/src/logs.rs", "// where.json Crash:\n")
        findings = MOD.check_issue_165(self.root)
        self.assertTrue(any(f.severity == "warning" and "KnownIssue" in f.message for f in findings))

    def test_1022_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_1022(self.root), [])

    def test_1022_missing_per_game_save_dir_fails(self) -> None:
        _write(self.root, "crates/core/src/saves.rs", "// 590d9cdd\n")
        findings = MOD.check_issue_1022(self.root)
        self.assertTrue(any(f.severity == "error" for f in findings))

    def test_1022_missing_provenance_refs_warns(self) -> None:
        _write(self.root, "crates/core/src/saves.rs", "pub fn per_game_dir() {}\n")
        findings = MOD.check_issue_1022(self.root)
        self.assertTrue(any(f.severity == "warning" and "provenance" in f.message for f in findings))

    def test_433_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_433(self.root), [])

    def test_433_missing_aspect_safe_area_fails(self) -> None:
        _write(self.root, "crates/core/src/aspect.rs", "// 6:5 3:2 16:9 16:10\n")
        findings = MOD.check_issue_433(self.root)
        self.assertTrue(any("safe_area" in f.message for f in findings))

    def test_433_missing_aspect_matrix_tests_warns(self) -> None:
        _write(self.root, "crates/core/src/aspect.rs", "pub fn safe_area() {}\n")
        findings = MOD.check_issue_433(self.root)
        self.assertTrue(any(f.severity == "warning" and "6:5" in f.message for f in findings))

    def test_436_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_436(self.root), [])

    def test_436_missing_resize_handler_fails(self) -> None:
        _write(self.root, "gpu/shim/bbport_presenter.cpp", "// 2092x1080 2208x1840\n")
        findings = MOD.check_issue_436(self.root)
        self.assertTrue(any(f.severity == "error" and "resize" in f.message for f in findings))

    def test_436_missing_foldable_dimensions_warns(self) -> None:
        _write(self.root, "gpu/shim/bbport_presenter.cpp", "void OnResize() {}\n")
        findings = MOD.check_issue_436(self.root)
        self.assertTrue(any(f.severity == "warning" and "2092x1080" in f.message for f in findings))

    def test_cli_json_report_contract(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(["--root", str(self.root), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 66)
        self.assertEqual(payload["issues"], list(MOD.ISSUES))
        self.assertTrue(payload["clean"])

    def test_cli_strict_exits_nonzero_on_errors(self) -> None:
        _write(self.root, "ROADMAP.md", "# empty\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(["--root", str(self.root), "--strict"])
        self.assertEqual(code, 1)

    def test_cli_clean_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(["--root", str(self.root), "--strict"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
