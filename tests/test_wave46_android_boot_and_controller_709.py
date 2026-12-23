# Teaching guide — What it does: Unit tests for docs/android-709-full-boot-and-706-plan.md and tools/check_android_boot_and_controller_709.py.
# How it fits: Verifies report-mode JSON schema on REPO_ROOT and strict exit codes (1 vs 0) on defective/clean synthetic fixtures.
# What to read next: tools/check_android_boot_and_controller_709.py and docs/android-709-full-boot-and-706-plan.md.
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "check_android_boot_and_controller_709.py"
PLAN_DOC = REPO_ROOT / "docs" / "android-709-full-boot-and-706-plan.md"


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "gpu/CMakeLists.txt",
        "if(ANDROID)\nadd_library(bbgpu SHARED a.cpp)\n# VK_KHR_android_surface ANativeWindow\nendif()\n",
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        "#!/usr/bin/env bash\n# link libFEXCore libSDL3 libbbgpu.so\n",
    )
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        """
        const long page_size = sysconf(_SC_PAGESIZE);
        if (page_size != 4096) { return; }
        // game_files_present=1 -> eboot.bin + sce_module/libc.prx + libSceFios2.prx
        // safe_area fov movie_fit_rect needs_restart touch_overlay WindowMetrics
        // uncharted_apk_session_connect_gamepad
        """,
    )
    _write(
        root,
        "android/apk/src/display.rs",
        "pub struct DisplayAdaptation { safe_area: u32, fov: f32, movie_fit_rect: u32, needs_restart: bool, touch_overlay: bool }\n",
    )
    _write(
        root,
        "android/apk/src/entry.rs",
        "pub const REQUIRED_PAGE_SIZE_BYTES: i64 = 4096;\npub enum BootstrapError { UnsupportedPageSize }\npub fn validate_page_size(ps: i64) -> bool { ps == REQUIRED_PAGE_SIZE_BYTES }\n",
    )
    _write(
        root,
        "android/synthetic/fex_smoke.cpp",
        "size_t QueryPageSize() { const long ps = sysconf(_SC_PAGESIZE); if (ps != 4096) { return 0; } return 4096; }\n",
    )
    _write(
        root,
        "android/synthetic/fexcore_smoke_entry.cpp",
        "size_t QueryPageSize() { const long ps = sysconf(_SC_PAGESIZE); if (ps != 4096) { return 0; } return 4096; }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/Home.java",
        "class Home implements InputManager.InputDeviceListener { void init() { setFocusable(true); } }\n",
    )
    _write(
        root,
        "android/apk/java/org/uncharted/universal/Screen.java",
        "class Screen { boolean onKeyDown(int code) { return true; } }\n",
    )
    _write(
        root,
        "android/driver_loader.cpp",
        "// 0x5143 libadrenotools turnip | 0x13b5 BB_ANDROID_DRIVER_SYSTEM VK_API_VERSION_1_3\n",
    )
    _write(
        root,
        "android/apk/src/driver.rs",
        "// 0x5143 turnip adrenotools | 0x13B5 system_mali vulkan_1_3\n",
    )


def _populate_defective_fixture(root: Path) -> None:
    _write(root, "gpu/CMakeLists.txt", "add_library(bbgpu STATIC a.cpp)\n")
    _write(root, "android/scripts/build_apks.sh", "#!/usr/bin/env bash\n# stub only\n")
    _write(
        root,
        "android/apk/native/android_bridge.cpp",
        "void android_main() { int w = 1280, h = 720; (void)w; (void)h; /* 1280, 720 */ }\n",
    )
    _write(root, "android/apk/src/display.rs", "pub struct DisplayAdaptation { safe_area: u32 }\n")
    _write(root, "android/apk/src/entry.rs", "pub fn bootstrap_session() {}\n")
    _write(
        root,
        "android/synthetic/fex_smoke.cpp",
        "size_t QueryPageSize() { const long ps = sysconf(_SC_PAGESIZE); if (ps < 4096) { return 0; } return ps; }\n",
    )
    _write(
        root,
        "android/synthetic/fexcore_smoke_entry.cpp",
        "size_t QueryPageSize() { const long ps = sysconf(_SC_PAGESIZE); if (ps < 4096) { return 0; } return ps; }\n",
    )
    _write(root, "android/apk/java/org/uncharted/universal/Home.java", "class Home {}\n")
    _write(root, "android/apk/java/org/uncharted/universal/Screen.java", "class Screen {}\n")
    _write(root, "android/driver_loader.cpp", "// empty\n")
    _write(root, "android/apk/src/driver.rs", "// empty\n")


class TestAndroidBootAndController709(unittest.TestCase):
    def test_plan_doc_contains_required_tokens(self) -> None:
        self.assertTrue(PLAN_DOC.is_file(), f"Missing plan doc: {PLAN_DOC}")
        text = PLAN_DOC.read_text(encoding="utf-8")
        for token in (
            "#620",
            "#853",
            "#536",
            "libbbgpu.so",
            "libFEXCore",
            "libSDL3",
            "DisplayAdaptation",
            "WindowMetrics",
            "InputDeviceListener",
            "4096",
            "0x5143",
            "0x13b5",
            "BB_ANDROID_DRIVER_SYSTEM",
            "libadrenotools",
        ):
            self.assertIn(token, text)

    def test_live_repo_report_mode_exits_zero_and_valid_schema(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(REPO_ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema_version"], 1)
        self.assertIn("checks", data)
        self.assertIn("summary", data)
        ids = {chk["id"] for chk in data["checks"]}
        self.assertEqual(
            ids,
            {
                "stage_709_full_boot",
                "stage_706_display_and_controller",
                "page_size_4k_guard",
                "stage_708_mali_turnip_drivers",
            },
        )
        self.assertEqual(data["summary"]["total"], 4)

    def test_clean_synthetic_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 0)
            self.assertEqual(data["summary"]["passed"], 4)

    def test_defective_synthetic_fixture_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 4)
            self.assertEqual(data["summary"]["passed"], 0)


if __name__ == "__main__":
    unittest.main()
