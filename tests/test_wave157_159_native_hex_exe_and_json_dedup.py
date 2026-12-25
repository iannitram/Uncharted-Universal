# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests for tools/check_wave157_159_native_hex_exe_and_json_dedup.py.
# How it fits: Verifies live repo compliance and synthetic negative mutations across Waves 157-159 without subprocess calls.
# What to read next: tools/check_wave157_159_native_hex_exe_and_json_dedup.py and docs/wave157-161-native-hex-exe-json-dedup-and-codemap-sync.md.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDITOR_PATH = REPO_ROOT / "tools" / "check_wave157_159_native_hex_exe_and_json_dedup.py"
SPEC = importlib.util.spec_from_file_location("check_wave157_159", AUDITOR_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

TRACKED_FILES = (
    "crates/core/src/game_download.rs",
    "crates/core/src/cheats.rs",
    "crates/recomp/src/pipeline.rs",
    "crates/core/src/launch.rs",
    "crates/cli/src/setup.rs",
    "app/src/pages_io.rs",
    "crates/runtime/src/benchmark.rs",
    "crates/runtime/src/thread.rs",
)


def _check_map(report: dict) -> dict[str, bool]:
    return {item["id"]: item["ok"] for item in report["checks"]}


class TestWave157To159NativeHexExeAndJsonDedup(unittest.TestCase):
    def _clone_tree(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="w157-159-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for rel in TRACKED_FILES:
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dst)
        return tmp

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"expected {old!r} in {rel}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def test_01_live_repo_passes_all_checks(self) -> None:
        report = MOD.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], 8)

    def test_02_cloned_fixture_passes_strict_main(self) -> None:
        tmp = self._clone_tree()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("8 passed, 0 failed", buf.getvalue())

    def test_03_json_cli_output_schema(self) -> None:
        tmp = self._clone_tree()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(tmp), "--json", "--strict"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["auditor"], "wave157_159_native_hex_exe_and_json_dedup")
        self.assertTrue(payload["ok"])

    def test_04_invalid_root_returns_exit_code_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = MOD.main(["--root", "/nonexistent/wave157_159_missing_dir", "--strict"])
        self.assertEqual(rc, 2)

    def test_05_non_strict_returns_0_even_on_failure(self) -> None:
        tmp = self._clone_tree()
        (tmp / "crates/core/src/game_download.rs").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp)])
        self.assertEqual(rc, 0)
        self.assertIn("[FAIL]", buf.getvalue())

    def test_06_strict_returns_1_on_failure(self) -> None:
        tmp = self._clone_tree()
        (tmp / "crates/core/src/game_download.rs").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--root", str(tmp), "--strict"])
        self.assertEqual(rc, 1)

    def test_07_game_download_missing_parse_hex_u64_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/core/src/game_download.rs",
            "pub fn parse_hex_u64(value: &str) -> Option<u64>",
            "fn parse_hex_u64_private(value: &str) -> Option<u64>",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w157.game_download.parse_hex_u64_and_u32_exported"])

    def test_08_game_download_missing_parse_hex_u32_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/core/src/game_download.rs",
            "pub fn parse_hex_u32(value: &str) -> Option<u32>",
            "fn parse_hex_u32_private(value: &str) -> Option<u32>",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w157.game_download.parse_hex_u64_and_u32_exported"])

    def test_09_game_download_missing_double_prefix_test_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(tmp, "crates/core/src/game_download.rs", '"0x0x10eb"', '"0x10eb"')
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w157.game_download.parse_hex_u64_and_u32_exported"])

    def test_10_cheats_direct_from_str_radix_fails(self) -> None:
        tmp = self._clone_tree()
        p = tmp / "crates/core/src/cheats.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\n// u64::from_str_radix\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w157.cheats.delegates_prefixed_hex_offset"])

    def test_11_cheats_missing_delegation_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/core/src/cheats.rs",
            "crate::game_download::parse_prefixed_hex_u64(offset)",
            "Some(0)",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w157.cheats.delegates_prefixed_hex_offset"])

    def test_12_pipeline_trim_start_matches_regression_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/recomp/src/pipeline.rs",
            "uncharted_core::game_download::parse_hex_u64(text.trim())",
            'u64::from_str_radix(text.trim().trim_start_matches("0x"), 16).ok()',
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w157.recomp_pipeline.delegates_hex"])

    def test_13_launch_missing_beside_exe_for_os_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/core/src/launch.rs",
            "pub fn beside_exe_for_os(exe: &Path, name: &str, os: Os) -> PathBuf",
            "fn beside_exe_for_os(exe: &Path, name: &str, os: Os) -> PathBuf",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.launch.beside_exe_for_os_exported"])

    def test_14_launch_removing_host_beside_exe_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/core/src/launch.rs",
            "pub fn beside_exe(exe: &Path, name: &str) -> PathBuf",
            "fn beside_exe_removed(exe: &Path, name: &str) -> PathBuf",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.launch.beside_exe_for_os_exported"])

    def test_15_cli_setup_missing_beside_exe_for_os_delegation_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/cli/src/setup.rs",
            'uncharted_core::launch::beside_exe_for_os(exe, "uncharted-app", os)',
            'PathBuf::from("uncharted-app")',
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.cli_setup.app_exe_delegates"])

    def test_16_pages_io_missing_read_reports_delegation_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "app/src/pages_io.rs",
            'uncharted_core::language::read_existing_json_object(&folder.join("benchmark.json"))',
            "None",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.pages_io.json_helpers_and_no_tr"])

    def test_17_pages_io_missing_write_json_object_delegation_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "app/src/pages_io.rs",
            "uncharted_core::language::write_json_object(&config.join(TUNE_CACHE), &map)",
            "Ok(())",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.pages_io.json_helpers_and_no_tr"])

    def test_18_pages_io_fixed_tune_json_tmp_regression_fails(self) -> None:
        tmp = self._clone_tree()
        p = tmp / "app/src/pages_io.rs"
        p.write_text(p.read_text(encoding="utf-8") + '\n// "tune.json.tmp"\n', encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.pages_io.json_helpers_and_no_tr"])

    def test_19_pages_io_forbidden_tr_marker_fails(self) -> None:
        tmp = self._clone_tree()
        p = tmp / "app/src/pages_io.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\n// @tr(\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w158.pages_io.json_helpers_and_no_tr"])

    def test_20_benchmark_missing_prefixed_hex_delegation_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/runtime/src/benchmark.rs",
            "uncharted_core::game_download::parse_prefixed_hex_u64(value)",
            "Some(0)",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w159.runtime_benchmark.normalize_mask_delegates"])

    def test_21_benchmark_direct_from_str_radix_fails(self) -> None:
        tmp = self._clone_tree()
        p = tmp / "crates/runtime/src/benchmark.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\n// u64::from_str_radix\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w159.runtime_benchmark.normalize_mask_delegates"])

    def test_22_benchmark_missing_plus_decimal_test_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(tmp, "crates/runtime/src/benchmark.rs", '"+32"', '"32"')
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w159.runtime_benchmark.normalize_mask_delegates"])

    def test_23_thread_missing_parse_hex_u32_delegation_fails(self) -> None:
        tmp = self._clone_tree()
        self._mutate(
            tmp,
            "crates/runtime/src/thread.rs",
            "uncharted_core::game_download::parse_hex_u32(raw.trim()).unwrap_or(0)",
            "0",
        )
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w159.runtime_thread.parse_guest_mxcsr_delegates"])

    def test_24_thread_direct_from_str_radix_fails(self) -> None:
        tmp = self._clone_tree()
        p = tmp / "crates/runtime/src/thread.rs"
        p.write_text(p.read_text(encoding="utf-8") + "\n// u32::from_str_radix\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit_repo(tmp))["w159.runtime_thread.parse_guest_mxcsr_delegates"])

    def test_25_invalid_utf8_file_handled_gracefully(self) -> None:
        tmp = self._clone_tree()
        (tmp / "crates/runtime/src/thread.rs").write_bytes(b"\xff\xfe\xfd")
        report = MOD.audit_repo(tmp)
        self.assertFalse(report["ok"])
        self.assertFalse(_check_map(report)["w159.runtime_thread.parse_guest_mxcsr_delegates"])


if __name__ == "__main__":
    unittest.main()
