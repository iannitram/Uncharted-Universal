# Teaching guide — What it does: Unit tests for the Wave 63 Wave 5 auditor (24 tests, stdlib only, in-process CLI).
# How it fits: Verifies clean fixtures, targeted failure modes for #943/#941/#942/#937/#933/#931/#925, hygiene gates, Rust lifetimes, and CLI flags.
# What to read next: tools/check_wave63_core_tune_saves_hub_playtest_hash_and_cli_dedup.py.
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
AUDITOR_PATH = TOOLS_DIR / "check_wave63_core_tune_saves_hub_playtest_hash_and_cli_dedup.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave63_wave5", AUDITOR_PATH)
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
        "crates/core/src/tune.rs",
        'pub fn parse_bench() {}\npub fn pick_for() {}\npub fn upscalers() -> [&\'static str; 1] { ["fsr"] }\n',
    )
    _write(
        root,
        "app/src/vm/settings.rs",
        'pub fn load() { let _ = tune::parse_bench(); }\npub fn upscaler_label(k: &str) -> &str { match k { "fsr" => "FSR", _ => "Off" } }\n',
    )
    _write(
        root,
        "crates/core/src/saves.rs",
        "pub fn synced_files() {}\npub fn copy_tree() {}\n",
    )
    _write(root, "crates/core/src/backup.rs", "pub fn run() { saves::copy_tree(); }\n")
    _write(root, "crates/core/src/update.rs", "pub fn run() { saves::synced_files(); }\n")
    _write(root, "app/src/pages_io.rs", "pub fn run() { saves::copy_tree(); }\n")
    _write(root, "crates/core/src/hub.rs", "pub fn parse_pairing_code(_s: &str) -> Option<String> { None }\n")
    _write(root, "crates/core/src/setup.rs", "pub fn run() {}\n")
    _write(root, "crates/cli/src/commands/hub.rs", "pub fn pair(s: &str) { let _ = hub::parse_pairing_code(s); }\n")
    _write(
        root,
        "crates/cli/src/commands.rs",
        "pub fn playtest() { playtest::run_route(); }\npub fn launch() { let _ = ChildRunner; }\n",
    )
    _write(
        root,
        "crates/core/src/playtest.rs",
        "pub const PAD_BUTTON_TOKENS: &[&str] = &[];\npub fn run_route() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/read.rs",
        "pub fn shared_pad_tokens() {}\n",
    )
    _write(
        root,
        "crates/core/src/patches.rs",
        "pub fn to_bin_with_base() {}\npub fn to_cheats_bin() {}\npub fn to_patches_bin() {}\npub fn is_sha256_hex() {}\npub fn decode_hex() {}\npub fn regular_file_in_tree() {}\n",
    )
    _write(
        root,
        "crates/core/src/hub_android.rs",
        "pub fn sha256_file() { let mut hasher = Sha256::new(); let _ = &mut hasher; }\n",
    )
    _write(
        root,
        "crates/core/src/prepare.rs",
        'pub fn scan(name: &str) -> bool { name.to_ascii_lowercase().ends_with(".xml") && name.eq_ignore_ascii_case("a.xml") }\n',
    )
    _write(root, "crates/cli/src/setup.rs", "pub fn run(ctx: &Ctx) { let _ = ctx; }\n")
    _write(root, "crates/core/src/relay.rs", "impl DesktopRelay { pub fn beside() {} }\n")
    _write(root, "app/src/work.rs", "pub fn run() {}\n")
    _write(root, "app/src/settings_file.rs", "pub fn load() {}\n")


class Wave63Wave5AuditorTests(unittest.TestCase):
    def _run_in_temp(self, mutate=None, issue_filter=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            if mutate is not None:
                mutate(root)
            return AUDITOR.run_audit(root, issue_filter=issue_filter)

    def test_clean_repo_passes_with_zero_findings(self) -> None:
        self.assertEqual(self._run_in_temp(), [])

    def test_943_unused_legacy_tune_apis_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/core/src/tune.rs",
                "pub fn bench_from() {}\npub fn cards_from() {}\npub fn pick() {}\n",
            ),
            issue_filter={943},
        )
        self.assertIn("TUNE_UNUSED_LEGACY_API", {f.code for f in findings})

    def test_943_raw_bench_parse_and_missing_parse_bench(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "app/src/vm/settings.rs", 'let fps = r["avg_fps"].as_f64();\n'),
            issue_filter={943},
        )
        codes = {f.code for f in findings}
        self.assertIn("SETTINGS_RAW_BENCH_PARSE", codes)
        self.assertIn("SETTINGS_MISSING_PARSE_BENCH", codes)

    def test_943_unreachable_upscaler_labels_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "app/src/vm/settings.rs",
                'pub fn load() { tune::parse_bench(); let _ = ("fsr411", "xess"); }\n',
            ),
            issue_filter={943},
        )
        self.assertIn("SETTINGS_UNREACHABLE_UPSCALER_LABEL", {f.code for f in findings})

    def test_941_unused_saves_legacy_apis_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/core/src/saves.rs",
                "pub enum SaveLayout {}\npub fn split_saves() {}\npub fn synced_files() {}\npub fn copy_tree() {}\n",
            ),
            issue_filter={941},
        )
        self.assertIn("SAVES_UNUSED_LEGACY_API", {f.code for f in findings})

    def test_941_missing_shared_saves_helpers_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/core/src/saves.rs", "pub fn other() {}\n"),
            issue_filter={941},
        )
        self.assertIn("SAVES_SHARED_HELPERS_MISSING", {f.code for f in findings})

    def test_941_duplicate_copy_tree_helper_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/core/src/backup.rs", "fn copy_synced() {}\n"),
            issue_filter={941},
        )
        self.assertIn("DUPLICATE_COPY_TREE_HELPER", {f.code for f in findings})

    def test_942_setup_duplicate_pairing_code_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/core/src/setup.rs", "pub fn pairing_code() {}\n"),
            issue_filter={942},
        )
        self.assertIn("SETUP_DUPLICATE_PAIRING_CODE", {f.code for f in findings})

    def test_942_cli_hub_inline_pairing_and_device_name(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/cli/src/commands/hub.rs",
                "fn check(c: char) -> bool { c.is_ascii_digit() }\nfn device_name() {}\n",
            ),
            issue_filter={942},
        )
        codes = {f.code for f in findings}
        self.assertIn("CLI_HUB_INLINE_PAIRING_PARSE", codes)
        self.assertIn("CLI_HUB_DUPLICATE_DEVICE_NAME", codes)

    def test_942_cli_duplicate_steam_helpers_and_os_bypass(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/cli/src/commands.rs",
                "fn steam_running() {}\nfn user_dirs() { let _ = Os::current(); }\n",
            ),
            issue_filter={942},
        )
        codes = {f.code for f in findings}
        self.assertIn("CLI_DUPLICATE_STEAM_HELPERS", codes)
        self.assertIn("CLI_BYPASSES_CTX_OS", codes)

    def test_937_duplicated_pad_token_tables_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/runtime/src/pad/read.rs", "const NAMES: &[&str] = &[];\n"),
            issue_filter={937},
        )
        self.assertIn("PAD_TOKEN_TABLE_DUPLICATED", {f.code for f in findings})

    def test_937_playtest_run_route_unwired_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/cli/src/commands.rs", "pub fn playtest() {}\n"),
            issue_filter={937},
        )
        self.assertIn("PLAYTEST_RUN_ROUTE_UNWIRED", {f.code for f in findings})

    def test_933_duplicate_bin_serializer_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/core/src/patches.rs",
                "pub fn to_cheats_bin() {}\npub fn to_patches_bin() {}\n",
            ),
            issue_filter={933},
        )
        self.assertIn("CORE_PATCH_DUPLICATE_BIN_SERIALIZER", {f.code for f in findings})

    def test_933_hub_android_non_streaming_sha256_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/core/src/hub_android.rs",
                "fn sha256_file(p: &Path) { let _ = std::fs::read(p); }\n",
            ),
            issue_filter={933},
        )
        self.assertIn("HUB_ANDROID_NON_STREAMING_SHA256", {f.code for f in findings})

    def test_933_duplicate_hex_and_path_safety_helpers(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/core/src/hub.rs",
                "fn is_sha256_hex() {}\nfn regular_file_in_tree() {}\n",
            ),
            issue_filter={933},
        )
        codes = {f.code for f in findings}
        self.assertIn("CORE_DUPLICATE_HEX_HELPER", codes)
        self.assertIn("CORE_DUPLICATE_PATH_SAFETY", codes)

    def test_931_cli_duplicate_runtime_runner_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/cli/src/commands.rs", "struct RuntimeRunner;\n"),
            issue_filter={931},
        )
        self.assertIn("CLI_DUPLICATE_RUNTIME_RUNNER", {f.code for f in findings})

    def test_931_duplicate_read_selection_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/cli/src/commands.rs", "fn read_selection() {}\n"),
            issue_filter={931},
        )
        self.assertIn("PATCHES_DUPLICATE_READ_SELECTION", {f.code for f in findings})

    def test_931_case_sensitive_xml_scan_warning(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/core/src/prepare.rs", 'let ok = name.ends_with(".xml");\n'),
            issue_filter={931},
        )
        self.assertIn("PATCHES_CASE_SENSITIVE_XML_SCAN", {f.code for f in findings})

    def test_925_cli_setup_standalone_cx_flagged(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/cli/src/setup.rs", "pub struct Cx<'a> { pub s: &'a str }\n"),
            issue_filter={925},
        )
        self.assertIn("CLI_SETUP_STANDALONE_CX", {f.code for f in findings})

    def test_925_relay_missing_desktop_beside_warning(self) -> None:
        findings = self._run_in_temp(
            lambda r: _write(r, "crates/core/src/relay.rs", "impl DesktopRelay {}\n"),
            issue_filter={925},
        )
        self.assertIn("RELAY_MISSING_DESKTOP_BESIDE", {f.code for f in findings})

    def test_925_app_duplicate_temp_and_stale_comment(self) -> None:
        def mutate(r: Path) -> None:
            _write(r, "app/src/work.rs", "struct Temp;\n// save-relay not in the build yet\n")

        codes = {f.code for f in self._run_in_temp(mutate, issue_filter={925})}
        self.assertIn("APP_DUPLICATE_TEMP_HELPER", codes)
        self.assertIn("APP_STALE_SAVE_RELAY_COMMENT", codes)

    def test_hygiene_flags_title_id_dump_root_and_license(self) -> None:
        bad_id = "CU" + "SA" + "00001"
        bad_root = "dvdroot_" + "ps4"
        bad_lic = "AG" + "PL"
        findings = self._run_in_temp(
            lambda r: _write(
                r,
                "crates/core/src/tune.rs",
                f"// {bad_id} {bad_root} {bad_lic}\npub fn parse_bench() {{}}\n",
            ),
            issue_filter={943},
        )
        codes = {f.code for f in findings}
        self.assertIn("HYGIENE_TITLE_ID", codes)
        self.assertIn("HYGIENE_LEGACY_DUMP_ROOT", codes)
        self.assertIn("HYGIENE_FORBIDDEN_LICENSE", codes)

    def test_rust_lifetime_safe_cx_struct_detection(self) -> None:
        src = "pub struct Cx<'a> { pub name: &'a str, pub brace: char } fn f() { let _ = '}'; }"
        cleaned = AUDITOR._strip_rust_or_cpp_comments_and_strings(src)
        self.assertIn("'a", cleaned)
        self.assertIn("pub struct Cx", cleaned)

    def test_cli_issue_filter_unknown_exit2_json_and_strict_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--issue", "4242"])
            self.assertEqual(rc, 2)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["finding_count"], 0)
            self.assertEqual(payload["issues"], list(AUDITOR.ISSUES))

            _write(root, "crates/core/src/relay.rs", "impl DesktopRelay {}\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_relaxed = AUDITOR.main(["--repo-root", str(root), "--issue", "925", "--json"])
            self.assertEqual(rc_relaxed, 0)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_strict = AUDITOR.main(["--repo-root", str(root), "--issue", "925", "--strict-warnings"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
