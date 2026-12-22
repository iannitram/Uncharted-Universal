# Teaching guide — What it does: Runs 24 unittest checks for the Wave 60 Wave 4 drift auditor.
# How it fits: Executed by ci_unittest.py and python3 -m unittest to verify zero false positives and single-mutation detection.
# What to read next: tools/check_wave60_m21_apk_drift_l10n_m19_updater_and_android_relay.py and docs/wave60-m21-android-l10n-updater-and-apple-recomp-ios-plan.md
#
# License: GPL-2.0-only

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import check_wave60_m21_apk_drift_l10n_m19_updater_and_android_relay as mod


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/display.rs",
        "pub fn resize_needs_restart(a: (u32, u32), b: (u32, u32)) -> bool { uncharted_core::aspect::resize_needs_restart(a, b) }\n"
        "pub extern \"C\" fn uncharted_runtime_display_fov() -> f32 { 1.0 }\n"
        "pub extern \"C\" fn uncharted_runtime_movie_fit_rect() -> u32 { 0 }\n"
        "pub extern \"C\" fn uncharted_runtime_resize_needs_restart() -> u32 { 0 }\n"
        "pub extern \"C\" fn uncharted_runtime_safe_area() -> u32 { 0 }\n",
    )
    _write(
        root,
        "gpu/shim/bbgpu.cpp",
        "void sync() {\n"
        "  uncharted_runtime_display_fov();\n"
        "  uncharted_runtime_movie_fit_rect();\n"
        "  uncharted_runtime_resize_needs_restart();\n"
        "  uncharted_runtime_safe_area();\n"
        "}\n",
    )
    _write(
        root,
        "crates/core/src/render_size.rs",
        "pub fn parse_size(s: &str) -> Option<(u32, u32)> { s.split_once('x').and_then(|_| Some((1, 1))) }\n"
        "pub fn game_res_env(s: &str) -> Option<(u32, u32)> { parse_size(s) }\n",
    )
    _write(
        root,
        "android/apk/Cargo.toml",
        "[package]\nname = \"uncharted-android\"\n[dependencies]\nuncharted_core = { path = \"../../crates/core\" }\n",
    )
    _write(
        root,
        "android/apk/src/display.rs",
        "use uncharted_core::aspect;\n"
        "pub fn fov(w: f32, h: f32) -> f32 { aspect::fov(w, h) }\n",
    )
    _write(
        root,
        "android/apk/src/gamepad.rs",
        "pub enum Nav { Left, Right }\n"
        "pub struct State { pub stick_x_held: Option<Nav> }\n"
        "pub fn from_android_device(n: &str) -> &'static str {\n"
        "  let _ = (\"xbox\", \"xinput\", \"sixaxis\", \"ps3 controller\", \"pro controller\");\n"
        "  n\n"
        "}\n",
    )
    _write(
        root,
        "android/apk/src/driver.rs",
        "pub const VENDOR_ID_SAMSUNG: u32 = 0x144d;\n"
        "pub struct android_vulkan_tuning { pub flags: u32 }\n",
    )
    _write(
        root,
        "android/driver_loader.h",
        "#define VENDOR_ID_SAMSUNG 0x144d\n"
        "struct android_vulkan_tuning { unsigned flags; };\n",
    )
    _write(
        root,
        "app/ui/app.slint",
        "export component App {\n"
        "  text: ready ? @tr(\"Saves\") : @tr(\"Please wait\");\n"
        "  label: @tr(\"Settings\") + \" \" + @tr(\"Choose\");\n"
        "}\n",
    )
    _write(
        root,
        "app/src/main.rs",
        "fn apply_settings(choice: Choice, t: &Texts) -> String {\n"
        "  match choice { Choice::Profile => t.profile.clone(), Choice::FrameRate => t.fps.clone() }\n"
        "}\n"
        "fn show_fleet(t: &Texts) {}\n"
        "fn apply_first(t: &Texts) {}\n"
        "fn apply_saves(t: &Texts) {}\n"
        "fn apply_trophies(t: &Texts) {}\n",
    )
    _write(
        root,
        "app/src/lang.rs",
        "pub fn check_slint_expr(src: &str) -> bool { src.contains('?') || src.contains(\"text: \\\"\") || src.contains(\"label: \\\"\") }\n",
    )
    _write(
        root,
        "crates/cli/src/commands/hub.rs",
        "pub fn run_update() { let _ = uncharted_core::update::update(); }\n"
        "pub fn serve_android() { let _ = AndroidHubManifest::default(); }\n",
    )
    _write(
        root,
        "app/src/work.rs",
        "pub fn check_updates() {\n"
        "  let _ = std::env::var(\"LINUX_BUILD\");\n"
        "  let _ = std::env::var(\"NO_UPDATE_CHECK\");\n"
        "  let _ = uncharted_core::update::update();\n"
        "}\n",
    )
    _write(root, "packaging/linux/package.sh", "echo LINUX_BUILD=1\necho NO_UPDATE_CHECK=0\n")
    _write(root, "install.sh", "REPO=iannitram/Uncharted-Universal\n")
    _write(
        root,
        "build.sh",
        "# tests/test_android_vulkan_loader.cpp\n# android/test_save_relay_bridge.cpp\n",
    )
    _write(
        root,
        "android/scripts/run_host_cpp_tests.sh",
        "echo tests/test_android_vulkan_loader.cpp\n"
        "echo android/test_save_relay_bridge.cpp\n"
        "if [ -f libsave_relay.a ]; then echo android/test_save_relay_real.cpp; fi\n",
    )
    _write(root, ".github/workflows/check.yml", "run: ./android/scripts/run_host_cpp_tests.sh\n")
    _write(
        root,
        "android/scripts/build_apks.sh",
        "OUT=\"uncharted-${game}-${version}.apk\"\n"
        "KEYSTORE=\"$RELEASE_KEYSTORE\"\n",
    )
    _write(
        root,
        "android/apk/manifests/u1/AndroidManifest.xml.in",
        "<manifest android:versionCode=\"@VERSION_CODE@\" android:versionName=\"@VERSION_NAME@\" />\n",
    )
    _write(root, "tools/check_no_game_data.sh", "echo scanning .apk archives\n")
    _write(
        root,
        "android/scripts/stage_dropbox_game.sh",
        "for f in boot-linked.bin content.bin patches.bin install.json; do test -f \"$f\"; done\n",
    )
    _write(
        root,
        "crates/core/src/hub.rs",
        "pub struct AndroidHubManifest { pub game: String }\n",
    )
    for idx in (1, 2, 3):
        _write(
            root,
            f"packaging/save-relay/uncharted-{idx}.json",
            json.dumps(
                {
                    "game_id": f"uncharted-{idx}",
                    "save_path": f"saves/u{idx}/slot-{{slot}}",
                }
            ),
        )
    lock_payload = json.dumps(
        {
            "save-relay": {
                "ref": "v1.0.0-rc.3",
                "commit": "1bb84b888f43c531afe3181b0888098979df71cb",
                "sha256": "0" * 64,
                "license": "MIT",
            }
        }
    )
    _write(root, "android/components.lock.json", lock_payload)
    _write(root, "packaging/save-relay/components.lock.json", lock_payload)
    _write(
        root,
        "crates/core/src/launch.rs",
        "pub fn launch() { relay_pull(); run_game(); relay_push(); }\n",
    )


class Wave60Wave4Tests(unittest.TestCase):
    def test_issues_order_finding_to_dict_and_clean_tree(self) -> None:
        self.assertEqual(mod.ISSUES, (940, 915, 882, 872, 855, 854, 249))
        sample = mod.Finding(940, "DRIFT", "a.rs", "msg")
        self.assertEqual(
            sample.to_dict(),
            {"issue": 940, "severity": "DRIFT", "file": "a.rs", "message": "msg"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(mod.audit_root(root), [])

    def test_main_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            out_ok = io.StringIO()
            with contextlib.redirect_stdout(out_ok):
                rc_ok = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_ok, 0)
            payload_ok = json.loads(out_ok.getvalue())
            self.assertEqual(payload_ok["issues"], list(mod.ISSUES))
            self.assertEqual(payload_ok["finding_count"], 0)

            _write(root, "install.sh", "REPO=spacepepperoni/uncharted_Linux\n")
            out_non = io.StringIO()
            with contextlib.redirect_stdout(out_non):
                rc_non = mod.main(["--root", str(root), "--json"])
            self.assertEqual(rc_non, 0)
            self.assertGreaterEqual(json.loads(out_non.getvalue())["finding_count"], 1)

            out_strict = io.StringIO()
            with contextlib.redirect_stdout(out_strict):
                rc_strict = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_main_cli_missing_files_emit_graceful_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            findings = mod.audit_root(root)
            self.assertTrue(findings)
            self.assertTrue(all(f.severity == "DRIFT" for f in findings))
            self.assertTrue(any("missing required file" in f.message for f in findings))

    def test_940_resize_needs_restart_must_delegate_single_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/display.rs",
                "pub fn resize_needs_restart(a: (u32, u32), b: (u32, u32)) -> bool { a != b }\n",
            )
            findings = mod.check_issue_940(root)
            self.assertTrue(any(f.issue == 940 and "resize_needs_restart" in f.message for f in findings))

    def test_940_dead_c_abi_exports_in_bbgpu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "gpu/shim/bbgpu.cpp", "struct BbResizeTracker { int w; };\n")
            findings = mod.check_issue_940(root)
            self.assertTrue(any(f.issue == 940 and "uncalled" in f.message for f in findings))
            self.assertTrue(any(f.issue == 940 and "BbResizeTracker" in f.message for f in findings))

    def test_940_duplicate_wxh_parser_in_game_res_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/core/src/render_size.rs",
                "pub fn parse_size(s: &str) -> Option<(u32, u32)> { s.split_once('x').map(|_| (1, 1)) }\n"
                "pub fn game_res_env(s: &str) -> Option<(u32, u32)> { s.split_once('x').map(|_| (1, 1)) }\n",
            )
            findings = mod.check_issue_940(root)
            self.assertTrue(any(f.issue == 940 and "duplicate WxH parser" in f.message for f in findings))

    def test_915_standalone_workspace_and_missing_core_dep(self) -> None:
        for case, content, keyword in (
            ("workspace", "[workspace]\nmembers = []\nuncharted_core = \"1\"\n", "[workspace]"),
            ("missing_dep", "[package]\nname = \"uncharted-android\"\n", "uncharted_core"),
        ):
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, "android/apk/Cargo.toml", content)
                    findings = mod.check_issue_915(root)
                    self.assertTrue(any(f.issue == 915 and keyword in f.message for f in findings))

    def test_915_duplicate_android_c_abi_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "android/apk/src/display.rs",
                "use uncharted_core::aspect;\n"
                "pub extern \"C\" fn uncharted_android_display_fov() -> f32 { aspect::fov(1.0, 1.0) }\n",
            )
            findings = mod.check_issue_915(root)
            self.assertTrue(any(f.issue == 915 and "uncharted_android_display_fov" in f.message for f in findings))

    def test_915_gamepad_aliases_stick_and_driver_header_drift(self) -> None:
        cases = (
            ("aliases", "android/apk/src/gamepad.rs", "pub fn from_android_device(n: &str) -> &str { n }\n", "missing aliases"),
            ("stick", "android/apk/src/gamepad.rs", "pub struct S { pub stick_x_held: bool }\n/* xbox xinput sixaxis ps3 controller pro controller */\n", "stick_x_held"),
            ("header", "android/driver_loader.h", "// empty\n", "VENDOR_ID_SAMSUNG"),
        )
        for case, rel, content, keyword in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_915(root)
                    self.assertTrue(any(f.issue == 915 and keyword in f.message for f in findings))

    def test_882_bare_slint_literals_in_ternary_and_concat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "app/ui/app.slint",
                "export component App { text: ready ? \"Saves\" : @tr(\"Please wait\"); }\n",
            )
            findings = mod.check_issue_882(root)
            self.assertTrue(any(f.issue == 882 and "Saves" in f.message for f in findings))

    def test_882_apply_settings_wildcard_choice_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "app/src/main.rs",
                "fn apply_settings(choice: Choice, t: &Texts) -> String { match choice { _ => choice.label.clone() } }\n"
                "fn show_fleet(t: &Texts) {}\nfn apply_first(t: &Texts) {}\nfn apply_saves(t: &Texts) {}\nfn apply_trophies(t: &Texts) {}\n",
            )
            findings = mod.check_issue_882(root)
            self.assertTrue(any(f.issue == 882 and "choice.label.clone()" in f.message for f in findings))

    def test_882_viewmodel_missing_texts_param(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "app/src/main.rs",
                "fn apply_settings(choice: Choice, t: &Texts) -> String { t.x.clone() }\n"
                "fn show_fleet() {}\nfn apply_first(t: &Texts) {}\nfn apply_saves(t: &Texts) {}\nfn apply_trophies(t: &Texts) {}\n",
            )
            findings = mod.check_issue_882(root)
            self.assertTrue(any(f.issue == 882 and "show_fleet" in f.message for f in findings))

    def test_872_missing_update_caller_in_cli_and_app(self) -> None:
        for case, rel, content in (
            ("cli", "crates/cli/src/commands/hub.rs", "pub fn noop() {}\n"),
            ("app", "app/src/work.rs", "pub fn noop() { let _ = (\"LINUX_BUILD\", \"NO_UPDATE_CHECK\"); }\n"),
        ):
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_872(root)
                    self.assertTrue(any(f.issue == 872 and "update::update" in f.message for f in findings))

    def test_872_unused_packaging_update_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "app/src/work.rs", "pub fn check() { uncharted_core::update::update(); }\n")
            findings = mod.check_issue_872(root)
            self.assertTrue(any(f.issue == 872 and "LINUX_BUILD" in f.message for f in findings))

    def test_872_stale_install_sh_repo_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "install.sh", "REPO=spacepepperoni/uncharted_Linux\n")
            findings = mod.check_issue_872(root)
            self.assertTrue(any(f.issue == 872 and "spacepepperoni/uncharted_Linux" in f.message for f in findings))

    def test_855_build_sh_missing_android_cpp_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "build.sh", "#!/bin/sh\necho ok\n")
            findings = mod.check_issue_855(root)
            self.assertTrue(any(f.issue == 855 and "test_android_vulkan_loader.cpp" in f.message for f in findings))

    def test_855_run_host_cpp_tests_missing_real_relay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "android/scripts/run_host_cpp_tests.sh",
                "echo tests/test_android_vulkan_loader.cpp\necho android/test_save_relay_bridge.cpp\n",
            )
            findings = mod.check_issue_855(root)
            self.assertTrue(any(f.issue == 855 and "test_save_relay_real.cpp" in f.message for f in findings))

    def test_855_ci_workflow_missing_host_cpp_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, ".github/workflows/check.yml", "run: cargo test\n")
            findings = mod.check_issue_855(root)
            self.assertTrue(any(f.issue == 855 and "run_host_cpp_tests.sh" in f.message for f in findings))

    def test_854_unversioned_apk_and_ephemeral_keystore(self) -> None:
        for case, content, keyword in (
            ("unversioned", "OUT=uncharted-$game-thin.apk\n", "uncharted-$game-thin.apk"),
            ("keystore", "keytool -genkey -keystore debug.keystore\n", "ephemeral debug keystore"),
        ):
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, "android/scripts/build_apks.sh", content)
                    findings = mod.check_issue_854(root)
                    self.assertTrue(any(f.issue == 854 and keyword in f.message for f in findings))

    def test_854_static_manifest_version_and_apk_scan(self) -> None:
        cases = (
            ("manifest", "android/apk/manifests/u1/AndroidManifest.xml.in", '<manifest android:versionCode="1" android:versionName="0.3.15" />', "versionCode"),
            ("scan", "tools/check_no_game_data.sh", "echo checking zip only\n", ".apk"),
        )
        for case, rel, content, keyword in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_854(root)
                    self.assertTrue(any(f.issue == 854 and keyword in f.message for f in findings))

    def test_854_stage_dropbox_and_hub_android_wiring(self) -> None:
        cases = (
            ("stage", "android/scripts/stage_dropbox_game.sh", "echo raw dump only\n", "boot-linked.bin"),
            ("core_hub", "crates/core/src/hub.rs", "pub struct Empty;\n", "AndroidHubManifest"),
            ("cli_hub", "crates/cli/src/commands/hub.rs", "pub fn run() { uncharted_core::update::update(); }\n", "AndroidHubManifest"),
        )
        for case, rel, content, keyword in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_854(root)
                    self.assertTrue(any(f.issue == 854 and keyword in f.message for f in findings))

    def test_249_duplicate_game_id_in_save_relay_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "packaging/save-relay/uncharted-2.json",
                json.dumps({"game_id": "uncharted-1", "save_path": "saves/u2/slot-{slot}"}),
            )
            findings = mod.check_issue_249(root)
            self.assertTrue(any(f.issue == 249 and "duplicate game_id" in f.message for f in findings))

    def test_249_save_relay_lockfile_pin_and_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "android/components.lock.json",
                json.dumps({"save-relay": {"ref": "v0.9.0", "commit": "deadbeef"}}),
            )
            findings = mod.check_issue_249(root)
            self.assertTrue(any(f.issue == 249 and "v1.0.0-rc.3" in f.message for f in findings))
            self.assertTrue(any(f.issue == 249 and "sha256" in f.message for f in findings))

    def test_249_launch_rs_missing_pull_push_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/core/src/launch.rs", "pub fn launch() { run_game(); }\n")
            findings = mod.check_issue_249(root)
            self.assertTrue(any(f.issue == 249 and "pull" in f.message for f in findings))


if __name__ == "__main__":
    unittest.main()
