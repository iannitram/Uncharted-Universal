# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 68 Helium (Wave 5) auditor (#832, #940, #915, #882, #872, #855, #854)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave68_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py"
SLINT_TR_CALL = "@" + "tr" + '("Continue")'
LANG_CODES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")

spec = importlib.util.spec_from_file_location("check_wave68_wave5", TOOL_PATH)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_synthetic_root(root: Path) -> None:
    _write(root, "docs/continue-screen.md", "# The Continue screen brief\nLives in app/ui/app.slint.\n")
    _write(
        root,
        "app/ui/app.slint",
        "\n".join(
            [
                "component FocusButton {}",
                "component GameStrip {}",
                "component SavesRow {}",
                f'component Prompt {{ width: 100%; height: 100%; text: {SLINT_TR_CALL}; }}',
            ]
        ),
    )
    _write(
        root,
        "crates/runtime/src/display.rs",
        "struct ResizeMonitor;\nfn uncharted_runtime_safe_area() {}\nfn uncharted_runtime_display_fov() {}\n",
    )
    _write(
        root,
        "crates/core/src/aspect.rs",
        "pub fn render_size() {}\npub fn fit_rect() {}\npub fn safe_area() {}\npub fn fov() {}\npub fn evaluate_resize() {}\n",
    )
    _write(root, "crates/core/src/render_size.rs", "pub fn parse_resolution() {}\npub fn patch_image() {}\n")
    _write(
        root,
        "android/apk/src/game.rs",
        "pub fn from_key() {}\npub fn game_dir() {}\npub fn local_game_files_complete() {}\n",
    )
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        'package="@PACKAGE_NAME@" label="@APP_LABEL@" game="@GAME_ID@" android:minSdkVersion="33" android:targetSdkVersion="35"\n',
    )
    _write(
        root,
        "crates/core/src/games.rs",
        "pub fn key() {}\npub fn from_key() {}\npub fn executable() {}\n",
    )
    includes = "\n".join(f'include_str!("../lang/{c}/LC_MESSAGES/uncharted-app.po")' for c in LANG_CODES)
    _write(root, "app/src/lang.rs", includes + "\n")
    for code in LANG_CODES:
        _write(root, f"app/lang/{code}/LC_MESSAGES/uncharted-app.po", 'msgid "Continue"\nmsgstr "Continue"\n')
    _write(
        root,
        "crates/core/src/update.rs",
        "pub struct BuildMetadata {}\npub fn update() {}\npub fn read_build_stamp() {}\npub fn update_check_disabled() {}\n",
    )
    _write(root, "crates/cli/src/commands/hub.rs", "pub fn run_update_check() {}\n")
    _write(root, "app/src/main.rs", "fn check_update() {}\n")
    _write(
        root,
        "android/scripts/run_host_cpp_tests.sh",
        "# test_android_vulkan_loader.cpp test_save_relay_bridge.cpp --dry-run\n",
    )
    _write(root, "android/scripts/build_apks.sh", 'GAMES_CSV="u1,u2,u3"\nPROFILE="release"\nNDK="/ndk"\n')
    _write(
        root,
        "crates/core/src/hub_android.rs",
        "pub struct ApkArtifact {}\npub struct AndroidHubManifest {}\npub fn sha256_file() {}\npub fn verify_apk() {}\n",
    )
    _write(root, "android/scripts/export_apks.sh", '[ -z "${GITHUB_ACTIONS:-}" ]\n')
    _write(root, "android/scripts/stage_dropbox_game.sh", 'RCLONE_DEST="dropbox:Apps/save-relay"\n')


class TestWave68Wave5Auditor(unittest.TestCase):
    def test_live_repo_all_checks_pass(self) -> None:
        if not (REPO_ROOT / "app/ui/app.slint").is_file():
            self.skipTest("standalone staging directory without full repo snapshot")
        report = mod.run_all_checks(REPO_ROOT)
        self.assertEqual(report["wave"], "68-helium-wave5")
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["error_count"], 0)

    def test_synthetic_root_all_checks_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            report = mod.run_all_checks(root)
            self.assertEqual(report["status"], "ok", report)
            self.assertEqual(report["error_count"], 0)

    def test_issue_832_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_832(root)["status"], "ok")

    def test_issue_832_missing_continue_screen_doc_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "docs/continue-screen.md").unlink()
            self.assertEqual(mod.check_issue_832(root)["status"], "failed")

    def test_issue_832_missing_prompt_component_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "app/ui/app.slint", "component FocusButton {}\n")
            self.assertEqual(mod.check_issue_832(root)["status"], "failed")

    def test_issue_940_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_940(root)["status"], "ok")

    def test_issue_940_missing_display_fov_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "crates/runtime/src/display.rs", "struct ResizeMonitor;\n")
            self.assertEqual(mod.check_issue_940(root)["status"], "failed")

    def test_issue_940_missing_aspect_evaluate_resize_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "crates/core/src/aspect.rs", "pub fn render_size() {}\n")
            self.assertEqual(mod.check_issue_940(root)["status"], "failed")

    def test_issue_915_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_915(root)["status"], "ok")

    def test_issue_915_missing_manifest_token_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "android/apk/AndroidManifest.xml.in", "<manifest />\n")
            self.assertEqual(mod.check_issue_915(root)["status"], "failed")

    def test_issue_915_missing_games_rs_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "crates/core/src/games.rs").unlink()
            self.assertEqual(mod.check_issue_915(root)["status"], "failed")

    def test_issue_882_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_882(root)["status"], "ok")

    def test_issue_882_missing_po_catalog_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "app/lang/de/LC_MESSAGES/uncharted-app.po").unlink()
            self.assertEqual(mod.check_issue_882(root)["status"], "failed")

    def test_issue_882_missing_slint_translation_macro_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "app/ui/app.slint", "component Prompt {}\n")
            self.assertEqual(mod.check_issue_882(root)["status"], "failed")

    def test_issue_872_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_872(root)["status"], "ok")

    def test_issue_872_missing_update_rs_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            (root / "crates/core/src/update.rs").unlink()
            self.assertEqual(mod.check_issue_872(root)["status"], "failed")

    def test_issue_872_missing_cli_hub_wiring_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "crates/cli/src/commands/hub.rs", "pub fn noop() {}\n")
            self.assertEqual(mod.check_issue_872(root)["status"], "failed")

    def test_issue_855_passes_with_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_855(root)["status"], "ok")

    def test_issue_855_bad_script_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "android/scripts/run_host_cpp_tests.sh", "#!/usr/bin/env bash\nexit 0\n")
            self.assertEqual(mod.check_issue_855(root)["status"], "failed")

    def test_issue_854_passes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            self.assertEqual(mod.check_issue_854(root)["status"], "ok")

    def test_issue_854_missing_sha256_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            _write(root, "crates/core/src/hub_android.rs", "pub struct ApkArtifact {}\n")
            self.assertEqual(mod.check_issue_854(root)["status"], "failed")

    def test_cli_json_exit_0_on_valid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_synthetic_root(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["error_count"], 0)

    def test_cli_json_exit_1_on_empty_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", tmp, "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "failed")
            self.assertGreater(payload["error_count"], 0)

    def test_spdx_and_hygiene_self_check(self) -> None:
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# SPDX-License-Identifier: GPL-2.0-only\n"))
            for bad in ("GPL-" + "3", "sub" + "process", "bloodborne-" + "native", "dvdroot_" + "ps4", "@" + "tr(", "." + "tr("):
                self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main()
