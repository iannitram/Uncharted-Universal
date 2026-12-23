# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Runs 24 unit tests against check_wave107_109_runtime_display_and_core_cli_dedup.py.
# How it fits: Covers live repo pass, synthetic negative mutations for every check, and CLI flags (--strict, --json).
# What to read next: tools/check_wave107_109_runtime_display_and_core_cli_dedup.py and docs/wave107-111-native-display-core-dedup-and-codemap-sync.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_wave107_109_runtime_display_and_core_cli_dedup.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave107_109", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

VALID_FILES = {
    "crates/runtime/src/display.rs": (
        "uncharted_core::aspect::resize_needs_restart(startup, current)\n"
        "pub fn from_first_extent(debounce_ms: u64) -> Self {}\n"
        "pub fn observe_extent(&mut self, current: (u32, u32), now_ms: u64) -> ResizeState {}\n"
        "pub fn startup_size(&self) -> (u32, u32) {}\n"
        "if now_ms < since_ms || now_ms - since_ms < self.debounce_ms {}\n"
        "render_size::parse_resolution(&size, render_size::ParseMode::Extent)\n"
    ),
    "crates/core/src/prepare.rs": (
        "pub fn env_dump_folder() {}\n"
        "let _ = env_dump_folder(game, env);\n"
    ),
    "crates/core/src/setup.rs": "prepare::env_dump_folder(game, env)\n",
    "crates/core/src/launch.rs": (
        "pub fn build_command() {}\n"
        "if !host.is_empty() { crate::host_env::apply_to_command(&mut command, host); }\n"
        "Self::build_command(&self.program, args, &child_env, false, &[])\n"
    ),
    "crates/cli/src/commands.rs": (
        "pub const COLLECTION_TITLE: &str = uncharted_core::setup::SHORTCUT_NAME;\n"
        "pub const FLEET_FILE: &str = uncharted_core::setup::FLEET_FILE;\n"
        "ChildRunner::build_command()\n"
    ),
    "crates/core/src/game_download.rs": "pub(crate) fn sha256_bytes_hex(bytes: &[u8]) -> String {}\n",
    "crates/core/src/bundle.rs": "crate::game_download::sha256_bytes_hex(bytes)\n",
    "crates/core/src/patches.rs": (
        "pub fn encode_bbpatch2(base: u64, writes: &[ByteWrite]) -> Vec<u8> {}\n"
        "encode_bbpatch2(EBOOT_BASE, writes)\n"
    ),
    "crates/core/src/cheats.rs": "encode_bbpatch2(0, writes)\n",
    "crates/core/src/render_size.rs": "crate::patches::encode_bbpatch2(0, &writes)\n",
}


def _make_repo(tmpdir: str, overrides: dict[str, str] | None = None, drop: set[str] | None = None) -> Path:
    root = Path(tmpdir)
    data = dict(VALID_FILES)
    if overrides:
        data.update(overrides)
    for rel, content in data.items():
        if drop and rel in drop:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


class Wave107To109AuditorTests(unittest.TestCase):
    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS (9/9 checks)", buf.getvalue())

    def test_02_live_repo_json_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["passed"], 9)
        self.assertEqual(payload["total"], 9)

    def test_03_synthetic_valid_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = AUDITOR.run_audit(_make_repo(td))
            self.assertTrue(report["clean"])

    def test_04_display_missing_aspect_delegation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/runtime/src/display.rs": VALID_FILES["crates/runtime/src/display.rs"].replace("uncharted_core::aspect::resize_needs_restart(startup, current)", "")})
            self.assertFalse(AUDITOR._check_display_resize_dedup(root)[0])

    def test_05_display_duplicated_threshold_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/runtime/src/display.rs": VALID_FILES["crates/runtime/src/display.rs"] + "startup.0.abs_diff(current.0) > 16\n"})
            self.assertFalse(AUDITOR._check_display_resize_dedup(root)[0])

    def test_06_display_missing_parse_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/runtime/src/display.rs": VALID_FILES["crates/runtime/src/display.rs"].replace("render_size::parse_resolution(&size, render_size::ParseMode::Extent)", "")})
            self.assertFalse(AUDITOR._check_display_parse_resolution(root)[0])

    def test_07_display_adhoc_split_once_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/runtime/src/display.rs": VALID_FILES["crates/runtime/src/display.rs"] + "size.split_once('x')\n"})
            self.assertFalse(AUDITOR._check_display_parse_resolution(root)[0])

    def test_08_display_missing_observe_extent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/runtime/src/display.rs": VALID_FILES["crates/runtime/src/display.rs"].replace("observe_extent", "observe_other")})
            self.assertFalse(AUDITOR._check_display_observe_extent(root)[0])

    def test_09_display_missing_monotonic_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/runtime/src/display.rs": VALID_FILES["crates/runtime/src/display.rs"].replace("now_ms < since_ms || ", "")})
            self.assertFalse(AUDITOR._check_display_observe_extent(root)[0])

    def test_10_prepare_missing_env_dump_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/prepare.rs": "pub fn other() {}\n"})
            self.assertFalse(AUDITOR._check_prepare_env_dump_folder(root)[0])

    def test_11_prepare_locate_not_reusing_helper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/prepare.rs": "pub fn env_dump_folder() {}\n"})
            self.assertFalse(AUDITOR._check_prepare_env_dump_folder(root)[0])

    def test_12_setup_missing_delegation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/setup.rs": "fn f() {}\n"})
            self.assertFalse(AUDITOR._check_setup_uses_env_dump_folder(root)[0])

    def test_13_setup_duplicated_key_format_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/setup.rs": VALID_FILES["crates/core/src/setup.rs"] + 'format!("BB_GAME_DIR_{}", game.key().to_ascii_uppercase())\n'})
            self.assertFalse(AUDITOR._check_setup_uses_env_dump_folder(root)[0])

    def test_14_launch_missing_build_command(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/launch.rs": "fn run() {}\n"})
            self.assertFalse(AUDITOR._check_launch_build_command(root)[0])

    def test_15_launch_missing_host_empty_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/launch.rs": VALID_FILES["crates/core/src/launch.rs"].replace("if !host.is_empty()", "")})
            self.assertFalse(AUDITOR._check_launch_build_command(root)[0])

    def test_16_cli_missing_shortcut_name_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/cli/src/commands.rs": VALID_FILES["crates/cli/src/commands.rs"].replace("uncharted_core::setup::SHORTCUT_NAME", '"Other"')})
            self.assertFalse(AUDITOR._check_cli_reuses_core_helpers(root)[0])

    def test_17_cli_unused_stdio_import_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/cli/src/commands.rs": VALID_FILES["crates/cli/src/commands.rs"] + "use std::process::{Command, Stdio};\n"})
            self.assertFalse(AUDITOR._check_cli_reuses_core_helpers(root)[0])

    def test_18_game_download_missing_sha256_helper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/game_download.rs": ""})
            self.assertFalse(AUDITOR._check_sha256_bytes_hex_dedup(root)[0])

    def test_19_bundle_duplicated_sha256_constants_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/bundle.rs": VALID_FILES["crates/core/src/bundle.rs"] + "const K: [u32; 64] = [0; 64];\n"})
            self.assertFalse(AUDITOR._check_sha256_bytes_hex_dedup(root)[0])

    def test_20_patches_missing_encode_bbpatch2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/patches.rs": ""})
            self.assertFalse(AUDITOR._check_encode_bbpatch2_dedup(root)[0])

    def test_21_cheats_direct_patches_magic_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/cheats.rs": VALID_FILES["crates/core/src/cheats.rs"] + "PATCHES_MAGIC\n"})
            self.assertFalse(AUDITOR._check_encode_bbpatch2_dedup(root)[0])

    def test_22_render_size_missing_encode_bbpatch2_call(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"crates/core/src/render_size.rs": "crate::cheats::to_cheats_bin(&writes)\n"})
            self.assertFalse(AUDITOR._check_encode_bbpatch2_dedup(root)[0])

    def test_23_missing_file_returns_nonzero_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"crates/core/src/bundle.rs"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())

    def test_24_json_reports_failure_details(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"crates/core/src/prepare.rs"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])
            self.assertLess(payload["passed"], payload["total"])


if __name__ == "__main__":
    unittest.main()
