# Teaching guide — What it does: Checks runtime window icon asset paths and packaging icon inclusion (#864, #902).
# How it fits: Run by python -m unittest discover -s tests; coordinates with gpu/shim/window.cpp and packaging/linux/package.sh.
# What to read next: gpu/shim/window.cpp and packaging/linux/package.sh.
"""Regression checks for #864 (unused font/icon cleanup) and #902 (Linux runtime window icon)."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from paths import ROOT, bash_executable, requires_bash


UNUSED_ASSETS = (
    "crates/core/data/fonts/Cinzel-Bold.ttf",
    "crates/core/data/fonts/Cinzel-Regular.ttf",
    "crates/core/data/fonts/Cinzel-SemiBold.ttf",
    "crates/core/data/fonts/OFL.txt",
    "crates/core/data/icons/github.png",
    "crates/core/data/icons/linux.png",
    "crates/core/data/icons/steam.png",
)

ACTIVE_ASSETS = (
    "crates/core/data/icons/uncharted.ico",
    "crates/core/data/icons/uncharted.png",
    "crates/core/data/known_issues.json",
    "crates/core/data/collection-artwork/u1.jpg",
    "crates/core/data/collection-artwork/u2.jpg",
    "crates/core/data/collection-artwork/u3.jpg",
    "crates/core/data/collection-artwork/collection_banner.jpg",
    "crates/core/data/collection-artwork/emblem.png",
)


class AssetsAndWindowIconTests(unittest.TestCase):
    def test_unused_fonts_and_icons_are_removed_while_active_assets_remain(self):
        present_unused = [rel for rel in UNUSED_ASSETS if (ROOT / rel).exists()]
        self.assertEqual(present_unused, [], f"Unused assets still tracked: {present_unused}")
        for rel in ACTIVE_ASSETS:
            self.assertTrue((ROOT / rel).is_file(), f"Active asset missing: {rel}")

    def test_linux_package_drops_phantom_cinzel_licence(self):
        package_sh = (ROOT / "packaging/linux/package.sh").read_text(encoding="utf-8")
        self.assertNotIn("Cinzel", package_sh)
        self.assertNotIn("OFL.txt", package_sh)
        self.assertIn("gpu/third_party/httplib/LICENSE:cpp-httplib", package_sh)
        self.assertIn("packaging/save-relay/LICENSE:save-relay", package_sh)

    def test_window_cpp_searches_packaged_and_source_icons_without_deleted_launcher(self):
        window_cpp = (ROOT / "gpu/shim/window.cpp").read_text(encoding="utf-8")
        self.assertNotIn("launcher/uncharted.ico", window_cpp)
        self.assertIn("ExecutableDirectory", window_cpp)
        self.assertIn("uncharted.ico", window_cpp)
        self.assertIn("share/icons/hicolor/256x256/apps/uncharted-linux.png", window_cpp)
        self.assertIn("uncharted-linux.png", window_cpp)
        self.assertIn("crates/core/data/icons/uncharted.ico", window_cpp)

    def test_stale_legacy_references_scrubbed_in_shim_and_dlss_script(self):
        for rel in (
            "gpu/shim/window.cpp",
            "gpu/shim/bbport_overlay.cpp",
            "gpu/shim/bbport_settings.h",
            "gpu/shim/bbport_settings.cpp",
            "packaging/linux/build_dlss.sh",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("launcher/uncharted", text, rel)
            self.assertNotIn("runtime_pad.c", text, rel)
            self.assertNotIn("runtime_savedata.c", text, rel)
        for rel in ("gpu/shim/bbport_settings.h", "gpu/shim/bbport_settings.cpp"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("run.sh", text, rel)
            self.assertNotIn("patches.py", text, rel)

    def test_linux_package_stages_runtime_window_icon_and_runs_game_data_guard(self):
        package_sh = (ROOT / "packaging/linux/package.sh").read_text(encoding="utf-8")
        self.assertIn('cp crates/core/data/icons/uncharted.ico "$dest/uncharted.ico"', package_sh)
        self.assertIn(
            'cp crates/core/data/icons/uncharted.png "$dest/share/icons/hicolor/256x256/apps/uncharted-linux.png"',
            package_sh,
        )
        self.assertIn('tools/check_no_game_data.sh"', package_sh)

    @requires_bash
    def test_linux_packaging_scripts_pass_syntax_and_game_data_guard(self):
        bash = bash_executable()
        for rel in ("packaging/linux/package.sh", "packaging/linux/build_dlss.sh"):
            res = subprocess.run(
                [bash, "-n", str(ROOT / rel)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"{rel}: {res.stderr}")

        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / "uncharted-linux"
            icons_dir = staged / "share/icons/hicolor/256x256/apps"
            icons_dir.mkdir(parents=True)
            shutil.copy2(ROOT / "crates/core/data/icons/uncharted.ico", staged / "uncharted.ico")
            shutil.copy2(
                ROOT / "crates/core/data/icons/uncharted.png",
                icons_dir / "uncharted-linux.png",
            )
            guard = subprocess.run(
                [bash, str(ROOT / "tools/check_no_game_data.sh"), str(staged)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(guard.returncode, 0, guard.stderr)


if __name__ == "__main__":
    unittest.main()
