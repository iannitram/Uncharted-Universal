# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for tools/check_wave137_139_native_hex_tree_and_self_dedup.py.
# How it fits: Verifies real-repo pass, --strict/--json CLI flags, and synthetic temp-tree mutations across Waves 137-139.
# What to read next: tools/check_wave137_139_native_hex_tree_and_self_dedup.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools/check_wave137_139_native_hex_tree_and_self_dedup.py"

SPEC = importlib.util.spec_from_file_location("check_wave137_139", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

FILES = [
    "crates/core/src/game_download.rs",
    "crates/core/src/bundle.rs",
    "crates/core/src/cheats.rs",
    "crates/core/src/hub_android.rs",
    "crates/core/src/patches.rs",
    "crates/core/src/prepare.rs",
    "crates/core/src/hub.rs",
    "crates/core/src/dump.rs",
    "crates/core/src/render_size.rs",
]


def _clone_subset(dst: Path) -> None:
    for rel in FILES:
        src = REPO_ROOT / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def _check_map(res: dict) -> dict[str, bool]:
    return {c["id"]: c["ok"] for c in res["checks"]}


class Wave137139AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _clone_subset(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mutate(self, rel: str, old: str, new: str) -> None:
        p = self.root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new), encoding="utf-8")

    def test_01_real_repo_passes(self) -> None:
        res = MOD.audit_repo(REPO_ROOT)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["failed"], 0)

    def test_02_strict_cli_passes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Summary:", buf.getvalue())

    def test_03_json_cli_with_repo_root_alias(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_04_non_strict_returns_zero_on_failure_while_strict_returns_one(self) -> None:
        (self.root / FILES[0]).unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(MOD.main(["--root", str(self.root)]), 0)
            self.assertEqual(MOD.main(["--root", str(self.root), "--strict"]), 1)

    def test_05_missing_is_sha256_hex_pub_fails(self) -> None:
        self._mutate(FILES[0], "pub fn is_sha256_hex(value: &str) -> bool", "fn is_sha256_hex(value: &str) -> bool")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.game_download.is_sha256_hex_pub"])

    def test_06_missing_encode_hex_lower_pub_fails(self) -> None:
        self._mutate(FILES[0], "pub fn encode_hex_lower(bytes: &[u8]) -> String", "fn encode_hex_lower(bytes: &[u8]) -> String")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.game_download.encode_hex_lower_pub"])

    def test_07_missing_decode_hex_bytes_chars_fails(self) -> None:
        self._mutate(FILES[0], ".chars()", ".bytes()")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.game_download.decode_hex_bytes_pub"])

    def test_08_bundle_undelegated_sha256_hex_fails(self) -> None:
        self._mutate(FILES[1], "crate::game_download::is_sha256_hex(value)", "value.len() == 64")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.bundle.is_sha256_hex_delegated"])

    def test_09_cheats_undelegated_hex_fails(self) -> None:
        self._mutate(FILES[2], "crate::game_download::decode_hex_bytes(value, false).ok()", "None")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.cheats.hex_delegated"])

    def test_10_hub_android_undelegated_sha256_hex_fails(self) -> None:
        self._mutate(FILES[3], "crate::game_download::is_sha256_hex(value)", "false")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.hub_android.is_sha256_hex_delegated"])

    def test_11_patches_undelegated_decode_hex_fails(self) -> None:
        self._mutate(FILES[4], "crate::game_download::decode_hex_bytes(value, true).map_err(str::to_owned)", "Ok(Vec::new())")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.patches.decode_hex_delegated"])

    def test_12_prepare_undelegated_hex_fails(self) -> None:
        self._mutate(FILES[5], "crate::game_download::encode_hex_lower(bytes)", "String::new()")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.prepare.hex_delegated"])

    def test_13_hub_undelegated_hex_fails(self) -> None:
        self._mutate(FILES[6], "crate::game_download::encode_hex_lower(bytes)", "String::new()")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.hub.hex_delegated"])

    def test_14_game_download_missing_unit_test_fails(self) -> None:
        self._mutate(FILES[0], '"0é"', '"0g"')
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w137.game_download.unit_tests"])

    def test_15_bundle_missing_symlink_check_fails(self) -> None:
        self._mutate(FILES[1], "!file_type.is_symlink()", "true")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w138.bundle.verify_regular_file_in_tree_pub_crate"])

    def test_25_bundle_missing_colon_guard_fails(self) -> None:
        self._mutate(FILES[1], "part.contains(':')", "false")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w138.bundle.rejects_traversal_and_nul"])

    def test_16_bundle_missing_nul_guard_fails(self) -> None:
        self._mutate(FILES[1], r"contains('\0')", "contains('?')")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w138.bundle.rejects_traversal_and_nul"])

    def test_17_hub_missing_tree_walk_delegation_fails(self) -> None:
        self._mutate(FILES[6], "crate::bundle::verify_regular_file_in_tree(root, relative)", "Ok(())")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w138.hub.delegates_tree_walk"])

    def test_18_hub_android_missing_tree_walk_delegation_fails(self) -> None:
        self._mutate(FILES[3], "bundle::verify_regular_file_in_tree(root, rel_path)", "Ok(())")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w138.hub_android.delegates_tree_walk"])

    def test_19_bundle_missing_tree_walk_test_fails(self) -> None:
        self._mutate(FILES[1], "fn verify_regular_file_in_tree_rejects_traversal_and_symlinks", "fn renamed_test")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w138.bundle.tree_walk_unit_tests"])

    def test_20_prepare_missing_self_constants_fails(self) -> None:
        self._mutate(FILES[5], "pub const SELF_ENTRY_SEGMENT: u64 = 0x800;", "const SELF_ENTRY_SEGMENT: u64 = 0x800;")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w139.prepare.self_constants_exported"])

    def test_21_prepare_load_image_magic_literal_regression_fails(self) -> None:
        self._mutate(FILES[5], "if flags & SELF_ENTRY_SEGMENT == 0", "if flags & 0x800 == 0")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w139.prepare.load_image_uses_helpers"])

    def test_22_dump_duplicate_self_constant_regression_fails(self) -> None:
        self._mutate(FILES[7], "checked_mul(32)", "saturating_mul(32)")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w139.dump.uses_prepare_self_helpers"])

    def test_23_render_size_missing_movie_bounds_fails(self) -> None:
        self._mutate(FILES[8], "pub const MIN_MOVIE_SIZE: (u32, u32) = (64, 64);", "")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w139.render_size.movie_bounds_variant"])

    def test_24_render_size_missing_movie_bounds_test_fails(self) -> None:
        self._mutate(FILES[8], "fn parse_resolution_movie_bounds", "fn removed_movie_test")
        self.assertFalse(_check_map(MOD.audit_repo(self.root))["w139.render_size.movie_bounds_unit_tests"])


if __name__ == "__main__":
    unittest.main()
