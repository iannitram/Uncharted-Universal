# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 61 Wave 5 Android/Relay/hygiene auditor.
# How it fits: Verifies clean baselines, drift mutations, CLI flags, headers, plan coverage, and zero forbidden tokens.
# What to read next: tools/check_wave61_android_relay_downloader_boot_and_project_hygiene.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
AUDITOR_PATH = BASE_DIR / "tools" / "check_wave61_android_relay_downloader_boot_and_project_hygiene.py"
PLAN_PATH = BASE_DIR / "docs" / "wave61-apple-arm64-ios-static-android-relay-boot-and-governance-plan.md"

_SPEC = importlib.util.spec_from_file_location("wave61_w5_auditor", AUDITOR_PATH)
assert _SPEC and _SPEC.loader
AUDITOR = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = AUDITOR
_SPEC.loader.exec_module(AUDITOR)


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(
        root,
        "android/apk/src/GameDownload.java",
        "class GameDownload { native void save_relay_download_game_files(); native int save_relay_game_files_status(); }\n",
    )
    _write(
        root,
        "android/apk/src/Relay.java",
        "class Relay { void pushSaves() { nativePushSaves(); } native void nativePushSaves(); }\n",
    )
    _write(
        root,
        "android/components.lock.json",
        '{"save_relay": "v1.0.0-rc.3"}\n',
    )
    _write(
        root,
        "android/apk/src/save_relay.rs",
        '// packaging/save-relay/uncharted-1.json\npub extern "C" fn bb_android_save_relay_init() {}\n',
    )
    _write(
        root,
        "android/apk/src/GameInfo.java",
        '// packaging/save-relay/uncharted-1.json\nclass GameInfo {}\n',
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        'SAVE_RELAY_DIR="${SAVE_RELAY_DIR:-}"\n# arm64-v8a libbbgpu.so libFEXCore libSDL3\n',
    )
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        "// bb_android_open_vulkan_driver VK_KHR_android_surface ANativeWindow game_files_present PRX NID\n",
    )
    _write(
        root,
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        "name: Bug report\nbody:\n  - type: textarea\n    attributes:\n      label: Details\n",
    )
    _write(root, "README.md", "# Uncharted-Universal (iannitram/Uncharted-Universal)\n")
    _write(root, "install.sh", "#!/bin/sh\ncase \"$1\" in report) echo ok ;; esac\n")
    _write(root, "shell.nix", "{ pkgs ? import <nixpkgs> {} }: pkgs.mkShell {}\n")
    _write(root, "packaging/linux/build_dlss.sh", "#!/bin/sh\necho dlss\n")
    _write(
        root,
        "crates/core/src/prepare.rs",
        '// writes install.json: 9 files on U1, 7 files on U2/U3\n',
    )
    _write(root, "src/probe.c", "// run uncharted-universal prepare\n")
    _write(root, "packaging/windows/README-Uncharted.txt", "Supports 01.00 only.\n")
    _write(
        root,
        "docs/power-benchmark.md",
        "# Phoenix Power Benchmark\n- Target: 18W measured, 15W read, 60 FPS max.\n",
    )


class TestWave61Wave5Auditor(unittest.TestCase):
    def test_clean_baseline_has_no_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(AUDITOR.audit_repo(root), [])

    def test_issue_916_flags_triple_stack_downloaders_and_dead_job(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/GameDownload.java", 'String p = "games/u1/.installed";\n')
            _write(root, "android/DropboxAuth.java", "class DropboxAuth {}\n")
            _write(root, "crates/core/src/game_download.rs", "pub struct Stage704DownloadState;\n")
            _write(root, "android/GameDownloadJob.java", "static final int JOB_ID = 704;\n")
            codes = {f.code for f in AUDITOR.check_issue_916(root)}
            self.assertIn("ANDROID_TRIPLE_STACK_DOWNLOADER", codes)
            self.assertIn("ANDROID_DEAD_STAGE704_BACKEND", codes)
            self.assertIn("ANDROID_DEAD_GAME_DOWNLOAD_JOB", codes)

    def test_issue_916_flags_unwired_push_saves_and_vulkan_driver(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/Relay.java", "class Relay { void pushSaves() {} }\n")
            _write(root, "android/apk/native/android_bridge.cpp", "void init() {}\n")
            codes = {f.code for f in AUDITOR.check_issue_916(root)}
            self.assertIn("ANDROID_UNWIRED_PUSH_SAVES", codes)
            self.assertIn("ANDROID_BYPASSED_VULKAN_DRIVER_HOOK", codes)

    def test_issue_916_passes_when_single_downloader_and_vulkan_wired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/Relay.java", "class Relay { void pushSaves() { nativePushSaves(); } }\n")
            _write(root, "android/apk/native/android_bridge.cpp", "bb_android_open_vulkan_driver();\n")
            self.assertEqual(AUDITOR.check_issue_916(root), [])

    def test_issue_852_flags_custom_java_http_downloader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/GameDownload.java", "HttpURLConnection conn;\n")
            codes = {f.code for f in AUDITOR.check_issue_852(root)}
            self.assertIn("STAGE704_CUSTOM_JAVA_HTTP", codes)

    def test_issue_852_flags_orphaned_cbridge_and_lock_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/bridge.cpp", "class CBridgeGameFilesBackend {};\n")
            _write(root, "android/components.lock.json", '{"save_relay": "v0.9.0"}\n')
            codes = {f.code for f in AUDITOR.check_issue_852(root)}
            self.assertIn("STAGE704_ORPHANED_CBRIDGE", codes)
            self.assertIn("ANDROID_LOCK_VERSION_DRIFT", codes)

    def test_issue_852_passes_with_save_relay_ffi_and_rc3_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "android/GameDownload.java",
                "save_relay_download_game_files(); save_relay_game_files_status();\n",
            )
            _write(root, "android/components.lock.json", '{"save_relay": "v1.0.0-rc.3"}\n')
            self.assertEqual(AUDITOR.check_issue_852(root), [])

    def test_issue_917_flags_duplicate_bridge_and_4x_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/save_relay_bridge.cpp", 'const char *m = "uncharted-1.json";\n')
            _write(root, "android/apk/src/save_relay.rs", 'let m = "uncharted-2.json";\n')
            _write(root, "android/GameInfo.java", 'String m = "uncharted-3.json";\n')
            codes = {f.code for f in AUDITOR.check_issue_917(root)}
            self.assertIn("ANDROID_DUP_SAVE_RELAY_BRIDGE", codes)
            self.assertIn("ANDROID_DUP_SAVE_RELAY_MANIFESTS", codes)

    def test_issue_917_flags_hardcoded_deck_path_and_dup_adrenotools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/scripts/build_apks.sh", "SR=/home/deck/dev/save-relay\n")
            _write(root, "android/a/CMakeLists.txt", "add_subdirectory(adrenotools)\n")
            _write(root, "android/b/CMakeLists.txt", "add_subdirectory(adrenotools)\n")
            codes = {f.code for f in AUDITOR.check_issue_917(root)}
            self.assertIn("ANDROID_HARDCODED_DECK_PATH", codes)
            self.assertIn("ANDROID_DUP_ADRENOTOOLS_CMAKE", codes)

    def test_issue_917_passes_with_single_source_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/apk/src/save_relay.rs", "// packaging/save-relay/uncharted-1.json\n")
            _write(root, "android/GameInfo.java", "// packaging/save-relay/uncharted-1.json\n")
            _write(root, "android/scripts/build_apks.sh", "SR=${SAVE_RELAY_DIR}\n")
            self.assertEqual(AUDITOR.check_issue_917(root), [])

    def test_issue_620_flags_missing_arm64_link_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/scripts/build_apks.sh", "echo build\n")
            codes = {f.code for f in AUDITOR.check_issue_620(root)}
            self.assertIn("ANDROID_BOOT_MISSING_LINK_TARGET", codes)

    def test_issue_620_flags_synthetic_smoke_only_boot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                "int game_files_present = 1; // smoke_probe_only\n",
            )
            codes = {f.code for f in AUDITOR.check_issue_620(root)}
            self.assertIn("ANDROID_BOOT_MISSING_SURFACE_HOOK", codes)
            self.assertIn("ANDROID_BOOT_SMOKE_ONLY", codes)
            self.assertIn("ANDROID_BOOT_MISSING_HLE_DISPATCH", codes)

    def test_issue_620_passes_when_real_boot_dispatch_wired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/scripts/build_apks.sh", "arm64-v8a libbbgpu.so libFEXCore libSDL3\n")
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                "VK_KHR_android_surface ANativeWindow game_files_present PRX NID\n",
            )
            self.assertEqual(AUDITOR.check_issue_620(root), [])

    def test_issue_821_flags_stale_upstream_and_deleted_launcher_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                ".github/ISSUE_TEMPLATE/bug_report.yml",
                "owner: spacepepperoni\nhint: Advanced -> Copy log for GitHub\n",
            )
            _write(root, "README.md", "https://github.com/spacepepperoni/uncharted_Linux\n")
            _write(root, "packaging/linux/build_dlss.sh", "python launcher/uncharted_launcher.py\n")
            codes = {f.code for f in AUDITOR.check_issue_821(root)}
            self.assertIn("HYGIENE_STALE_OWNER_IN_TEMPLATE", codes)
            self.assertIn("HYGIENE_DELETED_LAUNCHER_REF", codes)
            self.assertIn("HYGIENE_STALE_REPO_URL", codes)
            self.assertIn("HYGIENE_DELETED_PY_LAUNCHER", codes)

    def test_issue_821_flags_unhandled_report_and_deleted_native_probe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "install.sh", "#!/bin/sh\necho --report\n")
            _write(root, "shell.nix", "src = ./native_probe/;\n")
            codes = {f.code for f in AUDITOR.check_issue_821(root)}
            self.assertIn("HYGIENE_UNHANDLED_REPORT_FLAG", codes)
            self.assertIn("HYGIENE_DELETED_NATIVE_PROBE", codes)

    def test_issue_671_flags_wrong_prepared_file_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/core/src/prepare.rs", "// U1 prepares 8 files; U2 prepares 6 files\n")
            codes = {f.code for f in AUDITOR.check_issue_671(root)}
            self.assertIn("PREPARE_WRONG_FILE_COUNT_U1", codes)
            self.assertIn("PREPARE_WRONG_FILE_COUNT_U23", codes)

    def test_issue_671_flags_deleted_prepare_py_and_bad_102_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/probe.c", "// run prepare.py first\n")
            _write(root, "packaging/windows/README-Uncharted.txt", "Raw mouse requires 1.02 update.\n")
            codes = {f.code for f in AUDITOR.check_issue_671(root)}
            self.assertIn("PROBE_STALE_PREPARE_PY", codes)
            self.assertIn("WIN_README_BAD_102_CLAIM", codes)

    def test_issue_23_flags_forbidden_title_id_and_legacy_dump_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "notes.md", "bad " + "CU" + "SA" + "02320 and " + "dvdroot_" + "ps4\n")
            codes = {f.code for f in AUDITOR.check_issue_23(root)}
            self.assertIn("RULE_FORBIDDEN_TITLE_ID", codes)
            self.assertIn("RULE_FORBIDDEN_DUMP_ROOT", codes)

    def test_issue_23_flags_license_bleed_power_fps_and_unlabeled_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/a.rs", "// SPDX-License-Identifier: MIT\n")
            _write(root, "docs/phoenix-power.md", "Phoenix target 25W and 120 FPS.\n")
            codes = {f.code for f in AUDITOR.check_issue_23(root)}
            self.assertIn("RULE_LICENSE_BLEED", codes)
            self.assertIn("RULE_POWER_BUDGET_EXCEEDED", codes)
            self.assertIn("RULE_FPS_CEILING_EXCEEDED", codes)
            self.assertIn("RULE_UNLABELED_METRICS", codes)

    def test_issue_23_passes_on_clean_gpl_20w_60fps_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/a.rs", "// License: GPL-2.0-only\n")
            _write(root, "docs/phoenix-power.md", "Phoenix 18W measured, 15W read, 60 FPS max.\n")
            self.assertEqual(AUDITOR.check_issue_23(root), [])

    def test_cli_json_and_strict_and_issues_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/components.lock.json", '{"save_relay": "v0.8.0"}\n')
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--issues", "852", "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], [852])
            self.assertGreater(payload["count"], 0)

    def test_teaching_guide_header_lines_1_to_5(self) -> None:
        for path in (AUDITOR_PATH, Path(__file__).resolve()):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide"), msg=str(path))
            self.assertTrue(lines[1].startswith("# How it fits:"), msg=str(path))
            self.assertTrue(lines[2].startswith("# What to read next:"), msg=str(path))
            self.assertEqual(lines[3], "#", msg=str(path))
            self.assertEqual(lines[4], "# License: GPL-2.0-only", msg=str(path))

    def test_plan_doc_covers_all_14_issues(self) -> None:
        text = PLAN_PATH.read_text(encoding="utf-8")
        for issue in (929, 928, 880, 878, 874, 873, 695, 916, 852, 917, 620, 821, 671, 23):
            self.assertIn(f"#{issue}", text, msg=f"Plan doc missing #{issue}")

    def test_no_forbidden_game_data_tokens_in_wave61_files(self) -> None:
        title_re = re.compile("CU" + "SA" + r"\d{5}")
        dump_tok = "dvdroot_" + "ps4"
        for path in (AUDITOR_PATH, PLAN_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(title_re.search(text), msg=f"Forbidden title ID in {path}")
            self.assertNotIn(dump_tok, text, msg=f"Forbidden dump root token in {path}")


if __name__ == "__main__":
    unittest.main()
