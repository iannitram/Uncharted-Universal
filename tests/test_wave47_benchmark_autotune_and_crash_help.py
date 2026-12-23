# Teaching guide — What it does: Unit tests for tools/check_benchmark_autotune_and_crash_help.py and docs/benchmark-autotune-crash-help-plan.md (Refs #173, #166, #165).
# How it fits: Verifies Wave Train 17 Wave 2 checks, benchmark.json schema validation, repeatability math, and fixture strict-mode gates.
# What to read next: tools/check_benchmark_autotune_and_crash_help.py and docs/benchmark-autotune-crash-help-plan.md.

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_benchmark_autotune_and_crash_help.py"
PLAN_PATH = REPO_ROOT / "docs" / "benchmark-autotune-crash-help-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_benchmark_autotune_and_crash_help", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(root, "crates/runtime/src/benchmark.rs", "// missing env token and schema\n")
    _write(root, "crates/runtime/src/pad/read.rs", "// no scripted pad override\n")
    _write(root, "crates/core/src/tune.rs", "// empty tune\n")
    _write(root, "crates/core/src/dump.rs", "// empty dump\n")
    _write(root, "crates/core/src/logs.rs", "// no KnownIssue\n")
    _write(root, "crates/core/data/known_issues.json", "[]\n")
    _write(root, "app/src/vm/after_crash.rs", "// missing where and playthrough\n")


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/benchmark.rs",
        "// BB_BENCHMARK=<seconds>\n"
        "// game seconds settings frame_ms avg_fps vram_peak_mib stalls_over_40ms ended\n",
    )
    _write(
        root,
        "crates/runtime/src/benchmark_run.rs",
        "pub fn write_report() { let _ = (\"game\", \"seconds\", \"settings\", \"frame_ms\", "
        "\"avg_fps\", \"vram_peak_mib\", \"stalls_over_40ms\", \"ended\"); }\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/read.rs",
        "// BB_BENCHMARK scripted pad override\nfn sample() { benchmark_pad(); }\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        "// Handheld 30 | Balanced 60 | Max quality\n"
        "const MIN_VRAM_MIB: u64 = 6144;\n"
        "pub fn warn_integrated(is_integrated: bool) -> bool { is_integrated }\n",
    )
    _write(
        root,
        "crates/core/src/dump.rs",
        "pub fn check() -> &'static str { \"encrypted PS4 SELF\" }\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        "pub struct KnownIssue { pub id: String, pub signature: String, pub message: String }\n"
        "// where.json playthrough.jsonl\n",
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        json.dumps(
            [
                {
                    "id": "u1-sample",
                    "game": "u1",
                    "contains": "SIGSEGV",
                    "message": "Sample known crash entry.",
                    "toggle": "BB_TEST=1",
                    "build": "main",
                    "issue": "https://github.com/iannitram/Uncharted-Universal/issues/165",
                }
            ]
        ),
    )
    _write(
        root,
        "app/src/vm/after_crash.rs",
        "// reads where.json and appends playthrough.jsonl\n",
    )


class BenchmarkAutotuneAndCrashHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_plan_document_covers_required_tokens(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing plan doc: {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8")
        for token in (
            "#173",
            "#166",
            "#165",
            "BB_BENCHMARK",
            "benchmark.json",
            "where.json",
            "known_issues.json",
            "Handheld 30",
            "Balanced 60",
            "Max quality",
        ):
            self.assertIn(token, text, f"Plan doc missing expected token: {token}")

    def test_validate_benchmark_report_and_repeatability(self) -> None:
        sample = {
            "game": "u2",
            "seconds": 45,
            "settings": {"upscaler": "dlss", "output_res": "3440x1440"},
            "frame_ms": {"p50": 16.7, "p95": 19.2, "p99": 22.8},
            "avg_fps": 58.24,
            "vram_peak_mib": 2674,
            "stalls_over_40ms": 1,
            "ended": "ok",
        }
        good = self.checker.validate_benchmark_report(sample, repeatability_fps=[58.0, 58.4, 59.1])
        self.assertTrue(good["valid"])
        self.assertTrue(good["repeatability_ok"])
        self.assertLessEqual(good["repeatability_spread"], 0.05)

        bad_spread = self.checker.validate_benchmark_report(sample, repeatability_fps=[50.0, 60.0, 58.0])
        self.assertFalse(bad_spread["valid"])
        self.assertFalse(bad_spread["repeatability_ok"])

        bad_schema = self.checker.validate_benchmark_report({"game": "", "frame_ms": {"p50": 20.0, "p95": 10.0, "p99": 30.0}})
        self.assertFalse(bad_schema["valid"])
        self.assertTrue(bad_schema["errors"])

    def test_live_repo_report_mode_exits_zero_with_schema(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [173, 166, 165])
        self.assertIn(payload["status"], {"clean", "findings"})
        for key in ("benchmark_at3", "autotune", "crash_help"):
            self.assertIn(key, payload["checks"])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_flags_all_checks_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.checker.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            checks = {item["check"] for item in report["findings"]}
            self.assertIn("benchmark_missing_env_token", checks)
            self.assertIn("benchmark_schema_incomplete", checks)
            self.assertIn("benchmark_pad_override_missing", checks)
            self.assertIn("autotune_missing_cards", checks)
            self.assertIn("autotune_missing_vram_gate", checks)
            self.assertIn("autotune_missing_integrated_warning", checks)
            self.assertIn("dump_check_missing_or_incomplete", checks)
            self.assertIn("invalid_known_issues_catalog", checks)
            self.assertIn("missing_known_issue_struct", checks)
            self.assertIn("missing_where_json_reference", checks)
            self.assertIn("missing_playthrough_jsonl_reference", checks)

            code_default, _ = self._run_cli("--root", str(root))
            self.assertEqual(code_default, 0)

            code_strict, out_strict = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code_strict, 1)
            self.assertEqual(json.loads(out_strict)["finding_count"], report["finding_count"])

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "clean")
            self.assertEqual(payload["finding_count"], 0)


if __name__ == "__main__":
    sys.exit(unittest.main())
