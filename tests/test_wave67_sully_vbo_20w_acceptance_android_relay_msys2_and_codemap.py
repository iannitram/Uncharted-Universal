# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 67 Wave 5 auditor (24 tests)."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = (
    REPO_ROOT
    / "tools/check_wave67_sully_vbo_20w_acceptance_android_relay_msys2_and_codemap.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("wave67_wave5_auditor", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_module()


def _write_file(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_valid_fixture(root: Path) -> None:
    _write_file(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        'bool BufferCache::DeferGuestCopy() { return std::getenv("BB_SCALAR_COPY64_DEFER"); }\n',
    )
    _write_file(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        "void MergeAddressRanges(); std::size_t FindAddressRangeIndex();\n",
    )
    _write_file(root, "ROADMAP.md", "# Roadmap\n")
    _write_file(root, "crates/core/src/games.rs", "// games\n")
    _write_file(root, "crates/runtime/src/benchmark.rs", "// benchmark\n")
    _write_file(root, "crates/core/src/saves.rs", "// saves\n")
    _write_file(root, "crates/core/src/run_env.rs", "BB_TINY_READBACK BB_TOGGLE2\n")
    _write_file(root, "android/apk/src/save_relay.rs", "// save_relay\n")
    _write_file(root, "android/apk/java/org/uncharted/universal/Relay.java", "class Relay {}\n")
    _write_file(root, "android/components.lock.json", "{}\n")
    _write_file(
        root,
        "android/apk/AndroidManifest.xml.in",
        'package="@PACKAGE_NAME@" label="@APP_LABEL@" value="@GAME_ID@" '
        'scheme="uncharted-@GAME_ID@" authorities="@PACKAGE_NAME@.saverelay.token"\n',
    )
    _write_file(root, "android/README.md", "# Android\n")
    _write_file(root, "android/LICENSES.md", "# Licenses\n")
    _write_file(root, "android/apk/README.md", "# APK\n")
    _write_file(root, "android/scripts/build_apks.sh", "#!/usr/bin/env bash\n")
    _write_file(root, "msys2-env.sh", "#!/usr/bin/env bash\n")
    _write_file(root, ".github/workflows/build.yml", "mingw-w64-clang-x86_64-cmake\n")
    _write_file(root, ".github/workflows/check.yml", "mingw-w64-clang-x86_64-ninja\n")
    _write_file(root, "packaging/windows/README.md", "mingw-w64-clang-x86_64-sdl3\n")
    _write_file(root, "packaging/windows/build_ffmpeg.sh", 'echo "FFmpeg (LGPL-2.1)"\n')
    _write_file(root, "docs/code-map.md", "hub_bundle.rs hub_discover.rs hub_service.rs\n")
    _write_file(root, "crates/core/src/launch.rs", "// launch\n")
    _write_file(root, "crates/cli/src/main.rs", "fn main() {}\n")


class Wave67Wave5AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _build_valid_fixture(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_live_repo_passes_all_checks(self) -> None:
        results = AUDITOR.run_all_checks(REPO_ROOT)
        self.assertEqual(
            results,
            {k: [] for k in ("#160", "#77", "#78", "#250", "#851", "#930", "#823")},
        )

    def test_02_synthetic_fixture_passes_all_checks(self) -> None:
        results = AUDITOR.run_all_checks(self.root)
        self.assertTrue(all(not v for v in results.values()))

    def test_03_issue_160_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_160(self.root), [])

    def test_04_issue_160_fails_without_defer_guest_copy(self) -> None:
        _write_file(
            self.root,
            "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
            "BB_SCALAR_COPY64_DEFER\n",
        )
        self.assertTrue(any("DeferGuestCopy" in e for e in AUDITOR.check_issue_160(self.root)))

    def test_05_issue_160_fails_without_merge_address_ranges(self) -> None:
        _write_file(
            self.root,
            "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
            "FindAddressRangeIndex\n",
        )
        self.assertTrue(any("MergeAddressRanges" in e for e in AUDITOR.check_issue_160(self.root)))

    def test_06_issue_77_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_77(self.root), [])

    def test_07_issue_77_fails_when_benchmark_missing(self) -> None:
        (self.root / "crates/runtime/src/benchmark.rs").unlink()
        self.assertTrue(any("benchmark.rs" in e for e in AUDITOR.check_issue_77(self.root)))

    def test_08_issue_78_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_78(self.root), [])

    def test_09_issue_78_fails_without_toggle2_token(self) -> None:
        _write_file(self.root, "crates/core/src/run_env.rs", "BB_TINY_READBACK\n")
        self.assertTrue(any("BB_TOGGLE2" in e for e in AUDITOR.check_issue_78(self.root)))

    def test_10_issue_250_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_250(self.root), [])

    def test_11_issue_250_fails_without_package_token(self) -> None:
        _write_file(
            self.root,
            "android/apk/AndroidManifest.xml.in",
            "@APP_LABEL@ @GAME_ID@ uncharted-@GAME_ID@\n",
        )
        self.assertTrue(any("@PACKAGE_NAME@" in e for e in AUDITOR.check_issue_250(self.root)))

    def test_12_issue_250_fails_when_save_relay_rs_missing(self) -> None:
        (self.root / "android/apk/src/save_relay.rs").unlink()
        self.assertTrue(any("save_relay.rs" in e for e in AUDITOR.check_issue_250(self.root)))

    def test_13_issue_851_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_851(self.root), [])

    def test_14_issue_851_fails_when_retired_base_manifest_exists(self) -> None:
        _write_file(self.root, "android/apk/AndroidManifest.xml", "<manifest/>\n")
        self.assertTrue(any("retired path" in e for e in AUDITOR.check_issue_851(self.root)))

    def test_15_issue_851_fails_when_retired_u3_manifest_exists(self) -> None:
        _write_file(self.root, "android/apk/manifests/u3/AndroidManifest.xml", "<manifest/>\n")
        self.assertTrue(any("manifests/u3" in e for e in AUDITOR.check_issue_851(self.root)))

    def test_16_issue_930_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_930(self.root), [])

    def test_17_issue_930_fails_when_check_yml_drops_prefix(self) -> None:
        _write_file(self.root, ".github/workflows/check.yml", "name: check\n")
        self.assertTrue(any("check.yml" in e for e in AUDITOR.check_issue_930(self.root)))

    def test_18_issue_930_fails_without_lgpl_marker(self) -> None:
        _write_file(self.root, "packaging/windows/build_ffmpeg.sh", "#!/usr/bin/env bash\n")
        self.assertTrue(any("LGPL-2.1" in e for e in AUDITOR.check_issue_930(self.root)))

    def test_19_issue_823_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_823(self.root), [])

    def test_20_issue_823_fails_without_hub_discover(self) -> None:
        _write_file(self.root, "docs/code-map.md", "hub_bundle.rs hub_service.rs\n")
        self.assertTrue(any("hub_discover.rs" in e for e in AUDITOR.check_issue_823(self.root)))

    def test_21_issue_823_fails_when_retired_overview_exists(self) -> None:
        _write_file(self.root, "docs/maps/overview.md", "# stale\n")
        self.assertTrue(any("overview.md" in e for e in AUDITOR.check_issue_823(self.root)))

    def test_22_cli_json_returns_zero_on_pass(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_23_cli_json_returns_one_on_failure(self) -> None:
        _write_file(self.root, "docs/maps/overview.md", "# stale\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(self.root), "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["issues"]["#823"])

    def test_24_standing_rules_hygiene(self) -> None:
        expected_header = "# SPDX-License-Identifier: GPL-2.0-only"
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.splitlines()[0], expected_header)
            self.assertNotIn("GPL" + "-3", text)
            self.assertNotIn("sub" + "process", text)
            self.assertNotIn("dvdroot_" + "ps4", text)
            self.assertNotIn("bloodborne-" + "native", text)


if __name__ == "__main__":
    unittest.main()
