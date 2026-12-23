# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Waves 94-96 imported shadps4 BufferCache deduplication (#967) and shadowed log.h/triage/core-delta parity (#842, #843, #837).
# How it fits: Pure Python 3 stdlib unittest suite exercising tools/check_wave94_96_imported_shadps4_buffer_cache_and_vendor_hygiene.py on the live repo and synthetic fixtures.
# What to read next: tools/check_wave94_96_imported_shadps4_buffer_cache_and_vendor_hygiene.py and docs/wave92-96-imported-bbcpu-bbrecomp-and-shadps4-dedup.md.
"""24 unit tests for Waves 94-96 imported shadps4 BufferCache and vendor hygiene (#967, #842, #843, #837)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave94_96_imported_shadps4_buffer_cache_and_vendor_hygiene.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_wave94_96", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_fixture(root: Path) -> None:
    _write(
        root,
        CHECKER.BC_H_REL,
        "u64 NormalizeLandingTick(u64 t) const;\nvoid RecordLandingFlushStat();\n"
        "void SnapshotLandingGuard(Landing& l, u64 n);\nbool EnqueueLandings(int x, bool g);\n",
    )
    _write(
        root,
        CHECKER.BC_CPP_REL,
        "static void AppendCoalescedSideCopy(int a) {}\n"
        "bool SubmitCopy(int x) { return true; }\n"
        "void dl() { AppendCoalescedSideCopy(1); side.SubmitCopy(1); }\n"
        "void rb() { AppendCoalescedSideCopy(2); side.SubmitCopy(2); }\n"
        "void ex() { side.SubmitCopy(3); }\n"
        "u64 NormalizeLandingTick(u64 t) const { return t; }\n"
        "bool EnqueueLandings(int x, bool g) { return true; }\n"
        "void d1() { DeferGuestCopyBatch({&single, 1}, gated, unhandled); NormalizeLandingTick(1); RecordLandingFlushStat(); EnqueueLandings(1, true); }\n"
        "void d2() { NormalizeLandingTick(2); RecordLandingFlushStat(); EnqueueLandings(2, true); }\n",
    )
    _write(
        root,
        CHECKER.SHAD_LOG_REL,
        "// bbport: shadowed by gpu/shim/common/logging/log.h\n#include <fmt/format.h>\n"
        "constexpr const char* basename(const char* p) { return p; }\n#define LOG_GENERIC(a, b, c, ...)\n",
    )
    _write(root, CHECKER.SHIM_LOG_REL, "// bbport: shim logger\n#include <fmt/format.h>\n")
    _write(root, CHECKER.TRIAGE_REL, "\n".join(CHECKER._TRIAGE_REQUIRED_PATHS) + "\n")
    _write(root, CHECKER.DELTA_REL, "\n".join(CHECKER._DELTA_REQUIRED_HEADERS) + "\n")
    _write(root, CHECKER.DOC_REL, "Waves 92 93 94 95 96 #928 #929 #967 #842\n")


class TestWave94To96ImportedShadps4AndVendorHygiene(unittest.TestCase):
    def test_01_live_repo_passes_strict_audit(self) -> None:
        report = CHECKER.audit_repo(REPO_ROOT)
        self.assertTrue(report["ok"], msg=json.dumps(report["failures"], indent=2))
        self.assertEqual(report["failure_count"], 0)

    def test_02_live_cli_strict_json_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["waves"], [94, 95, 96])

    def test_03_live_cli_human_summary_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("[wave94-96] PASS", buf.getvalue())

    def test_04_live_buffer_cache_shares_coalesced_side_copy(self) -> None:
        bc = (REPO_ROOT / CHECKER.BC_CPP_REL).read_text(encoding="utf-8")
        self.assertGreaterEqual(bc.count("AppendCoalescedSideCopy("), 3)

    def test_05_live_buffer_cache_shares_landing_helpers(self) -> None:
        bc = (REPO_ROOT / CHECKER.BC_CPP_REL).read_text(encoding="utf-8")
        self.assertIn("DeferGuestCopyBatch({&single, 1}, gated, unhandled);", bc)
        self.assertGreaterEqual(bc.count("NormalizeLandingTick("), 3)
        self.assertGreaterEqual(bc.count("SnapshotLandingGuard("), 2)
        self.assertGreaterEqual(bc.count("EnqueueLandings("), 3)

    def test_06_live_shadowed_log_h_free_of_spdlog_and_relative_escapes(self) -> None:
        log_h = (REPO_ROOT / CHECKER.SHAD_LOG_REL).read_text(encoding="utf-8")
        self.assertNotIn("<spdlog/", log_h)
        self.assertNotIn("../../", log_h)
        self.assertIn("<fmt/format.h>", log_h)
        self.assertIn("basename(", log_h)
        self.assertIn("LOG_GENERIC(", log_h)

    def test_07_live_shadps4_triage_contains_all_tracked_paths(self) -> None:
        triage = (REPO_ROOT / CHECKER.TRIAGE_REL).read_text(encoding="utf-8")
        for rel in CHECKER._TRIAGE_REQUIRED_PATHS:
            self.assertIn(rel, triage)

    def test_08_live_shadps4_core_delta_contains_all_shim_headers(self) -> None:
        delta = (REPO_ROOT / CHECKER.DELTA_REL).read_text(encoding="utf-8")
        for hdr in CHECKER._DELTA_REQUIRED_HEADERS:
            self.assertIn(hdr, delta)

    def test_09_synthetic_valid_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            self.assertTrue(CHECKER.audit_repo(root)["ok"])

    def test_10_missing_buffer_cache_h_helper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.BC_H_REL, "class BufferCache {};\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("buffer_cache_h_landing_helpers", [f["check"] for f in res["failures"]])

    def test_11_missing_coalesced_side_copy_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            bc = (root / CHECKER.BC_CPP_REL).read_text(encoding="utf-8").replace("AppendCoalescedSideCopy", "Noop")
            _write(root, CHECKER.BC_CPP_REL, bc)
            res = CHECKER.audit_repo(root)
            self.assertIn("buffer_cache_coalesced_side_copy_helper", [f["check"] for f in res["failures"]])

    def test_12_missing_sidequeue_submit_copy_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            bc = (root / CHECKER.BC_CPP_REL).read_text(encoding="utf-8").replace("SubmitCopy", "InlineSubmit")
            _write(root, CHECKER.BC_CPP_REL, bc)
            res = CHECKER.audit_repo(root)
            self.assertIn("buffer_cache_sidequeue_submit_copy", [f["check"] for f in res["failures"]])

    def test_13_missing_defer_batch_delegation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            bc = (root / CHECKER.BC_CPP_REL).read_text(encoding="utf-8").replace("DeferGuestCopyBatch({&single, 1}, gated, unhandled);", "")
            _write(root, CHECKER.BC_CPP_REL, bc)
            res = CHECKER.audit_repo(root)
            self.assertIn("buffer_cache_defer_delegation_and_shared_enqueue", [f["check"] for f in res["failures"]])

    def test_14_missing_enqueue_landings_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            bc = (root / CHECKER.BC_CPP_REL).read_text(encoding="utf-8").replace("EnqueueLandings", "OldQueue")
            _write(root, CHECKER.BC_CPP_REL, bc)
            res = CHECKER.audit_repo(root)
            self.assertIn("buffer_cache_defer_delegation_and_shared_enqueue", [f["check"] for f in res["failures"]])

    def test_15_spdlog_include_in_shadowed_log_h_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            log_h = (root / CHECKER.SHAD_LOG_REL).read_text(encoding="utf-8") + "#include <spdlog/spdlog.h>\n"
            _write(root, CHECKER.SHAD_LOG_REL, log_h)
            res = CHECKER.audit_repo(root)
            self.assertIn("shadowed_log_h_no_external_spdlog_include", [f["check"] for f in res["failures"]])

    def test_16_relative_escape_in_shadowed_log_h_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            log_h = (root / CHECKER.SHAD_LOG_REL).read_text(encoding="utf-8") + '#include "../../shim/common/logging/log.h"\n'
            _write(root, CHECKER.SHAD_LOG_REL, log_h)
            res = CHECKER.audit_repo(root)
            self.assertIn("shadowed_log_h_no_external_spdlog_include", [f["check"] for f in res["failures"]])

    def test_17_spdlog_include_in_shim_log_h_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.SHIM_LOG_REL, "#include <spdlog/spdlog.h>\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("shadowed_log_h_no_external_spdlog_include", [f["check"] for f in res["failures"]])

    def test_18_missing_triage_path_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.TRIAGE_REL, "gpu/shadps4/common/logging/log.h\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("shadps4_triage_catalogs_modified_paths", [f["check"] for f in res["failures"]])

    def test_19_missing_core_delta_header_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.DELTA_REL, "bbport_page_align.h\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("shadps4_core_delta_lists_all_shim_headers", [f["check"] for f in res["failures"]])

    def test_20_missing_blueprint_doc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            (root / CHECKER.DOC_REL).unlink()
            res = CHECKER.audit_repo(root)
            self.assertFalse(res["ok"])

    def test_21_incomplete_blueprint_doc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            _write(root, CHECKER.DOC_REL, "Wave 92 only\n")
            res = CHECKER.audit_repo(root)
            self.assertIn("wave92_96_blueprint_present", [f["check"] for f in res["failures"]])

    def test_22_invalid_utf8_in_buffer_cache_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_fixture(root)
            (root / CHECKER.BC_CPP_REL).write_bytes(b"\xff\xfe")
            res = CHECKER.audit_repo(root)
            self.assertIn("valid_utf8", [f["check"] for f in res["failures"]])

    def test_23_non_strict_cli_returns_zero_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp])
            self.assertEqual(rc, 0)
            self.assertIn("[wave94-96] FAIL", buf.getvalue())

    def test_24_strict_cli_returns_one_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--root", tmp, "--strict"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
