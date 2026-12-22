# Teaching guide — What it does: Tests Wave 59 Wave 4 core/CLI dedup checker across clean and mutated synthetic repos.
# How it fits: Executed by ci_unittest.py to guarantee all 14 finding codes and CLI exit contracts stay intact.
# What to read next: tools/check_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup.py and docs/wave59-core-cli-dedup-android-docs-and-codemap-hygiene-plan.md
#
# License: GPL-2.0-only
import contextlib
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = (
    REPO_ROOT
    / "tools"
    / "check_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup.py"
)
TEST_PATH = Path(__file__).resolve()
PLAN_PATH = (
    REPO_ROOT
    / "docs"
    / "wave59-core-cli-dedup-android-docs-and-codemap-hygiene-plan.md"
)


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup",
        CHECKER_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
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
        "crates/core/src/tune.rs",
        'pub struct BenchSummary { pub avg_fps: f64 }\n'
        'pub fn parse_bench(_raw: &str) -> Option<BenchSummary> { None }\n'
        'pub fn pick_for(_s: &BenchSummary) {}\n'
        'pub fn upscalers() -> &\'static [&\'static str] { &["fsr", "taa"] }\n',
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'use uncharted_core::tune::{self, BenchSummary};\n'
        'fn bench_from_reports(raw: &str) -> Option<BenchSummary> { tune::parse_bench(raw) }\n'
        'fn upscaler_label(id: &str) -> &\'static str {\n'
        '    match id { "fsr" => "FSR", _ => "TAA" }\n'
        '}\n',
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        'pub fn migrate_windows_slots() {}\n'
        'pub fn synced_files() -> Vec<String> { Vec::new() }\n'
        'pub fn copy_tree() {}\n',
    )
    _write(
        root,
        "app/src/pages_io.rs",
        'use uncharted_core::saves;\n'
        'pub fn export_saves() { saves::copy_tree(); }\n',
    )
    _write(
        root,
        "crates/core/src/backup.rs",
        'use uncharted_core::saves;\n'
        'fn copy_synced() { let _ = saves::synced_files(); }\n',
    )
    _write(
        root,
        "crates/core/src/update.rs",
        'use uncharted_core::saves;\n'
        'fn count_synced() -> usize { saves::synced_files().len() }\n',
    )
    _write(
        root,
        "crates/core/src/hub.rs",
        'pub fn parse_pairing_code(s: &str) -> Option<String> { Some(s.to_string()) }\n',
    )
    _write(
        root,
        "crates/core/src/setup.rs",
        'pub fn device_name() -> String { "deck".to_string() }\n'
        'pub fn close_steam() {}\n',
    )
    _write(
        root,
        "crates/core/src/steam.rs",
        'pub fn userdata_roots_for() {}\n'
        'pub fn steam_running() -> bool { false }\n',
    )
    _write(
        root,
        "crates/cli/src/commands/hub.rs",
        'use uncharted_core::{hub, setup};\n'
        'pub fn pair(raw: &str) { let _ = hub::parse_pairing_code(raw); let _ = setup::device_name(); }\n',
    )
    _write(
        root,
        "crates/cli/src/commands.rs",
        'use uncharted_core::{launch::ChildRunner, patches, playtest, steam};\n'
        'pub fn run() { let _ = ChildRunner; let _ = playtest::run_route(); let _ = patches::load_dir(); let _ = steam::steam_running(); }\n',
    )
    _write(
        root,
        "crates/core/src/playtest.rs",
        'pub const PAD_TOKENS: &[&str] = &["cross", "circle"];\n'
        'pub fn run_route() {}\n',
    )
    _write(
        root,
        "crates/runtime/src/pad/read.rs",
        'use uncharted_core::playtest::PAD_TOKENS;\n'
        'pub fn tokens() -> &\'static [&\'static str] { PAD_TOKENS }\n',
    )
    _write(
        root,
        "crates/core/src/patches.rs",
        'pub fn to_bin_with_base() {}\n'
        'pub fn decode_hex(_s: &str) -> Vec<u8> { Vec::new() }\n'
        'pub fn load_dir() {}\n',
    )
    _write(
        root,
        "crates/core/src/cheats.rs",
        'use crate::patches;\n'
        'fn to_cheats_bin() { patches::to_bin_with_base(); }\n',
    )
    _write(
        root,
        "crates/core/src/bundle.rs",
        'pub fn is_sha256_hex(s: &str) -> bool { s.len() == 64 }\n',
    )
    _write(
        root,
        "crates/core/src/game_download.rs",
        'use crate::bundle::is_sha256_hex;\n'
        'pub fn ok(s: &str) -> bool { is_sha256_hex(s) }\n',
    )
    _write(
        root,
        "crates/core/src/hub_android.rs",
        'fn sha256_file(_p: &std::path::Path) -> String { String::new() }\n',
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        'pub struct ChildRunner;\n',
    )
    _write(
        root,
        "crates/core/src/prepare.rs",
        'use crate::patches;\n'
        'pub fn scan() { patches::load_dir(); }\n',
    )
    _write(
        root,
        "crates/cli/src/setup.rs",
        'use uncharted_core::setup;\n'
        'pub fn run(_ctx: &crate::Ctx) { setup::close_steam(); }\n',
    )
    _write(
        root,
        "crates/cli/src/main.rs",
        'pub const COMMANDS: &[&str] = &["setup", "relay", "play"];\n',
    )
    _write(
        root,
        "app/src/work.rs",
        'use uncharted_core::setup;\n'
        'pub fn stop() { setup::close_steam(); }\n',
    )
    _write(
        root,
        "app/src/firstrun.rs",
        'pub fn ready() -> bool { true }\n',
    )
    _write(
        root,
        "crates/core/src/relay.rs",
        'pub struct DesktopRelay;\n'
        'impl DesktopRelay { pub fn beside() {} }\n',
    )


class TestWave59Wave4CoreCliDedup(unittest.TestCase):
    def _run_cli(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = CHECKER.main(argv)
        return code, json.loads(buf.getvalue())

    def test_metadata_constants(self):
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 59)
        self.assertEqual(
            CHECKER.CHECKER_NAME,
            "check_wave59_core_tune_saves_hub_hash_and_cli_runner_dedup",
        )
        self.assertEqual(CHECKER.ISSUES, [943, 941, 942, 937, 933, 931, 925])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_teaching_header_and_hygiene(self):
        forbidden_tokens = [
            "sub" + "process",
            "GPL-" + "3.0",
            "dvdroot_" + "ps4",
        ]
        title_id_re = re.compile("CUSA" + r"\d{5}")
        for py_path in (CHECKER_PATH, TEST_PATH):
            lines = py_path.read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(lines), 5)
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does: "))
            self.assertTrue(lines[1].startswith("# How it fits: "))
            self.assertTrue(lines[2].startswith("# What to read next: "))
            self.assertEqual(lines[3], "#")
            self.assertEqual(lines[4], "# License: GPL-2.0-only")
            text = "\n".join(lines)
            for token in forbidden_tokens:
                self.assertNotIn(token, text, f"Forbidden token in {py_path}")
            self.assertIsNone(title_id_re.search(text), f"Title ID in {py_path}")
        if PLAN_PATH.is_file():
            plan_text = PLAN_PATH.read_text(encoding="utf-8")
            for token in forbidden_tokens:
                self.assertNotIn(token, plan_text, f"Forbidden token in {PLAN_PATH}")
            self.assertIsNone(title_id_re.search(plan_text), f"Title ID in {PLAN_PATH}")

    def test_live_repo_non_strict_exits_zero(self):
        code, report = self._run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(report["wave"], 59)
        self.assertEqual(report["issues"], [943, 941, 942, 937, 933, 931, 925])

    def test_empty_repo_non_strict_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report = self._run_cli(["--repo-root", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertFalse(report["passed"])
            self.assertGreater(report["finding_count"], 0)

    def test_empty_repo_strict_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report = self._run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(code, 1)
            self.assertFalse(report["passed"])

    def test_clean_synthetic_repo_strict_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            code, report = self._run_cli(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(code, 0)
            self.assertTrue(report["passed"])
            self.assertEqual(report["finding_count"], 0)

    def test_943_flags_unvalidated_bench_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "app/src/vm/settings.rs",
                'fn bench_from_reports(r: &serde_json::Value) -> Option<f64> { r["avg_fps"].as_f64() }\n'
                'fn upscaler_label(id: &str) -> &\'static str { match id { _ => "TAA" } }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE", codes)

    def test_943_flags_dead_pick_in_tune_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/tune.rs",
                'pub fn pick() {}\n'
                'pub fn pick_for() {}\n'
                'pub fn upscalers() -> &\'static [&\'static str] { &["fsr"] }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("TUNE_UNVALIDATED_SETTINGS_BENCH_PARSE", codes)

    def test_943_flags_unreachable_upscaler_labels(self):
        with self.subTest("multiline_label_missing_from_single_line_upscalers"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_repo(root)
                _write(
                    root,
                    "app/src/vm/settings.rs",
                    'use uncharted_core::tune::{self, BenchSummary};\n'
                    'fn bench_from_reports(raw: &str) -> Option<BenchSummary> { tune::parse_bench(raw) }\n'
                    'fn upscaler_label(id: &str) -> &\'static str {\n'
                    '    match id { "fsr411" => "FSR4", "xess" => "XeSS", _ => "TAA" }\n'
                    '}\n',
                )
                findings = [
                    f
                    for f in CHECKER.run_audit(root)["findings"]
                    if f["code"] == "TUNE_UNREACHABLE_UPSCALER_LABELS"
                ]
                self.assertEqual(len(findings), 1)
                self.assertEqual(findings[0]["details"]["unreachable"], ["fsr411", "xess"])
        with self.subTest("single_line_label_allows_token_in_single_line_upscalers"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_repo(root)
                _write(
                    root,
                    "crates/core/src/tune.rs",
                    'pub struct BenchSummary { pub avg_fps: f64 }\n'
                    'pub fn parse_bench(_raw: &str) -> Option<BenchSummary> { None }\n'
                    'pub fn pick_for(_s: &BenchSummary) {}\n'
                    'pub fn upscalers() -> &\'static [&\'static str] { &["fsr", "taa", "fsr411"] }\n',
                )
                _write(
                    root,
                    "app/src/vm/settings.rs",
                    'use uncharted_core::tune::{self, BenchSummary};\n'
                    'fn bench_from_reports(raw: &str) -> Option<BenchSummary> { tune::parse_bench(raw) }\n'
                    'fn upscaler_label(id: &str) -> &\'static str { match id { "fsr411" => "FSR4", "xess" => "XeSS", _ => "TAA" } }\n',
                )
                findings = [
                    f
                    for f in CHECKER.run_audit(root)["findings"]
                    if f["code"] == "TUNE_UNREACHABLE_UPSCALER_LABELS"
                ]
                self.assertEqual(len(findings), 1)
                self.assertEqual(findings[0]["details"]["unreachable"], ["xess"])

    def test_941_flags_dead_split_saves_or_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/saves.rs",
                'pub enum SaveLayout { Legacy }\n'
                'pub fn split_saves() {}\n'
                'pub fn migrate_windows_slots() {}\n'
                'pub fn synced_files() -> Vec<String> { Vec::new() }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("SAVES_DEAD_SPLIT_SAVES_OR_LAYOUT_API", codes)

    def test_941_flags_missing_synced_files_helper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/saves.rs",
                'pub fn migrate_windows_slots() {}\n'
                'pub fn copy_tree() {}\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("SAVES_DEAD_SPLIT_SAVES_OR_LAYOUT_API", codes)

    def test_941_flags_duplicated_copy_tree_and_sync_walk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "app/src/pages_io.rs", 'fn copy_tree() {}\n')
            _write(root, "crates/core/src/backup.rs", 'fn copy_synced() {}\n')
            _write(root, "crates/core/src/update.rs", 'fn count_synced() -> usize { 0 }\n')
            findings = CHECKER.run_audit(root)["findings"]
            dup_findings = [
                f for f in findings if f["code"] == "SAVES_DUPLICATED_COPY_TREE_OR_SYNC_WALK"
            ]
            self.assertEqual(len(dup_findings), 3)

    def test_942_flags_duplicated_device_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands/hub.rs",
                'use uncharted_core::hub;\n'
                'fn device_name() -> String { "dup".to_string() }\n'
                'pub fn pair(raw: &str) { let _ = hub::parse_pairing_code(raw); }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("HUB_DUPLICATED_PAIRING_OR_DEVICE_NAME", codes)

    def test_942_flags_inline_pairing_parser_in_cli_hub(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands/hub.rs",
                'pub fn parse(s: &str) -> bool { s.len() == 6 && s.chars().all(|c| c.is_ascii_digit()) }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("HUB_DUPLICATED_PAIRING_OR_DEVICE_NAME", codes)

    def test_942_flags_duplicated_steam_user_dirs_or_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands.rs",
                'use uncharted_core::{launch::ChildRunner, patches, playtest};\n'
                'pub fn user_dirs() {}\n'
                'pub fn steam_running() -> bool { false }\n'
                'pub fn run() { let _ = ChildRunner; let _ = playtest::run_route(); let _ = patches::load_dir(); }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("STEAM_DUPLICATED_USER_DIRS_OR_RUNNING", codes)

    def test_937_flags_orphaned_run_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands.rs",
                'use uncharted_core::{launch::ChildRunner, patches, playtest, steam};\n'
                'pub fn run() { let _ = ChildRunner; let _ = playtest::Route::from_json("{}"); let _ = patches::load_dir(); let _ = steam::steam_running(); }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("PLAYTEST_ORPHANED_RUN_ROUTE", codes)

    def test_937_flags_duplicated_pad_token_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/playtest.rs",
                'pub const PAD_BUTTON_TOKENS: &[&str] = &["cross"];\n'
                'pub fn run_route() {}\n',
            )
            _write(
                root,
                "crates/runtime/src/pad/read.rs",
                'const NAMES: &[&str] = &["cross"];\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("PLAYTEST_DUPLICATED_PAD_TOKEN_TABLE", codes)

    def test_933_flags_non_streaming_sha256_file(self):
        with self.subTest("multiline"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_repo(root)
                _write(
                    root,
                    "crates/core/src/hub_android.rs",
                    'fn sha256_file(path: &std::path::Path) -> Vec<u8> {\n'
                    '    std::fs::read(path).unwrap_or_default()\n'
                    '}\n',
                )
                codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
                self.assertIn("CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ", codes)
        with self.subTest("single_line"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_repo(root)
                _write(
                    root,
                    "crates/core/src/hub_android.rs",
                    'fn sha256_file(path: &std::path::Path) -> Vec<u8> { std::fs::read(path).unwrap_or_default() }\n',
                )
                codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
                self.assertIn("CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ", codes)

    def test_933_flags_competing_is_sha256_hex(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/game_download.rs",
                'fn is_sha256_hex(s: &str) -> bool { s.len() == 64 }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CORE_DUPLICATED_SHA256_OR_WHOLE_FILE_READ", codes)

    def test_933_flags_duplicated_bbpatch2_or_decode_hex(self):
        with self.subTest("single_line_to_cheats_bin"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_repo(root)
                _write(
                    root,
                    "crates/core/src/cheats.rs",
                    'fn to_cheats_bin() -> Vec<u8> { Vec::new() }\n',
                )
                findings = [
                    f
                    for f in CHECKER.run_audit(root)["findings"]
                    if f["code"] == "CORE_DUPLICATED_BBPATCH2_OR_PATH_SAFETY"
                ]
                self.assertEqual(len(findings), 1)
                self.assertIn("to_cheats_bin", findings[0]["message"])
        with self.subTest("duplicate_decode_hex"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_repo(root)
                _write(
                    root,
                    "crates/core/src/cheats.rs",
                    'use crate::patches;\n'
                    'fn to_cheats_bin() { patches::to_bin_with_base(); }\n'
                    'fn decode_hex(_s: &str) -> Vec<u8> { Vec::new() }\n',
                )
                findings = [
                    f
                    for f in CHECKER.run_audit(root)["findings"]
                    if f["code"] == "CORE_DUPLICATED_BBPATCH2_OR_PATH_SAFETY"
                ]
                self.assertEqual(len(findings), 1)
                self.assertEqual(
                    findings[0]["details"]["files"],
                    ["crates/core/src/cheats.rs", "crates/core/src/patches.rs"],
                )

    def test_931_flags_duplicate_runtime_runner_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands.rs",
                'use uncharted_core::{patches, playtest, steam};\n'
                'pub struct RuntimeRunner;\n'
                'pub fn run() { let _ = playtest::run_route(); let _ = patches::load_dir(); let _ = steam::steam_running(); }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CLI_DUPLICATE_RUNTIME_RUNNER_WRAPPER", codes)

    def test_931_flags_divergent_patches_xml_scanner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/prepare.rs",
                'pub fn is_xml(name: &str) -> bool { name.ends_with(".xml") }\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CLI_DIVERGENT_PATCHES_XML_SCANNER", codes)

    def test_925_flags_local_cx_and_missing_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/setup.rs",
                'pub struct Cx;\n'
                'pub fn run(_cx: &Cx) {}\n',
            )
            _write(
                root,
                "crates/cli/src/main.rs",
                'pub const COMMANDS: &[&str] = &["play"];\n',
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("SETUP_BYPASSES_CTX_WITH_LOCAL_CX", codes)

    def test_925_flags_duplicate_close_steam_or_missing_relay_beside(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "app/src/work.rs", 'fn close_steam() {}\n')
            _write(
                root,
                "crates/cli/src/setup.rs",
                'fn close_steam() {}\n'
                'pub fn run(_ctx: &crate::Ctx) {}\n',
            )
            _write(root, "crates/core/src/relay.rs", 'pub struct DesktopRelay;\n')
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("APP_CLI_DUPLICATED_CLOSE_STEAM_OR_RELAY_BESIDE", codes)


if __name__ == "__main__":
    unittest.main()
