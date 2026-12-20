# Teaching guide — What it does: Unit tests for tools/check_apple_803_recomp_and_adr0006.py (Refs #396, #834).
# How it fits: Verifies Wave Train 18 Wave 3 live-repo report mode, defective fixture detection across all 3 checks, and clean fixture strict-mode pass.
# What to read next: tools/check_apple_803_recomp_and_adr0006.py and docs/adr/0006-apple-recompiled-metal.md.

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_apple_803_recomp_and_adr0006.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_apple_803_recomp_and_adr0006", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(
        root,
        "crates/recomp/src/lib.rs",
        "pub const GUEST_BASE: u64 = 0x7020000000;\n// imports bbnet20\n",
    )
    _write(root, "apple/u1_gen.c", "// committed generated file\n")
    _write(
        root,
        "docs/apple/feasibility-211.md",
        "Install is by Xcode signing over a cable.\n"
        "The synthetic Metal probe was not executed in this run.\n",
    )
    _write(
        root,
        "docs/apple/peer-findings-2026-11.md",
        "| `truwa/nathan-drake-collection-macos` | unlicensed |\n",
    )
    _write(
        root,
        "docs/apple/metal-peers.md",
        "bloodborne-runtime's renderer_metal remains the base.\n",
    )


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "crates/recomp/src/lib.rs",
        "// SPDX-License-Identifier: GPL-2.0-only\n"
        "pub struct RecompConfig { pub guest_base: u64 }\n",
    )
    _write(root, "tests/recomp/test_synthetic.c", "// authored synthetic code test\n")
    _write(
        root,
        "docs/apple/feasibility-211.md",
        "Historical note (superseded by SideStore): Xcode signing over a cable.\n"
        "Historical note (superseded by tests/apple_metal/): synthetic Metal probe was not executed.\n",
    )
    _write(
        root,
        "docs/apple/peer-findings-2026-11.md",
        "| `truwa/nathan-drake-collection-macos` (renamed to `macgametest/nathan-drake-collection-macos`) |\n",
    )
    _write(
        root,
        "docs/apple/metal-peers.md",
        "Historical (superseded by Route A lumen-emu): renderer_metal remains the base.\n",
    )


class Apple803RecompAndAdr0006Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_live_repo_report_mode_exits_zero_with_schema(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [396, 834])
        self.assertIn(payload["status"], {"clean", "findings"})
        for key in (
            "recomp_803_no_hardcoded_bb_addresses",
            "recomp_803_synthetic_generator_tests",
            "apple_docs_adr0006_alignment_834",
        ):
            self.assertIn(key, payload["checks"])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_flags_all_checks_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.checker.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            checks = {item["check"] for item in report["findings"]}
            self.assertIn("recomp_hardcoded_bb_guest_base", checks)
            self.assertIn("recomp_committed_generated_output", checks)
            self.assertIn("recomp_missing_synthetic_tests", checks)
            self.assertIn("recomp_missing_gpl2_spdx_notice", checks)
            self.assertIn("recomp_forbidden_bbnet20_reference", checks)
            self.assertIn("apple_doc_unmarked_xcode_cable_signing", checks)
            self.assertIn("apple_doc_unmarked_unrun_metal_probe", checks)
            self.assertIn("apple_doc_unmarked_truwa_repo_name", checks)
            self.assertIn("apple_doc_unmarked_renderer_metal_base", checks)

            code_default, _ = self._run_cli("--root", str(root))
            self.assertEqual(code_default, 0)

            code_strict, out_strict = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code_strict, 1)
            self.assertEqual(json.loads(out_strict)["finding_count"], report["finding_count"])

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "clean")
            self.assertEqual(payload["finding_count"], 0)


if __name__ == "__main__":
    sys.exit(unittest.main())
