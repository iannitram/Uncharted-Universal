# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetically tests all Wave 74 Wave 2 auditor invariants, mutation regressions, and CLI exit/output modes.
# How it fits: Verifies tools/check_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py inside TemporaryDirectory fixtures with zero external deps.
# What to read next: tools/check_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py and tests/test_wave74_rules23_at3_benchmark_autotune_saves_and_m21.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave74_apple_ci_paths_android_relay_709_drift_and_signing.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location(
        "check_wave74_apple_ci_paths_android_relay_709_drift_and_signing",
        _AUDITOR_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


_W = "android/apk/java/org/uncharted/universal/"
_SH = "android/scripts/build_apks.sh"
_BR = "android/apk/native/android_bridge.cpp"
_LK = "android/components.lock.json"
_JN = "android/apk/native/save_relay_jni.c"
_IOS = ".github/workflows/apple-ios.yml"
_GPU = ".github/workflows/apple-gpu.yml"
_WIN = "packaging/windows/README-Uncharted.txt"


def _make_clean_repo(root: Path) -> None:
    _write(root, _IOS, "paths: ['apple/**', 'packaging/save-relay/**']\n")
    _write(root, _GPU, "paths: ['tests/apple_metal/**']\n")
    _write(root, _BR, "void bb_android_open_vulkan_driver(ANativeWindow* w) {}\n")
    _write(root, _W + "DropboxAuth.java", "class DropboxAuth {}\n")
    _write(root, _W + "GameDownload.java", "class GameDownload {}\n")
    _write(root, _LK, '{"save_relay": "v1.0.0-rc.3"}\n')
    _write(root, _JN, "void save_relay_pull(){} void save_relay_push(){}\n")
    _write(root, _SH, "SAVE_RELAY_SOURCE_DIR=r\nsave_relay_jni.c libvulkan_freedreno.so\n")
    _write(root, "gpu/CMakeLists.txt", "if(NOT ANDROID)\nendif()\n")
    _write(root, "README.md", "iannitram/Uncharted-Universal\n")
    _write(root, "install.sh", "REPO=iannitram/Uncharted-Universal\n")
    _write(root, ".github/ISSUE_TEMPLATE/bug_report.yml", "name: Bug Report\n")
    _write(root, "shell.nix", "pkgs.mkShell {}\n")
    _write(root, "packaging/linux/build_dlss.sh", "#!/bin/sh\n")
    _write(root, _WIN, "Supported patch: 01.00\n")
    _write(root, "src/probe.c", "int bb_probe(void) { return 0; }\n")


class TestWave74Wave2Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clean_repo_passes(self) -> None:
        r = AUDITOR.audit_repo(self.root)
        self.assertEqual(r["wave"], 74)
        self.assertEqual(r["issues"], [695, 916, 852, 917, 620, 821, 671])
        self.assertEqual((r["total_findings"], r["error_count"], r["warning_count"]), (0, 0, 0))
        self.assertTrue(r["ok"] and r["clean"])
        self.assertEqual(set(r["by_issue"]), {"695", "916", "852", "917", "620", "821", "671"})
        self.assertEqual(r["findings"], [])

    def test_695_missing_apple_ios_workflow(self) -> None:
        (self.root / _IOS).unlink()
        self.assertGreaterEqual(AUDITOR.audit_repo(self.root)["by_issue"]["695"], 1)

    def test_695_missing_save_relay_path_trigger(self) -> None:
        _write(self.root, _IOS, "paths: ['apple/**']\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["695"], 1)

    def test_695_missing_apple_gpu_trigger(self) -> None:
        _write(self.root, _GPU, "paths: ['other/**']\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["695"], 1)

    def test_916_missing_vulkan_driver_symbol(self) -> None:
        _write(self.root, _BR, "void f(ANativeWindow* w){}\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["916"], 1)

    def test_916_forbidden_dropbox_secret_leak(self) -> None:
        _write(self.root, _W + "DropboxAuth.java", "SECRET_" + "LEAK_" + "X")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["916"], 1)

    def test_916_empty_game_download_java(self) -> None:
        _write(self.root, _W + "GameDownload.java", "   \n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["916"], 1)

    def test_916_forbidden_stage704_state(self) -> None:
        _write(self.root, _W + "GameDownload.java", "int Stage704DownloadState;")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["916"], 1)

    def test_852_missing_rc3_in_lock(self) -> None:
        _write(self.root, _LK, '{"save_relay": "v1.0.0-rc.1"}\n')
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["852"], 1)

    def test_852_forbidden_rc2_in_lock(self) -> None:
        _write(self.root, _LK, '{"a": "v1.0.0-rc.3", "b": "v1.0.0-rc.2"}\n')
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["852"], 1)

    def test_852_missing_save_relay_push(self) -> None:
        _write(self.root, _JN, "void save_relay_pull(){}\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["852"], 1)

    def test_917_missing_save_relay_source_dir(self) -> None:
        _write(self.root, _SH, "save_relay_jni.c libvulkan_freedreno.so\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["917"], 1)

    def test_917_forbidden_hardcoded_home_path(self) -> None:
        bad = "/ho" + "me/" + "runner/work"
        _write(self.root, _SH, f"SAVE_RELAY_SOURCE_DIR={bad}\nsave_relay_jni.c libvulkan_freedreno.so\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["917"], 1)

    def test_917_forbidden_save_relay_bridge_cpp(self) -> None:
        _write(self.root, _SH, "SAVE_RELAY_SOURCE_DIR=x\nsave_relay_jni.c save_relay_bridge.cpp libvulkan_freedreno.so\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["917"], 1)

    def test_620_missing_not_android_cmake_guard(self) -> None:
        _write(self.root, "gpu/CMakeLists.txt", "message(STATUS always)\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["620"], 1)

    def test_620_missing_freedreno_so_and_native_window(self) -> None:
        _write(self.root, _SH, "SAVE_RELAY_SOURCE_DIR=r\nsave_relay_jni.c\n")
        _write(self.root, _BR, "void bb_android_open_vulkan_driver(){}\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["620"], 2)

    def test_821_old_slug_in_shell_nix(self) -> None:
        _write(self.root, "shell.nix", "# " + "spacepepperoni/" + "uncharted_Linux\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["821"], 1)

    def test_821_missing_new_slug_in_readme(self) -> None:
        _write(self.root, "README.md", "No repo slug here.\n")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["821"], 1)

    def test_821_missing_bug_report_template(self) -> None:
        (self.root / ".github/ISSUE_TEMPLATE/bug_report.yml").unlink()
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["821"], 1)

    def test_671_stale_102_without_0100(self) -> None:
        _write(self.root, _WIN, "Supported patch: 1.02\n")
        self.assertGreaterEqual(AUDITOR.audit_repo(self.root)["by_issue"]["671"], 1)

    def test_671_empty_probe_c(self) -> None:
        _write(self.root, "src/probe.c", "")
        self.assertEqual(AUDITOR.audit_repo(self.root)["by_issue"]["671"], 1)

    def test_cli_json_clean_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["clean"])
        self.assertEqual(data["wave"], 74)

    def test_cli_repo_root_alias_and_text_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertIn("CLEAN", buf.getvalue())

    def test_cli_strict_failure_exit_one(self) -> None:
        (self.root / "src/probe.c").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 1)
        data = json.loads(buf.getvalue())
        self.assertFalse(data["clean"])
        self.assertEqual(data["error_count"], 1)


if __name__ == "__main__":
    unittest.main()
