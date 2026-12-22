"""Cross-platform tests verifying android/README.md and thin APK layout (Refs #851)."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ANDROID_README = REPO_ROOT / "android" / "README.md"
LEGACY_UNIFIED_MANIFEST = REPO_ROOT / "android" / "apk" / "AndroidManifest.xml"
MANIFEST_TEMPLATE = REPO_ROOT / "android" / "apk" / "AndroidManifest.xml.in"


class AndroidReadmeAndLayoutTests(unittest.TestCase):
    def test_readme_documents_scripts_games_and_save_relay(self) -> None:
        self.assertTrue(ANDROID_README.is_file(), f"missing {ANDROID_README}")
        text = ANDROID_README.read_text(encoding="utf-8")

        for script_name in (
            "build_apks.sh",
            "stage_dropbox_game.sh",
            "export_apks.sh",
            "run_host_cpp_tests.sh",
        ):
            self.assertIn(script_name, text, f"android/README.md must document {script_name}")

        for game_id in ("u1", "u2", "u3"):
            self.assertIn(game_id, text, f"android/README.md must document thin APK target {game_id}")

        self.assertIn("save-relay", text, "android/README.md must document save-relay boundary")
        self.assertIn(
            "AndroidManifest.xml.in",
            text,
            "android/README.md must document per-game manifest template split",
        )

    def test_legacy_unified_manifest_does_not_exist(self) -> None:
        self.assertFalse(
            LEGACY_UNIFIED_MANIFEST.exists(),
            f"legacy single-APK manifest must not exist: {LEGACY_UNIFIED_MANIFEST}",
        )
        self.assertTrue(
            MANIFEST_TEMPLATE.is_file(),
            f"expected per-game manifest template: {MANIFEST_TEMPLATE}",
        )


if __name__ == "__main__":
    unittest.main()
