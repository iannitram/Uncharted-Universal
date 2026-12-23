# Teaching guide — What it does: Verifies Wave 54 Wave 2 AT3 benchmark, auto-tune VRAM/dump/location gates, crash-help schema, and per-game save isolation checker and plan doc.
# How it fits: Pure stdlib unittest suite for tools/check_wave54_benchmark_autotune_crash_and_saves.py under GPL-2.0-only with zero subprocess calls.
# What to read next: tools/check_wave54_benchmark_autotune_crash_and_saves.py and docs/wave54-benchmark-autotune-m21-and-settings-plan.md.
"""Unit tests for Wave 54 Wave 2 checker (issues #173, #166, #165, #1022)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CHECKER_PATH = _REPO_ROOT / "tools" / "check_wave54_benchmark_autotune_crash_and_saves.py"
_PLAN_PATH = _REPO_ROOT / "docs" / "wave54-benchmark-autotune-m21-and-settings-plan.md"
_FORBIDDEN_LICENSE = "GPL-" + "3.0"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave54_benchmark_autotune_crash_and_saves", _CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _valid_report(avg_fps: float = 59.1, game: str = "u2", settings: dict | None = None) -> dict:
    return {
        "game": game,
        "seconds": 90,
        "settings": {"preset": "balanced_60"} if settings is None else settings,
        "frame_ms": {"p50": 16.4, "p95": 19.8, "p99": 24.0},
        "avg_fps": avg_fps,
        "vram_peak_mib": 5120,
        "stalls_over_40ms": 3,
        "ended": "ok",
    }


def _populate_clean_repo(root: Path) -> None:
    files = {
        "crates/runtime/src/benchmark.rs": (
            'const ENV: &str = "BB_BENCHMARK";\n'
            'const FILE: &str = "benchmark.json";\n'
            "struct Report { frame_ms: (), vram_peak_mib: u32, stalls_over_40ms: u32 }\n"
        ),
        "crates/runtime/src/pad/mod.rs": "pub fn scripted_benchmark_camera() {}\n",
        "crates/core/src/tune.rs": (
            "pub const MIN_FRAME_GEN_VRAM_MIB: u32 = 6144;\n"
            "pub fn apply_where_json_location_toggles() {}\n"
        ),
        "crates/core/src/dump.rs": (
            '// Refuses version "1.02" and "Itemzflow" plain SELF headers.\n'
        ),
        "crates/core/src/logs.rs": (
            "pub struct KnownIssue {\n"
            "    pub id: String,\n"
            "    pub game: String,\n"
            "    pub contains: String,\n"
            "    pub message: String,\n"
            "    pub toggle: String,\n"
            "    pub fixed_in: Option<String>,\n"
            "    pub issue_url: String,\n"
            "}\n"
        ),
        "crates/runtime/src/savedata.rs": 'pub const WHERE_FILE: &str = "where.json";\n',
        "crates/core/src/saves.rs": "pub fn relay_saves_dir(game: Game) { let _ = game.id; }\n",
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _codes(report: dict) -> set[str]:
    return {item["code"] for item in report["findings"]}


class TestWave54BenchmarkAutotuneCrashAndSaves(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_and_license_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 54)
        self.assertEqual(self.mod.ISSUES, [173, 166, 165, 1022])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

        checker_text = _CHECKER_PATH.read_text(encoding="utf-8")
        test_text = Path(__file__).read_text(encoding="utf-8")
        plan_text = _PLAN_PATH.read_text(encoding="utf-8")
        for text in (checker_text, test_text, plan_text):
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
        self.assertNotIn("import " + "subprocess", checker_text)
        self.assertNotIn("import " + "subprocess", test_text)

        for issue in (173, 166, 165, 1022, 433, 436, 158, 921):
            self.assertIn(f"#{issue}", plan_text)

    def test_benchmark_repeatability_valid_and_spread(self) -> None:
        ok = self.mod.validate_benchmark_report_and_repeatability(
            [_valid_report(59.0), _valid_report(60.0), _valid_report(61.0)]
        )
        self.assertTrue(ok["repeatable"])
        self.assertEqual(ok["game"], "u2")
        self.assertEqual(ok["runs"], 3)
        self.assertAlmostEqual(ok["mean_avg_fps"], 60.0, places=6)
        self.assertAlmostEqual(ok["spread_pct"], (2.0 / 60.0) * 100.0, places=6)

        wide = self.mod.validate_benchmark_report_and_repeatability(
            [_valid_report(50.0), _valid_report(55.0), _valid_report(60.0)]
        )
        self.assertFalse(wide["repeatable"])
        self.assertAlmostEqual(wide["spread_pct"], (10.0 / 55.0) * 100.0, places=6)

    def test_benchmark_repeatability_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            self.mod.validate_benchmark_report_and_repeatability([_valid_report(), _valid_report()])

        with self.assertRaises(ValueError):
            self.mod.validate_benchmark_report_and_repeatability(
                [_valid_report(game="u1"), _valid_report(game="u2"), _valid_report(game="u1")]
            )

        with self.assertRaises(ValueError):
            self.mod.validate_benchmark_report_and_repeatability(
                [
                    _valid_report(settings={"a": 1}),
                    _valid_report(settings={"a": 2}),
                    _valid_report(settings={"a": 1}),
                ]
            )

        bad_p = _valid_report()
        bad_p["frame_ms"] = {"p50": 20.0, "p95": 19.0, "p99": 24.0}
        with self.assertRaises(ValueError):
            self.mod.validate_benchmark_report_and_repeatability([bad_p, _valid_report(), _valid_report()])

        bad_bool = _valid_report()
        bad_bool["seconds"] = True
        with self.assertRaises(ValueError):
            self.mod.validate_benchmark_report_and_repeatability([bad_bool, _valid_report(), _valid_report()])

    def test_autotune_vram_and_igpu_gates(self) -> None:
        low = self.mod.evaluate_autotune_vram_and_igpu_gates(4096, True)
        self.assertFalse(low["allow_frame_gen"])
        self.assertFalse(low["allow_4k"])
        self.assertTrue(low["warn_igpu_fallback"])
        self.assertEqual(low["cards"], ["handheld_30", "balanced_60", "max_quality"])

        exact = self.mod.evaluate_autotune_vram_and_igpu_gates(6144, False)
        self.assertTrue(exact["allow_frame_gen"])
        self.assertTrue(exact["allow_4k"])
        self.assertFalse(exact["warn_igpu_fallback"])

        with self.assertRaises(ValueError):
            self.mod.evaluate_autotune_vram_and_igpu_gates(-1, False)
        with self.assertRaises(ValueError):
            self.mod.evaluate_autotune_vram_and_igpu_gates(True, False)  # type: ignore[arg-type]

    def test_clean_synthetic_repo_and_cli_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            report = self.mod.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(parsed["ok"])

    def test_each_finding_code_individually(self) -> None:
        cases = [
            ("crates/runtime/src/benchmark.rs", "// missing fields\n", "BENCHMARK_REPORT_MISSING_AT3_FIELDS"),
            ("crates/runtime/src/pad/mod.rs", "pub fn poll_pad() {}\n", "BENCHMARK_PAD_SCRIPT_MISSING"),
            ("crates/core/src/tune.rs", "pub fn location_fix() {}\n", "AUTOTUNE_MISSING_6GB_VRAM_FRAMEGEN_GATE"),
            ("crates/core/src/tune.rs", "pub const VRAM: u32 = 6144;\n", "AUTOTUNE_MISSING_LOCATION_TOGGLE_HOOK"),
            ("crates/core/src/dump.rs", '// checks 1.02 only\n', "DUMP_CHECK_MISSING_102_OR_ITEMZFLOW_REFUSAL"),
            (
                "crates/core/src/logs.rs",
                "pub struct KnownIssue { pub id: String, pub message: String }\n",
                "KNOWN_ISSUES_STUB_MISSING_TOGGLE_OR_LINK",
            ),
            ("crates/runtime/src/savedata.rs", "pub fn save_slot() {}\n", "SAVEDATA_MISSING_WHERE_JSON_WRITER"),
            ("crates/core/src/saves.rs", 'pub fn saves_dir() -> &str { "saves" }\n', "FLAT_SHARED_SAVE_FOLDER_WITHOUT_PER_GAME_SUBDIR"),
        ]
        for rel, bad_content, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _populate_clean_repo(root)
                    (root / rel).write_text(bad_content, encoding="utf-8")
                    report = self.mod.audit_repo(root)
                    self.assertFalse(report["ok"])
                    self.assertIn(expected_code, _codes(report))

    def test_cli_exit_codes_without_and_with_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            (root / "crates/core/src/saves.rs").write_text('pub fn saves_dir() -> &str { "saves" }\n', encoding="utf-8")

            buf_normal = io.StringIO()
            with contextlib.redirect_stdout(buf_normal):
                rc_normal = self.mod.main(["--repo-root", str(root)])
            self.assertEqual(rc_normal, 0)
            self.assertIn("FLAT_SHARED_SAVE_FOLDER_WITHOUT_PER_GAME_SUBDIR", buf_normal.getvalue())

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)
            payload = json.loads(buf_strict.getvalue())
            self.assertFalse(payload["ok"])
            self.assertGreaterEqual(payload["finding_count"], 1)


if __name__ == "__main__":
    unittest.main()
