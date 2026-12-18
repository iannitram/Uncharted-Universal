# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Wave 19 (#681) regression tests for Turnip APK packaging, fail-closed Vulkan driver loading, and canonical game-dir layout.
# How it fits: Called by python3 -m unittest; verifies android/scripts/build_apks.sh, android/apk/native/android_bridge.cpp, android/apk/src/entry.rs, and android/apk/src/game.rs.
# What to read next: android/scripts/build_apks.sh and android/apk/src/entry.rs.
"""Wave 19 (#681) regression tests for Turnip packaging, fail-closed driver bootstrap, and game-dir parity."""

import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD_APKS = ROOT / "android" / "scripts" / "build_apks.sh"
ANDROID_BRIDGE = ROOT / "android" / "apk" / "native" / "android_bridge.cpp"
ENTRY_RS = ROOT / "android" / "apk" / "src" / "entry.rs"
GAME_RS = ROOT / "android" / "apk" / "src" / "game.rs"
GAME_INFO_JAVA = ROOT / "android" / "apk" / "java" / "org" / "uncharted" / "universal" / "GameInfo.java"
GAME_DOWNLOAD_JAVA = ROOT / "android" / "apk" / "java" / "org" / "uncharted" / "universal" / "GameDownload.java"


def _clean_bash_env() -> dict[str, str]:
    env = os.environ.copy()
    env["BASH_ENV"] = ""
    return env


class TestWave19TurnipPackaging(unittest.TestCase):
    """Finding 1A: build_apks.sh must stage and verify libvulkan_freedreno.so fail-closed."""

    def test_build_apks_syntax_and_self_test_pass(self) -> None:
        syntax = subprocess.run(
            ["bash", "-n", str(BUILD_APKS)],
            cwd=ROOT,
            env=_clean_bash_env(),
            capture_output=True,
            text=True,
        )
        self.assertEqual(syntax.returncode, 0, f"bash -n failed:\n{syntax.stderr}")

        self_test = subprocess.run(
            ["bash", str(BUILD_APKS), "--self-test"],
            cwd=ROOT,
            env=_clean_bash_env(),
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            self_test.returncode,
            0,
            f"build_apks.sh --self-test failed:\nstdout={self_test.stdout}\nstderr={self_test.stderr}",
        )
        self.assertIn("PASSED", self_test.stdout)
        leftover = list(Path("/tmp").glob("uncharted-build-apks-selftest.*"))
        self.assertEqual(leftover, [], f"Stray selftest temp dirs left behind: {leftover}")

    def test_build_apks_help_documents_turnip_and_self_test(self) -> None:
        res = subprocess.run(
            ["bash", str(BUILD_APKS), "--help"],
            cwd=ROOT,
            env=_clean_bash_env(),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--turnip-so", res.stdout)
        self.assertIn("TURNIP_SO", res.stdout)
        self.assertIn("--self-test", res.stdout)

    def test_build_apks_stages_and_verifies_libvulkan_freedreno(self) -> None:
        text = BUILD_APKS.read_text(encoding="utf-8")
        self.assertIn("resolve_turnip_so()", text)
        self.assertIn("verify_turnip_elf_aarch64()", text)
        self.assertIn("stage_turnip_so()", text)
        self.assertIn("verify_apk_zip_entries()", text)
        self.assertIn('stage_turnip_so "$TURNIP_SO" "$STAGE/lib/arm64-v8a"', text)
        self.assertIn('"lib/arm64-v8a/libvulkan_freedreno.so" not in names', text)
        self.assertNotIn("readelf -h", text)


class TestWave19FailClosedDriverBridge(unittest.TestCase):
    """Finding 1B & 1C: android_bridge.cpp and entry.rs must validate Turnip and Mali fail-closed."""

    def test_android_bridge_calls_open_vulkan_driver_and_fails_closed(self) -> None:
        text = ANDROID_BRIDGE.read_text(encoding="utf-8")
        self.assertNotIn('turnip_cfg.custom_driver_so = "";', text)
        self.assertIn("ResolveAndStageTurnipDriverSo", text)
        self.assertIn("UNCHARTED_TURNIP_SO", text)
        self.assertIn("libvulkan_freedreno.so", text)
        self.assertIn("bb_android_select_driver_for_gpu(", text)
        self.assertIn("bb_android_open_vulkan_driver(", text)
        self.assertIn("bb_android_probe_vulkan_caps_from_handle(", text)
        self.assertIn("bb_android_validate_mali_caps(", text)
        self.assertIn("O_NOFOLLOW", text)
        self.assertIn("fchmod(out_fd, 0755)", text)
        self.assertIn("if (sel_rc < 0)", text)
        self.assertIn("if (open_rc < 0 || !driver_handle)", text)
        self.assertIn("if (!state->driver_ready)", text)
        self.assertIn("if (!state.driver_ready || state.session_failed)", text)
        self.assertIn("dlclose(state.driver_handle);", text)

    def test_entry_rs_never_uses_system_adreno_and_validates_mali_caps(self) -> None:
        text = ENTRY_RS.read_text(encoding="utf-8")
        self.assertNotIn("TurnipDriverConfig::system_adreno()", text)
        self.assertIn("select_driver_for_gpu(", text)
        self.assertIn("TurnipDriverConfig::bundled_turnip(", text)
        self.assertIn("fn query_mali_caps(", text)
        self.assertIn("MaliVulkanCaps {", text)
        self.assertIn("VK_CAPS_MALI_REQUIRED_MASK", text)

    def test_ffi_session_create_parameter_count_matches_cpp_and_rust(self) -> None:
        cpp_text = ANDROID_BRIDGE.read_text(encoding="utf-8")
        rs_text = ENTRY_RS.read_text(encoding="utf-8")

        cpp_match = re.search(
            r"AndroidApkFfiSession\*\s+uncharted_apk_session_create\((.*?)\);",
            cpp_text,
            re.DOTALL,
        )
        rs_match = re.search(
            r"pub unsafe extern \"C\" fn uncharted_apk_session_create\((.*?)\)\s*->\s*\*mut AndroidApkFfiSession",
            rs_text,
            re.DOTALL,
        )
        self.assertIsNotNone(cpp_match, "Missing C++ declaration for uncharted_apk_session_create")
        self.assertIsNotNone(rs_match, "Missing Rust definition for uncharted_apk_session_create")

        cpp_params = [p.strip() for p in cpp_match.group(1).split(",") if p.strip()]
        rs_params = [p.strip() for p in rs_match.group(1).split(",") if p.strip()]
        self.assertEqual(len(cpp_params), 12)
        self.assertEqual(len(rs_params), 12)


class TestWave19CanonicalGameDirAndManifest(unittest.TestCase):
    """Finding 2: Rust, C++, and Java must agree on games/{u1,u2,u3}/manifest.json and .installed."""

    def test_game_rs_uses_short_keys_and_manifest_json(self) -> None:
        game_rs = GAME_RS.read_text(encoding="utf-8")
        self.assertIn('pub const GAME_FILES_MANIFEST_NAME: &str = "manifest.json";', game_rs)
        self.assertNotIn('"game-files.json"', game_rs)
        self.assertIn('pub const GAME_FILES_INSTALLED_MARKER: &str = ".installed";', game_rs)
        self.assertIn('app_storage_dir.join("games").join(self.key())', game_rs)
        self.assertNotIn('app_storage_dir.join("games").join(game_id(self))', game_rs)

    def test_cpp_and_java_agree_on_games_subdir_manifest_and_marker(self) -> None:
        cpp_text = ANDROID_BRIDGE.read_text(encoding="utf-8")
        java_info = GAME_INFO_JAVA.read_text(encoding="utf-8")
        java_dl = GAME_DOWNLOAD_JAVA.read_text(encoding="utf-8")

        self.assertIn('"games/" + key', java_info)
        self.assertIn('".installed"', java_info)
        self.assertIn('"manifest.json"', java_dl)
        self.assertIn('".installed"', java_dl)

        self.assertIn('meta.app_storage_dir + "/games/" + meta.game_id', cpp_text)
        self.assertIn('game_dir + "/.installed"', cpp_text)
        self.assertIn('game_dir + "/manifest.json"', cpp_text)


if __name__ == "__main__":
    unittest.main()
