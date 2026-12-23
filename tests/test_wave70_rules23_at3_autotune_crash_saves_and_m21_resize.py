# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 70 Wave 3 static auditor behavior with 24 isolated unit tests.
# How it fits: Dynamically loads tools/check_wave70_rules23_at3_autotune_crash_saves_and_m21_resize.py and runs CLI in-process.
# What to read next: tools/check_wave70_rules23_at3_autotune_crash_saves_and_m21_resize.py and docs/wave70-apple-ci-android-apk-rules23-at3-and-m21-plan.md.
"""Unit tests for Wave 70 Wave 3 auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave70_rules23_at3_autotune_crash_saves_and_m21_resize.py"
)

_SPEC = importlib.util.spec_from_file_location("wave70_w3_auditor", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = MOD
_SPEC.loader.exec_module(MOD)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "ROADMAP.md", "License: GPL-2.0\nTarget power: 20 W\n")
    _write(root, "LICENSE", "GNU GENERAL PUBLIC LICENSE Version 2\n")
    _write(
        root,
        "tools/check_wave70_sample.py",
        "# SPDX-License-Identifier: GPL-2.0-only\n",
    )
    _write(root, "crates/runtime/src/pad.rs", "let bench = env!(\"BB_BENCHMARK\");\n")
    _write(
        root,
        "crates/runtime/src/benchmark.rs",
        "const OUT: &str = \"benchmark.json\"; let avg_fps = 60.0;\n",
    )
    _write(root, "crates/runtime/src/benchmark_run.rs", "pub fn run() {}\n")
    _write(
        root,
        "crates/core/src/tune.rs",
        'const A: &str = "Handheld 30";\nconst B: &str = "Balanced 60";\n'
        'const C: &str = "Max quality";\nconst MIN_VRAM_MB: u32 = 6144;\n',
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        "const W: &str = \"where.json\"; const P: &str = \"Crash:\";\n"
        "struct KnownIssue; const T: &str = \"playthrough.jsonl\";\n",
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "const DIR: &str = \"SAVEDATA0\"; let slot = 0; // 590d9cdd 3e8d574b\n",
    )
    _write(
        root,
        "crates/core/src/aspect.rs",
        "pub fn safe_area() {}\n// presets: 6:5 3:2 16:9 16:10\n",
    )
    _write(
        root,
        "gpu/shim/bbport_resize.h",
        "// Pixel Fold cover 2092x1080 <-> inner 2208x1840\nvoid bbport_resize(int w, int h);\n",
    )


def _by_issue(report: dict, issue: int) -> list[dict]:
    return [f for f in report["findings"] if f["issue"] == issue]


class TestWave70Wave3Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(list(args))
        return code, buf.getvalue()

    def test_23_rules_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 23), [])

    def test_23_forbidden_spdx_in_wave70_tool_error(self) -> None:
        bad_header = "# SPDX-License-Identifier: " + "GPL" + "-3.0-only\n"
        _write(self.root, "tools/check_wave70_sample.py", bad_header)
        findings = _by_issue(MOD.audit_repo(self.root), 23)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_23_missing_license_warning(self) -> None:
        (self.root / "LICENSE").unlink()
        findings = _by_issue(MOD.audit_repo(self.root), 23)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_173_at3_benchmark_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 173), [])

    def test_173_missing_avg_fps_error(self) -> None:
        _write(self.root, "crates/runtime/src/benchmark.rs", 'const OUT: &str = "benchmark.json";\n')
        findings = _by_issue(MOD.audit_repo(self.root), 173)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_173_missing_benchmark_run_warning(self) -> None:
        (self.root / "crates/runtime/src/benchmark_run.rs").unlink()
        findings = _by_issue(MOD.audit_repo(self.root), 173)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_166_autotune_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 166), [])

    def test_166_missing_profile_card_error(self) -> None:
        _write(
            self.root,
            "crates/core/src/tune.rs",
            'const A: &str = "Handheld 30";\nconst B: &str = "Balanced 60";\n',
        )
        findings = _by_issue(MOD.audit_repo(self.root), 166)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_166_missing_vram_gate_warning(self) -> None:
        _write(
            self.root,
            "crates/core/src/tune.rs",
            'const A: &str = "Handheld 30";\nconst B: &str = "Balanced 60";\nconst C: &str = "Max quality";\n',
        )
        findings = _by_issue(MOD.audit_repo(self.root), 166)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_165_crash_help_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 165), [])

    def test_165_missing_where_json_error(self) -> None:
        _write(self.root, "crates/core/src/logs.rs", 'const P: &str = "Crash:";\n')
        findings = _by_issue(MOD.audit_repo(self.root), 165)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_165_missing_known_issue_warning(self) -> None:
        _write(
            self.root,
            "crates/core/src/logs.rs",
            'const W: &str = "where.json"; const P: &str = "Crash:";\n',
        )
        findings = _by_issue(MOD.audit_repo(self.root), 165)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_1022_saves_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 1022), [])

    def test_1022_missing_savedata0_error(self) -> None:
        _write(self.root, "crates/core/src/saves.rs", "let slot = 0;\n")
        findings = _by_issue(MOD.audit_repo(self.root), 1022)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_1022_missing_parity_hashes_warning(self) -> None:
        _write(self.root, "crates/core/src/saves.rs", 'const DIR: &str = "SAVEDATA0"; let slot = 0;\n')
        findings = _by_issue(MOD.audit_repo(self.root), 1022)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_433_aspect_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 433), [])

    def test_433_missing_safe_area_error(self) -> None:
        _write(self.root, "crates/core/src/aspect.rs", "// 6:5 3:2 16:9 16:10\n")
        findings = _by_issue(MOD.audit_repo(self.root), 433)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_433_missing_ratio_preset_warning(self) -> None:
        _write(self.root, "crates/core/src/aspect.rs", "pub fn safe_area() {} // 16:9\n")
        findings = _by_issue(MOD.audit_repo(self.root), 433)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_436_resize_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 436), [])

    def test_436_missing_resize_symbol_error(self) -> None:
        _write(self.root, "gpu/shim/bbport_resize.h", "void bbport_noop(void);\n")
        findings = _by_issue(MOD.audit_repo(self.root), 436)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_436_missing_fold_dimensions_warning(self) -> None:
        _write(self.root, "gpu/shim/bbport_resize.h", "void bbport_resize(int w, int h);\n")
        findings = _by_issue(MOD.audit_repo(self.root), 436)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_cli_json_clean_report_schema(self) -> None:
        code, out = self._run_cli("--root", str(self.root), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["wave"], 70)
        self.assertEqual(payload["issues"], list(MOD.ISSUES))
        self.assertEqual(payload["total_findings"], 0)
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual(payload["warning_count"], 0)
        self.assertTrue(payload["clean"])

    def test_cli_strict_exits_zero_when_clean(self) -> None:
        code, out = self._run_cli("--root", str(self.root), "--json", "--strict")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["clean"])

    def test_cli_strict_exits_one_when_findings_exist(self) -> None:
        (self.root / "LICENSE").unlink()
        code, out = self._run_cli("--root", str(self.root), "--json", "--strict")
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["clean"])
        self.assertEqual(payload["warning_count"], 1)


if __name__ == "__main__":
    unittest.main()
