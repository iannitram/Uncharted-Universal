# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetically tests all Wave 74 Wave 3 auditor invariants, mutation regressions, and CLI exit/output modes.
# How it fits: Verifies tools/check_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py inside TemporaryDirectory fixtures with zero external deps.
# What to read next: tools/check_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py and tests/test_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location(
        "check_wave74_rules23_at3_benchmark_autotune_saves_and_m21",
        _AUDITOR_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "ROADMAP.md", "License: GPL-2.0\nHandheld budget: 20 W\n")
    _write(root, "LICENSE", "GNU GENERAL PUBLIC LICENSE Version 2\n")
    _write(
        root,
        "tools/check_wave74_sample.py",
        "# SPDX-License-Identifier: GPL-2.0-only\nVALUE = 1\n",
    )
    _write(root, "crates/runtime/src/pad.rs", 'let mode = std::env::var("BB_BENCHMARK");\n')
    _write(
        root,
        "crates/runtime/src/benchmark.rs",
        'const FILE: &str = "benchmark.json";\nstruct Stats { avg_fps: f32 }\n',
    )
    _write(root, "crates/runtime/src/benchmark_run.rs", "pub fn run() {}\n")
    _write(
        root,
        "crates/core/src/tune.rs",
        'pub const PRESETS: &[&str] = &["Handheld 30", "Balanced 60", "Max quality"];\n'
        "pub const MIN_VRAM_MB: u32 = 6144;\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        'let a = "where.json"; let b = "Crash:"; let c = "KnownIssue"; let d = "playthrough.jsonl";\n',
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        'const PREFIX: &str = "SAVEDATA0";\npub fn slot_count() -> usize { 1 }\n',
    )
    _write(
        root,
        "crates/core/src/aspect.rs",
        'pub fn safe_area() -> &\'static str { "16:9" }\n',
    )
    _write(
        root,
        "gpu/shim/bbport_resize.h",
        "#pragma once\nvoid bbport_handle_resize(int w, int h);\n",
    )


class TestWave74Wave3Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clean_repo_passes(self) -> None:
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["wave"], 74)
        self.assertEqual(report["issues"], [23, 173, 166, 165, 1022, 433, 436])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(
            set(report["by_issue"].keys()),
            {"23", "173", "166", "165", "1022", "433", "436"},
        )
        self.assertEqual(report["findings"], [])

    def test_23_missing_roadmap_tokens(self) -> None:
        _write(self.root, "ROADMAP.md", "Project roadmap\n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["23"], 2)

    def test_23_empty_license(self) -> None:
        _write(self.root, "LICENSE", "   \n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["23"], 1)

    def test_23_bad_spdx_header_in_wave74_script(self) -> None:
        _write(root := self.root, "tools/check_wave74_bad.py", "print('hi')\n")
        report = AUDITOR.audit_repo(root)
        self.assertEqual(report["by_issue"]["23"], 1)

    def test_23_forbidden_spdx_in_wave74_script(self) -> None:
        bad_license = "GPL" + "-3.0-only"
        _write(
            self.root,
            "tools/check_wave74_bad.py",
            f"# SPDX-License-Identifier: {bad_license}\n",
        )
        report = AUDITOR.audit_repo(self.root)
        self.assertGreaterEqual(report["by_issue"]["23"], 2)

    def test_23_raw_title_id_in_wave74_script(self) -> None:
        raw_id = "CUSA" + "00" + "900"
        _write(
            self.root,
            "tools/check_wave74_bad.py",
            f"# SPDX-License-Identifier: GPL-2.0-only\nID = '{raw_id}'\n",
        )
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["23"], 1)

    def test_173_missing_bb_benchmark_in_pad(self) -> None:
        _write(self.root, "crates/runtime/src/pad.rs", "pub fn poll() {}\n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["173"], 1)

    def test_173_missing_avg_fps_in_benchmark(self) -> None:
        _write(self.root, "crates/runtime/src/benchmark.rs", 'const F: &str = "benchmark.json";\n')
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["173"], 1)

    def test_173_empty_benchmark_run(self) -> None:
        _write(self.root, "crates/runtime/src/benchmark_run.rs", "")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["173"], 1)

    def test_166_accepts_underscore_vram_literal(self) -> None:
        _write(
            self.root,
            "crates/core/src/tune.rs",
            'let p = ["Handheld 30", "Balanced 60", "Max quality"];\nlet v = 6_144;\n',
        )
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["166"], 0)

    def test_166_missing_preset_name(self) -> None:
        _write(
            self.root,
            "crates/core/src/tune.rs",
            'let p = ["Handheld 30", "Balanced 60"];\nlet v = 6144;\n',
        )
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["166"], 1)

    def test_166_missing_vram_gate(self) -> None:
        _write(
            self.root,
            "crates/core/src/tune.rs",
            'let p = ["Handheld 30", "Balanced 60", "Max quality"];\nlet v = 4096;\n',
        )
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["166"], 1)

    def test_165_missing_crash_and_known_issue(self) -> None:
        _write(
            self.root,
            "crates/core/src/logs.rs",
            'let a = "where.json"; let d = "playthrough.jsonl";\n',
        )
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["165"], 2)

    def test_165_missing_logs_file(self) -> None:
        (self.root / "crates/core/src/logs.rs").unlink()
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["165"], 1)

    def test_1022_missing_savedata_prefix(self) -> None:
        _write(self.root, "crates/core/src/saves.rs", "pub fn slot() {}\n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["1022"], 1)

    def test_1022_missing_slot_token(self) -> None:
        _write(self.root, "crates/core/src/saves.rs", 'const P: &str = "SAVEDATA0";\n')
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["1022"], 1)

    def test_433_missing_safe_area(self) -> None:
        _write(self.root, "crates/core/src/aspect.rs", 'const BASE: &str = "16:9";\n')
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["433"], 1)

    def test_433_missing_aspect_baseline(self) -> None:
        _write(self.root, "crates/core/src/aspect.rs", "pub fn safe_area() {}\n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["433"], 1)

    def test_436_case_insensitive_resize_passes(self) -> None:
        _write(self.root, "gpu/shim/bbport_resize.h", "void BBPORT_RESIZE_NOW(void);\n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["436"], 0)

    def test_436_missing_resize_token(self) -> None:
        _write(self.root, "gpu/shim/bbport_resize.h", "#pragma once\nint ok;\n")
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["436"], 1)

    def test_436_missing_resize_header(self) -> None:
        (self.root / "gpu/shim/bbport_resize.h").unlink()
        report = AUDITOR.audit_repo(self.root)
        self.assertEqual(report["by_issue"]["436"], 1)

    def test_cli_json_clean_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["clean"])
        self.assertEqual(data["wave"], 74)

    def test_cli_repo_root_alias_and_text_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertIn("CLEAN", buf.getvalue())

    def test_cli_strict_failure_exit_one(self) -> None:
        (self.root / "gpu/shim/bbport_resize.h").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 1)
        data = json.loads(buf.getvalue())
        self.assertFalse(data["clean"])
        self.assertEqual(data["error_count"], 1)


if __name__ == "__main__":
    unittest.main()
