# Teaching guide — What it does: Runs 24 unittest checks for the Wave 60 Wave 5 drift auditor.
# How it fits: Executed by ci_unittest.py and python3 -m unittest to verify zero false positives and single-mutation detection.
# What to read next: tools/check_wave60_apple_recomp_ios_nojit_dropbox_ci_and_docs.py and docs/wave60-m21-android-l10n-updater-and-apple-recomp-ios-plan.md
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

import check_wave60_apple_recomp_ios_nojit_dropbox_ci_and_docs as mod


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "crates/recomp/src/main.rs",
        "fn parse(arg: &str) { let _ = arg.split_once('='); }\n"
        "fn main() {\n"
        "  let img = load_image(&bytes);\n"
        "  let _inputs = recomp_inputs_from_image(&img);\n"
        "}\n",
    )
    _write(root, "crates/recomp/src/guard.rs", "pub fn check() -> bool { true }\n")
    _write(
        root,
        "crates/core/src/link.rs",
        "pub fn recomp_inputs_from_image(_img: &Image) -> Inputs { Inputs::default() }\n",
    )
    _write(
        root,
        "crates/recomp/Cargo.toml",
        "[package]\nname = \"uncharted_recomp\"\n"
        "[target.'cfg(all(target_vendor = \"apple\", target_arch = \"aarch64\"))'.build-dependencies]\n"
        "cc = \"1.0\"\n",
    )
    _write(
        root,
        "crates/recomp/src/lib.rs",
        "pub mod guard;\n"
        "pub const API_VERSION: u32 = 1;\n"
        "pub const EXPECTED_API_VERSION: u32 = 1;\n"
        "fn _check() { assert_eq!(API_VERSION, EXPECTED_API_VERSION); }\n",
    )
    _write(root, "crates/recomp/build.rs", "fn main() {}\n")
    _write(root, "tests/recomp/fixture.rs", "pub fn fixture() {}\n")
    _write(
        root,
        "tests/recomp/host.c",
        "void run_tls() { /* fs: TCB */ }\n"
        "void run_cb() { bbcpu_call(); }\n"
        "void run_jmp() { longjmp(env, 1); }\n",
    )
    _write(
        root,
        "crates/recomp/tests/e2e.rs",
        "#[test] fn runs_corpus() { /* callback + longjmp */ }\n",
    )
    _write(
        root,
        ".github/workflows/apple-recomp.yml",
        "run: iphonesimulator BB_NO_JIT=1 ./run_corpus\n",
    )
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "on:\n  push:\n    paths: ['crates/runtime/src/**', 'Cargo.toml', 'Cargo.lock']\n"
        "steps:\n  - run: ./smoke u1 u2 u3\n",
    )
    _write(
        root,
        "tests/apple_nojit/run.sh",
        "BBCPU=apple/vendor/bbcpu\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "cargo build --target aarch64-apple-darwin\n",
    )
    _write(
        root,
        "packaging/rust_licences.py",
        "CRATES = ['uncharted_recomp']\n",
    )
    _write(
        root,
        "packaging/licence_check.py",
        "DIRS = ['crates/recomp', 'tests/recomp']\n",
    )
    _write(
        root,
        "tools/ci_unittest.py",
        "PLATFORMS = ('linux', 'windows', 'macos')\n",
    )
    _write(
        root,
        "apple/scripts/stage_ios_game.sh",
        'echo \'{"game": "u1"}\' > manifest.json\n',
    )
    _write(
        root,
        "android/apk/native/save_relay.h",
        "int save_relay_download_to_file_resume(const char* path);\n",
    )
    _write(
        root,
        "apple/ios/App/RelayHost.swift",
        "class URLSessionNetwork { func fetch() { let _ = URLSessionDownloadTask.self } }\n",
    )
    _write(
        root,
        "apple/ios/Info.plist.in",
        "<key>CFBundleURLTypes</key><key>CFBundleURLSchemes</key>\n",
    )
    _write(
        root,
        "apple/ios/App/SceneDelegate.swift",
        "func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {\n"
        "  save_relay_sign_in_finish()\n"
        "}\n",
    )
    _write(
        root,
        "PIPELINE.md",
        "# Pipeline\nAndroid supports ARM64 / Adreno, Tensor, and Mali.\n",
    )
    _write(
        root,
        "docs/ARCHITECTURE.md",
        "# Architecture\nThe launcher uses Slint across platforms.\n",
    )
    _write(
        root,
        "docs/apple/feasibility-211.md",
        "# Feasibility\nCurrent status: SideStore .ipa, tests/apple_metal/, ADR 0006 Route A lumen-emu.\n",
    )
    _write(
        root,
        "docs/apple/peer-findings-2026-11.md",
        "# Peers\nRenamed to macgametest/nathan-drake-collection-macos.\n",
    )
    _write(
        root,
        "docs/apple/metal-peers.md",
        "# Metal Peers\nActive base is ADR 0006 Route A lumen-emu; renderer_metal is Route B fallback.\n",
    )


class Wave60Wave5Tests(unittest.TestCase):
    def test_issues_order_finding_to_dict_and_clean_tree(self) -> None:
        self.assertEqual(mod.ISSUES, (946, 944, 860, 859, 858, 848, 834))
        sample = mod.Finding(946, "DRIFT", "a.rs", "msg")
        self.assertEqual(
            sample.to_dict(),
            {"issue": 946, "severity": "DRIFT", "file": "a.rs", "message": "msg"},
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
            self.assertEqual(json.loads(out_ok.getvalue())["finding_count"], 0)

            _write(root, "crates/recomp/build.rs", "fn main() { println!(\"cargo:rustc-env=UU_RECOMP_LIB_DIR=foo\"); }\n")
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

    def test_946_hardcoded_default_game_dir_and_expand_home(self) -> None:
        for case, snippet, keyword in (
            ("default_dir", 'const DEFAULT_GAME_DIR: &str = "~/Games/shadps4 games/' + "CUSA" + "02320" + '";', "DEFAULT_GAME_DIR"),
            ("expand_home", "fn expand_home(p: &str) -> &str { p }", "expand_home"),
            ("direct_join", "let p = game_dir.join(args.game.executable());", "game_dir.join"),
        ):
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(
                        root,
                        "crates/recomp/src/main.rs",
                        f"{snippet}\nfn main() {{ let _ = a.split_once('='); recomp_inputs_from_image(&i); }}\n",
                    )
                    findings = mod.check_issue_946(root)
                    self.assertTrue(any(f.issue == 946 and keyword in f.message for f in findings))

    def test_946_double_elf_parse_and_missing_recomp_inputs_from_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/src/main.rs",
                "fn main() { let _ = a.split_once('='); load_image(&b); recomp_inputs(&b); }\n",
            )
            _write(root, "crates/core/src/link.rs", "pub fn load_image() {}\n")
            findings = mod.check_issue_946(root)
            self.assertTrue(any(f.issue == 946 and "double ELF parse" in f.message for f in findings))
            self.assertTrue(any(f.issue == 946 and "recomp_inputs_from_image" in f.message for f in findings))

    def test_946_missing_cli_flag_value_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/src/main.rs",
                "fn main() { let _ = recomp_inputs_from_image(&i); }\n",
            )
            findings = mod.check_issue_946(root)
            self.assertTrue(any(f.issue == 946 and "--flag=value" in f.message for f in findings))

    def test_944_unconditional_cc_build_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/Cargo.toml",
                "[package]\nname = \"uncharted_recomp\"\n[build-dependencies]\ncc = \"1.0\"\n",
            )
            findings = mod.check_issue_944(root)
            self.assertTrue(any(f.issue == 944 and "unconditional" in f.message for f in findings))

    def test_944_guard_mod_apple_gated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/src/lib.rs",
                "#[cfg(target_vendor = \"apple\")] pub mod guard;\n",
            )
            findings = mod.check_issue_944(root)
            self.assertTrue(any(f.issue == 944 and "blanket-gated" in f.message for f in findings))

    def test_944_dead_lib_dir_env_and_api_version_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/build.rs",
                'fn main() { println!("cargo:rustc-env=UU_RECOMP_LIB_DIR=/tmp"); }\n',
            )
            _write(
                root,
                "crates/recomp/src/lib.rs",
                "pub mod guard;\npub const API_VERSION: u32 = 1;\npub const EXPECTED_API_VERSION: u32 = 2;\n",
            )
            findings = mod.check_issue_944(root)
            self.assertTrue(any(f.issue == 944 and "UU_RECOMP_LIB_DIR" in f.message for f in findings))
            self.assertTrue(any(f.issue == 944 and "EXPECTED_API_VERSION" in f.message for f in findings))

    def test_860_host_missing_tls_callback_longjmp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "tests/recomp/host.c", "int main() { return 0; }\n")
            findings = mod.check_issue_860(root)
            self.assertTrue(any(f.issue == 860 and "TLS/TCB" in f.message for f in findings))
            self.assertTrue(any(f.issue == 860 and "bbcpu_call" in f.message for f in findings))
            self.assertTrue(any(f.issue == 860 and "longjmp" in f.message for f in findings))

    def test_860_e2e_static_setjmp_only_and_missing_callback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/tests/e2e.rs",
                "#[test] fn t() { assert!(setjmp_callers_left == 1); }\n",
            )
            findings = mod.check_issue_860(root)
            self.assertTrue(any(f.issue == 860 and "setjmp_callers_left == 1" in f.message for f in findings))
            self.assertTrue(any(f.issue == 860 and "callback" in f.message for f in findings))

    def test_860_workflow_missing_iphonesimulator_nojit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                ".github/workflows/apple-recomp.yml",
                "run: cargo build --target aarch64-apple-ios\n",
            )
            findings = mod.check_issue_860(root)
            self.assertTrue(any(f.issue == 860 and "iphonesimulator" in f.message for f in findings))

    def test_859_ios_workflow_triggers_continue_on_error_and_titles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                ".github/workflows/apple-ios.yml",
                "on:\n  push:\n    paths: ['apple/**']\ncontinue-on-error: true\nrun: ./smoke u1\n",
            )
            findings = mod.check_issue_859(root)
            self.assertTrue(any(f.issue == 859 and "crates/runtime/src/**" in f.message for f in findings))
            self.assertTrue(any(f.issue == 859 and "continue-on-error: true" in f.message for f in findings))
            self.assertTrue(any(f.issue == 859 and "u2" in f.message for f in findings))

    def test_859_run_sh_git_clone_and_host_runtime_low_map_stub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "tests/apple_nojit/run.sh",
                "git clone https://github.com/bloodborne-native/bbcpu.git\n",
            )
            _write(
                root,
                "tests/recomp/host.c",
                "void *runtime_low_map(void) { return 0; }\n",
            )
            findings = mod.check_issue_859(root)
            self.assertTrue(any(f.issue == 859 and "clones upstream bbcpu" in f.message for f in findings))
            self.assertTrue(any(f.issue == 859 and "runtime_low_map" in f.message for f in findings))

    def test_859_bundle_licenses_and_ci_unittest_macos(self) -> None:
        cases = (
            ("bundle", "packaging/macos/bundle.sh", "cargo build\n", "aarch64-apple-darwin"),
            ("rust_lic", "packaging/rust_licences.py", "CRATES = []\n", "uncharted_recomp"),
            ("lic_chk", "packaging/licence_check.py", "DIRS = []\n", "crates/recomp"),
            ("ci_unit", "tools/ci_unittest.py", "PLATFORMS = ('linux', 'windows')\n", "macos"),
        )
        for case, rel, content, keyword in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_859(root)
                    self.assertTrue(any(f.issue == 859 and keyword in f.message for f in findings))

    def test_858_missing_stager_game_field_and_resumable_ffi(self) -> None:
        cases = (
            ("stager", "apple/scripts/stage_ios_game.sh", "echo '{}' > manifest.json\n", '"game"'),
            ("header", "android/apk/native/save_relay.h", "int save_relay_ping(void);\n", "resumable download"),
        )
        for case, rel, content, keyword in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_858(root)
                    self.assertTrue(any(f.issue == 858 and keyword in f.message for f in findings))

    def test_858_relay_host_in_memory_buffering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/ios/App/RelayHost.swift",
                "transfer.body = Data()\ntransfer.body.append(data)\n",
            )
            findings = mod.check_issue_858(root)
            self.assertTrue(any(f.issue == 858 and "buffers full HTTP download" in f.message for f in findings))

    def test_858_plist_url_scheme_and_scene_delegate_oauth(self) -> None:
        cases = (
            ("plist", "apple/ios/Info.plist.in", "<dict></dict>\n", "CFBundleURLTypes"),
            ("scene_handler", "apple/ios/App/SceneDelegate.swift", "func ok() { save_relay_sign_in_finish() }\n", "openURLContexts"),
            ("scene_finish", "apple/ios/App/SceneDelegate.swift", "func scene(_ s: UIScene, openURLContexts c: Set<UIOpenURLContext>) {}\n", "save_relay_sign_in_finish"),
        )
        for case, rel, content, keyword in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_tree(root)
                    _write(root, rel, content)
                    findings = mod.check_issue_858(root)
                    self.assertTrue(any(f.issue == 858 and keyword in f.message for f in findings))

    def test_848_pipeline_stale_2026_11_06_phrases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "PIPELINE.md",
                "scope/status refreshed 2026-11-06\n",
            )
            findings = mod.check_issue_848(root)
            self.assertTrue(any(f.issue == 848 and "2026-11-06" in f.message for f in findings))

    def test_848_pipeline_adreno_only_without_tensor_mali(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "PIPELINE.md", "Android target: ARM64 / Adreno only.\n")
            findings = mod.check_issue_848(root)
            self.assertTrue(any(f.issue == 848 and "Tensor/Mali" in f.message for f in findings))

    def test_848_architecture_legacy_c_and_gtk4_tkinter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/ARCHITECTURE.md",
                "Memory is in src/runtime_memory.c. The launcher is GTK4 on Linux and Tkinter on Windows.\n",
            )
            findings = mod.check_issue_848(root)
            self.assertTrue(any(f.issue == 848 and "runtime_memory.c" in f.message for f in findings))
            self.assertTrue(any(f.issue == 848 and "GTK4/Tkinter" in f.message for f in findings))

    def test_834_feasibility_unmarked_superseded_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/apple/feasibility-211.md",
                "Install is by the owner's own provisioning (Xcode signing over a cable).\n",
            )
            findings = mod.check_issue_834(root)
            self.assertTrue(any(f.issue == 834 and "SideStore" in f.message for f in findings))

    def test_834_peer_findings_missing_repo_rename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/apple/peer-findings-2026-11.md",
                "See truwa/nathan-drake-collection-macos.\n",
            )
            findings = mod.check_issue_834(root)
            self.assertTrue(any(f.issue == 834 and "macgametest/nathan-drake-collection-macos" in f.message for f in findings))

    def test_834_metal_peers_unmarked_renderer_metal_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "docs/apple/metal-peers.md",
                "bloodborne-runtime's renderer_metal remains the base for Metal.\n",
            )
            findings = mod.check_issue_834(root)
            self.assertTrue(any(f.issue == 834 and "Route B fallback" in f.message for f in findings))


if __name__ == "__main__":
    unittest.main()
