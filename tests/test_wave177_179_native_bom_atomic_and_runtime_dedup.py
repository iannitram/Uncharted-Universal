# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Pure-stdlib unit tests for tools/check_wave177_179_native_bom_atomic_and_runtime_dedup.py.
# How it fits: Verifies Wave 177-179 checks pass on valid trees and fail cleanly on every regression mutation.
# What to read next: tools/check_wave177_179_native_bom_atomic_and_runtime_dedup.py.
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave177_179_native_bom_atomic_and_runtime_dedup.py"

_SPEC = importlib.util.spec_from_file_location("check_wave177_179", CHECKER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
CHECKER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(CHECKER)

SYNTHETIC_MEMORY_RS = """
fn apply_chapter_toggles(dir: &Path, name: &str, data: &[u8]) {
    let _ = crate::os::write_atomic_file(dir, name, data);
}
"""

SYNTHETIC_STORE_RS = """
fn write_param(dir: &Path, name: &str, data: &[u8]) {
    let _ = crate::os::write_atomic_file(dir, name, data);
}
fn save_icon(dir: &Path, name: &str, data: &[u8]) {
    let _ = crate::os::write_atomic_file(dir, name, data);
}
"""

SYNTHETIC_FILE_RS = """
fn parse_escape(s: &str) -> Option<u32> {
    if !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    uncharted_core::game_download::parse_hex_u32(s)
}
"""


class Wave177To179CheckerTests(unittest.TestCase):
    def _make_valid_tree(self, dst: Path) -> None:
        for rel in CHECKER.WAVE177_178_FILES:
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, target)
        for rel, body in (
            ("crates/runtime/src/memory.rs", SYNTHETIC_MEMORY_RS),
            ("crates/runtime/src/savedata/store.rs", SYNTHETIC_STORE_RS),
            ("crates/runtime/src/file.rs", SYNTHETIC_FILE_RS),
        ):
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"mutation anchor missing in {rel}: {old!r}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def _failed_ids(self, root: Path) -> set[str]:
        report = CHECKER.audit(root, strict=True)
        return {c["id"] for c in report["checks"] if not c["ok"]}

    def test_01_live_repo_passes(self) -> None:
        report = CHECKER.audit(REPO_ROOT, strict=True)
        self.assertTrue(report["ok"], report["checks"])
        self.assertEqual(report["failed"], 0)

    def test_02_valid_synthetic_tree_passes_strict_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            proc = subprocess.run(
                [sys.executable, str(CHECKER_PATH), "--root", str(root), "--strict", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["failed"], 0)

    def test_03_missing_launch_settings_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            (root / "crates/core/src/launch_settings.rs").unlink()
            self.assertIn("launch_settings_exists", self._failed_ids(root))

    def test_04_launch_settings_raw_serde_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/core/src/launch_settings.rs",
                "crate::language::read_existing_json_object(settings_file)",
                "serde_json::from_str::<Value>(\"\")",
            )
            self.assertIn("launch_settings_bom_object", self._failed_ids(root))

    def test_05_launch_settings_missing_bom_test_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/core/src/launch_settings.rs",
                "fn load_for_launch_accepts_utf8_bom_settings_json",
                "fn dropped_test",
            )
            self.assertIn("launch_settings_bom_test", self._failed_ids(root))

    def test_06_missing_tune_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            (root / "crates/core/src/tune.rs").unlink()
            self.assertIn("tune_exists", self._failed_ids(root))

    def test_07_tune_parse_probe_without_bom_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(root, "crates/core/src/tune.rs", "crate::language::strip_utf8_bom(json)", "json")
            self.assertIn("tune_parse_probe_bom", self._failed_ids(root))

    def test_08_tune_missing_bom_test_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(root, "crates/core/src/tune.rs", "fn parse_probe_accepts_utf8_bom", "fn dropped_test")
            self.assertIn("tune_parse_probe_bom_test", self._failed_ids(root))

    def test_09_missing_playtest_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            (root / "crates/core/src/playtest.rs").unlink()
            self.assertIn("playtest_exists", self._failed_ids(root))

    def test_10_playtest_route_from_json_without_bom_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(root, "crates/core/src/playtest.rs", "crate::language::strip_utf8_bom(text)", "text")
            self.assertIn("playtest_route_from_json_bom", self._failed_ids(root))

    def test_11_playtest_second_from_json_without_bom_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            path = root / "crates/core/src/playtest.rs"
            text = path.read_text(encoding="utf-8")
            idx = text.rfind("crate::language::strip_utf8_bom(text)")
            self.assertGreater(idx, 0)
            path.write_text(text[:idx] + "text" + text[idx + len("crate::language::strip_utf8_bom(text)") :], encoding="utf-8")
            self.assertIn("playtest_all_from_json_bom", self._failed_ids(root))

    def test_12_playtest_missing_bom_test_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(root, "crates/core/src/playtest.rs", "fn from_json_accepts_utf8_bom", "fn dropped_test")
            self.assertIn("playtest_bom_test", self._failed_ids(root))

    def test_13_missing_trophies_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            (root / "crates/core/src/trophies.rs").unlink()
            self.assertIn("trophies_exists", self._failed_ids(root))

    def test_14_trophies_raw_write_icon_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/core/src/trophies.rs",
                "crate::language::write_atomic_bytes(&out.join(name), blob)",
                "std::fs::write(out.join(name), blob)",
            )
            self.assertIn("trophies_write_cache_atomic", self._failed_ids(root))

    def test_15_trophies_raw_write_cache_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/core/src/trophies.rs",
                "crate::language::write_atomic_bytes(&out.join(CACHE_FILE), text.as_bytes())",
                "std::fs::write(out.join(CACHE_FILE), text)",
            )
            self.assertIn("trophies_write_cache_atomic", self._failed_ids(root))

    def test_16_trophies_missing_atomic_test_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/core/src/trophies.rs",
                "fn write_cache_writes_atomically_without_tmp_residue",
                "fn dropped_test",
            )
            self.assertIn("trophies_atomic_test", self._failed_ids(root))

    def test_17_after_crash_unfinished_raw_read_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "app/src/vm/after_crash.rs",
                "uncharted_core::language::read_existing_json_object(&logs.join(RUN_MARK))",
                "fs::read_to_string(&logs.join(RUN_MARK))",
            )
            self.assertIn("after_crash_unfinished_bom", self._failed_ids(root))

    def test_18_after_crash_write_mark_raw_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "app/src/vm/after_crash.rs",
                "uncharted_core::language::write_atomic_bytes(&logs.join(RUN_MARK)",
                "fs::write(&logs.join(RUN_MARK)",
            )
            self.assertIn("after_crash_write_mark_atomic", self._failed_ids(root))

    def test_19_after_crash_tr_marker_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "app/src/vm/after_crash.rs",
                "let text = json!",
                'let _ = @' + 'tr("oops"); let text = json!',
            )
            self.assertIn("after_crash_zero_tr", self._failed_ids(root))

    def test_20_runtime_memory_missing_atomic_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/runtime/src/memory.rs",
                "crate::os::write_atomic_file(dir, name, data)",
                "std::fs::write(path, data)",
            )
            self.assertIn("runtime_memory_apply_chapter_toggles_atomic", self._failed_ids(root))

    def test_21_runtime_store_only_one_atomic_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/runtime/src/savedata/store.rs",
                "crate::os::write_atomic_file(dir, name, data)",
                "std::fs::write(path, data)",
            )
            self.assertIn("runtime_store_atomic_writes", self._failed_ids(root))

    def test_22_runtime_store_fs_write_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            path = root / "crates/runtime/src/savedata/store.rs"
            path.write_text(path.read_text(encoding="utf-8") + "\nfn extra() { let _ = fs::write(a, b); }\n", encoding="utf-8")
            self.assertIn("runtime_store_atomic_writes", self._failed_ids(root))

    def test_23_runtime_file_missing_parse_hex_u32_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            self._mutate(
                root,
                "crates/runtime/src/file.rs",
                "uncharted_core::game_download::parse_hex_u32(s)",
                "u32::from_str_radix(s, 16).ok()",
            )
            self.assertIn("runtime_file_parse_hex_u32", self._failed_ids(root))

    def test_24_runtime_file_from_str_radix_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_valid_tree(root)
            path = root / "crates/runtime/src/file.rs"
            path.write_text(path.read_text(encoding="utf-8") + "\n// u32::from_str_radix(x, 16)\n", encoding="utf-8")
            self.assertIn("runtime_file_parse_hex_u32", self._failed_ids(root))


if __name__ == "__main__":
    unittest.main()
