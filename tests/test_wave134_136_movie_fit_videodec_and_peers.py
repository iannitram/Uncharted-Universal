# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for tools/check_wave134_136_movie_fit_videodec_and_peers.py.
# How it fits: Verifies real-repo pass, --strict/--json CLI output, and synthetic mutation failures.
# What to read next: tools/check_wave134_136_movie_fit_videodec_and_peers.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools/check_wave134_136_movie_fit_videodec_and_peers.py"

SPEC = importlib.util.spec_from_file_location("check_wave134_136", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

FILES = [
    "gpu/shim/bbport_movie.h",
    "gpu/shim/bbport_movie.cpp",
    "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
    "gpu/VENDOR.txt",
    "docs/shadps4-triage.md",
    "tests/test_movie_scaling.cpp",
    "PEERS.md",
    "docs/wave132-136-imported-bbcpu-f16c-bbrecomp-rip-movie-fit-and-peers.md",
]


def _clone_subset(dst: Path) -> None:
    for rel in FILES:
        src = REPO_ROOT / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def _check_map(res: dict) -> dict[str, bool]:
    return {c["id"]: c["ok"] for c in res["checks"]}


class Wave134136AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _clone_subset(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mutate(self, rel: str, old: str, new: str) -> None:
        p = self.root / rel
        txt = p.read_text(encoding="utf-8")
        self.assertIn(old, txt)
        p.write_text(txt.replace(old, new), encoding="utf-8")

    def test_01_real_repo_passes(self) -> None:
        res = MOD.audit(REPO_ROOT)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["failed"], 0)

    def test_02_strict_cli_passes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("Summary:", buf.getvalue())

    def test_03_json_cli_with_repo_root_alias(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertTrue(data["strict"])

    def test_04_missing_movie_h_fails_strict(self) -> None:
        (self.root / FILES[0]).unlink()
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_h_exists"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(MOD.main(["--root", str(self.root), "--strict"]), 1)

    def test_05_missing_movie_fit_struct_fails(self) -> None:
        self._mutate(FILES[0], "struct MovieFitRect", "struct RemovedRect")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_h_struct"])

    def test_06_missing_align_even_fails(self) -> None:
        self._mutate(FILES[0], "constexpr std::uint32_t AlignEvenExtent(", "uint32_t RemovedAlign(")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_h_align_even"])

    def test_07_missing_compute_fit_fails(self) -> None:
        self._mutate(FILES[0], "constexpr MovieFitRect ComputeMovieFitRect(", "MovieFitRect RemovedCompute(")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_h_compute_fit"])

    def test_08_missing_zero_guard_in_header_fails(self) -> None:
        self._mutate(FILES[0], "return {0u, 0u, 0u, 0u};", "return {1u, 1u, 0u, 0u};")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_h_zero_guard"])

    def test_09_movie_cpp_missing_align_even_fails(self) -> None:
        self._mutate(FILES[1], "AlignEvenExtent(w), AlignEvenExtent(h)", "w, h")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_cpp_align_even"])

    def test_10_movie_cpp_missing_compute_fit_fails(self) -> None:
        self._mutate(FILES[1], "ComputeMovieFitRect(display_w, display_h, frame_w, frame_h)", "{}")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_cpp_compute_fit"])

    def test_11_movie_cpp_missing_tolerance_fails(self) -> None:
        self._mutate(FILES[1], "diff * 100 <= std::min(lhs, rhs)", "false")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_cpp_tolerance"])

    def test_12_videodec_missing_compute_fit_fails(self) -> None:
        self._mutate(FILES[2], "BbMovie::ComputeMovieFitRect(", "ManualFit(")
        self.assertFalse(_check_map(MOD.audit(self.root))["videodec_uses_compute_fit"])

    def test_13_videodec_missing_zero_guard_fails(self) -> None:
        self._mutate(FILES[2], "if (fit.width == 0u || fit.height == 0u)", "if (false)")
        self.assertFalse(_check_map(MOD.audit(self.root))["videodec_zero_guard"])

    def test_25_videodec_missing_signed_frame_guard_fails(self) -> None:
        self._mutate(FILES[2], "if (frame.width <= 0 || frame.height <= 0)", "if (false)")
        self.assertFalse(_check_map(MOD.audit(self.root))["videodec_zero_guard"])

    def test_14_gpu_vendor_missing_wave134_fails(self) -> None:
        self._mutate(FILES[3], "Wave 134", "Wave 100")
        self.assertFalse(_check_map(MOD.audit(self.root))["gpu_vendor_wave134"])

    def test_15_triage_missing_wave134_fails(self) -> None:
        self._mutate(FILES[4], "Wave 134", "Wave 100")
        self.assertFalse(_check_map(MOD.audit(self.root))["triage_wave134"])

    def test_16_movie_test_missing_assertions_fails(self) -> None:
        self._mutate(FILES[5], "BbMovie::ComputeMovieFitRect(", "RemovedFit(")
        self.assertFalse(_check_map(MOD.audit(self.root))["movie_test_wave134"])

    def test_17_peers_missing_lumen_emu_fails(self) -> None:
        self._mutate(FILES[6], "peer: gs-soft-it/lumen-emu", "peer: removed")
        self.assertFalse(_check_map(MOD.audit(self.root))["peers_lumen_emu"])

    def test_18_peers_missing_issue_140_fails(self) -> None:
        self._mutate(FILES[6], "0cdde58e4", "removed_sha")
        self.assertFalse(_check_map(MOD.audit(self.root))["peers_issue_140"])

    def test_19_peers_missing_issue_430_fails(self) -> None:
        self._mutate(FILES[6], "e8d4a6b", "removed_sha")
        self.assertFalse(_check_map(MOD.audit(self.root))["peers_issue_430"])

    def test_20_peers_legacy_wave80_broken_fails(self) -> None:
        self._mutate(FILES[6], "(#427, #450 — imported and closed)", "(#427, partial)")
        self.assertFalse(_check_map(MOD.audit(self.root))["peers_legacy_wave80"])

    def test_21_blueprint_oversize_fails(self) -> None:
        bp = self.root / FILES[7]
        bp.write_text(bp.read_text(encoding="utf-8") + ("x" * 4500), encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit(self.root))["blueprint_size"])

    def test_22_blueprint_hr_fails(self) -> None:
        bp = self.root / FILES[7]
        bp.write_text(bp.read_text(encoding="utf-8") + "\n---\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit(self.root))["blueprint_no_hr"])

    def test_23_blueprint_br_tag_fails(self) -> None:
        bp = self.root / FILES[7]
        bp.write_text(bp.read_text(encoding="utf-8") + "\n<br>\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit(self.root))["blueprint_no_br"])

    def test_24_blueprint_wide_table_fails(self) -> None:
        bp = self.root / FILES[7]
        bp.write_text(bp.read_text(encoding="utf-8") + "\n| a | b | c | d | e | f |\n", encoding="utf-8")
        self.assertFalse(_check_map(MOD.audit(self.root))["blueprint_table_cols"])


if __name__ == "__main__":
    unittest.main()
