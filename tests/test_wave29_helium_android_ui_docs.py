# SPDX-License-Identifier: BSD-2-Clause
"""Wave 29 Helium regression tests for #914, #922, #919, and #961."""

from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class Wave29HeliumAndroidUiDocsTests(unittest.TestCase):
    # ---- #914: Single AndroidManifest.xml.in template & acnhrecomp scoping ----

    def test_914_single_manifest_template_replaces_copies(self):
        template = REPO_ROOT / "android" / "apk" / "AndroidManifest.xml.in"
        self.assertTrue(template.is_file(), "AndroidManifest.xml.in must exist")

        removed = [
            REPO_ROOT / "android" / "apk" / "AndroidManifest.xml",
            REPO_ROOT / "android" / "apk" / "manifests" / "u1" / "AndroidManifest.xml",
            REPO_ROOT / "android" / "apk" / "manifests" / "u2" / "AndroidManifest.xml",
            REPO_ROOT / "android" / "apk" / "manifests" / "u3" / "AndroidManifest.xml",
        ]
        for path in removed:
            self.assertFalse(path.exists(), f"Copy-pasted manifest should be removed: {path}")

        text = template.read_text(encoding="utf-8")
        for token in ("@PACKAGE_NAME@", "@APP_LABEL@", "@GAME_ID@"):
            self.assertIn(token, text)
        self.assertNotIn("io.github.acnhrecomp", text)

        relay_java = (
            REPO_ROOT / "android" / "apk" / "java" / "org" / "uncharted" / "universal" / "Relay.java"
        ).read_text(encoding="utf-8")
        self.assertNotIn("io.github.acnhrecomp", relay_java)

        entry_rs = (REPO_ROOT / "android" / "apk" / "src" / "entry.rs").read_text(encoding="utf-8")
        self.assertIn('include_str!("../AndroidManifest.xml.in")', entry_rs)
        self.assertNotIn('include_str!("../manifests/', entry_rs)

    def test_914_build_apks_renders_valid_per_game_manifests(self):
        build_sh = REPO_ROOT / "android" / "scripts" / "build_apks.sh"
        res = subprocess.run(["bash", "-n", str(build_sh)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"bash -n failed: {res.stderr}")

        src = build_sh.read_text(encoding="utf-8")
        m = re.search(r"render_manifest\(\) \{.*?\n\}", src, re.DOTALL)
        self.assertIsNotNone(m, "render_manifest() helper missing from build_apks.sh")
        render_fn = m.group(0)

        expected = {
            "u1": ("org.uncharted.universal.u1", "Uncharted 1"),
            "u2": ("org.uncharted.universal.u2", "Uncharted 2"),
            "u3": ("org.uncharted.universal.u3", "Uncharted 3"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for game, (pkg, label) in expected.items():
                out = Path(tmp) / game / "AndroidManifest.xml"
                script = f'set -euo pipefail\nREPO_ROOT="{REPO_ROOT}"\n{render_fn}\nrender_manifest "{game}" "{out}"\n'
                run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, f"render_manifest({game}) failed: {run.stderr}")
                rendered = out.read_text(encoding="utf-8")
                self.assertNotRegex(rendered, r"@[A-Z_]+@")
                self.assertNotIn("io.github.acnhrecomp", rendered)
                root = ET.fromstring(rendered)
                self.assertEqual(root.attrib.get("package"), pkg)
                app = root.find("application")
                self.assertIsNotNone(app)
                self.assertEqual(app.attrib.get(f"{ANDROID_NS}label"), label)
                meta = app.find(f"meta-data[@{ANDROID_NS}name='org.uncharted.game_id']")
                self.assertIsNotNone(meta)
                self.assertEqual(meta.attrib.get(f"{ANDROID_NS}value"), game)
                provider = app.find("provider")
                self.assertIsNotNone(provider)
                self.assertEqual(provider.attrib.get(f"{ANDROID_NS}authorities"), f"{pkg}.saverelay.token")
                self.assertEqual(
                    provider.attrib.get(f"{ANDROID_NS}permission"),
                    "org.uncharted.universal.permission.READ_SHARED_TOKEN",
                )

    # ---- #922: Slint component unification and extraction ----

    def test_922_slint_unified_buttons_and_extracted_components(self):
        slint = (REPO_ROOT / "app" / "ui" / "app.slint").read_text(encoding="utf-8")
        self.assertNotIn("LauncherButton", slint)
        self.assertNotIn("MenuButton", slint)
        self.assertIn("component FocusButton inherits Rectangle", slint)
        self.assertIn("component GameStrip inherits HorizontalLayout", slint)
        self.assertIn("component SavesRow inherits Rectangle", slint)
        self.assertGreaterEqual(slint.count("GameStrip {"), 3)
        self.assertGreaterEqual(slint.count("SavesRow {"), 3)

        prompt_block = re.search(r"component Prompt inherits Rectangle \{(.*?)\n\}", slint, re.DOTALL)
        self.assertIsNotNone(prompt_block)
        body = prompt_block.group(1)
        for prop in ("x: 0;", "y: 0;", "width: parent.width;", "height: parent.height;"):
            self.assertIn(prop, body)

        self.assertEqual(slint.count("{"), slint.count("}"))

    # ---- #919: Dead / shadowed launcher paths ----

    def test_919_dead_paths_cleaned(self):
        main_rs = (REPO_ROOT / "app" / "src" / "main.rs").read_text(encoding="utf-8")
        trophies_rs = (REPO_ROOT / "app" / "src" / "vm" / "trophies.rs").read_text(encoding="utf-8")

        self.assertNotIn("fn page_status(", main_rs)
        self.assertIn("load::warning_for(here.as_ref(), &records, &s.card)", main_rs)
        self.assertIn("Shown::Trophies(vm) => Cmd::Trophies(vm.handle(input)),", main_rs)
        self.assertIn("Intentional no-op", main_rs)

        self.assertIn("pub fn handle(&mut self, input: Input) -> TrophiesCommand", trophies_rs)
        click_block = re.search(r"pub fn click\(&mut self, row: i32, col: usize\).*?\n    \}", trophies_rs, re.DOTALL)
        self.assertIsNotNone(click_block)
        self.assertNotIn("row == -3", click_block.group(0))

    # ---- #961: Docs cleanup ----

    def test_961_docs_cleanup(self):
        self.assertFalse((REPO_ROOT / "docs" / "maps" / "overview.md").exists())
        readme = (REPO_ROOT / "docs" / "README.md").read_text(encoding="utf-8")
        self.assertIn("redirect pointer to [../ROADMAP.md](../ROADMAP.md)", readme)
        self.assertNotIn("historical Linux-fork goals and phases", readme)

        brief_190 = (REPO_ROOT / "docs" / "flint-briefs" / "190-retire-icon-generator.md").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("/tmp/claude-1000", brief_190)
        self.assertNotIn("/home/", brief_190)
        self.assertIn("<scratch>/uncharted.ico <scratch>/uncharted.png", brief_190)


if __name__ == "__main__":
    unittest.main()
