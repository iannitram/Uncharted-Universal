# Teaching guide — What it does: Unit tests for the Wave 62 Wave 2 auditor (24 tests, stdlib only, in-process CLI).
# How it fits: Verifies clean fixtures, targeted failure modes, Rust lifetime safety, hygiene gates, and CLI flags in-process.
# What to read next: tools/check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
AUDITOR_PATH = TOOLS_DIR / "check_wave62_at3_autotune_crash_saves_m21_and_settings_json.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave62_wave2", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


AUDITOR = _load_auditor()


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _populate_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/benchmark.rs",
        """
        pub fn parse_env() -> Option<u64> { std::env::var("BB_BENCHMARK").ok()?.parse().ok() }
        pub fn report() -> &'static str {
            r#"{"game":"u1","seconds":30,"settings":{},"frame_ms":{"p50":16.6,"p95":18.0,"p99":21.0},"avg_fps":60.0,"vram_peak_mib":4096,"stalls_over_40ms":0,"ended":"ok"}"#
        }
        pub fn on_panic() -> &'static str { "crash" }
        """,
    )
    _write(
        root,
        "crates/runtime/src/pad.rs",
        "pub fn next_input<'a>(frame: u64) -> &'a str { let _ = frame; /* deterministic scripted benchmark */ \"idle\" }\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        """
        pub const CARDS: [&str; 4] = ["Handheld 30", "Balanced 60", "Max quality", "Custom"];
        pub const MIN_VRAM_MIB: u64 = 6144;
        pub const REPEATABILITY_LIMIT: f64 = 0.05;
        pub fn load_benchmark() -> &'static str { "benchmark.json" }
        pub fn probe_warning(is_integrated: bool, has_discrete: bool) -> bool { is_integrated && has_discrete }
        """,
    )
    _write(
        root,
        "crates/core/src/dump.rs",
        """
        pub fn check() {
            let _ = ("revision 1.02 vs 01.00", "Itemzflow SELF/ELF mismatch", "merged DLC");
        }
        """,
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "pub fn chapter_toggles() -> &'static str { \"where.json chapter\" }\n",
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        "pub fn cards() -> [&'static str; 3] { [\"Handheld 30\", \"Balanced 60\", \"Max quality\"] }\n",
    )
    _write(
        root,
        "crates/runtime/src/savedata.rs",
        "pub fn write_where() -> &'static str { \"where.json: title subtitle detail\" }\n",
    )
    _write(
        root,
        "crates/runtime/src/fault.rs",
        "pub fn emit_crash_signature() -> &'static str { \"one_line_signature\" }\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        """
        pub struct KnownIssue {
            pub id: String,
            pub game: String,
            pub contains: String,
            pub message: String,
            pub toggle: String,
            pub build: String,
            pub issue_url: String,
        }
        pub const PLAYTHROUGH: &str = "playthrough.jsonl";
        """,
    )
    _write(
        root,
        "crates/core/data/known_issues.json",
        json.dumps(
            [
                {
                    "id": "ki-1",
                    "game": "u1",
                    "contains": "SIGSEGV",
                    "message": "Known issue",
                    "toggle": "safe_draw",
                    "build": "v1.0.0",
                    "issue_url": "https://example.invalid/issue/1",
                }
            ]
        ),
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "pub fn prefix(game: &str) -> &str { match game { \"u1\" => \"SAVEDATA01\", \"u2\" => \"SAVEDATA02\", _ => \"SAVEDATA03\" } }\n",
    )
    for idx in (1, 2, 3):
        _write(
            root,
            f"packaging/save-relay/uncharted-{idx}.json",
            json.dumps({"game": f"u{idx}", "patterns": [f"SAVEDATA0{idx}*"]}),
        )
    _write(
        root,
        "crates/core/src/aspect.rs",
        "pub fn safe_area() -> [&'static str; 4] { [\"6:5\", \"3:2\", \"16:9\", \"16:10\"] }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        "struct SceneRect { int safe_area; };\n",
    )
    _write(
        root,
        "crates/runtime/src/display.rs",
        "pub fn on_resize() -> &'static str { \"2092x1080 -> 2208x1840 needs_restart\" }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "void rescale_presenter() { bool needs_restart = true; (void)needs_restart; }\n",
    )
    _write(
        root,
        "docs/resolution.md",
        "# Resolution\nM21b safe area anchoring.\nM21e live resize and Pixel Fold.\n",
    )
    _write(
        root,
        "crates/core/src/launch_settings.rs",
        "pub fn write_atomic() { let tmp = \"settings.json.tmp\"; let _ = tmp; std::fs::rename(tmp, \"settings.json\").ok(); }\n",
    )
    _write(
        root,
        "crates/core/src/language.rs",
        "pub fn save() { crate::launch_settings::write_atomic(); }\n",
    )
    _write(
        root,
        "app/src/settings_store.rs",
        "pub fn save() { core::launch_settings::write_atomic(); }\n",
    )
    _write(
        root,
        "app/src/settings_file.rs",
        "pub fn save() { core::launch_settings::write_atomic(); }\n",
    )
    _write(
        root,
        "crates/cli/src/commands.rs",
        "pub fn parse(id: &str) { let _ = prompts::Choice::from_id(id); }\n",
    )


class Wave62Wave2AuditorTests(unittest.TestCase):
    def test_01_clean_fixture_has_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            self.assertEqual(AUDITOR.run_audit(root), [])

    def test_02_issues_tuple_matches_contract(self) -> None:
        self.assertEqual(AUDITOR.ISSUES, (173, 166, 165, 1022, 433, 436, 921))

    def test_03_173_missing_bb_benchmark_env_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/benchmark.rs",
                'pub fn r() { let _ = "game seconds settings frame_ms p50 p95 p99 avg_fps vram_peak_mib stalls_over_40ms ended ok crash"; }',
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (173,))}
            self.assertIn("BENCH_ENV_MISSING", codes)

    def test_04_173_missing_schema_keys_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/benchmark.rs", 'const ENV: &str = "BB_BENCHMARK"; const E: &str = "ok crash";')
            codes = {f.code for f in AUDITOR.run_audit(root, (173,))}
            self.assertIn("BENCH_SCHEMA_INCOMPLETE", codes)

    def test_05_173_missing_ended_crash_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/benchmark.rs",
                'const ENV: &str = "BB_BENCHMARK"; const J: &str = "game seconds settings frame_ms p50 p95 p99 avg_fps vram_peak_mib stalls_over_40ms ended \\"ok\\"";',
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (173,))}
            self.assertIn("BENCH_ENDED_VALUES_MISSING", codes)

    def test_06_173_missing_repeatability_gate_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", 'pub fn load() { let _ = "benchmark.json"; }')
            codes = {f.code for f in AUDITOR.run_audit(root, (173,))}
            self.assertIn("BENCH_REPEATABILITY_GATE_MISSING", codes)

    def test_07_166_missing_outcome_cards_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", "pub const MIN: u64 = 6144; // integrated discrete")
            codes = {f.code for f in AUDITOR.run_audit(root, (166,))}
            self.assertIn("AUTOTUNE_CARDS_MISSING", codes)

    def test_08_166_missing_vram_gate_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/tune.rs", 'const C: &str = "Handheld 30 Balanced 60 Max quality Custom integrated discrete";')
            codes = {f.code for f in AUDITOR.run_audit(root, (166,))}
            self.assertIn("AUTOTUNE_VRAM_GATE_MISSING", codes)

    def test_09_166_dump_check_missing_refusals_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/dump.rs", "pub fn check() {}")
            findings = [f for f in AUDITOR.run_audit(root, (166,)) if f.code == "DUMP_CHECK_REFUSAL_MISSING"]
            self.assertEqual(len(findings), 3)

    def test_10_166_recipe_missing_where_json_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/recipe.rs", "pub fn fixes() {}")
            codes = {f.code for f in AUDITOR.run_audit(root, (166,))}
            self.assertIn("RECIPE_LOCATION_TOGGLES_MISSING", codes)

    def test_11_165_where_json_missing_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/savedata.rs", "pub fn save() {}")
            codes = {f.code for f in AUDITOR.run_audit(root, (165,))}
            self.assertIn("CRASH_WHERE_JSON_MISSING", codes)

    def test_12_165_known_issue_missing_extended_fields_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/logs.rs", 'pub struct KnownIssue { pub id: String } pub const P: &str = "playthrough.jsonl";')
            codes = {f.code for f in AUDITOR.run_audit(root, (165,))}
            self.assertIn("CRASH_KNOWN_ISSUE_FIELD_MISSING", codes)

    def test_13_165_known_issues_json_incomplete_entry_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/core/data/known_issues.json",
                json.dumps([{"id": "ki-1", "game": "u1", "contains": "X", "message": "M"}]),
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (165,))}
            self.assertIn("CRASH_KNOWN_ISSUE_ENTRY_INCOMPLETE", codes)

    def test_14_165_invalid_known_issues_json_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/data/known_issues.json", "{not valid json")
            codes = {f.code for f in AUDITOR.run_audit(root, (165,))}
            self.assertIn("CRASH_KNOWN_ISSUES_INVALID_JSON", codes)

    def test_15_1022_missing_per_game_isolation_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/saves.rs", "pub fn shared_save_dir() {}")
            codes = {f.code for f in AUDITOR.run_audit(root, (1022,))}
            self.assertIn("SAVES_PER_GAME_ISOLATION_MISSING", codes)
            self.assertIn("SAVES_SHARED_DIR_FORBIDDEN", codes)

    def test_16_1022_cross_game_relay_leak_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(
                root,
                "packaging/save-relay/uncharted-1.json",
                json.dumps({"game": "u1", "patterns": ["SAVEDATA01*", "SAVEDATA02*"]}),
            )
            codes = {f.code for f in AUDITOR.run_audit(root, (1022,))}
            self.assertIn("RELAY_CROSS_GAME_LEAK", codes)

    def test_17_433_missing_safe_area_in_gpu_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h", "struct SceneRect { int w; int h; };")
            codes = {f.code for f in AUDITOR.run_audit(root, (433,))}
            self.assertIn("GPU_SAFE_AREA_UNUSED", codes)

    def test_18_433_missing_aspect_ratio_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/core/src/aspect.rs", 'pub fn safe_area() { let _ = "16:9 16:10"; }')
            codes = {f.code for f in AUDITOR.run_audit(root, (433,))}
            self.assertIn("ASPECT_RATIOS_INCOMPLETE", codes)

    def test_19_436_missing_restart_prompt_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/display.rs", "pub fn on_resize() {}")
            codes = {f.code for f in AUDITOR.run_audit(root, (436,))}
            self.assertIn("DISPLAY_RESTART_PROMPT_MISSING", codes)

    def test_20_921_non_atomic_fs_write_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "app/src/settings_file.rs", 'pub fn save(p: &str) { std::fs::write(p, "{}").ok(); }')
            codes = {f.code for f in AUDITOR.run_audit(root, (921,))}
            self.assertIn("SETTINGS_NON_ATOMIC_WRITE", codes)

    def test_21_921_missing_choice_from_id_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            _write(root, "crates/cli/src/commands.rs", "pub fn parse(id: &str) { let _ = id; }")
            codes = {f.code for f in AUDITOR.run_audit(root, (921,))}
            self.assertIn("CLI_CHOICE_FROM_ID_MISSING", codes)

    def test_22_rust_lifetime_safe_brace_scanner(self) -> None:
        src = "pub fn demo<'a>(x: &'a str) -> &'static str { let c = '}'; let _ = c; \"ok\" }"
        start = src.index("{")
        body = AUDITOR.extract_brace_body(src, start)
        self.assertIsNotNone(body)
        self.assertTrue(body.endswith("}"))

    def test_23_hygiene_forbidden_tokens_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            bad_id = "CU" + "SA" + "12345"
            bad_dir = "dvdroot_" + "ps4"
            bad_lic = "GPL-" + "3.0"
            _write(root, "crates/core/src/saves.rs", f'// {bad_id} {bad_dir} {bad_lic}\n"u1" "u2" "u3"\n')
            codes = {f.code for f in AUDITOR.run_audit(root, (1022,))}
            self.assertIn("HYGIENE_TITLE_ID", codes)
            self.assertIn("HYGIENE_LEGACY_DUMP_ROOT", codes)
            self.assertIn("HYGIENE_FORBIDDEN_LICENSE", codes)

    def test_24_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = AUDITOR.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_clean, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["finding_count"], 0)

            _write(root, "app/src/settings_file.rs", 'pub fn save(p: &str) { std::fs::write(p, "{}").ok(); }')
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_nonstrict = AUDITOR.main(["--repo-root", str(root), "--issues", "921"])
            self.assertEqual(rc_nonstrict, 0)

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_strict = AUDITOR.main(["--repo-root", str(root), "--issues", "921", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
