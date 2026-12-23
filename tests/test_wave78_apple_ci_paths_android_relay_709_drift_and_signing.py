# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 78 Wave 2 auditor behavior across clean trees, missing/empty files, token mutations, malformed JSON, CLI flags, and #23 header hygiene.
# How it fits: Loads tools/check_wave78_apple_ci_paths_android_relay_709_drift_and_signing.py dynamically with Python 3.14-safe sys.modules registration and runs 24 isolated unittest cases.
# What to read next: tools/check_wave78_apple_ci_paths_android_relay_709_drift_and_signing.py.
"""Unit tests for Wave 78 Wave 2 auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TOOL_PATH = _REPO_ROOT / "tools" / "check_wave78_apple_ci_paths_android_relay_709_drift_and_signing.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "check_wave78_apple_ci_paths_android_relay_709_drift_and_signing",
        _TOOL_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()


def _write_file(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    _write_file(
        root,
        ".github/workflows/apple-ios.yml",
        "on:\n  push:\n    paths:\n      - 'apple/**'\n      - 'packaging/save-relay/**'\n",
    )
    _write_file(
        root,
        ".github/workflows/apple-gpu.yml",
        "on:\n  push:\n    paths:\n      - 'tests/apple_metal/**'\n",
    )
    _write_file(
        root,
        "android/apk/native/android_bridge.cpp",
        "void* bb_android_open_vulkan_driver(ANativeWindow* window) { return window; }\n",
    )
    _write_file(
        root,
        "android/apk/java/org/uncharted/universal/DropboxAuth.java",
        "class DropboxAuth { String tokenSource() { return \"env\"; } }\n",
    )
    _write_file(
        root,
        "android/apk/java/org/uncharted/universal/GameDownload.java",
        "class GameDownload { int stage = 709; }\n",
    )
    _write_file(
        root,
        "android/components.lock.json",
        json.dumps({"release": "v1.0.0-rc.3", "relay": "enabled"}),
    )
    _write_file(
        root,
        "android/apk/native/save_relay_jni.c",
        "void save_relay_pull(void) {}\nvoid save_relay_push(void) {}\n",
    )
    _write_file(
        root,
        "android/scripts/build_apks.sh",
        "#!/bin/sh\necho $SAVE_RELAY_SOURCE_DIR save_relay_jni.c libvulkan_freedreno.so\n",
    )
    _write_file(
        root,
        "gpu/CMakeLists.txt",
        "if (NOT ANDROID)\n  add_library(desktop_gpu STATIC gpu.cpp)\nendif()\n",
    )
    _write_file(root, "README.md", "Project: iannitram/Uncharted-Universal\n")
    _write_file(root, "install.sh", "#!/bin/sh\necho iannitram/Uncharted-Universal\n")
    _write_file(root, ".github/ISSUE_TEMPLATE/bug_report.yml", "name: Bug Report\n")
    _write_file(root, "shell.nix", "{ pkgs ? import <nixpkgs> {} }: pkgs.mkShell {}\n")
    _write_file(root, "packaging/linux/build_dlss.sh", "#!/bin/sh\necho build\n")
    _write_file(root, "packaging/windows/README-Uncharted.txt", "Supported update: 01.00\n")
    _write_file(root, "src/probe.c", "int bb_probe(void) { return 0; }\n")


class TestWave78Wave2Auditor(unittest.TestCase):
    def _audit_with_mutation(self, mutate_fn) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            mutate_fn(root)
            return TOOL.audit_repo(root)

    def test_01_clean_repo_passes(self) -> None:
        report = self._audit_with_mutation(lambda root: None)
        self.assertEqual(report["wave"], 78)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(set(report["by_issue"].keys()), {str(i) for i in TOOL.ISSUES})

    def test_02_run_audit_alias_matches_audit_repo(self) -> None:
        self.assertIs(TOOL.run_audit, TOOL.audit_repo)

    def test_03_issue_695_missing_apple_ios_workflow(self) -> None:
        report = self._audit_with_mutation(
            lambda root: (root / ".github/workflows/apple-ios.yml").unlink()
        )
        self.assertGreaterEqual(report["by_issue"]["695"], 1)

    def test_04_issue_695_missing_save_relay_path_filter(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                ".github/workflows/apple-ios.yml",
                "paths:\n  - 'apple/**'\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["695"], 1)

    def test_05_issue_695_missing_apple_gpu_metal_path(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                ".github/workflows/apple-gpu.yml",
                "paths:\n  - 'gpu/**'\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["695"], 1)

    def test_06_issue_916_missing_vulkan_driver_symbol(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/apk/native/android_bridge.cpp",
                "void* open_driver(ANativeWindow* w) { return w; }\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["916"], 1)

    def test_07_issue_916_forbids_secret_leak_prefix_in_dropbox_auth(self) -> None:
        bad_token = "SECRET_" + "LEAK_" + "VALUE"
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/apk/java/org/uncharted/universal/DropboxAuth.java",
                f'class DropboxAuth {{ String k = "{bad_token}"; }}\n',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["916"], 1)

    def test_08_issue_916_forbids_stage704_state_in_game_download(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/apk/java/org/uncharted/universal/GameDownload.java",
                "class GameDownload { String s = \"Stage704DownloadState\"; }\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["916"], 1)

    def test_09_issue_852_malformed_components_lock_json(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/components.lock.json",
                '{"release": "v1.0.0-rc.3"',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["852"], 1)

    def test_10_issue_852_non_object_components_lock_json(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/components.lock.json",
                '["v1.0.0-rc.3"]',
            )
        )
        self.assertGreaterEqual(report["by_issue"]["852"], 1)

    def test_11_issue_852_stale_rc2_in_components_lock(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/components.lock.json",
                json.dumps({"release": "v1.0.0-rc.2"}),
            )
        )
        self.assertGreaterEqual(report["by_issue"]["852"], 2)

    def test_12_issue_852_missing_save_relay_jni_symbol(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/apk/native/save_relay_jni.c",
                "void save_relay_pull(void) {}\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["852"], 1)

    def test_13_issue_917_missing_save_relay_source_dir(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/scripts/build_apks.sh",
                "#!/bin/sh\necho save_relay_jni.c libvulkan_freedreno.so\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["917"], 1)

    def test_14_issue_917_forbids_hardcoded_home_and_bridge_cpp(self) -> None:
        bad_home = "/" + "ho" + "me/builder/src"
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/scripts/build_apks.sh",
                f"#!/bin/sh\nSRC={bad_home} SAVE_RELAY_SOURCE_DIR save_relay_jni.c save_relay_bridge.cpp libvulkan_freedreno.so\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["917"], 2)

    def test_15_issue_620_missing_not_android_guard(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "gpu/CMakeLists.txt", "add_library(gpu gpu.cpp)\n")
        )
        self.assertGreaterEqual(report["by_issue"]["620"], 1)

    def test_16_issue_620_missing_freedreno_in_build_script(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/scripts/build_apks.sh",
                "#!/bin/sh\necho $SAVE_RELAY_SOURCE_DIR save_relay_jni.c\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["620"], 1)

    def test_17_issue_620_missing_anativewindow_in_bridge(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "android/apk/native/android_bridge.cpp",
                "void* bb_android_open_vulkan_driver(void* window) { return window; }\n",
            )
        )
        self.assertGreaterEqual(report["by_issue"]["620"], 1)

    def test_18_issue_821_forbids_legacy_slug_in_shell_nix(self) -> None:
        legacy = "spacepepperoni/" + "uncharted_Linux"
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "shell.nix", f"# {legacy}\n")
        )
        self.assertGreaterEqual(report["by_issue"]["821"], 1)

    def test_19_issue_821_requires_current_slug_in_readme_and_install(self) -> None:
        report = self._audit_with_mutation(
            lambda root: (
                _write_file(root, "README.md", "No repo slug here\n"),
                _write_file(root, "install.sh", "#!/bin/sh\necho hi\n"),
            )
        )
        self.assertGreaterEqual(report["by_issue"]["821"], 2)

    def test_20_issue_671_stale_102_without_0100(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(
                root,
                "packaging/windows/README-Uncharted.txt",
                "Supported update: 1.02\n",
            )
        )
        self.assertEqual(report["by_issue"]["671"], 1)
        self.assertIn("1.02", report["findings"][0]["message"])

    def test_21_issue_671_empty_probe_c_fails(self) -> None:
        report = self._audit_with_mutation(
            lambda root: _write_file(root, "src/probe.c", "   \n\t  ")
        )
        self.assertGreaterEqual(report["by_issue"]["671"], 1)

    def test_22_cli_strict_json_clean_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["error_count"], 0)

    def test_23_cli_text_mode_failure_returns_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_clean_repo(root)
            (root / "src/probe.c").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--root", str(root)])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())
            self.assertIn("#671", buf.getvalue())

    def test_24_own_files_have_rules_23_headers(self) -> None:
        for path in (_TOOL_PATH, Path(__file__).resolve()):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(lines), 4)
            self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
            self.assertTrue(lines[1].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[2].startswith("# How it fits:"))
            self.assertTrue(lines[3].startswith("# What to read next:"))


if __name__ == "__main__":
    unittest.main()
