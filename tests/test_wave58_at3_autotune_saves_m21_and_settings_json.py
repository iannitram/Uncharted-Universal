# Teaching guide — What it does: Unit tests for tools/check_wave58_at3_autotune_saves_m21_and_settings_json.py covering clean repos, negative findings for all 7 issues, CLI strict/non-strict modes, and source hygiene.
# How it fits: Loaded by ci_unittest.py to verify Wave 58 Wave 2 checker behavior with pure stdlib fixtures and zero external processes.
# What to read next: tools/check_wave58_at3_autotune_saves_m21_and_settings_json.py and docs/wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md.
#
# License: GPL-2.0-only

"""Unit tests for Wave 58 Wave 2 AT3, auto-tune, crash help, saves, M21, and settings.json checker."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave58_at3_autotune_saves_m21_and_settings_json.py"
PLAN_PATH = REPO_ROOT / "docs" / "wave58-at3-m21-settings-and-apple-metal-sidestore-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave58_at3_autotune_saves_m21_and_settings_json",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/pad.rs",
        "// BB_BENCHMARK deterministic scripted camera path\n",
    )
    _write(
        root,
        "gpu/shim/frame_stats.cpp",
        "// BB_FRAME_STATS\n// safe_area HUD menu pause map anchoring\n// presenter_only rescale 2092x1080 2208x1840\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "pub const BENCH_ENV: &str = \"BB_BENCHMARK\";\n",
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        "const REPORT: &str = \"benchmark.json\";\n"
        "// game seconds settings frame_ms p50 p95 p99 avg_fps vram_peak_mib stalls_over_40ms ended\n"
        "// u1 u2 u3 isolated saves\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        "// Handheld 30 | Balanced 60 | Max quality\n"
        "const VRAM_GATE_MIB: u32 = 6144; // disables frame_gen and 4K\n"
        "// --probe warns when integrated GPU selected and discrete GPU exists\n"
        "// reads where.json for location-scoped glitch/flicker toggles\n",
    )
    _write(
        root,
        "crates/core/src/dump.rs",
        "// plain-language dump refusal 1.02 vs 1.00 and Itemzflow SELF header check\n",
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "// dump validation recipe\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        "// Handheld 30 Balanced 60 Max quality\n// where.json\n",
    )
    _write(
        root,
        "crates/runtime/src/savedata.rs",
        "// writes where.json chapter metadata on save\n",
    )
    _write(
        root,
        "crates/runtime/src/crash.rs",
        "// emits one-line crash signature\n",
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        json.dumps(
            [
                {
                    "id": "ki-1",
                    "game": "u1",
                    "contains": "sample",
                    "message": "sample message",
                    "toggle": "safe_mode",
                    "fixed_in_build": "2026.12",
                    "issue_url": "https://example.invalid/issues/1",
                }
            ]
        ),
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        "pub struct KnownIssue { pub id: String }\n// writes playthrough.jsonl\n",
    )
    _write(
        root,
        "app/src/vm/after_crash.rs",
        "// one-click workaround and duplicate-linked bug_report with issue_url\n",
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "// isolated per-game save dirs for u1, u2, u3\n// migrates legacy #83 folder layout\n",
    )
    _write(
        root,
        "crates/core/src/aspect.rs",
        "// safe-area ratios: 6:5 3:2 16:9 16:10\n",
    )
    _write(
        root,
        "docs/resolution.md",
        "Supported safe-area ratios: 6:5, 3:2, 16:9, 16:10.\n",
    )
    _write(
        root,
        "crates/runtime/src/display.rs",
        "// presenter_only rescale for 2092x1080 <-> 2208x1840\n"
        "pub fn needs_restart_for_full_rerender() -> bool { true }\n",
    )
    _write(
        root,
        "crates/core/src/launch_settings.rs",
        "// atomic settings.json write via .tmp + rename\n",
    )
    _write(
        root,
        "crates/core/src/language.rs",
        "// uses core atomic settings helper\n",
    )
    _write(
        root,
        "app/src/settings_store.rs",
        "// delegates to core atomic settings helper\n",
    )
    _write(
        root,
        "app/src/settings_file.rs",
        "// delegates to uncharted_core::launch_settings::write_atomic\n",
    )
    _write(
        root,
        "crates/cli/src/commands.rs",
        "let choice = prompts::Choice::from_id(id);\n",
    )


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = CHECKER.main(argv)
    return rc, buf.getvalue()


class Wave58At3M21SettingsTests(unittest.TestCase):
    def test_metadata_and_contract(self) -> None:
        self.assertEqual(CHECKER.WAVE, 58)
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.ISSUES, [173, 166, 165, 1022, 433, 436, 921])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_clean_repo_passes_with_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            report = CHECKER.run_audit(root)
            self.assertTrue(report["passed"], report["findings"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["wave"], 58)

    def test_cli_non_strict_exits_zero_with_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, out = _run_cli(["--repo-root", tmp])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertFalse(payload["passed"])
            self.assertGreater(payload["finding_count"], 0)

    def test_cli_strict_exits_one_with_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, out = _run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(out)
            self.assertFalse(payload["passed"])

    def test_cli_strict_exits_zero_when_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rc, out = _run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertTrue(payload["passed"])

    def test_source_hygiene_no_forbidden_substrings(self) -> None:
        forbidden_py = ("sub" + "process", "GPL-" + "3.0", "dvdroot_" + "ps4")
        cusa_re = re.compile(r"CUSA\d{5}")
        for path in (CHECKER_PATH, Path(__file__)):
            text = path.read_text(encoding="utf-8")
            for token in forbidden_py:
                self.assertNotIn(token, text, f"{token} in {path.name}")
            self.assertIsNone(cusa_re.search(text), f"literal title id in {path.name}")
        if PLAN_PATH.is_file():
            plan_text = PLAN_PATH.read_text(encoding="utf-8")
            self.assertNotIn("GPL-" + "3.0", plan_text)
            self.assertIsNone(cusa_re.search(plan_text))
            self.assertNotIn("dvdroot_" + "ps4", plan_text)

    def test_173_missing_bb_benchmark_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/pad.rs", "// empty\n")
            _write(root, "crates/core/src/run_env.rs", "// empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("BENCH_MISSING_ENV_FLAG", 173), codes)

    def test_173_missing_bb_frame_stats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shim/frame_stats.cpp", "// safe_area HUD presenter_only 2092x1080 2208x1840\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("BENCH_MISSING_FRAME_STATS", 173), codes)

    def test_173_missing_benchmark_json_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/launch.rs", "// u1 u2 u3 benchmark.json missing fields\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("BENCH_MISSING_REPORT_FIELDS", 173), codes)

    def test_166_missing_autotune_outcome_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", "const V: u32 = 6144; // frame_gen 4K --probe integrated discrete where.json\n")
            _write(root, "app/src/vm/settings.rs", "// where.json\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("AUTOTUNE_MISSING_CARDS", 166), codes)

    def test_166_missing_vram_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", "// Handheld 30 Balanced 60 Max quality --probe integrated discrete where.json\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("AUTOTUNE_MISSING_VRAM_GATE", 166), codes)

    def test_166_missing_igpu_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", "// Handheld 30 Balanced 60 Max quality 6144 frame_gen 4K where.json\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("AUTOTUNE_MISSING_IGPU_WARNING", 166), codes)

    def test_166_missing_dump_refusal_and_itemzflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/dump.rs", "// no version check\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("AUTOTUNE_MISSING_DUMP_REFUSAL", 166), codes)

    def test_166_missing_location_toggles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", "// Handheld 30 Balanced 60 Max quality 6144 frame_gen 4K --probe integrated discrete\n")
            _write(root, "app/src/vm/settings.rs", "// empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("AUTOTUNE_MISSING_LOCATION_TOGGLES", 166), codes)

    def test_165_missing_where_json_in_savedata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/savedata.rs", "// no metadata\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("CRASH_MISSING_WHERE_JSON", 165), codes)

    def test_165_missing_crash_signature(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/crash.rs", "// panic only\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("CRASH_MISSING_SIGNATURE", 165), codes)

    def test_165_missing_known_issue_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/logs.rs", "// empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("CRASH_MISSING_KNOWN_ISSUE_SCHEMA", 165), codes)

    def test_165_missing_after_crash_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "app/src/vm/after_crash.rs", "// empty\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("CRASH_MISSING_AFTER_CRASH_FLOW", 165), codes)

    def test_1022_flat_shared_save_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/saves.rs", "const SHARED_FLAT_SAVE_ROOT: &str = \"saves\"; // legacy #83 migrate\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("SAVES_FLAT_SHARED_ROOT", 1022), codes)

    def test_1022_missing_legacy_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/saves.rs", "// u1 u2 u3\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("SAVES_MISSING_LEGACY_MIGRATION", 1022), codes)

    def test_433_missing_safe_area_ratios(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/aspect.rs", "// 16:9 only\n")
            _write(root, "docs/resolution.md", "16:9\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("M21B_MISSING_SAFE_AREA_RATIOS", 433), codes)

    def test_433_missing_ui_anchoring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/shim/frame_stats.cpp", "// BB_FRAME_STATS presenter_only 2092x1080 2208x1840\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("M21B_MISSING_UI_ANCHORING", 433), codes)

    def test_436_missing_live_resize_rescale_and_restart_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/display.rs", "// stub display\n")
            _write(root, "gpu/shim/frame_stats.cpp", "// BB_FRAME_STATS safe_area HUD\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("M21E_MISSING_LIVE_RESIZE_RESCALE", 436), codes)
            self.assertIn(("M21E_MISSING_FOLD_RESTART_PROMPT", 436), codes)

    def test_921_non_atomic_write_missing_helper_and_choice_from_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "app/src/settings_file.rs", "std::fs::write(path, data)?;\n")
            _write(root, "crates/core/src/launch_settings.rs", "// direct write\n")
            _write(root, "crates/cli/src/commands.rs", "// custom parser\n")
            report = CHECKER.run_audit(root)
            codes = {(f["code"], f["issue"]) for f in report["findings"]}
            self.assertIn(("SETTINGS_NON_ATOMIC_WRITE", 921), codes)
            self.assertIn(("SETTINGS_MISSING_ATOMIC_HELPER", 921), codes)
            self.assertIn(("SETTINGS_MISSING_CHOICE_FROM_ID", 921), codes)


if __name__ == "__main__":
    unittest.main()
