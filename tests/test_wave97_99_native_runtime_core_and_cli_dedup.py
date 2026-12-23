# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 97-99 native Rust deduplication across crates/runtime (#959), crates/core, and crates/cli (#942, #941).
# How it fits: Pure Python 3 stdlib unittest suite exercising tools/check_wave97_99_native_runtime_core_and_cli_dedup.py on the live repo and synthetic fixtures.
# What to read next: tools/check_wave97_99_native_runtime_core_and_cli_dedup.py and docs/wave97-101-native-runtime-core-dedup-and-codemap-sync.md.
"""24 unit tests for Waves 97-99 native Rust deduplication (#959, #942, #941)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave97_99_native_runtime_core_and_cli_dedup.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave97_99", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _seed(root: Path) -> None:
    _write(
        root,
        CHECKER.BENCH_REL,
        'pub fn current_pad() -> Option<BenchmarkPad> { None }\n'
        'pub unsafe extern "C" fn uncharted_benchmark_pad(out: *mut BenchmarkPad) -> i32 {\n'
        '    let Some(pad) = current_pad() else { return 0; };\n    1\n}\n',
    )
    _write(root, CHECKER.PAD_HOST_REL, "fn benchmark_pad(&self) { crate::benchmark_run::current_pad(); }\n")
    _write(
        root,
        CHECKER.TROPHY_REL,
        'fn user_dir(&self) -> Vec<u8> { crate::file::user_dir().to_bytes().to_vec() }\n'
        'pub extern "C" fn runtime_trophy_bind() {}\n',
    )
    _write(root, CHECKER.CORE_HUB_REL, "pub fn parse_pairing_code(input: &str) { crate::setup::pairing_code(input); }\n")
    _write(root, CHECKER.CLI_HUB_REL, "fn parse_pairing_code(typed: &str) { uncharted_core::setup::pairing_code(typed); }\n")
    _write(
        root,
        CHECKER.CLI_CMD_REL,
        "pub fn user_dirs(userdata: &Path) { uncharted_core::setup::steam_users(userdata); }\n"
        "pub fn steam_running() -> bool { uncharted_core::setup::steam_running() }\n",
    )
    _write(root, CHECKER.SAVES_REL, "pub fn synced_files_matching() {}\npub fn synced_files() {}\n")
    _write(root, CHECKER.BACKUP_REL, "fn b() { saves::synced_files_matching(r, |rel| saves::is_synced(g, rel)); }\n")
    _write(root, CHECKER.UPDATE_REL, "fn u() { saves::synced_files_matching(r, |rel| saves::is_synced(g, rel)); }\n")


class TestWave97To99NativeDedup(unittest.TestCase):
    def test_01_live_repo_passes_strict_audit(self) -> None:
        res = CHECKER.audit_repo(REPO_ROOT)
        self.assertTrue(res["ok"], msg=json.dumps(res["failures"], indent=2))

    def test_02_live_cli_strict_json_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["ok"])

    def test_03_live_cli_human_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("[wave97-99] PASS", buf.getvalue())

    def test_04_live_pad_host_has_no_raw_c_benchmark_call(self) -> None:
        txt = (REPO_ROOT / CHECKER.PAD_HOST_REL).read_text(encoding="utf-8")
        self.assertIn("crate::benchmark_run::current_pad()", txt)
        self.assertNotIn("uncharted_benchmark_pad", txt)

    def test_05_live_trophy_reads_file_user_dir_directly(self) -> None:
        txt = (REPO_ROOT / CHECKER.TROPHY_REL).read_text(encoding="utf-8")
        self.assertIn("crate::file::user_dir().to_bytes().to_vec()", txt)

    def test_06_live_pairing_code_single_source_of_truth(self) -> None:
        self.assertIn("crate::setup::pairing_code(input)", (REPO_ROOT / CHECKER.CORE_HUB_REL).read_text(encoding="utf-8"))
        self.assertIn("uncharted_core::setup::pairing_code(typed)", (REPO_ROOT / CHECKER.CLI_HUB_REL).read_text(encoding="utf-8"))

    def test_07_live_cli_steam_helpers_delegate_to_core_setup(self) -> None:
        txt = (REPO_ROOT / CHECKER.CLI_CMD_REL).read_text(encoding="utf-8")
        self.assertIn("uncharted_core::setup::steam_users(userdata)", txt)
        self.assertIn("uncharted_core::setup::steam_running()", txt)

    def test_08_live_saves_synced_files_shared_by_backup_and_update(self) -> None:
        self.assertIn("pub fn synced_files_matching(", (REPO_ROOT / CHECKER.SAVES_REL).read_text(encoding="utf-8"))
        self.assertNotIn("fn copy_synced(", (REPO_ROOT / CHECKER.BACKUP_REL).read_text(encoding="utf-8"))
        self.assertNotIn("fn count_synced(", (REPO_ROOT / CHECKER.UPDATE_REL).read_text(encoding="utf-8"))

    def test_09_synthetic_clean_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            self.assertTrue(CHECKER.audit_repo(root)["ok"])

    def test_10_missing_current_pad_in_benchmark_run_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.BENCH_REL, "fn noop() {}\n")
            self.assertIn("benchmark_run_exports_safe_current_pad", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_11_raw_ffi_call_in_pad_host_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.PAD_HOST_REL, "fn f() { crate::benchmark_run::uncharted_benchmark_pad(p); }\n")
            self.assertIn("pad_host_calls_safe_current_pad", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_12_trophy_missing_direct_user_dir_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.TROPHY_REL, 'pub extern "C" fn runtime_trophy_bind() {}\n')
            self.assertIn("trophy_bound_reads_file_user_dir_directly", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_13_trophy_removed_c_abi_bind_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.TROPHY_REL, "fn u() { crate::file::user_dir().to_bytes().to_vec(); }\n")
            self.assertIn("trophy_bound_reads_file_user_dir_directly", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_14_core_hub_duplicate_pairing_parser_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.CORE_HUB_REL, "pub fn parse_pairing_code(s: &str) {}\n")
            self.assertIn("core_hub_delegates_pairing_code", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_15_cli_hub_cfg_not_hub_duplicate_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.CLI_HUB_REL, '#[cfg(not(feature = "hub"))]\nfn parse_pairing_code() {}\n')
            self.assertIn("cli_hub_unconditional_setup_pairing_code", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_16_cli_commands_tasklist_regression_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.CLI_CMD_REL).read_text(encoding="utf-8") + 'Command::new("tasklist");\n'
            _write(root, CHECKER.CLI_CMD_REL, txt)
            self.assertIn("cli_commands_delegate_steam_helpers", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_17_cli_commands_missing_steam_users_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.CLI_CMD_REL, "pub fn user_dirs() {}\n")
            self.assertIn("cli_commands_delegate_steam_helpers", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_18_saves_missing_synced_files_matching_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            _write(root, CHECKER.SAVES_REL, "pub fn is_synced() {}\n")
            self.assertIn("saves_defines_synced_files_helpers", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_19_backup_duplicate_copy_synced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.BACKUP_REL).read_text(encoding="utf-8") + "fn copy_synced() {}\n"
            _write(root, CHECKER.BACKUP_REL, txt)
            self.assertIn("backup_uses_shared_synced_files_matching", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_20_update_duplicate_count_synced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            txt = (root / CHECKER.UPDATE_REL).read_text(encoding="utf-8") + "fn count_synced() {}\n"
            _write(root, CHECKER.UPDATE_REL, txt)
            self.assertIn("update_uses_shared_synced_files_matching", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_21_missing_file_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            (root / CHECKER.UPDATE_REL).unlink()
            self.assertFalse(CHECKER.audit_repo(root)["ok"])

    def test_22_invalid_utf8_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed(root)
            (root / CHECKER.SAVES_REL).write_bytes(b"\xff\xfe")
            self.assertIn("valid_utf8", [f["check"] for f in CHECKER.audit_repo(root)["failures"]])

    def test_23_non_strict_cli_returns_zero_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp])
            self.assertEqual(rc, 0)

    def test_24_strict_cli_returns_one_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp, "--strict"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
