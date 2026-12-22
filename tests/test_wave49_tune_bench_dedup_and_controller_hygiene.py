# Teaching guide — What it does: Verifies Wave 4 plan doc and check_tune_bench_dedup_and_controller_hygiene.py across live, defective, and clean trees.
# How it fits: Unit test suite for Wave Train 19 Wave 4; runs via unittest using importlib and checker.main() without subprocesses.
# What to read next: tools/check_tune_bench_dedup_and_controller_hygiene.py and docs/tune-bench-dedup-and-controller-hygiene-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_tune_bench_dedup_and_controller_hygiene.py"
PLAN_PATH = REPO_ROOT / "docs" / "tune-bench-dedup-and-controller-hygiene-plan.md"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_tune_bench_dedup_and_controller_hygiene",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_checker_json(checker: Any, args: list[str]) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = checker.main(list(args))
    return code, json.loads(buf.getvalue())


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_defective_fixture(root: Path) -> None:
    _write(
        root,
        "crates/core/src/tune.rs",
        "pub fn bench_from() {}\npub fn cards_from() {}\npub fn upscalers() -> &'static [&'static str] { &[\"fsr3\"] }\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'fn bench_from_reports(r: &serde_json::Value) -> Option<f64> { r["avg_fps"].as_f64() }\n'
        'fn upscaler_label(id: &str) -> &str { match id { "fsr411" => "FSR 4", "xess" => "XeSS", _ => id } }\n',
    )
    _write(
        root,
        "packaging/windows/setup_pad.ps1",
        "pip install vgamepad==0.2.0\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        "// overlay initialization without controller flag\nvoid init_overlay() {}\n",
    )


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "crates/core/src/tune.rs",
        'pub fn parse_bench(raw: &str) -> Option<f64> { let _ = raw; Some(60.0) }\n'
        'pub fn upscalers() -> &\'static [&\'static str] { &["fsr3", "fsr411", "xess"] }\n',
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'fn bench_from_reports(raw: &str) -> Option<f64> { parse_bench(raw) }\n'
        'fn upscaler_label(id: &str) -> &str { match id { "fsr411" => "FSR 4", "xess" => "XeSS", _ => id } }\n',
    )
    _write(
        root,
        "docs/tune-bench-dedup-and-controller-hygiene-plan.md",
        "# Preflight\nRun `sc query ViGEmBus` before controller automation.\n",
    )
    _write(
        root,
        "packaging/windows/check_pad.ps1",
        "sc query ViGEmBus\n",
    )
    _write(
        root,
        "tools/helper.py",
        "print('ok')\n",
    )
    _write(
        root,
        "gpu/shim/bbport_overlay.cpp",
        "io.ConfigFlags |= ImGuiConfigFlags_NavEnableGamepad;\n",
    )


class TestWave49TuneBenchDedupAndControllerHygiene(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_plan_doc_exists_and_contains_required_tokens(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8")
        for token in (
            "#943",
            "#624",
            "#167",
            "parse_bench",
            "bench_from_reports",
            "fsr411",
            "xess",
            "sc query ViGEmBus",
            "MsiInstaller",
            "1040",
            "1042",
            "ImGuiConfigFlags_NavEnableGamepad",
        ):
            self.assertIn(token, text, f"Missing required token in plan doc: {token}")

    def test_live_repo_report_mode_exits_zero_with_valid_schema(self) -> None:
        code, report = _run_checker_json(
            self.checker,
            ["--root", str(REPO_ROOT), "--json"],
        )
        self.assertEqual(code, 0)
        self.assertEqual(report["issues"], [943, 624, 167])
        self.assertEqual(
            [c["id"] for c in report["checks"]],
            [
                "tune_bench_and_upscaler_dedup_943",
                "windows_vigembus_driver_hygiene_624",
                "game_mode_menu_after_1_0_boundary_167",
            ],
        )

    def test_defective_synthetic_tree_flags_all_expected_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)

            report_code, report = _run_checker_json(
                self.checker,
                ["--root", str(root), "--json"],
            )
            self.assertEqual(report_code, 0)

            strict_code, strict_report = _run_checker_json(
                self.checker,
                ["--root", str(root), "--json", "--strict"],
            )
            self.assertEqual(strict_code, 1)

            expected_codes = {
                "vm_settings_unvalidated_raw_bench_json",
                "tune_unused_bench_from_or_cards_from",
                "vm_settings_unreachable_upscaler_labels",
                "automated_vgamepad_or_unattended_vigem_msi",
                "missing_vigembus_preflight_guard",
                "overlay_missing_gamepad_nav_flag",
            }
            actual_codes = {f["code"] for f in strict_report["findings"]}
            self.assertTrue(
                expected_codes.issubset(actual_codes),
                f"Missing finding codes: {expected_codes - actual_codes}",
            )
            self.assertEqual(report["finding_count"], strict_report["finding_count"])

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)

            code, report = _run_checker_json(
                self.checker,
                ["--root", str(root), "--json", "--strict"],
            )
            self.assertEqual(code, 0)
            self.assertEqual(report["finding_count"], 0)
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
