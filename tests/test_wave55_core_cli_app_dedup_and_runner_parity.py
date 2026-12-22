# Teaching guide — What it does: Verifies Wave 55 Wave 4 core, CLI, and app deduplication, pairing/Steam helpers, playtest pad-token parity, and test fixture hygiene checker.
# How it fits: Pure stdlib unittest suite exercising passing and failing synthetic fixtures for all 9 Wave 4 issues plus CLI --json/--strict output.
# What to read next: tools/check_wave55_core_cli_app_dedup_and_runner_parity.py and docs/wave55-core-cli-dedup-release-gates-and-docs-plan.md.
"""Unit tests for Wave 55 Wave 4 core, CLI, and app deduplication and runner parity checker."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave55_core_cli_app_dedup_and_runner_parity.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave55-core-cli-dedup-release-gates-and-docs-plan.md"

FORBIDDEN_LICENSE_TOKEN = "GPL-" + "3.0"
PAD_TOKENS_RS = (
    '["up", "down", "left", "right", "cross", "circle", "square", "triangle", '
    '"l1", "r1", "l2", "r2", "l3", "r3", "options", "touch"]'
)


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave55_core_cli_app_dedup_and_runner_parity",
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
        "app/src/vm/settings.rs",
        "pub fn bench_from_reports(reports: &[Value]) {\n"
        "    let _ = reports.iter().filter_map(tune::parse_bench);\n"
        "}\n"
        "pub fn upscaler_label(id: &str) -> &'static str {\n"
        '    match id { "fsr3" => "FSR 3", _ => "Off" }\n'
        "}\n",
    )
    _write(
        root,
        "crates/core/src/tune.rs",
        "pub fn parse_bench(v: &Value) -> Option<Bench> {\n"
        "    // validates avg_fps, seconds, frame_ms, vram as finite positive\n"
        "    None\n"
        "}\n"
        "pub fn pick_for(game: &str) -> Settings { Settings::default() }\n"
        'pub fn upscalers() -> &[&str] { &["off", "fsr3"] }\n',
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "pub fn synced_files(game: &str, save_root: &Path) -> Vec<PathBuf> { Vec::new() }\n",
    )
    _write(
        root,
        "crates/core/src/backup.rs",
        "pub fn collect(game: &str, root: &Path) { let _ = synced_files(game, root); }\n",
    )
    _write(
        root,
        "crates/core/src/update.rs",
        "pub fn collect(game: &str, root: &Path) { let _ = synced_files(game, root); }\n",
    )
    _write(
        root,
        "app/src/pages_io.rs",
        "pub fn save_page() { let _ = core::fs::copy_tree(); }\n",
    )
    _write(
        root,
        "crates/core/src/hub.rs",
        "pub fn parse_pairing_code(s: &str) -> Option<String> { None }\n"
        "pub fn device_name(vars: &Vars) -> String {\n"
        "    // BB_DEVICE_NAME, max 64 chars, strip c.is_control()\n"
        '    "desktop".to_string()\n'
        "}\n",
    )
    _write(
        root,
        "crates/cli/src/setup.rs",
        "pub fn dump_folder(vars: &Vars) { let _ = (\"BB_GAME_DIR_U1\", \"BB_GAME_DIR\"); }\n"
        "pub fn run(ctx: &Ctx) { let _ = hub::parse_pairing_code(\"123456\"); }\n",
    )
    _write(
        root,
        "crates/cli/src/commands/hub.rs",
        "pub fn pair_plan(code: &str) { let _ = hub::parse_pairing_code(code); }\n"
        "pub fn pull_plan() {}\n"
        "pub fn install_staged_games() {}\n",
    )
    _write(
        root,
        "crates/core/src/steam.rs",
        "pub fn user_dirs(root: &Path) -> Vec<PathBuf> { Vec::new() }\n"
        "pub fn userdata(os: Os, vars: &Vars) -> Option<PathBuf> {\n"
        "    let _ = (os, vars);\n"
        "    None\n"
        "}\n"
        "pub fn steam_running() -> bool { false }\n"
        "pub fn close_steam() {}\n"
        "pub fn start_steam() {}\n",
    )
    _write(
        root,
        "crates/core/src/playtest.rs",
        f"pub const PAD_TOKENS: &[&str] = &{PAD_TOKENS_RS};\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/read.rs",
        f"pub const PAD_TOKENS: &[&str] = &{PAD_TOKENS_RS};\n",
    )
    _write(
        root,
        "crates/core/src/cheats.rs",
        "pub fn to_cheats_bin() { to_bin_with_base(0); }\n",
    )
    _write(
        root,
        "crates/core/src/patches.rs",
        "pub fn to_patches_bin() { to_bin_with_base(EBOOT_BASE); }\n"
        "pub fn load_dir(dir: &Path) {\n"
        '    let _ = dir.extension().map(|e| e.eq_ignore_ascii_case("xml"));\n'
        "}\n"
        "pub fn read_selection() {}\n",
    )
    _write(
        root,
        "crates/core/src/hub_android.rs",
        "pub fn sha256_file(path: &Path) {\n"
        "    let _ = streaming_sha256(path);\n"
        "}\n",
    )
    _write(
        root,
        "crates/core/src/path_safety.rs",
        'pub const DOS: &[&str] = &["CON", "PRN", "AUX", "NUL"];\n'
        'pub fn check(p: &str) -> bool { !p.contains("..") && !p.ends_with(".part") }\n',
    )
    _write(
        root,
        "crates/core/src/prepare.rs",
        'pub fn locate() { let _ = ("BB_GAME_DIR_U1", "BB_GAME_DIR"); }\n'
        "pub fn compile_patches() { patches::load_dir(Path::new(\".\")); patches::read_selection(); }\n",
    )
    _write(
        root,
        "crates/core/src/link.rs",
        "// uses shared elf_self helper\n"
        "pub const TAGS: &[&str] = &[\"PT_DYNAMIC\", \"PT_SCE_DYNLIBDATA\", \"DT_SCE_JMPREL\", \"DT_SCE_RELA\"];\n",
    )
    _write(
        root,
        "app/src/load.rs",
        'pub fn game_dir() { let _ = ("BB_GAME_DIR_U1", "BB_GAME_DIR"); }\n',
    )
    _write(
        root,
        "crates/core/src/games.rs",
        'pub const G: &[(&str, &str)] = &[("u1", "u1.bin"), ("u2", "u2.bin"), ("u3", "u3.bin")];\n',
    )
    _write(
        root,
        "android/apk/src/game.rs",
        'pub const G: &[(&str, &str)] = &[("u1", "u1.bin"), ("u2", "u2.bin"), ("u3", "u3.bin")];\n',
    )
    _write(
        root,
        "crates/cli/src/main.rs",
        'const COMMANDS: &[&str] = &["prepare", "steam-add", "relay", "playtest"];\n',
    )
    _write(
        root,
        "crates/core/src/relay.rs",
        "pub struct DesktopRelay;\n"
        "impl DesktopRelay { pub fn beside(exe: &Path) -> Option<Self> { let _ = exe; None } }\n",
    )
    _write(
        root,
        "crates/core/src/nextcloud.rs",
        "pub fn validate(s: &str) -> bool { !s.is_empty() && !s.chars().any(|c| c.is_control()) }\n",
    )
    _write(
        root,
        "crates/cli/tests/cli.rs",
        "// uses shared test_support::TempDir\n"
        'fn test_prepare() { assert_eq!(code, 0); }\n',
    )
    _write(
        root,
        "crates/cli/tests/hub_loopback.rs",
        "// uses shared test_support::TempDir\n",
    )


class Wave55CoreCliAppDedupAndRunnerParityTests(unittest.TestCase):
    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 55)
        self.assertEqual(CHECKER.ISSUES, [943, 941, 942, 937, 933, 938, 931, 925, 932])
        self.assertEqual(len(CHECKER.EXPECTED_PAD_TOKENS), 16)
        src = CHECKER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", src)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, src)
        if PLAN_DOC_PATH.is_file():
            doc = PLAN_DOC_PATH.read_text(encoding="utf-8")
            self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, doc)
            for issue_num in CHECKER.ISSUES:
                self.assertIn(f"#{issue_num}", doc)

    def test_clean_repo_passes_all_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            report = CHECKER.audit_repo(root)
            self.assertTrue(report["ok"], report["findings"])
            self.assertEqual(report["finding_count"], 0)

    def test_943_settings_raw_avg_fps_and_bypass_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "app/src/vm/settings.rs",
                'pub fn bench_from_reports(r: &Value) { let _ = r["avg_fps"].as_f64(); }\n',
            )
            codes = {f["code"] for f in CHECKER.audit_tune_bench_settings_dedup(root)}
            self.assertIn("SETTINGS_BENCH_BYPASSES_PARSE_BENCH", codes)
            self.assertIn("SETTINGS_RAW_UNVALIDATED_AVG_FPS", codes)

    def test_943_dead_tune_helpers_and_unreachable_upscaler_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/tune.rs",
                "pub fn bench_from() {}\npub fn cards_from() {}\npub fn pick() {}\n"
                'pub fn upscalers() -> &[&str] { &["off", "fsr3"] }\n',
            )
            _write(
                root,
                "app/src/vm/settings.rs",
                "pub fn upscaler_label(id: &str) -> &'static str {\n"
                '    match id { "fsr411" => "FSR 4", "xess" => "XeSS", _ => "Off" }\n'
                "}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_tune_bench_settings_dedup(root)}
            self.assertIn("TUNE_DEAD_LEGACY_HELPER", codes)
            self.assertIn("TUNE_PICK_FOR_MISSING", codes)
            self.assertIn("TUNE_UNREACHABLE_UPSCALER_LABEL", codes)

    def test_941_retired_saves_api_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/saves.rs",
                "pub enum SaveLayout { Flat }\npub fn split_saves() {}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_saves_synced_walk_and_copy_tree_dedup(root)}
            self.assertIn("SAVES_RETIRED_PUBLIC_API_PRESENT", codes)

    def test_941_duplicate_synced_walk_and_private_copy_tree_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/backup.rs",
                "fn walk(p: &Path) { for _ in std::fs::read_dir(p) { let _ = saves::is_synced(); } }\n",
            )
            _write(
                root,
                "app/src/pages_io.rs",
                "fn copy_tree(src: &Path, dst: &Path) {}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_saves_synced_walk_and_copy_tree_dedup(root)}
            self.assertIn("SAVES_DUPLICATE_SYNCED_WALK", codes)
            self.assertIn("APP_PRIVATE_COPY_TREE_DUPLICATE", codes)

    def test_942_duplicate_pairing_parser_and_unsanitized_device_name_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/hub.rs", "pub fn device_name() -> String { String::new() }\n")
            _write(root, "crates/cli/src/setup.rs", "fn pairing_code(s: &str) -> Option<String> { None }\n")
            _write(root, "crates/cli/src/commands/hub.rs", "fn pair_plan(s: &str) {}\n")
            codes = {f["code"] for f in CHECKER.audit_pairing_code_hub_and_steam_dedup(root)}
            self.assertIn("HUB_PARSE_PAIRING_CODE_MISSING", codes)
            self.assertIn("HUB_DEVICE_NAME_UNSANITIZED", codes)
            self.assertIn("DUPLICATE_PAIRING_CODE_PARSER", codes)

    def test_942_cfg_split_pull_plan_and_os_current_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands/hub.rs",
                '#[cfg(feature = "hub")]\npub fn pull_plan() {}\n'
                '#[cfg(not(feature = "hub"))]\npub fn pull_plan() {}\n',
            )
            _write(
                root,
                "crates/core/src/steam.rs",
                "pub fn user_dirs() {}\n"
                "pub fn userdata() {\n    let _ = Os::current();\n}\n"
                "pub fn steam_running() {}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_pairing_code_hub_and_steam_dedup(root)}
            self.assertIn("HUB_CFG_SPLIT_DUPLICATE_PULL_PLAN", codes)
            self.assertIn("STEAM_USERDATA_IGNORES_CTX_OS", codes)

    def test_937_pad_token_mismatch_and_dead_run_route_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/playtest.rs",
                'pub const PAD_TOKENS: &[&str] = &["up", "down", "left", "right", "cross", "circle", "square", "triangle"];\n'
                "pub trait PlaytestHost {}\npub fn run_route() {}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_playtest_runner_and_pad_tokens(root)}
            self.assertIn("PLAYTEST_PAD_TOKENS_INCOMPLETE", codes)
            self.assertIn("PLAYTEST_PAD_TOKEN_MISMATCH", codes)
            self.assertIn("PLAYTEST_DEAD_RUN_ROUTE_API", codes)

    def test_933_bbpatch2_and_whole_file_sha256_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/cheats.rs", "pub fn to_cheats_bin() {}\n")
            _write(
                root,
                "crates/core/src/hub_android.rs",
                "pub fn sha256_file(p: &Path) {\n    let _ = std::fs::read(p);\n}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_core_hash_bbpatch2_and_path_safety_dedup(root)}
            self.assertIn("BBPATCH2_TO_BIN_WITH_BASE_MISSING", codes)
            self.assertIn("SHA256_WHOLE_FILE_READ", codes)

    def test_933_duplicate_hex_helpers_and_missing_path_safety_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/bundle.rs", "fn is_sha256_hex(s: &str) -> bool { true }\n")
            _write(root, "crates/core/src/game_download.rs", "fn is_sha256_hex(s: &str) -> bool { true }\n")
            (root / "crates/core/src/path_safety.rs").unlink()
            codes = {f["code"] for f in CHECKER.audit_core_hash_bbpatch2_and_path_safety_dedup(root)}
            self.assertIn("CORE_DUPLICATE_HEX_HELPER", codes)
            self.assertIn("CORE_UNIFIED_PATH_SAFETY_MISSING", codes)

    def test_938_game_dir_env_and_identity_mismatch_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "app/src/load.rs", 'pub fn game_dir() { let _ = "BB_GAME_DIR"; }\n')
            _write(
                root,
                "android/apk/src/game.rs",
                'pub const G: &[(&str, &str)] = &[("u1", "wrong.bin"), ("u2", "u2.bin"), ("u3", "u3.bin")];\n',
            )
            codes = {f["code"] for f in CHECKER.audit_prepare_game_dir_metadata_and_elf_self_dedup(root)}
            self.assertIn("GAME_DIR_MISSING_PER_GAME_ENV", codes)
            self.assertIn("GAME_IDENTITY_PARITY_MISMATCH", codes)

    def test_938_duplicate_sce_parser_and_dead_eboot_segments_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/prepare.rs",
                "pub const T: &[&str] = &[\"PT_DYNAMIC\", \"PT_SCE_DYNLIBDATA\", \"DT_SCE_JMPREL\"];\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "pub fn to_patches_bin() { to_bin_with_base(EBOOT_BASE); }\n"
                "pub fn eboot_segments() {}\n",
            )
            codes = {f["code"] for f in CHECKER.audit_prepare_game_dir_metadata_and_elf_self_dedup(root)}
            self.assertIn("DUPLICATE_SCE_DYNAMIC_TABLE_PARSING", codes)
            self.assertIn("PATCHES_DEAD_EBOOT_SEGMENTS", codes)

    def test_931_runtime_runner_and_unshared_patches_xml_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/cli/src/runner.rs", "struct RuntimeRunner;\n")
            _write(root, "crates/core/src/patches.rs", "pub fn other() {}\n")
            _write(root, "crates/core/src/prepare.rs", "pub fn compile_patches() {}\n")
            codes = {f["code"] for f in CHECKER.audit_cli_child_runner_and_patches_xml_dedup(root)}
            self.assertIn("CLI_DUPLICATE_RUNTIME_RUNNER", codes)
            self.assertIn("PATCHES_LOAD_DIR_MISSING", codes)
            self.assertIn("PATCHES_XML_CASE_SENSITIVE", codes)
            self.assertIn("PREPARE_COMPILE_PATCHES_NOT_SHARED", codes)

    def test_925_standalone_cx_missing_relay_and_stale_comments_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/setup.rs",
                "struct Cx;\n// waiting for save-relay\n",
            )
            _write(root, "crates/cli/src/main.rs", 'const COMMANDS: &[&str] = &["prepare"];\n')
            _write(root, "app/src/pages.rs", "// Continue texts are English\n")
            codes = {f["code"] for f in CHECKER.audit_setup_ctx_relay_steam_and_app_cleanup(root)}
            self.assertIn("SETUP_STANDALONE_CX_BYPASS", codes)
            self.assertIn("CLI_COMMANDS_MISSING_RELAY", codes)
            self.assertIn("STALE_SAVE_RELAY_COMMENT", codes)
            self.assertIn("STALE_CONTINUE_TEXTS_COMMENT", codes)

    def test_925_missing_helpers_and_duplicate_temp_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/relay.rs", "pub struct DesktopRelay;\n")
            _write(root, "crates/core/src/steam.rs", "pub fn user_dirs() {}\n")
            _write(root, "crates/core/src/nextcloud.rs", "pub fn validate(s: &str) -> bool { true }\n")
            _write(root, "app/src/a.rs", "struct Temp;\n")
            _write(root, "app/src/b.rs", "struct Temp;\n")
            codes = {f["code"] for f in CHECKER.audit_setup_ctx_relay_steam_and_app_cleanup(root)}
            self.assertIn("DESKTOP_RELAY_BESIDE_MISSING", codes)
            self.assertIn("STEAM_LIFECYCLE_HELPER_MISSING", codes)
            self.assertIn("NEXTCLOUD_VALIDATION_MISSING", codes)
            self.assertIn("APP_DUPLICATE_TEMP_TEST_HELPER", codes)

    def test_932_duplicate_tempdir_and_stale_not_built_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/tests/cli.rs",
                "struct TempDir;\n"
                'fn test_prepare() { assert_eq!(code, NOT_BUILT); }\n',
            )
            _write(root, "crates/cli/tests/hub_loopback.rs", "struct TempDir;\n")
            codes = {f["code"] for f in CHECKER.audit_cli_test_fixtures_and_not_built_assertions(root)}
            self.assertIn("CLI_DUPLICATE_TEMPDIR_FIXTURE", codes)
            self.assertIn("CLI_STALE_NOT_BUILT_ASSERTION", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["finding_count"], 0)

            _write(root, "crates/cli/src/main.rs", 'const COMMANDS: &[&str] = &["prepare"];\n')
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_non_strict = CHECKER.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)
            payload2 = json.loads(buf2.getvalue())
            self.assertFalse(payload2["ok"])

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_strict = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
