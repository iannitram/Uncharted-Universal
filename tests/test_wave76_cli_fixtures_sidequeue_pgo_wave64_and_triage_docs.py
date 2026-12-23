# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 76 Wave 4 invariant auditor across all 7 issues and CLI modes.
# How it fits: Verifies positive, negative, optional-file, UTF-8 error, and CLI contracts in-process or skips.
# What to read next: tools/check_wave76_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py.
"""Unit tests for Wave 76 Wave 4 auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave76_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py"
)
SPEC = importlib.util.spec_from_file_location("wave76_w4_auditor", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/cli/tests/cli.rs",
        "#[test]\nfn a(){}\n#[test]\nfn b(){}\n#[test]\nfn c(){}\n#[test]\nfn d(){}\n"
        "const BIN: &str = env!(\"CARGO_BIN_EXE_uncharted-universal\");\n"
        "struct TempDir;\nfn sfo() {}\nfn dump() {}\nfn uu() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
        "class SideQueue {};\nvoid DownloadOnSideQueue();\nint landing_mutex;\nint shadow_mutex;\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "SideQueue q;\nvoid DownloadOnSideQueue() { landing_mutex; shadow_mutex; DeferGuestCopy(); }\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "option(BB_PGO \"pgo\" OFF)\n# -fprofile-generate -fprofile-use=x -fprofile-update=atomic\n"
        "add_executable(a EXCLUDE_FROM_ALL a.cpp)\nadd_executable(b EXCLUDE_FROM_ALL b.cpp)\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/recompiler.cpp",
        "LowerWave64BallotPass(program);\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h",
        "void LowerWave64BallotPass(IR::Program& program);\n",
    )
    _write(
        root,
        "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp",
        "void LowerWave64BallotPass(IR::Program& program) { Ballot(); }\n",
    )
    _write(
        root,
        "docs/shadps4-triage.md",
        "# shadPS4 triage\n\n## Per-game files\n\nUses bbport notes.\n",
    )
    _write(
        root,
        "docs/MODS.md",
        "# File mods\n\nUncharted overlay for eboot.bin.\n",
    )
    _write(
        root,
        "crates/runtime/src/file.rs",
        "const APP: &str = \"/app0\";\nmod overlay;\npub fn from_io() {}\n",
    )
    _write(
        root,
        "docs/shadps4-core-delta.md",
        "BB_SHADPS4_CORE_DIR uses bbport_core_boundary.h and bbgpu.h.\n",
    )
    _write(
        root,
        "gpu/shim/bbport_core_boundary.h",
        "#define BBPORT_SHIM_BOUNDARY_VERSION 1\n// AllowedShimHeaders bbgpu.h bbport_core_boundary.h\n",
    )
    _write(
        root,
        "SPEC.md",
        "# Uncharted Universal: spec for 1.0\n\n## Overview\n",
    )
    _write(
        root,
        "docs/README.md",
        "See ../ROADMAP.md and ../SPEC.md.\n",
    )
    _write(root, "docs/ROADMAP.md", "Moved to ../ROADMAP.md.\n")
    _write(
        root,
        "ROADMAP.md",
        "# Uncharted Universal Roadmap\n\nMilestone tracking for desktop and Android builds.\n",
    )


class TestWave76Wave4(unittest.TestCase):
    def _with_repo(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        _build_clean_repo(root)
        return root

    def _issue_errors(self, report: dict, issue: int) -> list[dict]:
        return [f for f in report["findings"] if f["issue"] == issue]

    def test_01_wave_and_issues_constants(self) -> None:
        self.assertEqual(MOD.WAVE, 76)
        self.assertEqual(MOD.ISSUES, (932, 967, 909, 895, 838, 837, 833))

    def test_02_clean_repo_passes(self) -> None:
        root = self._with_repo()
        report = MOD.audit_repo(root)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(report["by_issue"], {str(i): 0 for i in MOD.ISSUES})

    def test_03_run_audit_alias(self) -> None:
        root = self._with_repo()
        self.assertIs(MOD.run_audit, MOD.audit_repo)
        self.assertEqual(MOD.run_audit(root), MOD.audit_repo(root))

    def test_04_empty_root_reports_all_issues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = MOD.audit_repo(Path(td))
            self.assertFalse(report["ok"])
            self.assertFalse(report["clean"])
            for issue in MOD.ISSUES:
                self.assertGreater(report["by_issue"][str(issue)], 0)

    def test_05_932_helpers_from_common_mod(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "crates/cli/tests/cli.rs",
            "mod common;\n#[test] fn a(){}\n#[test] fn b(){}\n#[test] fn c(){}\n#[test] fn d(){}\n",
        )
        _write(
            root,
            "crates/cli/tests/common/mod.rs",
            "CARGO_BIN_EXE_uncharted-universal TempDir fn sfo() {} fn dump() {} fn uu() {}\n",
        )
        self.assertTrue(MOD.audit_repo(root)["clean"])

    def test_06_932_insufficient_tests(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "crates/cli/tests/cli.rs",
            "#[test] fn a(){}\nCARGO_BIN_EXE_uncharted-universal TempDir fn sfo() {} fn dump() {} fn uu() {}\n",
        )
        self.assertTrue(self._issue_errors(MOD.audit_repo(root), 932))

    def test_07_932_missing_helper_token(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "crates/cli/tests/cli.rs",
            "#[test] fn a(){}\n#[test] fn b(){}\n#[test] fn c(){}\n#[test] fn d(){}\n"
            "CARGO_BIN_EXE_uncharted-universal TempDir fn sfo() {} fn dump() {}\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 932)
        self.assertEqual(len(errs), 1)
        self.assertIn("fn uu(", errs[0]["message"])

    def test_08_967_missing_defer_guest_copy(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
            "SideQueue DownloadOnSideQueue landing_mutex shadow_mutex\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 967)
        self.assertEqual(len(errs), 1)
        self.assertIn("DeferGuestCopy", errs[0]["message"])

    def test_09_967_missing_header_mutex(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
            "SideQueue DownloadOnSideQueue landing_mutex\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 967)
        self.assertEqual(len(errs), 1)
        self.assertIn("shadow_mutex", errs[0]["message"])

    def test_10_909_missing_exclude_from_all_count(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "gpu/CMakeLists.txt",
            "BB_PGO -fprofile-generate -fprofile-use=x -fprofile-update=atomic\n"
            "add_executable(a EXCLUDE_FROM_ALL a.cpp)\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 909)
        self.assertEqual(len(errs), 1)
        self.assertIn("EXCLUDE_FROM_ALL", errs[0]["message"])

    def test_11_909_missing_atomic_flag(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "gpu/CMakeLists.txt",
            "BB_PGO -fprofile-generate -fprofile-use=x\n"
            "add_executable(a EXCLUDE_FROM_ALL a.cpp)\nadd_executable(b EXCLUDE_FROM_ALL b.cpp)\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 909)
        self.assertEqual(len(errs), 1)
        self.assertIn("-fprofile-update=atomic", errs[0]["message"])

    def test_12_895_missing_call_in_recompiler(self) -> None:
        root = self._with_repo()
        _write(root, "gpu/shadps4/shader_recompiler/recompiler.cpp", "void Compile() {}\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 895)), 1)

    def test_13_895_missing_header_declaration(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h",
            "void OtherPass(IR::Program& program);\n",
        )
        errs = self._issue_errors(MOD.audit_repo(root), 895)
        self.assertEqual(len(errs), 1)
        self.assertIn("void LowerWave64BallotPass(", errs[0]["message"])

    def test_14_838_missing_triage_heading(self) -> None:
        root = self._with_repo()
        _write(root, "docs/shadps4-triage.md", "# shadPS4 triage\nbbport\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 838)), 1)

    def test_15_838_missing_overlay_in_file_rs(self) -> None:
        root = self._with_repo()
        _write(root, "crates/runtime/src/file.rs", "const A: &str = \"/app0\";\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 838)), 2)

    def test_16_837_missing_boundary_macro(self) -> None:
        root = self._with_repo()
        _write(
            root,
            "gpu/shim/bbport_core_boundary.h",
            "AllowedShimHeaders bbgpu.h bbport_core_boundary.h\n",
        )
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 837)), 1)

    def test_17_837_missing_doc_token(self) -> None:
        root = self._with_repo()
        _write(root, "docs/shadps4-core-delta.md", "bbport_core_boundary.h bbgpu.h\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 837)), 1)

    def test_18_833_docs_roadmap_too_long(self) -> None:
        root = self._with_repo()
        _write(root, "docs/ROADMAP.md", "../ROADMAP.md\n" + ("x" * 1024))
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 833)), 1)

    def test_19_833_root_roadmap_too_short(self) -> None:
        root = self._with_repo()
        _write(root, "ROADMAP.md", "  short roadmap  \n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 833)), 1)

    def test_20_833_missing_spec_section(self) -> None:
        root = self._with_repo()
        _write(root, "SPEC.md", "# Uncharted Universal: spec for 1.0\n")
        self.assertEqual(len(self._issue_errors(MOD.audit_repo(root), 833)), 1)

    def test_21_invalid_utf8_emits_error(self) -> None:
        root = self._with_repo()
        (root / "SPEC.md").write_bytes(b"\xff\xfe\xfd")
        errs = self._issue_errors(MOD.audit_repo(root), 833)
        self.assertTrue(errs)
        self.assertEqual(errs[0]["severity"], "error")

    def test_22_cli_json_clean_exit_zero(self) -> None:
        root = self._with_repo()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(root), "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["wave"], 76)
        self.assertTrue(parsed["clean"])

    def test_23_cli_repo_root_alias_and_error_exit(self) -> None:
        root = self._with_repo()
        (root / "ROADMAP.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(root), "--json"])
        self.assertEqual(rc, 1)
        parsed = json.loads(buf.getvalue())
        self.assertFalse(parsed["ok"])

    def test_24_cli_strict_text_mode(self) -> None:
        root = self._with_repo()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(root), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Wave 76 (OK)", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
