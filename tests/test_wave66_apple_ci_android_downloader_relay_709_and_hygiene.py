# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 66 Wave 2 auditor (24 tests)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "tools" / "check_wave66_apple_ci_android_downloader_relay_709_and_hygiene.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("wave66_w2", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["wave66_w2"] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, ".github/workflows/apple-ios.yml", "on:\n  push:\n    paths:\n      - crates/runtime/src/**\n      - crates/runtime/Cargo.toml\n      - crates/core/**\n      - Cargo.toml\n      - Cargo.lock\n")
    _write(root, ".github/workflows/apple-gpu.yml", "on:\n  push:\n    paths:\n      - apple/**\n      - gpu/**\n")
    _write(root, "android/apk/java/DropboxAuth.java", "class DropboxAuth {}\n")
    _write(root, "android/apk/java/GameDownload.java", "class GameDownload {}\n")
    _write(root, "android/apk/java/GameDownloadJob.java", "class GameDownloadJob {}\n")
    _write(root, "android/android_bridge.cpp", "void init() { bb_android_open_vulkan_driver(); /* FEXCore */ }\n")
    _write(root, "android/components.lock.json", '{"save_relay": {"tag": "v1.0.0-rc.3"}}\n')
    _write(root, "android/save_relay_jni.c", "void save_relay_download_game_files(void) {}\nvoid save_relay_game_files_status(void) {}\n")
    _write(root, "android/apk/java/SaveRelay.java", "class SaveRelay { native void save_relay_download_game_files(); native void save_relay_game_files_status(); }\n")
    _write(root, "android/build_apks.sh", "#!/usr/bin/env bash\n# libadrenotools libFEXCore libSDL3 libbbgpu.so save_relay_bridge.cpp\n")
    _write(root, "android/save_relay_bridge.cpp", "void bb_android_save_relay_init() {}\n")
    _write(root, "android/apk/src/save_relay.rs", 'extern "C" { fn bb_android_save_relay_init(); }\n')
    _write(root, "gpu/CMakeLists.txt", "# VK_KHR_android_surface ANativeWindow\n")
    _write(root, ".github/ISSUE_TEMPLATE/bug_report.yml", "name: Bug Report\n")
    _write(root, "README.md", "https://github.com/iannitram/Uncharted-Universal\n")
    _write(root, "install.sh", "#!/usr/bin/env bash\nREPO=iannitram/Uncharted-Universal\n")
    _write(root, "shell.nix", "{ pkgs ? import <nixpkgs> {} }: pkgs.mkShell {}\n")
    _write(root, "packaging/linux/build_dlss.sh", "#!/usr/bin/env bash\n")
    _write(root, "src/probe.c", "/* run uncharted-universal prepare */\n")
    _write(root, "packaging/windows/README-Uncharted.txt", "SUPPORTED: 01.00 only (raw mouse note).\n")


class Wave66Wave2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_695_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_695(self.root), [])

    def test_695_missing_ios_runtime_trigger_fails(self) -> None:
        _write(self.root, ".github/workflows/apple-ios.yml", "paths: []\n")
        self.assertTrue(any("crates/runtime/src/**" in f.message for f in MOD.check_issue_695(self.root)))

    def test_695_missing_gpu_apple_trigger_fails(self) -> None:
        _write(self.root, ".github/workflows/apple-gpu.yml", "paths:\n  - gpu/**\n")
        self.assertTrue(any("apple/**" in f.message for f in MOD.check_issue_695(self.root)))

    def test_916_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_916(self.root), [])

    def test_916_hardcoded_dropbox_app_key_fails(self) -> None:
        _write(self.root, "android/apk/java/DropboxAuth.java", 'class DropboxAuth { static final String APP_KEY = "abc123"; }\n')
        self.assertTrue(any(f.severity == "error" and "APP_KEY" in f.message for f in MOD.check_issue_916(self.root)))

    def test_916_vulkan_driver_bypass_fails(self) -> None:
        _write(self.root, "android/android_bridge.cpp", "void init() {}\n")
        self.assertTrue(any("bb_android_open_vulkan_driver" in f.message for f in MOD.check_issue_916(self.root)))

    def test_852_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_852(self.root), [])

    def test_852_missing_relay_game_files_exports_fails(self) -> None:
        _write(self.root, "android/save_relay_jni.c", "// empty\n")
        self.assertTrue(any("save_relay_download_game_files" in f.message for f in MOD.check_issue_852(self.root)))

    def test_852_stale_rc2_pin_warns(self) -> None:
        _write(self.root, "android/components.lock.json", '{"save_relay": {"tag": "v1.0.0-rc.2"}}\n')
        self.assertTrue(any(f.severity == "warning" and "rc.2" in f.message for f in MOD.check_issue_852(self.root)))

    def test_917_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_917(self.root), [])

    def test_917_hardcoded_deck_path_fails(self) -> None:
        _write(self.root, "android/build_apks.sh", "#!/usr/bin/env bash\nRELAY=/home/deck/dev/save-relay/bin\n")
        self.assertTrue(any(f.severity == "error" and "/home/deck" in f.message for f in MOD.check_issue_917(self.root)))

    def test_917_unwired_save_relay_bridge_warns(self) -> None:
        _write(self.root, "android/build_apks.sh", "#!/usr/bin/env bash\n# libadrenotools libFEXCore libSDL3 libbbgpu.so\n")
        self.assertTrue(any(f.severity == "warning" and "save_relay_bridge.cpp" in f.message for f in MOD.check_issue_917(self.root)))

    def test_620_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_620(self.root), [])

    def test_620_missing_android_surface_fails(self) -> None:
        _write(self.root, "gpu/CMakeLists.txt", "# no android surface\n")
        self.assertTrue(any("VK_KHR_android_surface" in f.message for f in MOD.check_issue_620(self.root)))

    def test_620_missing_arm64_link_deps_fails(self) -> None:
        _write(self.root, "android/build_apks.sh", "#!/usr/bin/env bash\n")
        self.assertTrue(any("libbbgpu.so" in f.message for f in MOD.check_issue_620(self.root)))

    def test_821_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_821(self.root), [])

    def test_821_stale_upstream_repo_ref_fails(self) -> None:
        _write(self.root, "README.md", "See " + "spacepepperoni/" + "uncharted_Linux\n")
        self.assertTrue(any(f.severity == "error" and f.file == "README.md" for f in MOD.check_issue_821(self.root)))

    def test_821_missing_issue_template_warns(self) -> None:
        (self.root / ".github/ISSUE_TEMPLATE/bug_report.yml").unlink()
        self.assertTrue(any(f.severity == "warning" for f in MOD.check_issue_821(self.root)))

    def test_671_clean_passes(self) -> None:
        self.assertEqual(MOD.check_issue_671(self.root), [])

    def test_671_legacy_prepare_py_ref_fails(self) -> None:
        _write(self.root, "src/probe.c", "/* run " + "prepare" + ".py */\n")
        self.assertTrue(any(f.severity == "error" and f.file == "src/probe.c" for f in MOD.check_issue_671(self.root)))

    def test_671_windows_readme_version_mismatch_fails(self) -> None:
        _write(self.root, "packaging/windows/README-Uncharted.txt", "Raw mouse fixed in 1.02.\n")
        self.assertTrue(any(f.severity == "error" and "1.02" in f.message for f in MOD.check_issue_671(self.root)))

    def test_cli_json_report_contract(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(["--root", str(self.root), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 66)
        self.assertEqual(payload["issues"], list(MOD.ISSUES))
        self.assertTrue(payload["clean"])

    def test_cli_strict_exits_nonzero_on_errors(self) -> None:
        _write(self.root, "src/probe.c", "/* " + "prepare" + ".py */\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(["--root", str(self.root), "--strict"])
        self.assertEqual(code, 1)

    def test_cli_clean_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(["--root", str(self.root), "--strict"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
