# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 71 Wave 5 static auditor across a clean fixture, live repo checkout, CLI flags, #23 headers, and negative mutations.
# How it fits: Pairs with tools/check_wave71_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py using only Python standard library modules.
# What to read next: tools/check_wave71_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py and docs/wave71-russian-overlay-rdna4-dof-videodec2-fsr31-and-acceptance-plan.md.
"""Unit tests for the Wave 71 Wave 5 static auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

LIVE_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = LIVE_ROOT / "tools" / "check_wave71_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py"

_SPEC = importlib.util.spec_from_file_location("check_wave71_w5_mod", AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = AUDITOR
_SPEC.loader.exec_module(AUDITOR)

FIXTURE_FILES: dict[str, str] = {
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": "// BB_SCALAR_COPY64_DEFER\nvoid DeferGuestCopy();\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": "void MergeAddressRanges(); int FindAddressRangeIndex();\n",
    "ROADMAP.md": "# Roadmap\nGPL-2.0\n",
    "crates/core/src/games.rs": "pub enum Game { U1, U2, U3 }\n",
    "crates/runtime/src/benchmark.rs": "pub fn run_benchmark() {}\n",
    "crates/core/src/saves.rs": "pub fn save_dir() {}\n",
    "crates/core/src/run_env.rs": 'BB_TINY_READBACK\nBB_TOGGLE2\n',
    "android/apk/src/save_relay.rs": "pub const SAVE_SLOT_MIN: u32 = 1;\n",
    "android/apk/java/org/uncharted/universal/Relay.java": "package org.uncharted.universal;\npublic class Relay {}\n",
    "android/components.lock.json": '{"abi": "arm64-v8a"}\n',
    "android/apk/AndroidManifest.xml.in": '@PACKAGE_NAME@ @APP_LABEL@ @GAME_ID@ uncharted-@GAME_ID@ @PACKAGE_NAME@.saverelay.token\n',
    "android/README.md": "# Android\n",
    "android/LICENSES.md": "# Licenses\nGPL-2.0\n",
    "android/apk/README.md": "# APK\n",
    "android/scripts/build_apks.sh": "#!/bin/sh\necho build\n",
    "msys2-env.sh": "export MSYS2_ROOT=/c/msys64\n",
    ".github/workflows/build.yml": "pkg: mingw-w64-clang-x86_64-cmake\n",
    ".github/workflows/check.yml": "pkg: mingw-w64-clang-x86_64-python\n",
    "packaging/windows/README.md": "Install mingw-w64-clang-x86_64-clang\n",
    "packaging/windows/build_ffmpeg.sh": "#!/bin/sh\n# LGPL-2.1\n",
    "docs/code-map.md": "- hub_bundle.rs\n- hub_discover.rs\n- hub_service.rs\n",
    "crates/core/src/launch.rs": "pub fn launch() {}\n",
    "crates/cli/src/main.rs": "fn main() {}\n",
}


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_fixture(root: Path) -> None:
    for rel_path, content in FIXTURE_FILES.items():
        _write(root, rel_path, content)


class TestWave71Wave5Auditor(unittest.TestCase):
    def _audit(self, mutate=None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_fixture(root)
            if mutate is not None:
                mutate(root)
            return AUDITOR.audit_repo(root)

    def _cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(argv)
        return code, buf.getvalue()

    def test_01_clean_synthetic_fixture(self) -> None:
        r = self._audit()
        self.assertEqual(r["wave"], 71)
        self.assertEqual(r["issues"], [160, 77, 78, 250, 851, 930, 823])
        self.assertEqual((r["total_findings"], r["error_count"], r["warning_count"]), (0, 0, 0))
        self.assertTrue(r["ok"] and r["clean"])

    def test_02_live_repo_clean_when_present(self) -> None:
        if not (LIVE_ROOT / "Cargo.toml").is_file():
            self.skipTest("Not running inside a full repository checkout")
        r = AUDITOR.audit_repo(LIVE_ROOT)
        self.assertEqual(r["error_count"], 0, msg=json.dumps(r["findings"], indent=2))
        self.assertTrue(r["ok"] and r["clean"])

    def test_03_teaching_header_present(self) -> None:
        lines = AUDITOR_PATH.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
        self.assertIn("What it does:", lines[1])
        self.assertIn("How it fits:", lines[2])
        self.assertIn("What to read next:", lines[3])

    def test_04_json_schema_keys(self) -> None:
        r = self._audit()
        expected = {"wave", "issues", "total_findings", "error_count", "warning_count", "ok", "clean", "by_issue", "findings"}
        self.assertEqual(set(r.keys()), expected)
        self.assertEqual(set(r["by_issue"].keys()), {str(i) for i in AUDITOR.ISSUES})

    def test_05_cli_root_json_clean_exit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _make_clean_fixture(Path(tmp))
            code, out = self._cli(["--root", tmp, "--json", "--strict"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["clean"])

    def test_06_cli_repo_root_alias_fail_exit_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self._cli(["--repo-root", tmp, "--json"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["ok"])
        self.assertGreater(data["error_count"], 0)

    def test_07_cli_text_output_strict_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self._cli(["--root", tmp, "--strict"])
        self.assertEqual(code, 1)
        self.assertIn("Wave 71 audit:", out)

    def test_08_issue_160_missing_defer_guest_copy(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "BB_SCALAR_COPY64_DEFER\n"))
        self.assertEqual(r["by_issue"]["160"], 1)

    def test_09_issue_160_missing_merge_address_ranges(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h", "FindAddressRangeIndex\n"))
        self.assertEqual(r["by_issue"]["160"], 1)

    def test_10_issue_77_missing_game_enum(self) -> None:
        r = self._audit(lambda d: _write(d, "crates/core/src/games.rs", "// missing\n"))
        self.assertEqual(r["by_issue"]["77"], 1)

    def test_11_issue_77_empty_benchmark_rs(self) -> None:
        r = self._audit(lambda d: _write(d, "crates/runtime/src/benchmark.rs", ""))
        self.assertEqual(r["by_issue"]["77"], 1)

    def test_12_issue_78_missing_bb_toggle2(self) -> None:
        r = self._audit(lambda d: _write(d, "crates/core/src/run_env.rs", "BB_TINY_READBACK\n"))
        self.assertEqual(r["by_issue"]["78"], 1)

    def test_13_issue_78_missing_saves_rs(self) -> None:
        r = self._audit(lambda d: (d / "crates/core/src/saves.rs").unlink())
        self.assertEqual(r["by_issue"]["78"], 1)

    def test_14_issue_250_missing_save_slot_min(self) -> None:
        r = self._audit(lambda d: _write(d, "android/apk/src/save_relay.rs", "pub fn noop() {}\n"))
        self.assertEqual(r["by_issue"]["250"], 1)

    def test_15_issue_250_missing_relay_package(self) -> None:
        r = self._audit(lambda d: _write(d, "android/apk/java/org/uncharted/universal/Relay.java", "class Relay {}\n"))
        self.assertEqual(r["by_issue"]["250"], 1)

    def test_16_issue_250_missing_arm64_lock(self) -> None:
        r = self._audit(lambda d: _write(d, "android/components.lock.json", "{}\n"))
        self.assertEqual(r["by_issue"]["250"], 1)

    def test_17_issue_250_missing_manifest_placeholder(self) -> None:
        r = self._audit(lambda d: _write(d, "android/apk/AndroidManifest.xml.in", "<manifest package='@PACKAGE_NAME@'/>\n"))
        self.assertGreaterEqual(r["by_issue"]["250"], 3)

    def test_18_issue_851_retired_static_manifest_reappears(self) -> None:
        r = self._audit(lambda d: _write(d, "android/apk/AndroidManifest.xml", "<manifest/>\n"))
        self.assertEqual(r["by_issue"]["851"], 1)

    def test_19_issue_851_retired_u2_u3_manifests_reappear(self) -> None:
        def mutate(d: Path) -> None:
            _write(d, "android/apk/manifests/u2/AndroidManifest.xml", "<manifest/>\n")
            _write(d, "android/apk/manifests/u3/AndroidManifest.xml", "<manifest/>\n")
        self.assertEqual(self._audit(mutate)["by_issue"]["851"], 2)

    def test_20_issue_851_missing_build_apks(self) -> None:
        r = self._audit(lambda d: (d / "android/scripts/build_apks.sh").unlink())
        self.assertEqual(r["by_issue"]["851"], 1)

    def test_21_issue_930_missing_msys2_root(self) -> None:
        r = self._audit(lambda d: _write(d, "msys2-env.sh", "#!/bin/sh\n"))
        self.assertEqual(r["by_issue"]["930"], 1)

    def test_22_issue_930_missing_clang64_prefix_in_ci(self) -> None:
        r = self._audit(lambda d: _write(d, ".github/workflows/check.yml", "name: check\n"))
        self.assertEqual(r["by_issue"]["930"], 1)

    def test_23_issue_823_missing_hub_service_in_codemap(self) -> None:
        r = self._audit(lambda d: _write(d, "docs/code-map.md", "hub_bundle.rs hub_discover.rs\n"))
        self.assertEqual(r["by_issue"]["823"], 1)

    def test_24_issue_823_retired_overview_reappears(self) -> None:
        r = self._audit(lambda d: _write(d, "docs/maps/overview.md", "# legacy\n"))
        self.assertEqual(r["by_issue"]["823"], 1)


if __name__ == "__main__":
    unittest.main()
