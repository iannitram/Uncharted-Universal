# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Tests the Wave 75 Wave 10 auditor with hermetic synthetic repos.
# How it fits: Covers clean pass, all 7 issue invariants (#160/#77/#78/#250/#851/#930/#823), and CLI flags.
# What to read next: tools/check_wave75_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave75_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location("wave75_wave10_auditor", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "DeferGuestCopy BB_SCALAR_COPY64_DEFER\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h",
        "MergeAddressRanges FindAddressRangeIndex\n",
    )
    _write(root, "ROADMAP.md", "# Roadmap\n")
    _write(root, "crates/core/src/games.rs", "pub enum Game { U1, U2, U3 }\n")
    _write(root, "crates/runtime/src/benchmark.rs", "pub fn bench() {}\n")
    _write(root, "crates/core/src/saves.rs", "pub fn load_saves() {}\n")
    _write(root, "crates/core/src/run_env.rs", "BB_TINY_READBACK BB_TOGGLE2\n")
    _write(root, "android/apk/src/save_relay.rs", "const SAVE_SLOT_MIN: u32 = 1;\n")
    _write(
        root,
        "android/apk/java/org/uncharted/universal/Relay.java",
        "package org.uncharted.universal;\n",
    )
    _write(root, "android/components.lock.json", '{"abi": "arm64-v8a"}\n')
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        'pkg="@PACKAGE_NAME@" label="@APP_LABEL@" game="@GAME_ID@" '
        'id="uncharted-@GAME_ID@" perm="@PACKAGE_NAME@.saverelay.token"\n',
    )
    _write(root, "android/README.md", "# Android\n")
    _write(root, "android/LICENSES.md", "# Licenses\n")
    _write(root, "android/apk/README.md", "# APK\n")
    _write(root, "android/scripts/build_apks.sh", "#!/bin/sh\n")
    _write(root, "msys2-env.sh", "export MSYS2_ROOT=/c/msys64\n")
    _write(root, ".github/workflows/build.yml", "mingw-w64-clang-x86_64-gcc\n")
    _write(root, ".github/workflows/check.yml", "mingw-w64-clang-x86_64-python\n")
    _write(root, "packaging/windows/README.md", "Install mingw-w64-clang-x86_64-clang\n")
    _write(root, "packaging/windows/build_ffmpeg.sh", "# LGPL-2.1\n")
    _write(root, "docs/code-map.md", "hub_bundle.rs hub_discover.rs hub_service.rs\n")
    _write(root, "crates/core/src/launch.rs", "pub fn launch() {}\n")
    _write(root, "crates/cli/src/main.rs", "fn main() {}\n")


class Wave75Wave10AuditorTests(unittest.TestCase):
    def _audit_with_mutation(self, mutate_fn) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            mutate_fn(root)
            return AUDITOR.audit_repo(root)

    def test_clean_repo_passes(self) -> None:
        report = self._audit_with_mutation(lambda r: None)
        self.assertTrue(report["clean"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["wave"], 75)
        self.assertEqual(report["issues"], [160, 77, 78, 250, 851, 930, 823])
        self.assertEqual(
            report["by_issue"], {str(i): 0 for i in (160, 77, 78, 250, 851, 930, 823)}
        )

    def test_constants_match_contract(self) -> None:
        self.assertEqual(AUDITOR.WAVE, 75)
        self.assertEqual(AUDITOR.ISSUES, (160, 77, 78, 250, 851, 930, 823))

    def test_160_missing_defer_token(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp", "DeferGuestCopy\n")
        )
        self.assertEqual(report["by_issue"]["160"], 1)

    def test_160_missing_address_range_merge(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(
                r, "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h", "FindAddressRangeIndex\n"
            )
        )
        self.assertEqual(report["by_issue"]["160"], 1)

    def test_77_empty_roadmap(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, "ROADMAP.md", "  \n"))
        self.assertEqual(report["by_issue"]["77"], 1)
        self.assertEqual(report["by_issue"]["78"], 1)

    def test_77_missing_game_enum(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, "crates/core/src/games.rs", "struct Game {}\n"))
        self.assertEqual(report["by_issue"]["77"], 1)

    def test_77_missing_benchmark_rs(self) -> None:
        report = self._audit_with_mutation(lambda r: (r / "crates/runtime/src/benchmark.rs").unlink())
        self.assertEqual(report["by_issue"]["77"], 1)

    def test_78_missing_saves_rs(self) -> None:
        report = self._audit_with_mutation(lambda r: (r / "crates/core/src/saves.rs").unlink())
        self.assertEqual(report["by_issue"]["78"], 1)

    def test_78_missing_bb_toggle2(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "crates/core/src/run_env.rs", "BB_TINY_READBACK\n")
        )
        self.assertEqual(report["by_issue"]["78"], 1)

    def test_250_missing_save_slot_min(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "android/apk/src/save_relay.rs", "const X: u32 = 0;\n")
        )
        self.assertEqual(report["by_issue"]["250"], 1)

    def test_250_missing_relay_package(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "android/apk/java/org/uncharted/universal/Relay.java", "class Relay {}\n")
        )
        self.assertEqual(report["by_issue"]["250"], 1)

    def test_250_missing_arm64_lock(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "android/components.lock.json", '{"abi": "x86_64"}\n')
        )
        self.assertEqual(report["by_issue"]["250"], 1)

    def test_250_missing_manifest_placeholder(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(
                r,
                "android/apk/AndroidManifest.xml.in",
                "@PACKAGE_NAME@ @APP_LABEL@ @GAME_ID@ unchanged\n",
            )
        )
        self.assertEqual(report["by_issue"]["250"], 2)

    def test_851_empty_android_doc(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, "android/LICENSES.md", ""))
        self.assertEqual(report["by_issue"]["851"], 1)

    def test_851_retired_root_manifest_present(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "android/apk/AndroidManifest.xml", "<manifest/>\n")
        )
        self.assertEqual(report["by_issue"]["851"], 1)

    def test_851_retired_u2_u3_manifests_present(self) -> None:
        def mutate(root: Path) -> None:
            _write(root, "android/apk/manifests/u2/AndroidManifest.xml", "<manifest/>\n")
            _write(root, "android/apk/manifests/u3/AndroidManifest.xml", "<manifest/>\n")

        report = self._audit_with_mutation(mutate)
        self.assertEqual(report["by_issue"]["851"], 2)

    def test_930_missing_msys2_root(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, "msys2-env.sh", "export FOO=bar\n"))
        self.assertEqual(report["by_issue"]["930"], 1)

    def test_930_missing_workflow_mingw(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, ".github/workflows/build.yml", "steps:\n"))
        self.assertEqual(report["by_issue"]["930"], 1)

    def test_930_missing_ffmpeg_lgpl(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "packaging/windows/build_ffmpeg.sh", "# no license\n")
        )
        self.assertEqual(report["by_issue"]["930"], 1)

    def test_823_missing_hub_service_entry(self) -> None:
        report = self._audit_with_mutation(
            lambda r: _write(r, "docs/code-map.md", "hub_bundle.rs hub_discover.rs\n")
        )
        self.assertEqual(report["by_issue"]["823"], 1)

    def test_823_missing_launch_or_main(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, "crates/core/src/launch.rs", ""))
        self.assertEqual(report["by_issue"]["823"], 1)

    def test_823_retired_overview_present(self) -> None:
        report = self._audit_with_mutation(lambda r: _write(r, "docs/maps/overview.md", "# Old\n"))
        self.assertEqual(report["by_issue"]["823"], 1)

    def test_cli_json_strict_clean_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["wave"], 75)

    def test_cli_strict_and_text_mode_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "docs/maps/overview.md", "# retired\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            out = buf.getvalue()
            self.assertIn("FAILED", out)
            self.assertIn("#823", out)


if __name__ == "__main__":
    unittest.main()
