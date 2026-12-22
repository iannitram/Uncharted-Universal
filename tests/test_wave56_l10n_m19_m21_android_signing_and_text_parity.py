# Teaching guide — What it does: Verifies Wave 56 Wave 4 repo auditor across synthetic passing/failing fixtures and live-repo non-strict report mode.
# How it fits: Pure stdlib unittest suite for tools/check_wave56_l10n_m19_m21_android_signing_and_text_parity.py under GPL-2.0-only with zero subprocess calls.
# What to read next: tools/check_wave56_l10n_m19_m21_android_signing_and_text_parity.py and docs/wave56-l10n-m19-android-apple-recomp-and-governance-plan.md.
"""Unit tests for Wave 56 Wave 4 auditor (#882, #872, #940, #915, #854, #855, #671)."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave56_l10n_m19_m21_android_signing_and_text_parity.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave56-l10n-m19-android-apple-recomp-and-governance-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot" + "_ps4"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave56_l10n_m19_m21_android_signing_and_text_parity", CHECKER_PATH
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
    # #882
    _write(
        root,
        "app/ui/app.slint",
        'Text { text: cond ? @tr("Saves") : @tr("Settings"); }\n'
        'Text { text: @tr("Tuning...") + " "; }\n',
    )
    _write(
        root,
        "app/src/lang.rs",
        "#[test]\nfn the_slint_file_shows_no_untranslated_text() {\n"
        "    // scans ternary ? and + concatenated @tr expressions\n}\n",
    )
    _write(
        root,
        "app/src/main.rs",
        "fn apply_settings(choice: Choice, texts: &Texts) {\n"
        "    match choice {\n"
        "        Choice::Profile => texts.profile(),\n"
        "        Choice::FrameRate => texts.frame_rate(),\n"
        "        Choice::Resolution => texts.resolution(),\n"
        "        Choice::Upscaler => texts.upscaler(),\n"
        "        Choice::Quality => texts.quality(),\n"
        "        Choice::FrameGeneration => texts.frame_gen(),\n"
        "        Choice::StereoMode => texts.stereo(),\n"
        "    }\n"
        "}\n"
        "fn show_fleet(texts: &Texts) {}\n"
        "fn apply_first(texts: &Texts) {}\n"
        "fn apply_saves(texts: &Texts) {}\n"
        "fn apply_trophies(texts: &Texts) {}\n",
    )
    for rel in (
        "app/src/card.rs",
        "app/src/firstrun.rs",
        "app/src/vm/saves.rs",
        "app/src/vm/fleet.rs",
        "app/src/vm/trophies.rs",
    ):
        _write(root, rel, "pub fn render(texts: &Texts) { let _ = texts; }\n")

    # #872
    _write(
        root,
        "crates/core/src/update.rs",
        'pub fn check_env() { let _ = ("LINUX_BUILD", "NO_UPDATE_CHECK"); }\n'
        "pub fn update() {}\n",
    )
    _write(root, "app/src/work.rs", "pub fn do_update() { uncharted_core::update::update(); }\n")
    _write(root, "crates/cli/src/commands/hub.rs", "pub fn run() { AndroidHubManifest::default(); }\n")
    _write(root, "packaging/linux/package.sh", "#!/bin/sh\necho LINUX_BUILD=1 NO_UPDATE_CHECK=1\n")
    _write(root, "install.sh", '#!/bin/sh\nrepo="iannitram/Uncharted-Universal"\n')

    # #940
    _write(root, "crates/core/src/render_size.rs", "pub fn parse_size(s: &str) -> Option<(u32, u32)> { None }\n")
    _write(root, "crates/core/src/aspect.rs", "pub fn resize_needs_restart() -> bool { false }\n")
    _write(
        root,
        "crates/runtime/src/display.rs",
        "pub fn needs_restart() -> bool { uncharted_core::aspect::resize_needs_restart() }\n",
    )
    _write(
        root,
        "gpu/shim/bbgpu.cpp",
        "uncharted_runtime_display_fov(); uncharted_runtime_movie_fit_rect();\n"
        "uncharted_runtime_safe_area(); uncharted_runtime_resize_needs_restart();\n",
    )
    _write(root, "gpu/shim/bbport_resize.h", "#pragma once\n// delegates to runtime FFI\n")

    # #915
    _write(root, "android/apk/Cargo.toml", '[package]\nname = "uncharted-android"\n')
    _write(root, "android/apk/src/display.rs", "pub use uncharted_core::aspect::resize_needs_restart;\n")
    _write(
        root,
        "android/apk/src/gamepad.rs",
        "pub struct State { stick_x: Option<Nav> }\n"
        'const KW: &[&str] = &["xbox", "x-box", "xinput", "sixaxis", "ps3 controller", "pro controller"];\n',
    )
    _write(
        root,
        "android/apk/src/driver.rs",
        "pub const VENDOR_ID_SAMSUNG: u32 = 0x144D;\npub struct android_vulkan_tuning {}\n",
    )
    _write(
        root,
        "android/driver_loader.h",
        "#define VENDOR_ID_SAMSUNG 0x144D\nstruct android_vulkan_tuning {};\n",
    )

    # #854
    _write(
        root,
        "android/scripts/build_apks.sh",
        '#!/bin/sh\nout="uncharted-${game}-${version}.apk"\nKEYSTORE="${SHARED_RELEASE_KEYSTORE}"\n',
    )
    _write(
        root,
        "android/apk/manifests/u1/AndroidManifest.xml",
        '<manifest android:versionCode="42" android:versionName="0.4.0"/>\n',
    )
    _write(root, "tools/check_no_game_data.sh", '#!/bin/sh\ncase "$f" in *.apk) unzip -l "$f" ;; esac\n')
    _write(
        root,
        "android/scripts/stage_dropbox_game.sh",
        "#!/bin/sh\nuncharted-universal prepare\n# boot-linked.bin content.bin patches.bin\n",
    )
    _write(root, "crates/core/src/hub_android.rs", "pub struct AndroidHubManifest {}\n")
    _write(root, "crates/core/src/hub/service.rs", "pub use crate::hub_android::AndroidHubManifest;\n")

    # #855
    _write(
        root,
        "android/scripts/run_host_cpp_tests.sh",
        "#!/bin/sh\n"
        "tests/test_android_vulkan_loader.cpp\n"
        "android/test_save_relay_bridge.cpp\n"
        "android/test_save_relay_real.cpp\n",
    )

    # #671
    _write(root, "crates/core/src/prepare.rs", "// 9 files for U1, 7 files for U2/U3 including install.json\n")
    _write(root, "src/probe.c", '// run uncharted-universal prepare\n')
    _write(root, "packaging/windows/README-Uncharted.txt", "Raw mouse works out of the box.\n")


class TestWave56L10nM19M21AndroidSigningAndTextParity(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 56)
        self.assertEqual(self.mod.ISSUES, [882, 872, 940, 915, 854, 855, 671])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)
        for path in (CHECKER_PATH, Path(__file__), PLAN_DOC_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
            self.assertIsNone(_TITLE_ID_RE.search(text), f"Forbidden title ID literal in {path}")
            self.assertNotIn(_DVDROOT_TOKEN, text)
        forbidden_import = "import " + "subprocess"
        self.assertNotIn(forbidden_import, CHECKER_PATH.read_text(encoding="utf-8"))
        self.assertNotIn(forbidden_import, Path(__file__).read_text(encoding="utf-8"))

    def test_live_repo_non_strict_report_mode(self) -> None:
        self.assertTrue(CHECKER_PATH.is_file())
        self.assertTrue(PLAN_DOC_PATH.is_file())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["wave"], 56)
        self.assertEqual(report["issues"], [882, 872, 940, 915, 854, 855, 671])

    def test_empty_repo_non_strict_exits_zero_and_strict_exits_one(self) -> None:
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

    def test_full_passing_synthetic_repo_strict_exits_zero(self) -> None:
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

    def test_882_flags_unwrapped_slint_ternary_and_concat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "app/ui/app.slint", 'Text { text: flag ? "Saves" : "Settings"; }\n')
            res = self.mod.check_882_l10n_slint_and_texts(root)
            self.assertFalse(res["passed"])
            self.assertIn("L10N_SLINT_UNWRAPPED_EXPR_LITERAL", _codes(res))

    def test_882_flags_shallow_lang_rs_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "app/src/lang.rs", "fn the_slint_file_shows_no_untranslated_text() { let _ = 1; }\n")
            res = self.mod.check_882_l10n_slint_and_texts(root)
            self.assertIn("L10N_LANG_GUARD_SHALLOW", _codes(res))

    def test_882_flags_choice_fallback_and_missing_texts_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "app/src/main.rs", "fn apply_settings() { _ => choice.label.clone() }\nfn show_fleet() {}\n")
            _write(root, "app/src/card.rs", "pub fn render() {}\n")
            res = self.mod.check_882_l10n_slint_and_texts(root)
            codes = _codes(res)
            self.assertIn("L10N_CHOICE_FALLBACK_UNTRANSLATED", codes)
            self.assertIn("L10N_CHOICE_VARIANTS_MISSING", codes)
            self.assertIn("L10N_TEXTS_ROUTE_MISSING", codes)
            self.assertIn("L10N_MODULE_MISSING_TEXTS", codes)

    def test_872_flags_bypassed_updater_and_missing_env_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "app/src/work.rs", "pub fn go() { setup::install_all_pulled(); bundle::install(); }\n")
            _write(root, "crates/core/src/update.rs", "pub fn update() {}\n")
            res = self.mod.check_872_m19_updater_and_install_sh(root)
            codes = _codes(res)
            self.assertIn("M19_BYPASSES_UPDATER", codes)
            self.assertIn("M19_NO_PRODUCTION_CALLER", codes)
            self.assertIn("M19_ENV_NOT_HONORED", codes)

    def test_872_flags_stale_install_sh_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "install.sh", 'repo="spacepepperoni/uncharted_Linux"\n')
            res = self.mod.check_872_m19_updater_and_install_sh(root)
            codes = _codes(res)
            self.assertIn("M19_INSTALL_SH_STALE_REPO", codes)
            self.assertIn("M19_INSTALL_SH_MISSING_CANONICAL_REPO", codes)

    def test_940_flags_duplicate_resize_and_wxh_parser(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "crates/runtime/src/display.rs", "fn game_res_env() {}\nfn resize_needs_restart() {}\n")
            res = self.mod.check_940_m21_display_patcher_and_ffi(root)
            codes = _codes(res)
            self.assertIn("M21_RESIZE_NEEDS_RESTART_DUPLICATED", codes)
            self.assertIn("M21_DUPLICATE_WXH_PARSER", codes)

    def test_940_flags_uncalled_cpp_runtime_ffi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "gpu/shim/bbgpu.cpp", "float bbgpu_fov_scale() { return 1.0f; }\n")
            _write(root, "gpu/shim/bbport_resize.h", "struct BbResizeTracker {};\n")
            res = self.mod.check_940_m21_display_patcher_and_ffi(root)
            codes = _codes(res)
            self.assertIn("M21_CPP_FFI_UNCALLED", codes)
            self.assertIn("M21_CPP_DISPLAY_DUPLICATION", codes)

    def test_915_flags_standalone_workspace_and_android_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/apk/Cargo.toml", "[workspace]\nmembers = []\n")
            _write(
                root,
                "android/apk/src/display.rs",
                'pub fn render_size() {}\npub extern "C" fn uncharted_android_fov() {}\n',
            )
            res = self.mod.check_915_android_workspace_and_gamepad_drift(root)
            self.assertIn("ANDROID_STANDALONE_DISPLAY_DRIFT", _codes(res))

    def test_915_flags_gamepad_keywords_and_bool_stick(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/apk/src/gamepad.rs", "pub struct S { stick_x_held: bool }\n")
            res = self.mod.check_915_android_workspace_and_gamepad_drift(root)
            codes = _codes(res)
            self.assertIn("ANDROID_GAMEPAD_PROMPT_KEYWORDS_MISSING", codes)
            self.assertIn("ANDROID_GAMEPAD_STICK_BOOL_DRIFT", codes)

    def test_915_flags_samsung_vendor_and_tuning_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/apk/src/driver.rs", "pub const OTHER: u32 = 0x1;\n")
            res = self.mod.check_915_android_workspace_and_gamepad_drift(root)
            codes = _codes(res)
            self.assertIn("ANDROID_VENDOR_SAMSUNG_DRIFT", codes)
            self.assertIn("ANDROID_VULKAN_TUNING_DRIFT", codes)

    def test_854_flags_ephemeral_keystore_and_unversioned_apk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/scripts/build_apks.sh", 'ks="$(mktemp)/debug.keystore"\nout="uncharted-$game-thin.apk"\n')
            _write(
                root,
                "android/apk/manifests/u1/AndroidManifest.xml",
                '<manifest android:versionCode="1" android:versionName="0.3.15"/>\n',
            )
            res = self.mod.check_854_android_signing_apk_scan_and_hub(root)
            codes = _codes(res)
            self.assertIn("ANDROID_EPHEMERAL_KEYSTORE", codes)
            self.assertIn("ANDROID_UNVERSIONED_APK_NAME", codes)
            self.assertIn("ANDROID_MANIFEST_HARDCODED_VERSION", codes)

    def test_854_flags_missing_apk_scan_prepare_gate_and_hub_caller(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "tools/check_no_game_data.sh", "#!/bin/sh\necho skipping binaries\n")
            _write(root, "android/scripts/stage_dropbox_game.sh", "#!/bin/sh\ncp raw files\n")
            _write(root, "crates/core/src/hub/service.rs", "pub fn serve() {}\n")
            _write(root, "crates/cli/src/commands/hub.rs", "pub fn run() {}\n")
            res = self.mod.check_854_android_signing_apk_scan_and_hub(root)
            codes = _codes(res)
            self.assertIn("ANDROID_APK_ZIP_SCAN_MISSING", codes)
            self.assertIn("ANDROID_STAGE_MISSING_PREPARE_GATE", codes)
            self.assertIn("ANDROID_HUB_MANIFEST_UNCALLED", codes)

    def test_855_flags_missing_cpp_test_suite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "android/scripts/run_host_cpp_tests.sh", "tests/test_android_vulkan_loader.cpp\n")
            res = self.mod.check_855_android_cpp_test_suites(root)
            self.assertFalse(res["passed"])
            self.assertIn("ANDROID_CPP_SUITE_NOT_WIRED", _codes(res))

    def test_671_flags_stale_prepare_count_probe_and_windows_readme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "crates/core/src/prepare.rs", "// 8 files for U1\n")
            _write(root, "src/probe.c", '// run prepare.py first\n')
            _write(root, "packaging/windows/README-Uncharted.txt", "Raw mouse needs the 1.02 update folder.\n")
            res = self.mod.check_671_user_facing_text_fixes(root)
            codes = _codes(res)
            self.assertIn("TEXT_PREPARE_OFF_BY_ONE_COUNT", codes)
            self.assertIn("TEXT_PROBE_STALE_PREPARE_PY", codes)
            self.assertIn("TEXT_WINDOWS_README_STALE_UPDATE_CLAIM", codes)

    def test_671_passes_when_probe_c_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            (root / "src" / "probe.c").unlink()
            res = self.mod.check_671_user_facing_text_fixes(root)
            self.assertTrue(res["passed"])

    def test_format_text_output_includes_issue_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root)])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            for issue in (882, 872, 940, 915, 854, 855, 671):
                self.assertIn(f"#{issue}", out)


if __name__ == "__main__":
    unittest.main()
