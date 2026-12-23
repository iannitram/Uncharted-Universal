# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 70 Wave 2 static auditor behavior with 24 isolated unit tests.
# How it fits: Dynamically loads tools/check_wave70_apple_ci_android_apk_text_drift_and_shell_hygiene.py and runs CLI in-process.
# What to read next: tools/check_wave70_apple_ci_android_apk_text_drift_and_shell_hygiene.py and docs/wave70-apple-ci-android-apk-rules23-at3-and-m21-plan.md.
"""Unit tests for Wave 70 Wave 2 auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave70_apple_ci_android_apk_text_drift_and_shell_hygiene.py"
)

_SPEC = importlib.util.spec_from_file_location("wave70_w2_auditor", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = MOD
_SPEC.loader.exec_module(MOD)

_LEGACY_REPO_SLUG = "spacepepperoni/" + "uncharted_Linux"
_CURRENT_REPO_SLUG = "iannitram/Uncharted-Universal"
_LEGACY_PREPARE_SCRIPT = "prepare" + ".py"
_SECRET_SENTINEL = "SECRET_" + "LEAK_"


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "paths:\n  - apple/**\n  - packaging/save-relay/**\n  - crates/runtime/src/**\n  - Cargo.lock\n",
    )
    _write(
        root,
        ".github/workflows/apple-gpu.yml",
        "paths:\n  - tests/apple_metal/**\n  - apple/**\n  - gpu/**\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/DropboxAuth.java",
        "class DropboxAuth { String getKey() { return System.getenv(\"DROPBOX_KEY\"); } }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/GameDownload.java",
        "class GameDownload { enum DownloadState { IDLE, RUNNING } }\n",
    )
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        "void bb_android_open_vulkan_driver(ANativeWindow* w) { /* FEXCore */ }\n",
    )
    _write(
        root,
        "android/components.lock.json",
        '{"save_relay": {"tag": "v1.0.0-rc.3", "sha": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"}}\n',
    )
    _write(
        root,
        "android/apk/native/save_relay_jni.c",
        "void save_relay_pull(void); void save_relay_push(void);\n"
        "void save_relay_download_game_files(void); void save_relay_game_files_status(void);\n",
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/usr/bin/env bash\nSAVE_RELAY_SOURCE_DIR=./relay\n# save_relay_jni.c libvulkan_freedreno.so libuncharted_android_apk.so\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "if(UNIX AND NOT APPLE AND NOT ANDROID)\n  set(BB_ENABLE_X11 ON)\nendif()\n# VK_KHR_android_surface\n",
    )
    _write(root, ".github/ISSUE_TEMPLATE/bug_report.yml", "name: Bug report\n")
    _write(root, "README.md", f"# {_CURRENT_REPO_SLUG}\n")
    _write(root, "install.sh", f"#!/usr/bin/env bash\n# {_CURRENT_REPO_SLUG}\n")
    _write(root, "shell.nix", "{ pkgs ? import <nixpkgs> {} }: pkgs.mkShell {}\n")
    _write(root, "packaging/linux/build_dlss.sh", "#!/usr/bin/env bash\necho ok\n")
    _write(root, "packaging/windows/README-Uncharted.txt", "Supported version: 01.00\n")
    _write(root, "src/probe.c", "int probe(void) { return 0; }\n")


def _by_issue(report: dict, issue: int) -> list[dict]:
    return [f for f in report["findings"] if f["issue"] == issue]


class TestWave70Wave2Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = MOD.main(list(args))
        return code, buf.getvalue()

    def test_695_apple_ci_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 695), [])

    def test_695_apple_ci_missing_required_filter_error(self) -> None:
        _write(self.root, ".github/workflows/apple-ios.yml", "paths:\n  - apple/**\n")
        findings = _by_issue(MOD.audit_repo(self.root), 695)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_695_apple_ci_missing_gpu_followup_warning(self) -> None:
        _write(self.root, ".github/workflows/apple-gpu.yml", "paths:\n  - tests/apple_metal/**\n")
        findings = _by_issue(MOD.audit_repo(self.root), 695)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_916_android_java_and_bridge_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 916), [])

    def test_916_missing_vulkan_entry_or_secret_error(self) -> None:
        _write(
            self.root,
            "android/apk/java/org/uncharted/universal/DropboxAuth.java",
            f'class DropboxAuth {{ String k = "{_SECRET_SENTINEL}1234"; }}\n',
        )
        findings = _by_issue(MOD.audit_repo(self.root), 916)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_916_legacy_state_and_app_key_warning(self) -> None:
        _write(
            self.root,
            "android/apk/java/org/uncharted/universal/GameDownload.java",
            "class GameDownload { String s = \"Stage704DownloadState\"; }\n",
        )
        findings = _by_issue(MOD.audit_repo(self.root), 916)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_852_save_relay_cutover_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 852), [])

    def test_852_outdated_rc2_pin_error(self) -> None:
        _write(self.root, "android/components.lock.json", '{"tag": "v1.0.0-rc.2"}\n')
        findings = _by_issue(MOD.audit_repo(self.root), 852)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_852_missing_download_symbol_warning(self) -> None:
        _write(
            self.root,
            "android/apk/native/save_relay_jni.c",
            "void save_relay_pull(void); void save_relay_push(void);\n",
        )
        findings = _by_issue(MOD.audit_repo(self.root), 852)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_917_build_apks_hygiene_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 917), [])

    def test_917_hardcoded_home_path_error(self) -> None:
        _write(
            self.root,
            "android/scripts/build_apks.sh",
            "SAVE_RELAY_SOURCE_DIR=/home/dev/relay\n# save_relay_jni.c libvulkan_freedreno.so\n",
        )
        findings = _by_issue(MOD.audit_repo(self.root), 917)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_917_legacy_cpp_bridge_warning(self) -> None:
        _write(self.root, "android/save_relay_bridge.cpp", "// legacy\n")
        findings = _by_issue(MOD.audit_repo(self.root), 917)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_620_android_boot_readiness_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 620), [])

    def test_620_missing_not_android_guard_error(self) -> None:
        _write(self.root, "gpu/CMakeLists.txt", "if(UNIX AND NOT APPLE)\nendif()\n")
        findings = _by_issue(MOD.audit_repo(self.root), 620)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_620_missing_fexcore_reference_warning(self) -> None:
        _write(
            self.root,
            "android/apk/native/android_bridge.cpp",
            "void bb_android_open_vulkan_driver(ANativeWindow* w) {}\n",
        )
        findings = _by_issue(MOD.audit_repo(self.root), 620)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_821_upstream_hygiene_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 821), [])

    def test_821_legacy_slug_error(self) -> None:
        _write(self.root, "shell.nix", f"# {_LEGACY_REPO_SLUG}\n")
        findings = _by_issue(MOD.audit_repo(self.root), 821)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_821_missing_bug_report_template_warning(self) -> None:
        (self.root / ".github/ISSUE_TEMPLATE/bug_report.yml").unlink()
        findings = _by_issue(MOD.audit_repo(self.root), 821)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_671_windows_text_clean(self) -> None:
        self.assertEqual(_by_issue(MOD.audit_repo(self.root), 671), [])

    def test_671_missing_0100_version_error(self) -> None:
        _write(self.root, "packaging/windows/README-Uncharted.txt", "Supported version: 1.02\n")
        findings = _by_issue(MOD.audit_repo(self.root), 671)
        self.assertTrue(any(f["severity"] == "error" for f in findings))

    def test_671_legacy_prepare_comment_warning(self) -> None:
        _write(self.root, "src/probe.c", f"// run {_LEGACY_PREPARE_SCRIPT}\n")
        findings = _by_issue(MOD.audit_repo(self.root), 671)
        self.assertTrue(any(f["severity"] == "warning" for f in findings))

    def test_cli_json_clean_report_schema(self) -> None:
        code, out = self._run_cli("--root", str(self.root), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["wave"], 70)
        self.assertEqual(payload["issues"], list(MOD.ISSUES))
        self.assertEqual(payload["total_findings"], 0)
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual(payload["warning_count"], 0)
        self.assertTrue(payload["clean"])

    def test_cli_strict_exits_zero_when_clean(self) -> None:
        code, out = self._run_cli("--root", str(self.root), "--json", "--strict")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["clean"])

    def test_cli_strict_exits_one_when_findings_exist(self) -> None:
        _write(self.root, "src/probe.c", f"// run {_LEGACY_PREPARE_SCRIPT}\n")
        code, out = self._run_cli("--root", str(self.root), "--json", "--strict")
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["clean"])
        self.assertEqual(payload["warning_count"], 1)


if __name__ == "__main__":
    unittest.main()
