# Teaching guide — What it does: Verifies Wave 57 Wave 4 Android auditor across synthetic passing/failing fixtures, CLI modes, and source hygiene.
# How it fits: Pure stdlib unittest suite for tools/check_wave57_android_3app_relay_downloader_and_boot.py under GPL-2.0-only.
# What to read next: tools/check_wave57_android_3app_relay_downloader_and_boot.py and docs/wave57-android-3app-full-boot-and-gpu-flip-vram-plan.md.
"""Unit tests for Wave 57 Wave 4 auditor (#916, #852, #917, #1148, #620, #536, #853)."""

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

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave57_android_3app_relay_downloader_and_boot.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave57-android-3app-full-boot-and-gpu-flip-vram-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot" + "_ps4"
_FORBIDDEN_PROC_TOKEN = "sub" + "process"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave57_android_3app_relay_downloader_and_boot", CHECKER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


def _seed_passing_repo(root: Path) -> None:
    # #916 (post-cleanup repo: dead GameDownloadJob.java and its unused manifest/permission entries removed)
    _write(
        root,
        "android/apk/java/org/uncharted/universal/GameDownload.java",
        "class GameDownload { /* delegates to SaveRelay */ }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/DropboxAuth.java",
        "class DropboxAuth { /* delegates OAuth to SaveRelay */ }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/GameInfo.java",
        "class GameInfo { String manifest = \"game-files.json\"; }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/Home.java",
        "class Home { void onExit() { Relay.pushSaves(); } WindowMetrics wm; InputDeviceListener l; }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/Screen.java",
        "class Screen { void onPadFocus() {} }\n",
    )
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        "// Stage704DownloadState CBridgeGameFilesBackend\n"
        "// bb_android_open_vulkan_driver\n"
        "void boot() {\n"
        "  if (sysconf(_SC_PAGESIZE) == 4096) {\n"
        "    if (game_files_present) { load(\"libc.prx\"); load(\"libSceFios2.prx\"); FEXCore_run(); }\n"
        "  }\n"
        "  // DisplayAdaptation: safe_area fov movie_fit_rect target_render_size needs_restart touch_overlay\n"
        "  // WindowMetrics InputDeviceListener uncharted_apk_session_connect_gamepad uncharted_apk_session_disconnect_gamepad\n"
        "}\n",
    )

    # #852
    for rel in (
        "android/apk/native/save_relay.h",
        "android/apk/native/save_relay_jni.c",
        "android/apk/java/org/uncharted/universal/SaveRelay.java",
    ):
        _write(
            root,
            rel,
            "save_relay_download_game_files();\nsave_relay_game_files_status();\n",
        )
    _write(root, "crates/core/src/game_download.rs", "pub fn download_resumable() {}\n")
    _write(root, "crates/core/src/hub_android.rs", "pub struct AndroidHubManifest {}\n")
    _write(
        root,
        "crates/core/src/hub/service.rs",
        "use crate::game_download::download_resumable;\n"
        "use crate::hub_android::AndroidHubManifest;\n",
    )

    # #917
    _write(root, "android/save_relay_bridge.cpp", "extern \"C\" void bb_android_save_relay_init() {}\n")
    _write(root, "android/apk/src/save_relay.rs", "pub fn bundle_manifest() {}\n")
    _write(root, "android/apk/src/game.rs", "pub fn manifest_path() {}\n")
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/bin/sh\n"
        "# compiles android/save_relay_bridge.cpp\n"
        "# single libadrenotools CMake block\n"
        "# packages lib/arm64-v8a/libbbgpu.so libFEXCore libSDL3\n",
    )
    _write(
        root,
        "android/scripts/run_host_cpp_tests.sh",
        "#!/bin/sh\n"
        "test_save_relay_bridge.cpp\n"
        "test_android_vulkan_loader.cpp\n",
    )

    # #1148
    for rel in (
        "android/components.lock.json",
        "apple/ios/components.lock.json",
        "packaging/save-relay/upstream.json",
        "android/LICENSES.md",
    ):
        _write(root, rel, '{"save_relay": "v1.0.0-rc.3"}\n')
    _write(root, "packaging/save-relay/uncharted-1.json", '{"folder": "SAVEDATA01"}\n')
    _write(root, "packaging/save-relay/uncharted-2.json", '{"folder": "SAVEDATA02"}\n')
    _write(root, "packaging/save-relay/uncharted-3.json", '{"folder": "SAVEDATA03"}\n')
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        "<manifest>\n"
        '  <permission android:name="${applicationId}.READ_SHARED_TOKEN"/>\n'
        '  <provider android:name="SharedTokenProvider" android:authorities="${applicationId}.sharedtoken"/>\n'
        "</manifest>\n",
    )
    _write(root, "Cargo.toml", '[workspace]\nmembers = ["crates/core"]\n')

    # #620
    _write(
        root,
        "gpu/CMakeLists.txt",
        "# android arm64-v8a libbbgpu.so VK_KHR_android_surface\n",
    )

    # #536
    _write(
        root,
        "android/driver_loader.cpp",
        "// 0x5143 Adreno BB_ANDROID_DRIVER_BUNDLED BB_ANDROID_DRIVER_CUSTOM\n"
        "// 0x13b5 Mali BB_ANDROID_DRIVER_SYSTEM libvulkan.so\n",
    )
    _write(
        root,
        "android/apk/src/driver.rs",
        "pub const VENDOR_ADRENO: u32 = 0x5143;\n"
        "pub const VENDOR_MALI: u32 = 0x13B5;\n",
    )

    # #853
    _write(
        root,
        "android/apk/src/entry.rs",
        "pub fn check_page_size(page_size: usize) -> bool { page_size == 4096 }\n",
    )


class TestWave57Android3AppRelayDownloaderAndBoot(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_constants(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 57)
        self.assertEqual(self.mod.ISSUES, [916, 852, 917, 1148, 620, 536, 853])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

    def test_source_hygiene_and_teaching_headers(self) -> None:
        for path in (CHECKER_PATH, Path(__file__)):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))
            text = "\n".join(lines)
            self.assertNotIn(_FORBIDDEN_PROC_TOKEN, text)
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
            self.assertIsNone(_TITLE_ID_RE.search(text))
            self.assertNotIn(_DVDROOT_TOKEN, text)
        plan_text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        self.assertNotIn(_FORBIDDEN_LICENSE, plan_text)
        self.assertIsNone(_TITLE_ID_RE.search(plan_text))
        self.assertNotIn(_DVDROOT_TOKEN, plan_text)

    def test_live_repo_non_strict_report_mode(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["wave"], 57)
        self.assertEqual(report["issues"], [916, 852, 917, 1148, 620, 536, 853])

    def test_empty_repo_non_strict_zero_and_strict_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_report = self.mod.main(["--repo-root", tmp, "--json"])
            self.assertEqual(rc_report, 0)
            rep = json.loads(buf.getvalue())
            self.assertFalse(rep["passed"])
            self.assertGreater(rep["finding_count"], 0)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_strict = self.mod.main(["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_passing_synthetic_repo_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["finding_count"], 0)

    def test_916_flags_custom_dropbox_and_tar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "android/apk/java/org/uncharted/universal/GameDownload.java",
                'String url = "/2/files/download"; extractTar();',
            )
            _write(
                root,
                "android/apk/java/org/uncharted/universal/DropboxAuth.java",
                'static final String APP_KEY = "x"; String tok = "/oauth2/token";',
            )
            res = self.mod.check_916_android_triple_stack_and_dead_jobservice(root)
            self.assertIn("ANDROID_JAVA_CUSTOM_DROPBOX_OR_TAR", _codes(res))

    def test_916_flags_install_layout_divergence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/apk/java/org/uncharted/universal/GameInfo.java", '".installed"')
            _write(root, "android/apk/native/android_bridge.cpp", "// only .installed")
            res = self.mod.check_916_android_triple_stack_and_dead_jobservice(root)
            self.assertIn("ANDROID_INSTALL_LAYOUT_DIVERGENCE", _codes(res))

    def test_916_flags_dead_jobservice_and_bypassed_driver_loader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "android/apk/java/org/uncharted/universal/GameDownloadJob.java",
                "class GameDownloadJob extends JobService {}\n",
            )
            _write(
                root,
                "android/apk/java/org/uncharted/universal/GameDownload.java",
                "class GameDownload { static final int JOB_ID = 704; }\n",
            )
            _write(
                root,
                "android/apk/AndroidManifest.xml.in",
                "<manifest>\n"
                '  <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED"/>\n'
                '  <uses-permission android:name="android.permission.RUN_USER_INITIATED_JOBS"/>\n'
                '  <service android:name="org.uncharted.universal.GameDownloadJob"/>\n'
                "</manifest>\n",
            )
            _write(root, "android/apk/java/org/uncharted/universal/Home.java", "class Home {}")
            _write(
                root,
                "android/apk/native/android_bridge.cpp",
                'dlopen("libvulkan.so", 0); ApplyPixelFoldOrientation();',
            )
            res = self.mod.check_916_android_triple_stack_and_dead_jobservice(root)
            self.assertIn("ANDROID_DEAD_JOBSERVICE_OR_BYPASSED_DRIVER_LOADER", _codes(res))
            self.assertGreaterEqual(len(res["details"]["dead_reasons"]), 5)

    def test_852_flags_missing_gamefiles_ffi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/apk/native/save_relay.h", "// empty\n")
            res = self.mod.check_852_stage704_save_relay_gamefiles_migration(root)
            self.assertIn("STAGE704_SAVE_RELAY_GAMEFILES_FFI_MISSING", _codes(res))

    def test_852_flags_orphaned_core_downloader_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "crates/core/src/hub/service.rs", "pub fn noop() {}\n")
            res = self.mod.check_852_stage704_save_relay_gamefiles_migration(root)
            self.assertIn("STAGE704_ORPHANED_CORE_DOWNLOADER_MODULES", _codes(res))

    def test_917_flags_uncompiled_save_relay_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/scripts/build_apks.sh", "#!/bin/sh\necho build\n")
            _write(
                root,
                "android/apk/src/save_relay.rs",
                'extern "C" { fn bb_android_save_relay_init(); }\n',
            )
            res = self.mod.check_917_save_relay_bridge_and_manifest_dedup(root)
            self.assertIn("ANDROID_UNCOMPILED_SAVE_RELAY_BRIDGE", _codes(res))
            self.assertIn("dead bb_android_save_relay_* extern C stubs", res["findings"][0]["message"])

    def test_917_flags_4x_duplicated_manifest_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "android/apk/java/org/uncharted/universal/GameInfo.java",
                'String s = "{\\"saves_from\\":\\"launcher\\"}";\n',
            )
            res = self.mod.check_917_save_relay_bridge_and_manifest_dedup(root)
            self.assertIn("ANDROID_4X_DUPLICATED_MANIFEST_JSON", _codes(res))

    def test_917_flags_hardcoded_build_apks_path_and_adrenotools_dup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "android/scripts/build_apks.sh",
                "SR=/home/deck/dev/save-relay\nlibadrenotools\nlibadrenotools\nlibadrenotools\n",
            )
            res = self.mod.check_917_save_relay_bridge_and_manifest_dedup(root)
            self.assertIn("ANDROID_BUILD_APKS_HARDCODED_PATH_OR_ADRENOTOOLS_DUP", _codes(res))

    def test_917_flags_unwired_cpp_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/scripts/run_host_cpp_tests.sh", "#!/bin/sh\n")
            res = self.mod.check_917_save_relay_bridge_and_manifest_dedup(root)
            self.assertIn("ANDROID_CPP_TESTS_UNWIRED", _codes(res))

    def test_1148_flags_stale_rc2_pin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/components.lock.json", '{"save_relay": "v1.0.0-rc.2"}\n')
            res = self.mod.check_1148_three_app_save_relay_rc3_isolation(root)
            self.assertIn("SAVE_RELAY_STALE_RC2_PIN", _codes(res))

    def test_1148_flags_3app_isolation_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "packaging/save-relay/uncharted-1.json",
                '{"folder": "SAVEDATA01", "alt": "SAVEDATA02", "glob": "SAVEDATA0*"}\n',
            )
            res = self.mod.check_1148_three_app_save_relay_rc3_isolation(root)
            self.assertIn("SAVE_RELAY_3APP_ISOLATION_DRIFT", _codes(res))

    def test_1148_flags_provider_authority_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "android/apk/AndroidManifest.xml.in",
                '<provider android:authorities="org.uncharted.SharedTokenProvider"/>\n',
            )
            res = self.mod.check_1148_three_app_save_relay_rc3_isolation(root)
            self.assertIn("ANDROID_3APP_PROVIDER_AUTHORITY_COLLISION", _codes(res))

    def test_1148_flags_hard_universal_libs_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "Cargo.toml", '[dependencies]\nuniversal-libs = "0.1"\n')
            res = self.mod.check_1148_three_app_save_relay_rc3_isolation(root)
            self.assertIn("UNIVERSAL_LIBS_HARD_DEPENDENCY", _codes(res))

    def test_620_flags_missing_cmake_libs_and_stub_boot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "gpu/CMakeLists.txt", "# desktop only\n")
            _write(root, "android/scripts/build_apks.sh", "#!/bin/sh\n")
            _write(root, "android/apk/native/android_bridge.cpp", "// diagnostics_only\n")
            res = self.mod.check_620_stage709_android_full_game_boot(root)
            codes = _codes(res)
            self.assertIn("ANDROID_709_CMAKE_LIBBBGPU_MISSING", codes)
            self.assertIn("ANDROID_709_APK_NATIVE_LIBS_MISSING", codes)
            self.assertIn("ANDROID_709_DIAGNOSTICS_STUB_BOOT", codes)

    def test_536_flags_incomplete_dual_vendor_vulkan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/driver_loader.cpp", "// 0x5143 only, silent fallback\n")
            _write(root, "android/apk/src/driver.rs", "// empty\n")
            res = self.mod.check_536_stage708_snapdragon_and_tensor_mali_vulkan(root)
            self.assertIn("ANDROID_708_DUAL_VENDOR_VULKAN_INCOMPLETE", _codes(res))

    def test_853_flags_dropped_insets_controller_and_pagesize_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/apk/native/android_bridge.cpp", "// 1280x720\n")
            _write(root, "android/apk/src/entry.rs", "pub fn ok() -> bool { true }\n")
            res = self.mod.check_853_stage706_controller_insets_and_4kb_pagesize(root)
            codes = _codes(res)
            self.assertIn("ANDROID_706_CONTROLLER_OR_DISPLAY_INSETS_DROPPED", codes)
            self.assertIn("ANDROID_16KB_PAGESIZE_GUARD_MISSING", codes)

    def test_format_text_output_lists_all_wave4_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root)])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            for issue in (916, 852, 917, 1148, 620, 536, 853):
                self.assertIn(f"#{issue}", out)


if __name__ == "__main__":
    unittest.main()
