# Teaching guide — What it does: Unit tests for tools/check_core_saves_hub_playtest_and_hash_dedup.py (#941, #942, #937, #933).
# How it fits: Exercises compare_pad_token_sets, live staging root report mode, defective synthetic trees, and clean synthetic trees in-process.
# What to read next: tools/check_core_saves_hub_playtest_and_hash_dedup.py.
"""In-process unit tests for check_core_saves_hub_playtest_and_hash_dedup."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_core_saves_hub_playtest_and_hash_dedup.py"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_core_saves_hub_playtest_and_hash_dedup", TOOL_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel_path: str, content: str) -> None:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _all_codes(report: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


class TestCoreSavesHubPlaytestAndHashDedup(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_json(self, argv: list[str]) -> tuple[int, dict[str, Any]]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.checker.main(argv)
        return rc, json.loads(buf.getvalue())

    def test_compare_pad_token_sets(self) -> None:
        same = self.checker.compare_pad_token_sets(
            ["CROSS", "CIRCLE", "L1"],
            ["L1", "CROSS", "CIRCLE"],
        )
        self.assertTrue(same["in_sync"])
        self.assertEqual(same["only_in_core"], [])
        self.assertEqual(same["only_in_runtime"], [])

        diff = self.checker.compare_pad_token_sets(
            ["CROSS", "SQUARE", "TRIANGLE"],
            ["CROSS", "CIRCLE", "TRIANGLE"],
        )
        self.assertFalse(diff["in_sync"])
        self.assertEqual(diff["only_in_core"], ["SQUARE"])
        self.assertEqual(diff["only_in_runtime"], ["CIRCLE"])

    def test_live_staging_root_report_mode(self) -> None:
        rc, report = self._run_json(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["wave"], 50)
        self.assertEqual(report["issues"], [941, 942, 937, 933])
        self.assertEqual(len(report["checks"]), 4)

    def test_defective_synthetic_tree_triggers_all_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/core/src/saves.rs",
                "pub enum SaveLayout { Flat }\npub fn split_saves() {}\n",
            )
            _write(root, "crates/core/src/backup.rs", "fn copy_synced() {}\n")
            _write(root, "crates/core/src/update.rs", "fn count_synced() {}\n")
            _write(root, "app/src/pages_io.rs", "fn copy_tree() {}\n")

            _write(root, "crates/core/src/setup.rs", "pub fn pairing_code() {}\n")
            _write(root, "crates/core/src/hub.rs", "pub fn parse_pairing_code() {}\n")
            _write(
                root,
                "crates/cli/src/commands/hub.rs",
                "fn device_name() -> &'static str { \"host\" }\n",
            )
            _write(
                root,
                "crates/cli/src/commands.rs",
                "pub fn steam_running() -> bool { false }\npub fn user_dirs() {}\n",
            )

            _write(
                root,
                "crates/core/src/playtest.rs",
                (
                    'const PAD_BUTTON_TOKENS: &[&str] = &["CROSS", "SQUARE"];\n'
                    "pub fn run_route() {}\n"
                ),
            )
            _write(
                root,
                "crates/runtime/src/pad/read.rs",
                'const NAMES: &[&str] = &["CROSS", "CIRCLE"];\n',
            )

            _write(
                root,
                "crates/core/src/cheats.rs",
                "pub fn to_cheats_bin() {}\nfn is_sha256_hex(_s: &str) -> bool { true }\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "pub fn to_patches_bin() {}\nfn is_sha256_hex(_s: &str) -> bool { true }\n",
            )
            _write(
                root,
                "crates/core/src/hub_android.rs",
                "fn sha256_file(p: &str) { let _ = std::fs::read(p); }\n",
            )

            rc_report, report = self._run_json(["--root", str(root), "--json"])
            self.assertEqual(rc_report, 0)
            self.assertFalse(report["ok"])
            expected = {
                "unused_split_saves_or_save_layout_941",
                "duplicated_synced_walk_backup_update_941",
                "duplicated_private_copy_tree_in_app_941",
                "duplicated_pairing_code_parsers_942",
                "unsanitized_cli_hub_device_name_942",
                "duplicated_cli_steam_helpers_942",
                "unused_playtest_run_route_937",
                "duplicated_pad_button_tokens_table_937",
                "duplicated_bbpatch2_serializer_933",
                "duplicated_is_sha256_hex_helpers_933",
                "non_streaming_fs_read_in_hub_android_933",
            }
            self.assertEqual(_all_codes(report), expected)

            rc_strict, strict_report = self._run_json(
                ["--root", str(root), "--json", "--strict"]
            )
            self.assertEqual(rc_strict, 1)
            self.assertEqual(strict_report["finding_count"], len(expected))

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/core/src/saves.rs", "pub fn synced_files() {}\n")
            _write(root, "crates/core/src/backup.rs", "fn copy_synced() {}\n")
            _write(root, "crates/core/src/update.rs", "fn count_synced() {}\n")
            _write(root, "app/src/pages_io.rs", "pub fn refresh() {}\n")

            _write(
                root,
                "crates/core/src/setup.rs",
                "pub fn pairing_code() {}\npub fn device_name() {}\n",
            )
            _write(root, "crates/core/src/hub.rs", "pub fn connect() {}\n")
            _write(
                root,
                "crates/cli/src/commands/hub.rs",
                "fn name() { uncharted_core::setup::device_name(); }\n",
            )
            _write(
                root,
                "crates/cli/src/commands.rs",
                "pub fn run() { uncharted_core::playtest::run_route(); }\n",
            )

            _write(
                root,
                "crates/core/src/playtest.rs",
                (
                    'pub const PAD_BUTTON_TOKENS: &[&str] = &["CROSS", "CIRCLE"];\n'
                    "pub fn run_route() {}\n"
                ),
            )
            _write(
                root,
                "crates/runtime/src/pad/read.rs",
                "use uncharted_core::playtest::PAD_BUTTON_TOKENS;\n",
            )

            _write(
                root,
                "crates/core/src/cheats.rs",
                "pub fn to_cheats_bin() { to_bin_with_base(); }\npub fn to_bin_with_base() {}\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "pub fn to_patches_bin() { to_bin_with_base(); }\n",
            )
            _write(
                root,
                "crates/core/src/bundle.rs",
                "pub fn is_sha256_hex(_s: &str) -> bool { true }\n",
            )
            _write(
                root,
                "crates/core/src/game_download.rs",
                "pub fn sha256_file(_p: &str) {}\n",
            )
            _write(
                root,
                "crates/core/src/hub_android.rs",
                "fn sha256_file(p: &str) { crate::game_download::sha256_file(p); }\n",
            )

            rc, report = self._run_json(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertEqual(report["finding_count"], 0)
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
