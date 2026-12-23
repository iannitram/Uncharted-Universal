# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 hermetic and live-repo unit tests for tools/check_wave87_89_recomp_runtime_and_settings_dedup.py.
# How it fits: Loaded by tools/ci_unittest.py via unittest discovery without subprocesses or platform skips.
# What to read next: tools/check_wave87_89_recomp_runtime_and_settings_dedup.py.
"""Unit tests for Waves 87-89 native Rust deduplication auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave87_89_recomp_runtime_and_settings_dedup.py"

_SPEC = importlib.util.spec_from_file_location("check_wave87_89_dedup", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = MOD
_SPEC.loader.exec_module(MOD)


def _write(base: Path, rel: str, content: str) -> None:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _seed_clean_fixture(base: Path) -> None:
    _write(
        base,
        "crates/recomp/Cargo.toml",
        '[package]\nname = "uncharted_recomp"\n\n'
        '[target.\'cfg(target_vendor = "apple")\'.build-dependencies]\ncc = "1"\n',
    )
    _write(base, "crates/recomp/src/api_version.rs", "pub const API_VERSION: u32 = 4;\n")
    _write(
        base,
        "crates/recomp/build.rs",
        '#[path = "src/api_version.rs"]\nmod api_version;\nfn main() {}\n',
    )
    _write(
        base,
        "crates/recomp/src/lib.rs",
        "mod api_version;\npub use api_version::API_VERSION;\n#[cfg(unix)]\npub mod guard;\n",
    )
    _write(
        base,
        "crates/recomp/src/main.rs",
        "fn run(p: &str) { let _ = uncharted_recomp::guard::expand_home(p, None); }\n",
    )
    _write(
        base,
        "crates/runtime/src/pad/hooks.rs",
        "fn ndgi_open(open: bool) { crate::fiber::runtime_ndgi_set(i32::from(open)); }\n",
    )
    _write(
        base,
        "crates/runtime/src/services.rs",
        'extern "sysv64" fn invitation_term() -> i32 { let _ = dialog_term(INVITATION); 0 }\n',
    )
    _write(
        base,
        "app/src/vm/settings.rs",
        "fn load(text: &str) { let _ = uncharted_core::tune::parse_bench_summary(text); }\n",
    )
    _write(
        base,
        "app/src/vm/settings/tests.rs",
        "#[test]\nfn benchmarks_match_their_card() { let _ = \"reached_gameplay\"; }\n",
    )


class Wave87To89AuditorTests(unittest.TestCase):
    def _fixture(self) -> Path:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        _seed_clean_fixture(root)
        return root

    def test_01_live_repository_passes_strict_audit(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--json", "--strict"])
        self.assertEqual(rc, 0, buf.getvalue())
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["total_findings"], 0)

    def test_02_module_metadata_and_alias(self) -> None:
        self.assertEqual(MOD.WAVE, 89)
        self.assertEqual(MOD.ISSUES, (944, 946, 827, 959, 943))
        self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_03_clean_fixture_passes(self) -> None:
        report = MOD.audit_repo(self._fixture())
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["error_count"], 0)

    def test_04_recomp_cargo_toml_rejects_unconditional_build_deps(self) -> None:
        root = self._fixture()
        _write(root, "crates/recomp/Cargo.toml", '[build-dependencies]\ncc = "1"\n')
        report = MOD.audit_repo(root)
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("unconditional_build_deps", codes)
        self.assertIn("missing_apple_target_build_deps", codes)

    def test_05_recomp_cargo_toml_requires_cc_dep(self) -> None:
        root = self._fixture()
        _write(
            root,
            "crates/recomp/Cargo.toml",
            '[target.\'cfg(target_vendor = "apple")\'.build-dependencies]\n',
        )
        report = MOD.audit_repo(root)
        self.assertIn("missing_cc_dep", {f["code"] for f in report["findings"]})

    def test_06_recomp_api_version_file_required(self) -> None:
        root = self._fixture()
        (root / "crates/recomp/src/api_version.rs").unlink()
        report = MOD.audit_repo(root)
        self.assertEqual(report["by_issue"]["946"], 1)

    def test_07_recomp_api_version_const_value_checked(self) -> None:
        root = self._fixture()
        _write(root, "crates/recomp/src/api_version.rs", "pub const API_VERSION: u32 = 3;\n")
        report = MOD.audit_repo(root)
        self.assertIn("missing_api_version_const", {f["code"] for f in report["findings"]})

    def test_08_recomp_build_rs_requires_shared_api_version(self) -> None:
        root = self._fixture()
        _write(root, "crates/recomp/build.rs", "fn main() {}\n")
        report = MOD.audit_repo(root)
        self.assertIn(
            "build_rs_missing_shared_api_version", {f["code"] for f in report["findings"]}
        )

    def test_09_recomp_build_rs_forbids_dead_uu_recomp_lib_dir(self) -> None:
        root = self._fixture()
        _write(
            root,
            "crates/recomp/build.rs",
            'mod api_version;\nfn main() { println!("cargo:rustc-env=UU_RECOMP_LIB_DIR="); }\n',
        )
        report = MOD.audit_repo(root)
        self.assertIn("dead_uu_recomp_lib_dir", {f["code"] for f in report["findings"]})

    def test_10_recomp_lib_rs_requires_api_version_export(self) -> None:
        root = self._fixture()
        _write(root, "crates/recomp/src/lib.rs", "#[cfg(unix)]\npub mod guard;\n")
        report = MOD.audit_repo(root)
        self.assertIn("lib_missing_api_version", {f["code"] for f in report["findings"]})

    def test_11_recomp_lib_rs_requires_unix_guard_gate(self) -> None:
        root = self._fixture()
        _write(
            root,
            "crates/recomp/src/lib.rs",
            "pub use api_version::API_VERSION;\n#[cfg(target_os = \"macos\")]\npub mod guard;\n",
        )
        report = MOD.audit_repo(root)
        self.assertEqual(report["by_issue"]["827"], 1)

    def test_12_recomp_main_rs_forbids_duplicate_expand_home_path(self) -> None:
        root = self._fixture()
        _write(
            root,
            "crates/recomp/src/main.rs",
            "fn expand_home_path(p: &str) { let _ = expand_home(p, None); }\n",
        )
        report = MOD.audit_repo(root)
        self.assertIn("duplicate_expand_home_path", {f["code"] for f in report["findings"]})

    def test_13_recomp_main_rs_requires_expand_home_reuse(self) -> None:
        root = self._fixture()
        _write(root, "crates/recomp/src/main.rs", "fn main() {}\n")
        report = MOD.audit_repo(root)
        self.assertIn("main_missing_guard_expand_home", {f["code"] for f in report["findings"]})

    def test_14_pad_hooks_requires_direct_fiber_call(self) -> None:
        root = self._fixture()
        _write(root, "crates/runtime/src/pad/hooks.rs", "fn ndgi_open() {}\n")
        report = MOD.audit_repo(root)
        self.assertIn("missing_direct_fiber_ndgi_call", {f["code"] for f in report["findings"]})

    def test_15_pad_hooks_forbids_extern_c_ndgi_block(self) -> None:
        root = self._fixture()
        _write(
            root,
            "crates/runtime/src/pad/hooks.rs",
            'extern "C" { fn runtime_ndgi_set(open: i32); }\n'
            "fn f() { crate::fiber::runtime_ndgi_set(1); }\n",
        )
        report = MOD.audit_repo(root)
        self.assertIn("intra_ffi_extern_c_ndgi", {f["code"] for f in report["findings"]})

    def test_16_services_requires_invitation_term_fn(self) -> None:
        root = self._fixture()
        _write(root, "crates/runtime/src/services.rs", "pub fn language() -> i32 { 1 }\n")
        report = MOD.audit_repo(root)
        self.assertIn("missing_invitation_term", {f["code"] for f in report["findings"]})

    def test_17_services_forbids_direct_dialogs_mutation_in_invitation_term(self) -> None:
        root = self._fixture()
        _write(
            root,
            "crates/runtime/src/services.rs",
            'extern "sysv64" fn invitation_term() -> i32 { lock(&DIALOGS)[7].status = 0; 0 }\n',
        )
        report = MOD.audit_repo(root)
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("invitation_term_missing_dialog_term", codes)
        self.assertIn("invitation_term_direct_dialogs_mutation", codes)

    def test_18_settings_requires_parse_bench_summary(self) -> None:
        root = self._fixture()
        _write(root, "app/src/vm/settings.rs", "pub struct Stored;\n")
        report = MOD.audit_repo(root)
        self.assertIn("missing_parse_bench_summary", {f["code"] for f in report["findings"]})

    def test_19_settings_tests_require_reached_gameplay_coverage(self) -> None:
        root = self._fixture()
        _write(root, "app/src/vm/settings/tests.rs", "fn benchmarks_match_their_card() {}\n")
        report = MOD.audit_repo(root)
        self.assertIn(
            "missing_reached_gameplay_rejection_test", {f["code"] for f in report["findings"]}
        )

    def test_20_empty_file_reported_cleanly(self) -> None:
        root = self._fixture()
        _write(root, "app/src/vm/settings.rs", "   \n")
        report = MOD.audit_repo(root)
        self.assertIn("empty_file", {f["code"] for f in report["findings"]})

    def test_21_invalid_utf8_reported_cleanly(self) -> None:
        root = self._fixture()
        (root / "app/src/vm/settings.rs").write_bytes(b"\xff\xfe\xfd")
        report = MOD.audit_repo(root)
        self.assertIn("unreadable_file", {f["code"] for f in report["findings"]})

    def test_22_cli_strict_returns_nonzero_on_finding(self) -> None:
        root = self._fixture()
        (root / "app/src/vm/settings.rs").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(root), "--strict"])
        self.assertEqual(rc, 1)
        self.assertIn("missing_file", buf.getvalue())

    def test_23_cli_non_strict_returns_zero_with_findings(self) -> None:
        root = self._fixture()
        (root / "app/src/vm/settings.rs").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main([str(root), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["total_findings"], 1)

    def test_24_crlf_line_endings_normalized(self) -> None:
        root = self._fixture()
        p = root / "crates/recomp/Cargo.toml"
        p.write_bytes(p.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
        self.assertTrue(MOD.audit_repo(root)["clean"])


if __name__ == "__main__":
    unittest.main()
