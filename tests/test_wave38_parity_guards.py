# SPDX-License-Identifier: GPL-2.0-or-later
"""Wave Train 8 parity guards and bbport: marker checker tests.

All tests in this module are read-only and MUST pass on the current repository
state (do not assert un-refactored tech debt is already removed).
Uses the Python standard library only.
"""

from __future__ import annotations

import importlib.util
import io
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_checker_module():
    checker_path = REPO_ROOT / "tools" / "check_bbport_markers.py"
    spec = importlib.util.spec_from_file_location("check_bbport_markers", checker_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {checker_path}")
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_text(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


class TestWave38DocsAndChecker(unittest.TestCase):
    """Verify Wave 4/5 docs exist and tools/check_bbport_markers.py behaves accurately."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker_module()

    def test_audit_doc_references_all_wave4_issues(self) -> None:
        doc = REPO_ROOT / "docs" / "gpu-vendor-markers-audit.md"
        self.assertTrue(doc.is_file(), f"Missing {doc}")
        text = doc.read_text(encoding="utf-8")
        for issue in ("#841", "#842", "#843", "#845"):
            self.assertIn(issue, text)
        self.assertIn("6849d33c", text)
        self.assertIn("#1153", text)

    def test_tech_debt_plan_references_all_wave5_issues(self) -> None:
        doc = REPO_ROOT / "docs" / "tech-debt-wave38-plan.md"
        self.assertTrue(doc.is_file(), f"Missing {doc}")
        text = doc.read_text(encoding="utf-8")
        for issue in ("#933", "#937", "#938", "#940", "#943"):
            self.assertIn(issue, text)

    def test_manifest_covers_expected_vendor_issues(self) -> None:
        covered_issues = {issue for entry in self.checker.AUDITED_FILES for issue in entry.issues}
        self.assertEqual(covered_issues, {"#841", "#842", "#843", "#845"})
        paths = [entry.path for entry in self.checker.AUDITED_FILES]
        self.assertEqual(len(paths), len(set(paths)), "Duplicate paths in AUDITED_FILES")

    def test_checker_passes_when_all_present_files_marked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_text(root, "gpu/VENDOR.txt", "upstream b4e7ae7\nLocal changes are marked with \"bbport:\" comments\n")
            for entry in self.checker.AUDITED_FILES:
                _write_text(root, entry.path, "// bbport: synthetic test marker\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = self.checker.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 0, buf.getvalue())

    def test_checker_fails_when_audited_file_missing_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_text(root, "gpu/VENDOR.txt", "upstream b4e7ae7\nbbport:\n")
            target = self.checker.AUDITED_FILES[0].path
            _write_text(root, target, "// unmarked vendor file\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = self.checker.main(["--repo-root", str(root)])
            output = buf.getvalue()
            self.assertNotEqual(rc, 0, output)
            self.assertIn(target, output)
            self.assertIn("[FAIL]", output)

    def test_checker_strict_mode_flags_missing_audited_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_text(root, "gpu/VENDOR.txt", "upstream b4e7ae7\nbbport:\n")
            buf_default = io.StringIO()
            with redirect_stdout(buf_default):
                rc_default = self.checker.main(["--repo-root", str(root)])
            self.assertEqual(rc_default, 0, buf_default.getvalue())

            buf_strict = io.StringIO()
            with redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--strict"])
            self.assertNotEqual(rc_strict, 0, buf_strict.getvalue())

    def test_checker_fails_when_vendor_txt_missing_or_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf_missing = io.StringIO()
            with redirect_stdout(buf_missing):
                rc_missing = self.checker.main(["--repo-root", str(root)])
            self.assertNotEqual(rc_missing, 0, buf_missing.getvalue())
            self.assertIn("gpu/VENDOR.txt", buf_missing.getvalue())

            _write_text(root, "gpu/VENDOR.txt", "no provenance tokens here\n")
            buf_bad = io.StringIO()
            with redirect_stdout(buf_bad):
                rc_bad = self.checker.main(["--repo-root", str(root)])
            self.assertNotEqual(rc_bad, 0, buf_bad.getvalue())
            self.assertIn("b4e7ae7", buf_bad.getvalue())


class TestWave38StaticParityGuards(unittest.TestCase):
    """Non-breaking invariants over current files referenced by #933, #937, #938, #940, #943."""

    def _read(self, rel_path: str) -> str:
        path = REPO_ROOT / rel_path
        self.assertTrue(path.is_file(), f"Expected repository file to exist: {rel_path}")
        return path.read_text(encoding="utf-8", errors="replace")

    def test_vendor_txt_has_provenance_tokens(self) -> None:
        text = self._read("gpu/VENDOR.txt")
        self.assertIn("b4e7ae7", text)
        self.assertIn("bbport:", text)

    def test_issue_933_patch_and_hash_modules_present(self) -> None:
        cheats = self._read("crates/core/src/cheats.rs")
        patches = self._read("crates/core/src/patches.rs")
        bundle = self._read("crates/core/src/bundle.rs")
        game_dl = self._read("crates/core/src/game_download.rs")
        self.assertIn("to_cheats_bin", cheats)
        self.assertIn("BBPATCH2", cheats)
        self.assertIn("to_patches_bin", patches)
        self.assertIn("sha256_hex", bundle)
        self.assertIn("is_sha256_hex", game_dl)

    def test_issue_937_pad_token_sources_present(self) -> None:
        playtest = self._read("crates/core/src/playtest.rs")
        pad_read = self._read("crates/runtime/src/pad/read.rs")
        self.assertIn("PAD_BUTTON_TOKENS", playtest)
        self.assertIn("const NAMES:", pad_read)

    def test_issue_938_game_metadata_and_prepare_present(self) -> None:
        prepare = self._read("crates/core/src/prepare.rs")
        setup = self._read("crates/core/src/setup.rs")
        android_game = self._read("android/apk/src/game.rs")
        dump_rs = self._read("crates/core/src/dump.rs")
        self.assertIn("BB_GAME_DIR", prepare)
        self.assertIn("dump_folder", setup)
        self.assertIn("AndroidGame", android_game)
        for exe in ("eboot.bin", "big2-ps4_Shipping.elf", "big3-ps4_Shipping.elf"):
            self.assertIn(exe, android_game)
        self.assertIn("self_is_plain", dump_rs)

    def test_issue_940_display_and_aspect_surfaces_present(self) -> None:
        aspect = self._read("crates/core/src/aspect.rs")
        display = self._read("crates/runtime/src/display.rs")
        self.assertIn("resize_needs_restart", aspect)
        self.assertIn("ResizeMonitor", display)
        for export in (
            "uncharted_runtime_display_fov",
            "uncharted_runtime_movie_fit_rect",
            "uncharted_runtime_resize_needs_restart",
            "uncharted_runtime_safe_area",
        ):
            self.assertIn(export, display)

    def test_issue_943_tune_and_settings_present(self) -> None:
        tune = self._read("crates/core/src/tune.rs")
        settings = self._read("app/src/vm/settings.rs")
        self.assertIn("parse_bench", tune)
        self.assertIn("bench_from_reports", settings)


if __name__ == "__main__":
    unittest.main()
