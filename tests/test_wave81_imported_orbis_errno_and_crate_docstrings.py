# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave81_imported_orbis_errno_and_crate_docstrings.py covering Wave 81 invariants.
# How it fits: Verifies every positive and negative invariant with 24 isolated unittest methods and zero skips.
# What to read next: tools/check_wave81_imported_orbis_errno_and_crate_docstrings.py and crates/runtime/src/errno.rs.
"""Tests for the Wave 81 errno unification and crate docstring checker."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave81_imported_orbis_errno_and_crate_docstrings.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("wave81_checker", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


checker = _load_checker()


def _copy_fixture(dst: Path) -> None:
    rel_files = (
        "crates/runtime/src/errno.rs",
        "crates/runtime/src/lib.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/sync.rs",
        "crates/runtime/src/time.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/os.rs",
        "crates/core/src/launch.rs",
        "crates/core/src/patches.rs",
        "crates/core/src/link.rs",
        "crates/cli/src/main.rs",
        "docs/wave81-imported-orbis-errno-shadps4-triage-and-bbrecomp-plan.md",
    )
    for rel in rel_files:
        src_path = REPO_ROOT / rel
        dst_path = dst / rel
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        dst_path.write_bytes(src_path.read_bytes())


class Wave81AuditTests(unittest.TestCase):
    def _with_mutated(self, rel: str, old: str, new: str) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_fixture(root)
            p = root / rel
            text = p.read_text(encoding="utf-8")
            self.assertIn(old, text)
            p.write_text(text.replace(old, new, 1), encoding="utf-8")
            return checker.audit_repo(root)

    def test_01_metadata_wave_and_issues(self) -> None:
        self.assertEqual(checker.WAVE, 81)
        self.assertEqual(checker.ISSUES, (953, 823, 828, 830, 827, 824, 959))

    def test_02_live_repo_passes_audit(self) -> None:
        result = checker.audit_repo(REPO_ROOT)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["errors"], [])

    def test_03_run_audit_alias_matches(self) -> None:
        self.assertEqual(checker.run_audit(REPO_ROOT), checker.audit_repo(REPO_ROOT))

    def test_04_main_cli_returns_zero_on_valid_repo(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = checker.main([str(REPO_ROOT)])
        self.assertEqual(code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["ok"])

    def test_05_main_cli_returns_one_on_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = checker.main([tmp])
            self.assertEqual(code, 1)
            parsed = json.loads(buf.getvalue())
            self.assertFalse(parsed["ok"])
            self.assertGreater(len(parsed["errors"]), 0)

    def test_06_errno_detects_missing_spdx(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/errno.rs",
            "// SPDX-License-Identifier: GPL-2.0-only\n",
            "",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/errno.rs:missing_spdx_header", res["errors"])

    def test_07_errno_detects_missing_constant(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/errno.rs",
            "pub(crate) const ECANCELED: u32 = 85;",
            "",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/errno.rs:missing_constant:ECANCELED", res["errors"])

    def test_08_errno_detects_missing_orbis_base(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/errno.rs",
            "pub(crate) const ORBIS_KERNEL_ERROR_BASE: u32 = 0x8002_0000;",
            "",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/errno.rs:missing_orbis_base", res["errors"])

    def test_09_errno_detects_missing_guest_tls(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/errno.rs",
            "static GUEST_ERRNO: std::cell::Cell<i32>",
            "static OTHER_ERRNO: std::cell::Cell<i32>",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/errno.rs:missing_guest_errno_tls", res["errors"])

    def test_10_errno_detects_missing_safety_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_fixture(root)
            p = root / "crates/runtime/src/errno.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("// SAFETY:", ""), encoding="utf-8")
            res = checker.audit_repo(root)
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/errno.rs:missing_safety_comment", res["errors"])

    def test_11_lib_detects_missing_cbindgen_ignore(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/lib.rs",
            "/// cbindgen:ignore\npub(crate) mod errno;",
            "pub(crate) mod errno;",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/lib.rs:missing_cbindgen_ignore_errno_mod", res["errors"])

    def test_12_lib_detects_stale_pending_doc(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/lib.rs",
            "and guest savedata ABI.",
            "are still pending.",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/lib.rs:stale_doc:are still pending", res["errors"])

    def test_13_lib_detects_stale_loader_doc(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/lib.rs",
            "[`loader`] (piece 3.16) powers the `uncharted-run` game loader binary.",
            "The `uncharted-run` binary has no game loader yet.",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/lib.rs:stale_doc:has no game loader yet", res["errors"])

    def test_14_file_guest_detects_duplicate_tls(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/file/guest.rs",
            "crate::errno::set_guest_errno(value);",
            "static ERRNO: i32 = 0;",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/file/guest.rs:duplicate_errno_tls", res["errors"])

    def test_15_file_guest_detects_stale_runtime_thread_c(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/file/guest.rs",
            "crates/runtime/src/thread.rs",
            "runtime_thread.c",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/file/guest.rs:stale_runtime_thread_c", res["errors"])

    def test_16_sync_detects_missing_reexport(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/sync.rs",
            "pub(crate) use crate::errno::{",
            "const LOCAL: u32 = 0; //",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/sync.rs:missing_errno_reexport", res["errors"])

    def test_17_sync_detects_missing_orbis_delegation(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/sync.rs",
            "crate::errno::orbis(errno)",
            "(0x8002_0000 | errno) as i32",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/sync.rs:missing_orbis_delegation", res["errors"])

    def test_18_time_detects_stale_compat_win(self) -> None:
        res = self._with_mutated(
            "crates/runtime/src/time.rs",
            "crates/runtime/src/os.rs",
            "src/compat_win.c",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/time.rs:stale_doc:src/compat_win.c", res["errors"])

    def test_19_launch_detects_stale_run_py_doc(self) -> None:
        res = self._with_mutated(
            "crates/core/src/launch.rs",
            "Implements the LOADEXEC loop in `crates/core::launch`",
            "Replaces `main` of `run.py`",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/core/src/launch.rs:stale_doc:Replaces `main` of `run.py`", res["errors"])

    def test_20_cli_main_detects_missing_playtest_usage(self) -> None:
        res = self._with_mutated(
            "crates/cli/src/main.rs",
            "//! uncharted-universal playtest     <route.json> [-- <runtime arguments>]\n",
            "",
        )
        self.assertFalse(res["ok"])
        self.assertIn("crates/cli/src/main.rs:missing_playtest_usage", res["errors"])

    def test_21_services_detects_missing_959_invariant(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_fixture(root)
            p = root / "crates/runtime/src/services.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("playgo_chunk_count", "removed"), encoding="utf-8")
            res = checker.audit_repo(root)
        self.assertFalse(res["ok"])
        self.assertIn("crates/runtime/src/services.rs:missing_959_invariant:playgo_chunk_count", res["errors"])

    def test_22_patches_detects_missing_824_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_fixture(root)
            p = root / "crates/core/src/patches.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("crates/runtime", "removed"), encoding="utf-8")
            res = checker.audit_repo(root)
        self.assertFalse(res["ok"])
        self.assertIn("crates/core/src/patches.rs:missing_824_runtime_reference", res["errors"])

    def test_23_doc_detects_oversized_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_fixture(root)
            p = root / "docs/wave81-imported-orbis-errno-shadps4-triage-and-bbrecomp-plan.md"
            p.write_text(p.read_text(encoding="utf-8") + ("x" * 5000), encoding="utf-8")
            res = checker.audit_repo(root)
        self.assertFalse(res["ok"])
        self.assertTrue(any("exceeds_4500_bytes" in e for e in res["errors"]))

    def test_24_doc_detects_missing_wave_section(self) -> None:
        res = self._with_mutated(
            "docs/wave81-imported-orbis-errno-shadps4-triage-and-bbrecomp-plan.md",
            "Wave 10",
            "Wave X",
        )
        self.assertFalse(res["ok"])
        self.assertIn(
            "docs/wave81-imported-orbis-errno-shadps4-triage-and-bbrecomp-plan.md:missing_section:Wave 10",
            res["errors"],
        )


if __name__ == "__main__":
    unittest.main()
