# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave117_119_native_json_pad_and_backup_dedup.py covering live, synthetic, and negative mutation cases.
# How it fits: Verifies every Wave 117-119 audit rule and CLI exit path using pure Python stdlib.
# What to read next: tools/check_wave117_119_native_json_pad_and_backup_dedup.py and docs/wave117-121-native-json-pad-backup-dedup-and-codemap-sync.md.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = ROOT / "tools" / "check_wave117_119_native_json_pad_and_backup_dedup.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("check_wave117_119_tool", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()


def _write_synthetic(base: Path) -> None:
    files = {
        "crates/core/src/language.rs": (
            "pub fn read_existing_json_object(path: &Path) {\n"
            "    let _ = text.strip_prefix('\\u{feff}');\n"
            "    match v { serde_json::Value::Object(map) => Some(map), _ => None }\n"
            "}\n"
            "pub fn write_json_object(path: &Path, map: &Map) {\n"
            "    let _ = \"JSON path has no file name\";\n"
            "    let mut file = OpenOptions::new().write(true).create_new(true).open(&tmp)?;\n"
            "    file.sync_all()?;\n"
            "    std::fs::rename(&tmp, path)\n"
            "    let _ = std::fs::remove_file(&tmp);\n"
            "}\n"
        ),
        "app/src/settings_file.rs": (
            "pub fn read(path: &Path) { uncharted_core::language::read_existing_json_object(path) }\n"
            "pub fn set_extra(path: &Path) {\n"
            "    let _ = io::ErrorKind::InvalidInput;\n"
            "    uncharted_core::language::write_json_object(path, &root)\n"
            "}\n"
        ),
        "crates/core/src/playtest.rs": (
            "pub const PAD_BUTTON_TOKENS: &[&str] = &[];\n"
            "pub const PAD_AXIS_PREFIXES: &[&str] = &[];\n"
            "pub const PAD_MOUSE_PREFIXES: &[&str] = &[];\n"
            "pub fn is_pad_button_token(t: &str) -> bool { false }\n"
            "pub fn parse_pad_axis_token(t: &str) -> Option<(&str, u8)> { None }\n"
            "pub fn parse_pad_mouse_token(t: &str) -> Option<(&str, f32)> {\n"
            "    parsed.is_finite().then_some((prefix, parsed))\n"
            "}\n"
        ),
        "crates/runtime/src/pad/read.rs": (
            "let _ = uncharted_core::playtest::parse_pad_axis_token(token);\n"
            "let _ = uncharted_core::playtest::PAD_AXIS_PREFIXES;\n"
            "let _ = uncharted_core::playtest::parse_pad_mouse_token(token);\n"
            "const PAD_FILE_BUTTON_NAMES: [(&str, u32); 0] = [];\n"
            "#[test] fn pad_file_button_names_match_core_playtest_tokens() {}\n"
        ),
        "crates/runtime/src/pad/hooks.rs": "// SAFETY: live guest pointer.\n",
        "crates/runtime/src/pad/u2sniper.rs": "// SAFETY: mapped image.\n",
        "crates/core/src/backup.rs": (
            "pub fn game_backups_dir(backups_root: &Path, game: Game) -> PathBuf { backups_root.join(game.key()) }\n"
            "pub fn unique_stamp(backups_dir: &Path, base: &str) -> String {\n"
            "    if backups_dir.join(base).symlink_metadata().is_err() { return base.to_owned(); }\n"
            "    base.to_owned()\n"
            "}\n"
            "pub fn unique_update_stamp(backups_dir: &Path, unix_secs: u64) -> String { unique_stamp(backups_dir, \"u\") }\n"
            "#[test] fn unique_stamp_skips_broken_symlink() {}\n"
        ),
        "app/src/pages_io.rs": (
            "pub fn backups_dir(backups: &Path, game: Game) -> PathBuf { backup::game_backups_dir(backups, game) }\n"
            "let stamp = backup::unique_stamp(&dir, &base);\n"
        ),
        "crates/cli/src/commands.rs": (
            "let _ = uncharted_core::backup::unique_update_stamp(backups, secs);\n"
            "let backups = uncharted_core::backup::game_backups_dir(&dirs.backups(), game);\n"
        ),
        "crates/cli/src/commands/hub.rs": (
            "let backups = uncharted_core::backup::game_backups_dir(&dirs.backups(), game);\n"
        ),
    }
    for rel, content in files.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class Wave117To119AuditTests(unittest.TestCase):
    def _with_synthetic(self, fn):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_synthetic(base)
            fn(base)

    def _mutate(self, rel: str, old: str, new: str) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_synthetic(base)
            path = base / rel
            path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            return TOOL.audit(base)

    def _assert_check_fails(self, report: dict[str, object], name: str) -> None:
        self.assertFalse(report["ok"])
        by_name = {c["name"]: c for c in report["checks"]}
        self.assertFalse(by_name[name]["passed"], f"expected {name} to fail")

    def test_01_live_repo_strict_passes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = TOOL.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0, buf.getvalue())

    def test_02_live_repo_json_passes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = TOOL.main(["--root", str(ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(data["check_count"], 9)

    def test_03_synthetic_valid_repo_passes(self):
        def check(base: Path):
            report = TOOL.audit(base)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["check_count"], 9)
        self._with_synthetic(check)

    def test_04_language_missing_bom_strip_fails(self):
        report = self._mutate("crates/core/src/language.rs", "strip_prefix('\\u{feff}')", "trim()")
        self._assert_check_fails(report, "language_read_existing_json_object")

    def test_05_language_missing_read_helper_fails(self):
        report = self._mutate("crates/core/src/language.rs", "pub fn read_existing_json_object(", "fn read_other(")
        self._assert_check_fails(report, "language_read_existing_json_object")

    def test_06_language_missing_create_new_fails(self):
        report = self._mutate("crates/core/src/language.rs", ".create_new(true)", ".create(true)")
        self._assert_check_fails(report, "language_write_json_object_atomic")

    def test_07_language_missing_sync_all_fails(self):
        report = self._mutate("crates/core/src/language.rs", "file.sync_all()?;", "")
        self._assert_check_fails(report, "language_write_json_object_atomic")

    def test_08_language_missing_tmp_cleanup_fails(self):
        report = self._mutate("crates/core/src/language.rs", "std::fs::remove_file(&tmp)", "()")
        self._assert_check_fails(report, "language_write_json_object_atomic")

    def test_09_settings_file_missing_read_delegation_fails(self):
        report = self._mutate("app/src/settings_file.rs", "uncharted_core::language::read_existing_json_object(path)", "Value::Null")
        self._assert_check_fails(report, "settings_file_delegates")

    def test_10_settings_file_missing_write_delegation_fails(self):
        report = self._mutate("app/src/settings_file.rs", "uncharted_core::language::write_json_object(path, &root)", "Ok(())")
        self._assert_check_fails(report, "settings_file_delegates")

    def test_11_settings_file_duplicate_next_tmp_fails(self):
        report = self._mutate("app/src/settings_file.rs", "io::ErrorKind::InvalidInput", "NEXT_TMP; io::ErrorKind::InvalidInput")
        self._assert_check_fails(report, "settings_file_delegates")

    def test_12_settings_file_missing_invalid_input_guard_fails(self):
        report = self._mutate("app/src/settings_file.rs", "io::ErrorKind::InvalidInput", "io::ErrorKind::Other")
        self._assert_check_fails(report, "settings_file_delegates")

    def test_13_playtest_missing_is_finite_fails(self):
        report = self._mutate("crates/core/src/playtest.rs", "parsed.is_finite().then_some((prefix, parsed))", "Some((prefix, parsed))")
        self._assert_check_fails(report, "playtest_exports_pad_helpers")

    def test_14_playtest_private_pad_axis_helper_fails(self):
        report = self._mutate("crates/core/src/playtest.rs", "pub fn parse_pad_axis_token(", "fn parse_pad_axis_token(")
        self._assert_check_fails(report, "playtest_exports_pad_helpers")

    def test_15_pad_read_missing_axis_delegation_fails(self):
        report = self._mutate("crates/runtime/src/pad/read.rs", "uncharted_core::playtest::parse_pad_axis_token(token)", "None")
        self._assert_check_fails(report, "pad_read_delegates_and_parity")

    def test_16_pad_read_adhoc_atoi_fails(self):
        report = self._mutate("crates/runtime/src/pad/read.rs", "PAD_FILE_BUTTON_NAMES", "atoi(value).clamp(0, 255); PAD_FILE_BUTTON_NAMES")
        self._assert_check_fails(report, "pad_read_delegates_and_parity")

    def test_17_pad_read_missing_parity_test_fails(self):
        report = self._mutate("crates/runtime/src/pad/read.rs", "fn pad_file_button_names_match_core_playtest_tokens()", "fn other()")
        self._assert_check_fails(report, "pad_read_delegates_and_parity")

    def test_18_pad_hooks_missing_safety_comment_fails(self):
        report = self._mutate("crates/runtime/src/pad/hooks.rs", "// SAFETY:", "// note:")
        self._assert_check_fails(report, "pad_safety_invariants")

    def test_19_pad_u2sniper_missing_safety_comment_fails(self):
        report = self._mutate("crates/runtime/src/pad/u2sniper.rs", "// SAFETY:", "// note:")
        self._assert_check_fails(report, "pad_safety_invariants")

    def test_20_backup_missing_symlink_metadata_fails(self):
        report = self._mutate("crates/core/src/backup.rs", "symlink_metadata().is_err()", "exists()")
        self._assert_check_fails(report, "backup_shared_helpers")

    def test_21_pages_io_duplicate_unique_stamp_fails(self):
        report = self._mutate("app/src/pages_io.rs", "backup::unique_stamp(&dir, &base);", "fn unique_stamp() {} backup::unique_stamp(&dir, &base);")
        self._assert_check_fails(report, "pages_io_delegates")

    def test_22_commands_missing_unique_update_stamp_fails(self):
        report = self._mutate("crates/cli/src/commands.rs", "uncharted_core::backup::unique_update_stamp(backups, secs)", "String::new()")
        self._assert_check_fails(report, "cli_commands_delegate_backup")

    def test_23_hub_inline_backups_join_fails(self):
        report = self._mutate("crates/cli/src/commands/hub.rs", "uncharted_core::backup::game_backups_dir(&dirs.backups(), game)", 'dirs.data.join("backups").join(game.key())')
        self._assert_check_fails(report, "cli_commands_delegate_backup")

    def test_24_cli_missing_root_exits_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = TOOL.main(["--root", str(ROOT / "does-not-exist-wave117-119")])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
