# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py covering live repo cleanliness and synthetic regressions for Wave 4 issues.
# How it fits: Verifies Wave 72 Wave 4 static invariants (#932, #967, #909, #895, #838, #837, #833).
# What to read next: tests/test_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = ROOT / "tools" / "check_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("wave72_wave4_auditor", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()
LIVE_REPO = Path(os.environ.get("UNCHARTED_TEST_REPO_ROOT", str(ROOT))).resolve()


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_valid_tree(base: Path) -> None:
    _write(
        base,
        "crates/cli/tests/cli.rs",
        "\n".join(
            [
                'const BIN: &str = env!("CARGO_BIN_EXE_uncharted-universal");',
                "struct TempDir;",
                "fn sfo() {}",
                "fn dump() {}",
                "fn uu() {}",
                "#[test] fn t1() {}",
                "#[test] fn t2() {}",
                "#[test] fn t3() {}",
                "#[test] fn t4() {}",
            ]
        ),
    )
    bc_body = "SideQueue\nDownloadOnSideQueue\nlanding_mutex\nshadow_mutex\nDeferGuestCopy\nBufferCache::CanDeferGuestCopy\n"
    _write(base, "gpu/shadps4/video_core/buffer_cache/buffer_cache.h", bc_body)
    _write(base, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", bc_body)
    _write(
        base,
        "gpu/CMakeLists.txt",
        "BB_PGO\n-fprofile-generate\n-fprofile-use=x\n-fprofile-update=atomic\n"
        + "EXCLUDE_FROM_ALL\n" * 6
        + "add_executable(demo main.cpp)\n",
    )
    _write(base, "gpu/shadps4/shader_recompiler/recompiler.cpp", "LowerWave64BallotPass(p);")
    _write(base, "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h", "void LowerWave64BallotPass();")
    _write(
        base,
        "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
        "void LowerWave64BallotPass() { /* Ballot */ }",
    )
    _write(base, "docs/shadps4-triage.md", "# shadPS4 triage\n## Per-game files\nbbport\n")
    _write(base, "docs/MODS.md", "# File mods\nUncharted\neboot.bin\n")
    _write(base, "crates/runtime/src/file.rs", "// /app0 mod overlay\npub fn from_io() {}\n")
    _write(base, "docs/shadps4-core-delta.md", "BB_SHADPS4_CORE_DIR\nbbport_core_boundary.h\nbbgpu.h\n")
    _write(
        base,
        "gpu/shim/bbport_core_boundary.h",
        "#define BBPORT_SHIM_BOUNDARY_VERSION 1\nAllowedShimHeaders\nbbgpu.h\nbbport_core_boundary.h\n",
    )
    _write(base, "SPEC.md", "# Uncharted Universal: spec for 1.0\n## Scope\n")
    _write(base, "docs/README.md", "../ROADMAP.md\n../SPEC.md\n")
    _write(base, "docs/ROADMAP.md", "See [ROADMAP.md](../ROADMAP.md).\n")
    _write(base, "ROADMAP.md", "# Roadmap\n" + ("Milestone details.\n" * 10))


def _issue_findings(report: dict[str, object], issue: str) -> list[dict[str, str]]:
    return [f for f in report["findings"] if f["issue"] == issue]


class Wave72Wave4AuditorTests(unittest.TestCase):
    def _run_synthetic(self, mutator=None) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _build_valid_tree(base)
            if mutator is not None:
                mutator(base)
            return AUDITOR.run_audit(base)

    def test_01_live_repo_clean(self) -> None:
        report = AUDITOR.run_audit(LIVE_REPO)
        self.assertTrue(report["clean"], report["findings"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_02_live_repo_cli_strict_json_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(LIVE_REPO), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["issues_checked"], ["#932", "#967", "#909", "#895", "#838", "#837", "#833"])

    def test_03_synthetic_baseline_clean(self) -> None:
        report = self._run_synthetic()
        self.assertTrue(report["clean"], report["findings"])
        self.assertEqual(report["wave"], 72)
        self.assertEqual(report["group"], "wave4")

    def test_04_json_schema_fields(self) -> None:
        report = self._run_synthetic()
        for key in ("wave", "group", "repo_root", "clean", "error_count", "warning_count", "issues_checked", "findings"):
            self.assertIn(key, report)

    def test_05_932_accepts_extracted_common_mod_rs(self) -> None:
        def mutate(base: Path) -> None:
            _write(base, "crates/cli/tests/cli.rs", "#[test] fn a(){}\n#[test] fn b(){}\n#[test] fn c(){}\n#[test] fn d(){}\n")
            _write(
                base,
                "crates/cli/tests/common/mod.rs",
                'env!("CARGO_BIN_EXE_uncharted-universal");\nstruct TempDir;\nfn sfo() {}\nfn dump() {}\nfn uu() {}\n',
            )

        report = self._run_synthetic(mutate)
        self.assertEqual(_issue_findings(report, "#932"), [])

    def test_06_932_missing_cli_rs_errors(self) -> None:
        report = self._run_synthetic(lambda b: (b / "crates/cli/tests/cli.rs").unlink())
        self.assertTrue(any(f["severity"] == "error" for f in _issue_findings(report, "#932")))

    def test_07_932_missing_sfo_fixture_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "crates/cli/tests/cli.rs"
            p.write_text(p.read_text().replace("fn sfo()", "fn other()"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#932"))

    def test_08_932_too_few_tests_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "crates/cli/tests/cli.rs"
            p.write_text(p.read_text().replace("#[test]", ""))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#932"))

    def test_09_967_missing_sidequeue_header_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "gpu/shadps4/video_core/buffer_cache/buffer_cache.h"
            p.write_text(p.read_text().replace("SideQueue", "MainQueue"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#967"))

    def test_10_967_missing_can_defer_guest_copy_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
            p.write_text(p.read_text().replace("BufferCache::CanDeferGuestCopy", "BufferCache::Removed"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#967"))

    def test_11_967_missing_landing_mutex_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
            p.write_text(p.read_text().replace("landing_mutex", "other_mutex"))

        report = self._run_synthetic(mutate)
        self.assertTrue(_issue_findings(report, "#967"))

    def test_12_909_missing_pgo_flag_errors(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "gpu/CMakeLists.txt"
            p.write_text(p.read_text().replace("-fprofile-update=atomic", ""))

        report = self._run_synthetic(mutate)
        self.assertTrue(any(f["severity"] == "error" for f in _issue_findings(report, "#909")))

    def test_13_909_few_exclude_from_all_warns(self) -> None:
        def mutate(base: Path) -> None:
            p = base / "gpu/CMakeLists.txt"
            p.write_text("BB_PGO\n-fprofile-generate\n-fprofile-use=x\n-fprofile-update=atomic\nEXCLUDE_FROM_ALL\nadd_executable(a a.c)\n")

        report = self._run_synthetic(mutate)
        self.assertTrue(any(f["severity"] == "warning" for f in _issue_findings(report, "#909")))

    def test_14_895_missing_recompiler_call_errors(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "gpu/shadps4/shader_recompiler/recompiler.cpp", "// removed")
        )
        self.assertTrue(_issue_findings(report, "#895"))

    def test_15_895_missing_pass_decl_errors(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h", "// empty")
        )
        self.assertTrue(_issue_findings(report, "#895"))

    def test_16_895_missing_ballot_logic_errors(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(
                b,
                "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
                "// pass body removed\n",
            )
        )
        self.assertTrue(_issue_findings(report, "#895"))

    def test_17_838_missing_triage_heading_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "docs/shadps4-triage.md", "# Other\n"))
        self.assertTrue(_issue_findings(report, "#838"))

    def test_18_838_missing_mods_doc_errors(self) -> None:
        report = self._run_synthetic(lambda b: (b / "docs/MODS.md").unlink())
        self.assertTrue(_issue_findings(report, "#838"))

    def test_19_838_missing_overlay_in_file_rs_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "crates/runtime/src/file.rs", "fn nope() {}"))
        self.assertTrue(_issue_findings(report, "#838"))

    def test_20_837_missing_boundary_version_errors(self) -> None:
        report = self._run_synthetic(
            lambda b: _write(b, "gpu/shim/bbport_core_boundary.h", "AllowedShimHeaders\nbbgpu.h\nbbport_core_boundary.h\n")
        )
        self.assertTrue(_issue_findings(report, "#837"))

    def test_21_837_missing_delta_doc_core_var_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "docs/shadps4-core-delta.md", "bbport_core_boundary.h\nbbgpu.h\n"))
        self.assertTrue(_issue_findings(report, "#837"))

    def test_22_833_roadmap_redirect_broken_errors(self) -> None:
        report = self._run_synthetic(lambda b: _write(b, "docs/ROADMAP.md", "Moved nowhere.\n"))
        self.assertTrue(any(f["severity"] == "error" for f in _issue_findings(report, "#833")))

    def test_23_833_bloated_roadmap_stub_warns_and_strict_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _build_valid_tree(base)
            _write(base, "docs/ROADMAP.md", "../ROADMAP.md\n" + ("extra line\n" * 8))
            with contextlib.redirect_stdout(io.StringIO()):
                rc_normal = AUDITOR.main(["--repo-root", str(base)])
                rc_strict = AUDITOR.main(["--repo-root", str(base), "--strict"])
        self.assertEqual(rc_normal, 0)
        self.assertEqual(rc_strict, 1)

    def test_24_cli_error_exit_code_and_text_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _build_valid_tree(base)
            (base / "SPEC.md").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(base)])
        self.assertEqual(rc, 1)
        self.assertIn("FAIL", buf.getvalue())
        self.assertIn("#833", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
