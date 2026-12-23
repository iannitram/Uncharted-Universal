# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 78 Wave 3 auditor behavior across clean synthetic repos, #23 hygiene scans, benchmark/autotune/logs/saves/aspect/resize mutations, and CLI modes.
# How it fits: Loads tools/check_wave78_rules23_at3_benchmark_autotune_saves_and_m21.py with Python 3.14-safe sys.modules registration and runs 24 isolated unittest cases.
# What to read next: tools/check_wave78_rules23_at3_benchmark_autotune_saves_and_m21.py.
"""Unit tests for Wave 78 Wave 3 auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TOOL_PATH = _REPO_ROOT / "tools" / "check_wave78_rules23_at3_benchmark_autotune_saves_and_m21.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "check_wave78_rules23_at3_benchmark_autotune_saves_and_m21",
        _TOOL_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()


def _write_file(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _clean_header(what: str = "Demo auditor") -> str:
    return (
        "# SPDX-License-Identifier: GPL-2.0-only\n"
        f"# Teaching guide — What it does: {what}.\n"
        "# How it fits: Demo helper.\n"
        "# What to read next: README.md.\n"
    )


def _seed_clean_repo(root: Path) -> None:
    _write_file(root, "ROADMAP.md", "License: GPL-2.0\nSteam Deck target: 20 W\n")
    _write_file(root, "LICENSE", "GNU General Public License version 2\n")
    _write_file(root, "tools/check_wave78_sample.py", _clean_header() + "VALUE = 1\n")
    _write_file(root, "tests/test_wave78_sample.py", _clean_header("Demo test") + "VALUE = 2\n")
    _write_file(root, "crates/runtime/src/pad.rs", 'pub const ENV: &str = "BB_BENCHMARK";\n')
    _write_file(
        root,
        "crates/runtime/src/benchmark.rs",
        'pub const OUT: &str = "benchmark.json";\npub struct Report { pub avg_fps: f32 }\n',
    )
    _write_file(root, "crates/runtime/src/benchmark_run.rs", "pub fn run() {}\n")
    _write_file(
        root,
        "crates/core/src/tune.rs",
        'pub const PROFILES: &[&str] = &["Handheld 30", "Balanced 60", "Max quality"];\n'
        "pub const VRAM_MB: u32 = 6_144;\n",
    )
    _write_file(
        root,
        "crates/core/src/logs.rs",
        'const WHERE: &str = "where.json";\n'
        'const PLAY: &str = "playthrough.jsonl";\n'
        'fn fmt() { println!("Crash: {:?}", KnownIssue::Unknown); }\n',
    )
    _write_file(
        root,
        "crates/core/src/saves.rs",
        'pub fn path(slot: u32) -> String { format!("SAVEDATA0/{slot}") }\n',
    )
    _write_file(
        root,
        "crates/core/src/aspect.rs",
        'pub fn safe_area() -> &\'static str { "16:9" }\n',
    )
    _write_file(root, "gpu/shim/bbport_resize.h", "void bbport_RESIZE_swapchain(int w, int h);\n")


class TestWave78Wave3Auditor(unittest.TestCase):
    def _audit_with_mutation(self, mutate_fn) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            mutate_fn(root)
            return TOOL.audit_repo(root)

    def test_01_clean_repo_passes(self) -> None:
        report = self._audit_with_mutation(lambda root: None)
        self.assertEqual(report["wave"], 78)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(set(report["by_issue"].keys()), {str(i) for i in TOOL.ISSUES})

    def test_02_run_audit_alias_matches_audit_repo(self) -> None:
        self.assertIs(TOOL.run_audit, TOOL.audit_repo)

    def test_03_issue_23_missing_roadmap_fails(self) -> None:
        report = self._audit_with_mutation(lambda root: (root / "ROADMAP.md").unlink())
        self.assertGreaterEqual(report["by_issue"]["23"], 1)

    def test_04_issue_23_roadmap_missing_20w_fails(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "ROADMAP.md", "License: GPL-2.0\n")
        )
        self.assertGreaterEqual(report["by_issue"]["23"], 1)

    def test_05_issue_23_empty_license_fails(self) -> None:
        report = self._audit_with_mutation(lambda root: _write_file(root, "LICENSE", "   \n"))
        self.assertGreaterEqual(report["by_issue"]["23"], 1)

    def test_06_issue_23_bad_spdx_header_in_wave78_tool(self) -> None:
        bad_license = "GPL" + "-3.0-only"
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "tools/check_wave78_sample.py",
                f"# SPDX-License-Identifier: {bad_license}\n"
                "# Teaching guide — What it does: x.\n"
                "# How it fits: y.\n"
                "# What to read next: z.\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["23"], 2)

    def test_07_issue_23_raw_title_id_detected(self) -> None:
        fake_id = "CUSA" + "02320"
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "tests/test_wave78_sample.py",
                _clean_header("Bad ID") + f'ID = "{fake_id}"\n',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["23"], 1)

    def test_08_issue_23_forbidden_runner_token_detected(self) -> None:
        bad_mod = "sub" + "process"
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "tools/check_wave78_sample.py",
                _clean_header("Bad import") + f"import {bad_mod}\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["23"], 1)

    def test_09_issue_23_missing_teaching_guide_lines(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "tools/check_wave78_sample.py",
                "# SPDX-License-Identifier: GPL-2.0-only\nVALUE = 1\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["23"], 3)

    def test_10_issue_173_missing_bb_benchmark_in_pad_rs(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "crates/runtime/src/pad.rs", "pub fn poll() {}\n")
        )
        self.assertGreaterEqual(report["by_issue"]["173"], 1)

    def test_11_issue_173_missing_avg_fps_in_benchmark_rs(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "crates/runtime/src/benchmark.rs",
                'pub const OUT: &str = "benchmark.json";\n',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["173"], 1)

    def test_12_issue_173_missing_benchmark_run_rs(self) -> None:
        report = self._audit_with_mutation(
            lambda root: (root / "crates/runtime/src/benchmark_run.rs").unlink()
        )
        self.assertGreaterEqual(report["by_issue"]["173"], 1)

    def test_13_issue_166_accepts_ununderscored_6144(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "crates/core/src/tune.rs",
                'const P: &[&str] = &["Handheld 30", "Balanced 60", "Max quality"];\n'
                "const VRAM: u32 = 6144;\n",
            )
        )
        self.assertTrue(report["clean"])

    def test_14_issue_166_missing_max_quality_and_vram(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "crates/core/src/tune.rs",
                'const P: &[&str] = &["Handheld 30", "Balanced 60"];\n',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["166"], 2)

    def test_15_issue_165_missing_known_issue_and_playthrough(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "crates/core/src/logs.rs",
                'const W: &str = "where.json";\nfn f() { println!("Crash: x"); }\n',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["165"], 2)

    def test_16_issue_1022_missing_savedata0(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "crates/core/src/saves.rs", "pub fn slot() {}\n")
        )
        self.assertGreaterEqual(report["by_issue"]["1022"], 1)

    def test_17_issue_1022_missing_slot(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "crates/core/src/saves.rs",
                'pub const DIR: &str = "SAVEDATA0";\n',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["1022"], 1)

    def test_18_issue_433_missing_safe_area(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "crates/core/src/aspect.rs", 'pub const R: &str = "16:9";\n')
        )
        self.assertGreaterEqual(report["by_issue"]["433"], 1)

    def test_19_issue_433_missing_16_9(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "crates/core/src/aspect.rs", "pub fn safe_area() {}\n")
        )
        self.assertGreaterEqual(report["by_issue"]["433"], 1)

    def test_20_issue_436_missing_resize_token(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "gpu/shim/bbport_resize.h", "void bbport_noop(void);\n")
        )
        self.assertGreaterEqual(report["by_issue"]["436"], 1)

    def test_21_issue_436_empty_resize_header(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "gpu/shim/bbport_resize.h", "\n\t \n")
        )
        self.assertGreaterEqual(report["by_issue"]["436"], 1)

    def test_22_cli_strict_json_clean_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["error_count"], 0)

    def test_23_cli_text_mode_failure_returns_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            (root / "gpu/shim/bbport_resize.h").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--root", str(root)])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())
            self.assertIn("#436", buf.getvalue())

    def test_24_own_files_have_rules_23_headers(self) -> None:
        for path in (_TOOL_PATH, Path(__file__).resolve()):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(lines), 4)
            self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
            self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[2].startswith("# How it fits:"))
            self.assertTrue(lines[3].startswith("# What to read next:"))


if __name__ == "__main__":
    unittest.main()
