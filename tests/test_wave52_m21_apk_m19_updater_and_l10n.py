# Teaching guide — What it does: Unit tests for check_wave52_m21_apk_m19_updater_and_l10n.py covering #940, #915, #872, and #882.
# How it fits: Wave Train 22 (Wave 52, Refs #940, #915, #872, #882, GPL-2.0-only).
# What to read next: tools/check_wave52_m21_apk_m19_updater_and_l10n.py
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave52_m21_apk_m19_updater_and_l10n.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave52_m21_apk_m19_updater_and_l10n", CHECKER_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load checker from {CHECKER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict) -> set[str]:
    return {item["code"] for check in report["checks"] for item in check["findings"]}


def _write_clean_repo(root: Path) -> None:
    _write(root, "crates/runtime/src/display.rs", "pub fn current_size() -> (u32, u32) { (1920, 1080) }\n")
    _write(root, "gpu/shim/bbport_resize.h", "#pragma once\n")
    _write(
        root,
        "android/apk/Cargo.toml",
        '[package]\nname = "uncharted-apk"\nversion = "0.1.0"\n',
    )
    _write(root, "android/apk/src/display.rs", "pub fn fit() {}\n")
    _write(
        root,
        "android/apk/src/gamepad.rs",
        "pub struct PadState { stick_x_held: Option<Nav> }\n"
        'const FAMILIES: &[&str] = &["xbox", "xinput", "sixaxis", "pro controller"];\n',
    )
    _write(
        root,
        "crates/cli/src/commands/hub.rs",
        "fn install() { update::update(); }\n",
    )
    _write(
        root,
        "app/src/work.rs",
        "fn handle_pair_pull() { /* PairPull */ update::update(); }\n",
    )
    _write(
        root,
        "packaging/linux/package.sh",
        "touch LINUX_BUILD\ntouch NO_UPDATE_CHECK\n",
    )
    _write(
        root,
        "crates/core/src/update.rs",
        'const A: &str = "LINUX_BUILD";\nconst B: &str = "NO_UPDATE_CHECK";\n',
    )
    _write(
        root,
        "app/ui/app.slint",
        "text: root.texts.title;\n"
        'label: @tr("Play");\n',
    )
    _write(
        root,
        "app/src/main.rs",
        "fn show_fleet(texts: &Texts) {}\n"
        "fn apply_first(texts: &Texts) {}\n"
        "fn apply_saves(texts: &Texts) {}\n"
        "fn apply_trophies(texts: &Texts) {}\n",
    )


class Wave52M21ApkM19UpdaterAndL10nTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_schema_and_metadata_constants(self) -> None:
        self.assertEqual(self.checker.SCHEMA_VERSION, 1)
        self.assertEqual(self.checker.WAVE, 52)
        self.assertEqual(self.checker.ISSUES, [940, 915, 872, 882])
        self.assertEqual(self.checker.CHECKER_ISSUES, self.checker.ISSUES)

    def test_no_forbidden_license_token(self) -> None:
        forbidden = "GPL-" + "3.0"
        self.assertNotIn(forbidden, CHECKER_PATH.read_text(encoding="utf-8"))
        self.assertNotIn(forbidden, Path(__file__).read_text(encoding="utf-8"))

    def test_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            report = self.checker.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(len(report["checks"]), 4)

    def test_m21_display_and_resize_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/display.rs",
                "pub extern fn uncharted_runtime_display_fov() {}\n"
                "pub struct ResizeMonitor {}\n"
                "fn parse_size() {}\n"
                "fn game_res_env() {}\n",
            )
            _write(
                root,
                "gpu/shim/bbport_resize.h",
                "class BbResizeTracker {};\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("DEAD_RUNTIME_DISPLAY_C_EXPORTS", codes)
            self.assertIn("DUPLICATE_SHIM_RESIZE_TRACKER", codes)

    def test_android_apk_workspace_and_gamepad_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "android/apk/Cargo.toml",
                '[workspace]\n\n[package]\nname = "uncharted-apk"\n',
            )
            _write(
                root,
                "android/apk/src/display.rs",
                "pub fn uncharted_android_movie_fit() {}\n",
            )
            _write(
                root,
                "android/apk/src/gamepad.rs",
                'pub struct Pad { stick_x_held: bool }\nconst F: &str = "xbox";\n',
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("ANDROID_APK_ISOLATED_WORKSPACE", codes)
            self.assertIn("DEAD_ANDROID_DISPLAY_EXPORTS", codes)
            self.assertIn("ANDROID_GAMEPAD_CLASSIFIER_DRIFT", codes)

    def test_m19_updater_wiring_and_marker_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands/hub.rs",
                "fn install() { bundle::install(); }\n",
            )
            _write(
                root,
                "app/src/work.rs",
                "match job { PairPull => bundle::install() }\n",
            )
            _write(root, "crates/core/src/update.rs", "pub fn check() {}\n")
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("CLI_HUB_BYPASSES_SAVE_PRESERVING_UPDATE", codes)
            self.assertIn("APP_WORK_MISSING_UPDATE_WIRING", codes)
            self.assertIn("UNREAD_LINUX_PACKAGE_MARKERS", codes)

    def test_slint_ternary_helper_edge_cases(self) -> None:
        slint = (
            "Text {\n"
            "  text: root.texts.header;\n"
            '  label: @tr("Play");\n'
            '  text: cond ? "Saves" : "Settings";\n'
            '  label: busy ? "Tuning..." : "Tune this device";\n'
            "}\n"
        )
        hits = self.checker.find_untranslated_slint_ternary_literals(slint)
        self.assertEqual([ln for ln, _ in hits], [4, 5])
        self.assertIn('"Saves"', hits[0][1])
        self.assertIn('"Tuning..."', hits[1][1])

    def test_m10_localization_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            _write(
                root,
                "app/ui/app.slint",
                'text: cond ? "Saves" : "Settings";\n',
            )
            _write(
                root,
                "app/src/main.rs",
                "fn map_choice() { match x { _ => choice.label.clone() } }\n"
                "fn show_fleet() {}\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("SLINT_UNTRANSLATED_TERNARY_OR_LITERAL", codes)
            self.assertIn("INCOMPLETE_CHOICE_LABEL_TRANSLATION", codes)
            self.assertIn("UNLOCALIZED_STATUS_HELPERS", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_clean, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            _write(root, "gpu/shim/bbport_resize.h", "struct BbResizeTracker {};\n")
            buf_non_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_non_strict):
                rc_non_strict = self.checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)
            self.assertFalse(json.loads(buf_strict.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
