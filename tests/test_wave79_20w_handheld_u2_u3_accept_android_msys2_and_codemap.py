# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 79 Wave 10 auditor against a synthetic clean repository, targeted issue mutations, JSON/retired-path checks, CLI flags, and repo hygiene.
# How it fits: Provides 24 self-contained unittest cases exercising tools/check_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py in-process.
# What to read next: tools/check_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py and docs/wave79-ru-overlay-rdna4-dof-videodec2-fsr31-and-handheld-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = (
    REPO_ROOT
    / "tools"
    / "check_wave79_20w_handheld_u2_u3_accept_android_msys2_and_codemap.py"
)

SPEC = importlib.util.spec_from_file_location("check_wave79_w10", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

CLEAN_FILES: dict[str, str] = {
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
        "void DeferGuestCopy(); // BB_SCALAR_COPY64_DEFER\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h": (
        "void MergeAddressRanges();\nint FindAddressRangeIndex();\n"
    ),
    "ROADMAP.md": "# Roadmap\n",
    "crates/core/src/games.rs": "pub enum Game { U1, U2, U3 }\n",
    "crates/runtime/src/benchmark.rs": "pub fn run_benchmark() {}\n",
    "crates/core/src/saves.rs": "pub fn load_save() {}\n",
    "crates/core/src/run_env.rs": "BB_TINY_READBACK\nBB_TOGGLE2\n",
    "android/apk/src/save_relay.rs": "pub const SAVE_SLOT_MIN: u32 = 1;\n",
    "android/apk/java/org/uncharted/universal/Relay.java": (
        "package org.uncharted.universal;\nclass Relay {}\n"
    ),
    "android/components.lock.json": '{"abi": "arm64-v8a", "components": {}}\n',
    "android/apk/AndroidManifest.xml.in": (
        "<manifest package=\"@PACKAGE_NAME@\" label=\"@APP_LABEL@\">\n"
        "  <meta-data name=\"game\" value=\"@GAME_ID@\" />\n"
        "  <meta-data name=\"scheme\" value=\"uncharted-@GAME_ID@\" />\n"
        "  <meta-data name=\"perm\" value=\"@PACKAGE_NAME@.saverelay.token\" />\n"
        "</manifest>\n"
    ),
    "android/README.md": "# Android\n",
    "android/LICENSES.md": "# Licenses\n",
    "android/apk/README.md": "# APK\n",
    "android/scripts/build_apks.sh": "#!/usr/bin/env bash\n",
    "msys2-env.sh": "export MSYS2_ROOT=/msys64\n",
    ".github/workflows/build.yml": "pkg: mingw-w64-clang-x86_64-cmake\n",
    ".github/workflows/check.yml": "pkg: mingw-w64-clang-x86_64-clang\n",
    "packaging/windows/README.md": "Use mingw-w64-clang-x86_64- toolchain.\n",
    "packaging/windows/build_ffmpeg.sh": "#!/usr/bin/env bash\n# LGPL-2.1\n",
    "docs/code-map.md": "- hub_bundle.rs\n- hub_discover.rs\n- hub_service.rs\n",
    "crates/core/src/launch.rs": "pub fn launch() {}\n",
    "crates/cli/src/main.rs": "fn main() {}\n",
}


def _populate_clean_repo(root: Path) -> None:
    for rel, content in CLEAN_FILES.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class TestWave79Wave10Auditor(unittest.TestCase):
    """Test suite for the Wave 79 Wave 10 auditor."""

    def _run_with_mutation(self, mutate_fn) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            mutate_fn(root)
            return MOD.audit_repo(root)

    def _assert_issue_error(self, report: dict, issue: int) -> None:
        self.assertFalse(report["ok"])
        self.assertFalse(report["clean"])
        self.assertGreaterEqual(report["by_issue"][str(issue)], 1)
        self.assertTrue(
            any(f["issue"] == issue and f["severity"] == "error" for f in report["findings"])
        )

    def test_01_clean_repo_passes_strict_and_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            report = MOD.audit_repo(root)
            self.assertEqual(report["wave"], 79)
            self.assertEqual(tuple(report["issues"]), (160, 77, 78, 250, 851, 930, 823))
            self.assertTrue(report["ok"])
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["warning_count"], 0)
            self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_02_issue_160_missing_buffer_cache_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
            ).write_text("void DeferGuestCopy();\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 160)

    def test_03_issue_160_missing_address_range_header(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/vk_address_range.h"
            ).unlink()
        )
        self._assert_issue_error(report, 160)

    def test_04_issue_77_empty_roadmap(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "ROADMAP.md").write_text("   \n", encoding="utf-8")
        )
        self._assert_issue_error(report, 77)
        self._assert_issue_error(report, 78)

    def test_05_issue_77_missing_games_enum_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "crates/core/src/games.rs").write_text(
                "pub struct Game {}\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 77)

    def test_06_issue_77_missing_benchmark(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "crates/runtime/src/benchmark.rs").unlink()
        )
        self._assert_issue_error(report, 77)

    def test_07_issue_78_empty_saves(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "crates/core/src/saves.rs").write_text("", encoding="utf-8")
        )
        self._assert_issue_error(report, 78)

    def test_08_issue_78_missing_toggle2_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "crates/core/src/run_env.rs").write_text(
                "BB_TINY_READBACK\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 78)

    def test_09_issue_250_missing_save_slot_min_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/apk/src/save_relay.rs").write_text(
                "pub const SLOT: u32 = 1;\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 250)

    def test_10_issue_250_missing_relay_package_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "android/apk/java/org/uncharted/universal/Relay.java"
            ).write_text("class Relay {}\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 250)

    def test_11_issue_250_malformed_components_lock_json(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/components.lock.json").write_text(
                "{not-valid-json", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 250)

    def test_12_issue_250_non_object_components_lock_json(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/components.lock.json").write_text(
                '["arm64-v8a"]', encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 250)

    def test_13_issue_250_missing_arm64_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/components.lock.json").write_text(
                '{"abi": "x86_64"}', encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 250)

    def test_14_issue_250_missing_manifest_placeholder(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/apk/AndroidManifest.xml.in").write_text(
                "@PACKAGE_NAME@ @APP_LABEL@ @GAME_ID@ uncharted-@GAME_ID@\n",
                encoding="utf-8",
            )
        )
        self._assert_issue_error(report, 250)

    def test_15_issue_851_missing_build_script(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/scripts/build_apks.sh").unlink()
        )
        self._assert_issue_error(report, 851)

    def test_16_issue_851_retired_root_manifest_present(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "android/apk/AndroidManifest.xml").write_text(
                "<manifest/>\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 851)

    def test_17_issue_851_retired_u2_u3_manifests_present(self) -> None:
        def _add_retired(r: Path) -> None:
            for rel in (
                "android/apk/manifests/u2/AndroidManifest.xml",
                "android/apk/manifests/u3/AndroidManifest.xml",
            ):
                p = r / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("<manifest/>\n", encoding="utf-8")

        report = self._run_with_mutation(_add_retired)
        self._assert_issue_error(report, 851)
        self.assertEqual(report["by_issue"]["851"], 2)

    def test_18_issue_930_missing_msys2_root_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "msys2-env.sh").write_text("export FOO=bar\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 930)

    def test_19_issue_930_missing_workflow_toolchain_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / ".github/workflows/build.yml").write_text(
                "name: build\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 930)

    def test_20_issue_930_missing_ffmpeg_lgpl_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "packaging/windows/build_ffmpeg.sh").write_text(
                "#!/usr/bin/env bash\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 930)

    def test_21_issue_823_missing_code_map_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "docs/code-map.md").write_text(
                "hub_bundle.rs\nhub_discover.rs\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 823)

    def test_22_issue_823_retired_overview_present(self) -> None:
        def _add_overview(r: Path) -> None:
            p = r / "docs/maps/overview.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# Old overview\n", encoding="utf-8")

        report = self._run_with_mutation(_add_overview)
        self._assert_issue_error(report, 823)

    def test_23_cli_json_strict_and_text_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = MOD.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc_clean, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["wave"], 79)

            (root / "crates/cli/src/main.rs").unlink()
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(err_buf):
                rc_fail = MOD.main(["--repo-root", str(root)])
            self.assertEqual(rc_fail, 1)
            self.assertIn("#823", err_buf.getvalue())

    def test_24_hygiene_headers_and_forbidden_tokens(self) -> None:
        forbidden = (
            "sub" + "process",
            "GPL" + "-3",
            "src/" + "import_names.inc",
            "bloodborne" + "-native",
            "dvdroot" + "_ps4",
            "/home/" + "deck/",
            "~/" + "Games/",
            "/working" + "_dir/",
            "/t" + "mp/",
        )
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
            self.assertTrue(lines[1].startswith("# Teaching guide — What it does: "))
            self.assertTrue(lines[2].startswith("# How it fits: "))
            self.assertTrue(lines[3].startswith("# What to read next: "))
            for token in forbidden:
                self.assertNotIn(token, text, f"forbidden token {token!r} in {path}")
