# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_AUDITOR_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave64_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py"
)
_SPEC = importlib.util.spec_from_file_location("wave64_w5_auditor", _AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)

_DUMP_ROOT_TOKEN = "dvdroot_" + "ps4"
_SYNTHETIC_TITLE_ID = "CU" + "SA" + "00001"


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    _write(root, "docs/MODS.md", "# Mods\nMods are CLI/folder-driven.\n")
    _write(root, "docs/ru/MODS.md", "# Mods RU\nMods are CLI/folder-driven.\n")
    _write(root, "docs/continue-screen.md", "# Continue\nStage 2.04-2.06 Slint launcher.\n")
    _write(
        root,
        "docs/keyboard-prompts.md",
        "# Keyboard\nUses crates/runtime/src/pad and Slint key handling.\n",
    )
    _write(root, "crates/core/src/render_size.rs", "pub fn render_size() {}\n")
    _write(root, "crates/core/src/aspect.rs", "pub fn aspect_fit() {}\n")
    _write(
        root,
        "crates/runtime/src/display.rs",
        "pub const RESIZE_DEBOUNCE_MS: u64 = 150;\npub struct ResizeMonitor;\n",
    )
    _write(root, "gpu/shim/bbgpu.cpp", "void Resize() {}\n")
    _write(
        root,
        "gpu/shim/bbport_resize.h",
        "constexpr int RESIZE_DEBOUNCE_MS = 150;\nstruct BbResizeTracker {};\n",
    )
    _write(root, "android/apk/src/display.rs", "use uncharted_core::aspect;\n")
    _write(root, "android/apk/src/aspect.rs", "pub use uncharted_core::aspect::*;\n")
    _write(
        root,
        "android/apk/src/gamepad.rs",
        (
            "pub fn detect(name: &str) -> &'static str {\n"
            '  if name.contains("xbox") || name.contains("xinput") { "xbox" }\n'
            '  else if name.contains("sixaxis") { "ps" }\n'
            '  else if name.contains("pro controller") { "nintendo" }\n'
            '  else { "generic" }\n'
            "}\n"
            "pub fn stick_edge() -> Option<Nav> { None }\n"
        ),
    )
    _write(root, "android/apk/src/driver.rs", "pub const DRIVER_ABI_VERSION: u32 = 2;\n")
    _write(root, "android/driver_loader.h", "#define DRIVER_ABI_VERSION 2\n")
    _write(
        root,
        "app/ui/app.slint",
        (
            'text: flag ? @tr("Saves") : @tr("Settings");\n'
            'sub: busy ? @tr("Tuning...") : @tr("Tune this device");\n'
            'hint: @tr("Please wait");\n'
        ),
    )
    choices = "\n".join(
        f"Choice {{ label: texts.choice_{i} }}" for i in range(1, 12)
    )
    _write(root, "app/src/main.rs", f"fn choices() {{\n{choices}\n}}\n")
    _write(root, "app/src/firstrun.rs", "pub fn render(texts: &Texts) { set_status(texts.ready); }\n")
    _write(root, "app/src/card.rs", "pub fn render(texts: &Texts) { set_title(texts.title); }\n")
    _write(root, "app/src/vm/saves.rs", "pub fn render(texts: &Texts) {}\n")
    _write(root, "app/src/vm/fleet.rs", "pub fn render(texts: &Texts) {}\n")
    _write(root, "app/src/vm/settings.rs", "pub fn render(texts: &Texts) {}\n")
    _write(root, "app/src/vm/trophies.rs", "pub fn render(texts: &Texts) {}\n")
    _write(
        root,
        "app/src/updater.rs",
        (
            "pub fn run() {\n"
            '  if std::env::var("NO_UPDATE_CHECK").is_ok() || cfg!(LINUX_BUILD) { return; }\n'
            "  let _ = update::update();\n"
            "}\n"
        ),
    )
    _write(
        root,
        "install.sh",
        '#!/usr/bin/env bash\nREPO="iannitram/Uncharted-Universal"\n',
    )
    _write(
        root,
        "android/scripts/run_host_cpp_tests.sh",
        (
            "#!/usr/bin/env bash\n"
            "g++ tests/test_android_vulkan_loader.cpp\n"
            "g++ android/test_save_relay_bridge.cpp\n"
            "g++ android/test_save_relay_real.cpp\n"
        ),
    )
    _write(
        root,
        "packaging/linux/build.sh",
        "#!/usr/bin/env bash\nbash android/scripts/run_host_cpp_tests.sh\n",
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "jobs:\n  android:\n    steps:\n      - run: bash android/scripts/run_host_cpp_tests.sh\n",
    )
    _write(
        root,
        "android/scripts/build_apks.sh",
        (
            "#!/usr/bin/env bash\n"
            'KEYSTORE="${RELEASE_KEYSTORE}"\n'
            'OUT="uncharted-${game}-${version}.apk"\n'
        ),
    )
    _write(root, "android/scripts/check_apk_release_naming.sh", "#!/usr/bin/env bash\nexit 0\n")
    _write(root, "tools/check_apk_no_game_data.py", "import zipfile\n")
    _write(
        root,
        "android/scripts/export_apks.sh",
        '#!/usr/bin/env bash\ncp "$src" "$dst.partial" && mv "$dst.partial" "$dst"\n',
    )
    _write(
        root,
        "android/scripts/stage_dropbox_game.sh",
        '#!/usr/bin/env bash\n# requires --prepared-dir\n',
    )
    _write(
        root,
        "crates/core/src/hub_android.rs",
        "pub struct AndroidHubManifest;\n",
    )
    _write(root, "crates/core/src/hub.rs", "use crate::hub_android::AndroidHubManifest;\n")
    _write(root, "crates/cli/src/commands/hub.rs", "use uncharted_core::hub_android;\n")


class TestWave64Wave5Auditor(unittest.TestCase):
    def test_baseline_clean_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.audit_repo(root), [])
            report = _MOD.build_report(root)
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)

    def test_832_flags_legacy_mod_tokens_and_title_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/MODS.md",
                f'bash run.sh --dump {_DUMP_ROOT_TOKEN} AppVer="01.09" Bloodborne.xml {_SYNTHETIC_TITLE_ID}\n',
            )
            findings = _MOD.check_issue_832(root)
            self.assertGreaterEqual(len(findings), 6)

    def test_832_flags_stale_continue_and_keyboard_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "docs/continue-screen.md", "Draft Python launcher.\n")
            _write(root, "docs/keyboard-prompts.md", "Uses runtime_pad.c and Tk keysym.\n")
            findings = _MOD.check_issue_832(root)
            self.assertGreaterEqual(len(findings), 4)

    def test_832_passes_with_synced_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_832(root), [])

    def test_940_flags_duplicate_runtime_resize_ffi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/display.rs",
                'pub extern "C" fn uncharted_runtime_set_resize() {}\n',
            )
            findings = _MOD.check_issue_940(root)
            self.assertTrue(any("FFI export" in f.message for f in findings))

    def test_940_flags_divergent_resize_debounce(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shim/bbport_resize.h",
                "constexpr int RESIZE_DEBOUNCE_MS = 300;\n",
            )
            findings = _MOD.check_issue_940(root)
            self.assertTrue(any("diverges" in f.message for f in findings))

    def test_940_passes_with_converged_display_constants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_940(root), [])

    def test_915_flags_dead_c_abi_and_missing_gamepad_families(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "android/apk/src/aspect.rs",
                'pub extern "C" fn uncharted_android_aspect() {}\npub fn aspect_fit() {}\n',
            )
            _write(root, "android/apk/src/gamepad.rs", 'fn detect() { "xbox"; }\n')
            findings = _MOD.check_issue_915(root)
            self.assertGreaterEqual(len(findings), 5)

    def test_915_flags_driver_abi_version_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "android/apk/src/driver.rs", "pub const DRIVER_ABI_VERSION: u32 = 9;\n")
            findings = _MOD.check_issue_915(root)
            self.assertTrue(any("DRIVER_ABI_VERSION" in f.message for f in findings))

    def test_915_passes_with_android_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_915(root), [])

    def test_882_flags_unwrapped_slint_strings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "app/ui/app.slint",
                'text: flag ? "Saves" : "Settings";\n',
            )
            findings = _MOD.check_issue_882(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_882_flags_partial_choice_localization_and_rust_literal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            choices = "\n".join(
                f'Choice {{ label: texts.choice_{i} }}' if i <= 4 else f'Choice {{ label: "Raw {i}" }}'
                for i in range(1, 12)
            )
            _write(root, "app/src/main.rs", f"fn choices() {{\n{choices}\n}}\n")
            _write(root, "app/src/card.rs", 'set_title("Play Now");\n')
            findings = _MOD.check_issue_882(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_882_passes_with_full_localization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_882(root), [])

    def test_872_flags_unwired_updater_and_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "app/src/updater.rs", "pub fn run() {}\n")
            findings = _MOD.check_issue_872(root)
            self.assertEqual(len(findings), 3)

    def test_872_flags_legacy_install_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "install.sh", 'REPO="spacepepperoni/uncharted_Linux"\n')
            findings = _MOD.check_issue_872(root)
            self.assertEqual(len(findings), 2)

    def test_872_passes_with_wired_updater_and_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_872(root), [])

    def test_855_flags_missing_cpp_test_in_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "android/scripts/run_host_cpp_tests.sh",
                "g++ tests/test_android_vulkan_loader.cpp\n",
            )
            findings = _MOD.check_issue_855(root)
            self.assertEqual(len(findings), 2)

    def test_855_flags_missing_build_sh_and_ci_invocation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "packaging/linux/build.sh", "#!/usr/bin/env bash\n")
            _write(root, ".github/workflows/check.yml", "jobs: {}\n")
            findings = _MOD.check_issue_855(root)
            self.assertEqual(len(findings), 2)

    def test_855_passes_when_runner_wired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_855(root), [])

    def test_854_flags_debug_keystore_and_unversioned_apk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "android/scripts/build_apks.sh", "KEY=debug.keystore\nOUT=app.apk\n")
            findings = _MOD.check_issue_854(root)
            self.assertGreaterEqual(len(findings), 3)

    def test_854_flags_missing_scan_export_stage_and_hub_wiring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "tools/check_apk_no_game_data.py", "# empty\n")
            _write(root, "android/scripts/export_apks.sh", "cp a b\n")
            _write(root, "android/scripts/stage_dropbox_game.sh", "# no flag\n")
            _write(root, "crates/core/src/hub.rs", "pub fn serve() {}\n")
            findings = _MOD.check_issue_854(root)
            self.assertGreaterEqual(len(findings), 4)

    def test_854_passes_with_full_android_packaging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_854(root), [])

    def test_cli_json_output_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], 64)
            self.assertEqual(payload["issues"], list(_MOD.ISSUES))
            self.assertTrue(payload["clean"])

    def test_cli_strict_exit_code_and_issues_tuple(self) -> None:
        self.assertEqual(_MOD.ISSUES, (832, 940, 915, 882, 872, 855, 854))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "app/src/card.rs", 'set_title("Unlocalized");\n')
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_default = _MOD.main(["--root", str(root)])
            self.assertEqual(rc_default, 0)
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_strict = _MOD.main(["--root", str(root), "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
