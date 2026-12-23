# Teaching guide — What it does: In-process unittest suite for Wave 53 Android 3-app/save-relay/boot plan doc and checker.
# How it fits: Wave 53 / Wave Train 23 tests for issues #916, #852, #917, #1148, #250, #620, #536, #853 (GPL-2.0-only, pure stdlib).
# What to read next: tools/check_wave53_android_3app_relay_and_full_boot.py and docs/wave53-android-3app-boot-and-gpu-movie-vram-plan.md

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave53_android_3app_relay_and_full_boot.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave53-android-3app-boot-and-gpu-movie-vram-plan.md"

FORBIDDEN_LICENSE_TOKEN = "GPL-" + "3.0"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_wave53_android_3app_relay_and_full_boot", CHECKER_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load checker module from {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


def _make_clean_tree(root: Path) -> None:
    _write(
        root,
        "android/apk/java/org/uncharted/universal/GameDownload.java",
        "class GameDownload { native void startRelayDownload(); }\n",
    )
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        (
            "void* drv = bb_android_open_vulkan_driver();\n"
            "DisplayAdaptation ad = uncharted_apk_session_on_display_change(w, h, insets);\n"
            "// WindowMetrics cutout propagation active\n"
            "if (game_files_present) { launch_guest(\"eboot.bin\"); }\n"
        ),
    )
    _write(
        root,
        "android/LICENSES.md",
        "# Licenses\n- save-relay v1.0.0-rc.3 (1bb84b888f43c531afe3181b0888098979df71cb)\n",
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/usr/bin/env bash\nlink libFEXCore libSDL3 libbbgpu.so save_relay_bridge.cpp\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "add_library(bbgpu SHARED save_relay_bridge.cpp)\n",
    )
    _write(
        root,
        "android/save_relay_bridge.cpp",
        "extern \"C\" void relay_init() {}\n",
    )
    _write(
        root,
        "Cargo.toml",
        "[package]\nname = \"uncharted-universal\"\nlicense = \"GPL-2.0-only\"\n",
    )
    _write(
        root,
        "android/driver_loader.cpp",
        "bool is_qualcomm = (vendor == 0x5143); bool is_mali = (vendor == 0x13B5);\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/Home.java",
        "class Home implements InputManager.InputDeviceListener {}\n",
    )


class TestWave53AndroidChecker(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_module_metadata_and_plan_doc_coverage(self) -> None:
        self.assertEqual(self.checker.SCHEMA_VERSION, 1)
        self.assertEqual(self.checker.WAVE, 53)
        self.assertEqual(self.checker.ISSUES, [916, 852, 917, 1148, 250, 620, 536, 853])
        self.assertEqual(self.checker.CHECKER_ISSUES, self.checker.ISSUES)

        self.assertTrue(PLAN_DOC_PATH.is_file(), f"Missing plan doc: {PLAN_DOC_PATH}")
        doc_text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for issue in (916, 852, 917, 1148, 250, 620, 536, 853, 592, 675, 191, 140, 695):
            self.assertIn(f"#{issue}", doc_text)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, doc_text)

        checker_text = CHECKER_PATH.read_text(encoding="utf-8")
        test_text = Path(__file__).read_text(encoding="utf-8")
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, checker_text)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, test_text)

    def test_clean_synthetic_tree_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            report = self.checker.audit_repo(root)
            self.assertEqual(report["schema_version"], 1)
            self.assertEqual(report["wave"], 53)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(len(report["checks"]), 4)

    def test_flags_custom_java_dropbox_downloader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                "android/apk/java/org/uncharted/universal/GameDownload.java",
                'String url = "https://content.dropboxapi.com/2/files/download";\n',
            )
            report = self.checker.audit_repo(root)
            self.assertFalse(report["ok"])
            self.assertIn("ANDROID_CUSTOM_JAVA_DROPBOX_DOWNLOADER", _all_codes(report))

    def test_flags_dead_game_download_job(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                "android/apk/java/org/uncharted/universal/GameDownloadJob.java",
                "class GameDownloadJob { static final int JOB_ID = 704; }\n",
            )
            report = self.checker.audit_repo(root)
            self.assertFalse(report["ok"])
            self.assertIn("ANDROID_DEAD_GAME_DOWNLOAD_JOB_PRESENT", _all_codes(report))

    def test_flags_vulkan_dlopen_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                'void* vk = dlopen("libvulkan.so", RTLD_NOW);\n',
            )
            report = self.checker.audit_repo(root)
            self.assertIn("ANDROID_BRIDGE_BYPASSES_DRIVER_LOADER", _all_codes(report))

    def test_flags_rc2_license_deck_path_orphan_bridge_and_universal_libs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(root, "android/LICENSES.md", "save-relay v1.0.0-rc.2 (961513cb)\n")
            _write(
                root,
                "android/scripts/build_apks.sh",
                "RELAY=/home/deck/dev/save-relay\nlink libFEXCore libbbgpu.so\n",
            )
            _write(root, "gpu/CMakeLists.txt", "add_library(bbgpu SHARED renderer.cpp)\n")
            _write(
                root,
                "Cargo.toml",
                '[dependencies]\nuniversal-libs = "0.1"\n',
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("ANDROID_LICENSES_STALE_RC2_PIN", codes)
            self.assertIn("ANDROID_HARDCODED_DECK_RELAY_PATH", codes)
            self.assertIn("UNCOMPILED_SAVE_RELAY_BRIDGE_ORPHAN", codes)
            self.assertIn("FORBIDDEN_UNIVERSAL_LIBS_DEPENDENCY", codes)

    def test_flags_stage_709_missing_libs_stub_and_708_missing_mali(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(root, "android/scripts/build_apks.sh", "echo build\n")
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                'const char* msg = "Surface frame rendered";\n',
            )
            _write(
                root,
                "android/driver_loader.cpp",
                "if (vendor == 0x5143) { open_turnip(); }\n",
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("ANDROID_BUILD_APKS_MISSING_BBGPU_OR_FEXCORE", codes)
            self.assertIn("ANDROID_BRIDGE_DIAGNOSTICS_STUB_ON_PLAY", codes)
            self.assertIn("ANDROID_DRIVER_LOADER_MISSING_TENSOR_MALI_0X13B5", codes)

    def test_flags_discarded_display_adaptation_and_missing_hotplug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                "(void)uncharted_apk_session_on_display_change(1280, 720);\n",
            )
            _write(
                root,
                "android/apk/java/org/uncharted/universal/Home.java",
                "class Home {}\n",
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("ANDROID_BRIDGE_DISCARDS_DISPLAY_ADAPTATION", codes)
            self.assertIn("ANDROID_HOME_MISSING_INPUT_DEVICE_LISTENER", codes)

    def test_flags_hardcoded_1280x720_without_window_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                "int w = 1280; int h = 720;\n",
            )
            report = self.checker.audit_repo(root)
            self.assertIn("ANDROID_BRIDGE_DISCARDS_DISPLAY_ADAPTATION", _all_codes(report))

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])

            _write(root, "android/LICENSES.md", "save-relay v1.0.0-rc.2\n")
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_nonstrict = self.checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_nonstrict, 0)
            payload_fail = json.loads(buf_fail.getvalue())
            self.assertFalse(payload_fail["ok"])

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
