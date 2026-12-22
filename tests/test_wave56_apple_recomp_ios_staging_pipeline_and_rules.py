# Teaching guide — What it does: Verifies Wave 56 Wave 5 repo auditor across synthetic passing/failing fixtures and live-repo non-strict report mode.
# How it fits: Pure stdlib unittest suite for tools/check_wave56_apple_recomp_ios_staging_pipeline_and_rules.py under GPL-2.0-only with zero subprocess calls.
# What to read next: tools/check_wave56_apple_recomp_ios_staging_pipeline_and_rules.py and docs/wave56-l10n-m19-android-apple-recomp-and-governance-plan.md.
"""Unit tests for Wave 56 Wave 5 auditor (#946, #944, #860, #858, #848, #821, #23)."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave56_apple_recomp_ios_staging_pipeline_and_rules.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave56-l10n-m19-android-apple-recomp-and-governance-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot" + "_ps4"
_SYNTH_TITLE_ID = "CUSA" + "00001"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave56_apple_recomp_ios_staging_pipeline_and_rules", CHECKER_PATH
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
    # #946
    _write(
        root,
        "crates/recomp/src/main.rs",
        "fn parse(arg: &str) { let _ = arg.strip_prefix(\"--\").and_then(|s| s.split_once('=')); }\n"
        "fn run() {\n"
        "    let _ = uncharted_core::setup::dump_folder();\n"
        "    let _ = uncharted_core::prepare::locate();\n"
        "    let _ = uncharted_core::link::recomp_inputs_from_image(&image);\n"
        "}\n",
    )
    _write(root, "crates/recomp/src/guard.rs", "pub fn guard_ok() -> bool { true }\n")
    _write(
        root,
        "crates/core/src/link.rs",
        "pub fn recomp_inputs_from_image(_img: &Image) -> Inputs { Inputs }\n",
    )

    # #944
    _write(
        root,
        "crates/recomp/Cargo.toml",
        '[package]\nname = "uncharted_recomp"\n'
        '[target.\'cfg(all(target_vendor = "apple", target_arch = "aarch64"))\'.build-dependencies]\n'
        'cc = "1.0"\n',
    )
    _write(root, "crates/recomp/build.rs", "fn main() {}\n")
    _write(root, "crates/recomp/src/lib.rs", "pub const API_VERSION: u32 = 1;\npub mod guard;\n")

    # #860
    _write(root, "tests/recomp/fixture.rs", '// TLS load fs:[0] and gs:[0x28]\n')
    _write(root, "tests/recomp/host.c", "// nested callback bbcpu_call re-entry\n")
    _write(root, "crates/recomp/tests/e2e.rs", "// executes setjmp and longjmp unwind\n")
    _write(
        root,
        "docs/apple-recomp-ios-static-plan.md",
        "iphonesimulator BB_NO_JIT\n"
        "cargo build --target aarch64-apple-ios -p uncharted_recomp --lib\n",
    )

    # #858
    _write(
        root,
        "apple/ios/App/RelayHost.swift",
        "// streams HTTP downloads to disk .part files\n",
    )
    _write(
        root,
        "android/apk/native/save_relay.h",
        "// save sync + resumable game download chunk FFI\n",
    )
    _write(root, "apple/ios/Info.plist.in", "<key>CFBundleURLTypes</key>\n")
    _write(root, "apple/ios/App/SceneDelegate.swift", "func scene(_ scene: UIScene, openURLContexts: Set<UIOpenURLContext>) {}\n")
    _write(
        root,
        "apple/export_ipas.sh",
        '#!/bin/sh\necho \'{"GameAssetManifest": {"game": "u1"}}\'\n',
    )

    # #848
    _write(
        root,
        "PIPELINE.md",
        "Android supports ARM64 / Adreno, Google Tensor, and ARM Mali.\n"
        "Target: 20 W AMD Phoenix, 60 FPS ceiling.\n",
    )
    _write(root, "docs/ARCHITECTURE.md", "The launcher is Slint + Rust across desktop platforms.\n")

    # #821
    _write(root, ".github/ISSUE_TEMPLATE/bug_report.yml", "name: Bug report\n")
    _write(root, "README.md", "Repository: iannitram/Uncharted-Universal\n20 W Phoenix, 60 FPS cap.\n")
    _write(root, "install.sh", '#!/bin/sh\nrepo="iannitram/Uncharted-Universal"\n')
    _write(root, "shell.nix", "{ pkgs ? import <nixpkgs> {} }: pkgs.mkShell {}\n")
    _write(root, "packaging/linux/build_dlss.sh", "#!/bin/sh\necho building\n")

    # #23
    _write(root, "LICENSE", "GNU GENERAL PUBLIC LICENSE Version 2\n")
    _write(root, "Cargo.toml", '[workspace.package]\nlicense = "GPL-2.0-only"\n')


class TestWave56AppleRecompIosStagingPipelineAndRules(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 56)
        self.assertEqual(self.mod.ISSUES, [946, 944, 860, 858, 848, 821, 23])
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
        self.assertEqual(report["issues"], [946, 944, 860, 858, 848, 821, 23])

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

    def test_946_flags_hardcoded_game_dir_and_triple_parse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "crates/recomp/src/main.rs",
                f'const DEFAULT_GAME_DIR: &str = "~/Games/shadps4 games/{_SYNTH_TITLE_ID}";\n'
                "fn run() {\n"
                "    let _ = game_dir.join(args.game.executable());\n"
                "    let _ = load_image(&bytes);\n"
                "    let _ = recomp_inputs(&bytes);\n"
                "}\n",
            )
            _write(root, "crates/recomp/src/guard.rs", "fn expand_home(p: &str) -> String { p.into() }\n")
            _write(root, "crates/core/src/link.rs", "pub fn recomp_inputs(b: &[u8]) {}\n")
            res = self.mod.check_946_uu_recomp_reuse_and_single_parse(root)
            codes = _codes(res)
            self.assertIn("RECOMP_HARDCODED_GAME_DIR", codes)
            self.assertIn("RECOMP_BYPASSES_CORE_DUMP_RESOLVER", codes)
            self.assertIn("RECOMP_CLI_FLAG_VALUE_GUARD_MISSING", codes)
            self.assertIn("RECOMP_TRIPLE_PARSE_MAIN", codes)
            self.assertIn("RECOMP_CUSTOM_EXPAND_HOME", codes)
            self.assertIn("RECOMP_LINK_MISSING_FROM_IMAGE", codes)

    def test_944_flags_unconditional_cc_and_dead_env_and_dup_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "crates/recomp/Cargo.toml", '[package]\nname = "r"\n[build-dependencies]\ncc = "1.0"\n')
            _write(root, "crates/recomp/build.rs", 'fn main() { println!("cargo:rustc-env=UU_RECOMP_LIB_DIR=/tmp"); }\n')
            _write(
                root,
                "crates/recomp/src/lib.rs",
                '#![cfg(target_vendor = "apple")]\n'
                "pub const API_VERSION: u32 = 1;\n"
                "const EXPECTED_API_VERSION: u32 = 1;\n",
            )
            res = self.mod.check_944_recomp_apple_cfg_and_api_version(root)
            codes = _codes(res)
            self.assertIn("RECOMP_UNCONDITIONAL_CC_BUILD_DEP", codes)
            self.assertIn("RECOMP_MISSING_APPLE_BUILD_DEP_CFG", codes)
            self.assertIn("RECOMP_DEAD_LIB_DIR_ENV", codes)
            self.assertIn("RECOMP_CRATE_LEVEL_APPLE_CFG", codes)
            self.assertIn("RECOMP_DUPLICATE_API_VERSION", codes)

    def test_860_flags_missing_tls_callback_setjmp_and_sim_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "tests/recomp/fixture.rs", "// nop\n")
            _write(root, "tests/recomp/host.c", "// no callback\n")
            _write(root, "crates/recomp/tests/e2e.rs", "// assert_eq!(setjmp_callers_left, 1)\n")
            _write(root, "docs/apple-recomp-ios-static-plan.md", "# plan\n")
            res = self.mod.check_860_ios_recomp_sim_and_tests(root)
            codes = _codes(res)
            self.assertIn("IOS_RECOMP_MISSING_TLS_TEST", codes)
            self.assertIn("IOS_RECOMP_MISSING_CALLBACK_REENTRY", codes)
            self.assertIn("IOS_RECOMP_MISSING_SETJMP_EXEC_TEST", codes)
            self.assertIn("IOS_RECOMP_MISSING_SIM_NO_JIT", codes)
            self.assertIn("IOS_RECOMP_MISSING_IOS_BUILD_CMD", codes)

    def test_858_flags_memory_buffering_and_missing_oauth_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "apple/ios/App/RelayHost.swift",
                "transfer.body = Data()\ntransfer.body.append(data)\n",
            )
            _write(root, "android/apk/native/save_relay.h", "// 9 save sync symbols only\n")
            _write(root, "apple/ios/Info.plist.in", "<dict/>\n")
            _write(root, "apple/ios/App/SceneDelegate.swift", "class SceneDelegate {}\n")
            _write(root, "apple/export_ipas.sh", "#!/bin/sh\necho export\n")
            res = self.mod.check_858_ios_dropbox_stager_and_oauth(root)
            codes = _codes(res)
            self.assertIn("IOS_RELAY_FULL_BODY_BUFFERING", codes)
            self.assertIn("IOS_RELAY_MISSING_PART_STREAMING", codes)
            self.assertIn("IOS_SAVE_RELAY_NO_DOWNLOAD_FFI", codes)
            self.assertIn("IOS_INFO_PLIST_MISSING_URL_TYPES", codes)
            self.assertIn("IOS_SCENE_MISSING_OAUTH_CALLBACK", codes)
            self.assertIn("IOS_STAGER_MISSING_GAME_MANIFEST", codes)

    def test_848_flags_stale_pipeline_and_architecture_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "PIPELINE.md",
                "refreshed 2026-11-06\nretain the legacy C/C++/Python path\n"
                "every command still says not built\n"
                "Apple and Android engine/app adoption is still planned\n"
                "ARM64 / Adreno only\n",
            )
            _write(
                root,
                "docs/ARCHITECTURE.md",
                "The launcher is GTK4 on Linux and Tkinter on Windows.\n"
                "See src/runtime_memory.c.\n",
            )
            res = self.mod.check_848_pipeline_and_architecture_docs(root)
            codes = _codes(res)
            self.assertIn("DOC_PIPELINE_STALE_CLAIM", codes)
            self.assertIn("DOC_PIPELINE_ADRENO_ONLY", codes)
            self.assertIn("DOC_ARCHITECTURE_STALE_LAUNCHER", codes)
            self.assertIn("DOC_ARCHITECTURE_ACTIVE_RUNTIME_C", codes)

    def test_821_flags_stale_templates_urls_and_deleted_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                ".github/ISSUE_TEMPLATE/bug_report.yml",
                "in the Linux port\nAdvanced -> Copy log for GitHub\n",
            )
            _write(root, "README.md", "https://github.com/spacepepperoni/uncharted_Linux\n")
            _write(root, "install.sh", 'repo="spacepepperoni/uncharted_Linux"\nExec=app --report\n')
            _write(root, "shell.nix", "import ./native_probe/shell.nix\n")
            _write(root, "packaging/linux/build_dlss.sh", "launcher/uncharted_launcher.py\n")
            res = self.mod.check_821_stage_001_repo_cleanup(root)
            codes = _codes(res)
            self.assertIn("CLEANUP_BUG_REPORT_STALE_TEXT", codes)
            self.assertIn("CLEANUP_STALE_REPO_URL", codes)
            self.assertIn("CLEANUP_UNHANDLED_REPORT_FLAG", codes)
            self.assertIn("CLEANUP_DELETED_NATIVE_PROBE", codes)
            self.assertIn("CLEANUP_DELETED_PY_LAUNCHER", codes)

    def test_821_passes_when_report_handled_in_main_and_apprun(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "install.sh", 'repo="iannitram/Uncharted-Universal"\nExec=app --report\n')
            _write(root, "app/src/main.rs", 'if arg == "--report" {}\n')
            _write(root, "packaging/linux/AppRun", '#!/bin/sh\n# passes --report\n')
            res = self.mod.check_821_stage_001_repo_cleanup(root)
            self.assertTrue(res["passed"])

    def test_23_flags_forbidden_license_and_missing_budget_or_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "LICENSE", f"Forbidden {_FORBIDDEN_LICENSE}\n")
            _write(root, "Cargo.toml", '[workspace.package]\nlicense = "MIT"\n')
            _write(root, "README.md", "No power or frame cap mentioned.\n")
            _write(root, "PIPELINE.md", "No power or frame cap mentioned.\n")
            res = self.mod.check_23_governance_guardrails(root)
            codes = _codes(res)
            self.assertIn("GOV_FORBIDDEN_LICENSE_TOKEN", codes)
            self.assertIn("GOV_MISSING_GPL2_ONLY", codes)
            self.assertIn("GOV_MISSING_20W_BUDGET", codes)
            self.assertIn("GOV_MISSING_60FPS_CEILING", codes)

    def test_23_flags_over_60fps_unlock_and_forbidden_title_or_dump(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "README.md",
                f"20 W Phoenix, 60 FPS ceiling.\nUnlock past 60 fps.\n{_SYNTH_TITLE_ID}\n{_DVDROOT_TOKEN}\n",
            )
            res = self.mod.check_23_governance_guardrails(root)
            codes = _codes(res)
            self.assertIn("GOV_OVER_60FPS_UNLOCK_CLAIM", codes)
            self.assertIn("GOV_FORBIDDEN_TITLE_ID", codes)
            self.assertIn("GOV_FORBIDDEN_DUMP_DIR", codes)

    def test_23_flags_ps4_self_magic_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            (root / "README.md").write_bytes(b"20 W 60 FPS \x4f\x15\x3d\x1d\n")
            res = self.mod.check_23_governance_guardrails(root)
            self.assertIn("GOV_PS4_SELF_MAGIC_BYTES", _codes(res))

    def test_946_passes_when_split_once_double_quoted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(
                root,
                "crates/recomp/src/main.rs",
                'fn parse(a: &str) { let _ = a.split_once("="); }\n'
                "fn run() { setup::dump_folder(); recomp_inputs_from_image(&img); }\n",
            )
            res = self.mod.check_946_uu_recomp_reuse_and_single_parse(root)
            self.assertTrue(res["passed"])

    def test_860_accepts_workflow_ci_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            (root / "docs" / "apple-recomp-ios-static-plan.md").unlink()
            _write(
                root,
                ".github/workflows/apple-recomp.yml",
                "iphonesimulator BB_NO_JIT\ncargo build --target aarch64-apple-ios -p uncharted_recomp --lib\n",
            )
            res = self.mod.check_860_ios_recomp_sim_and_tests(root)
            self.assertTrue(res["passed"])

    def test_848_allows_adreno_when_tensor_or_mali_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "PIPELINE.md", "Android: ARM64 / Adreno and ARM Mali supported.\n20 W 60 FPS\n")
            res = self.mod.check_848_pipeline_and_architecture_docs(root)
            self.assertTrue(res["passed"])

    def test_858_flags_missing_game_key_in_export_ipas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "apple/export_ipas.sh", '#!/bin/sh\necho "GameAssetManifest"\n')
            res = self.mod.check_858_ios_dropbox_stager_and_oauth(root)
            self.assertIn("IOS_STAGER_MISSING_GAME_MANIFEST", _codes(res))

    def test_944_allows_non_apple_cfg_in_lib_rs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_passing_repo(root)
            _write(root, "crates/recomp/src/lib.rs", "pub const API_VERSION: u32 = 1;\n#[cfg(test)]\nmod tests {}\n")
            res = self.mod.check_944_recomp_apple_cfg_and_api_version(root)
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
            for issue in (946, 944, 860, 858, 848, 821, 23):
                self.assertIn(f"#{issue}", out)


if __name__ == "__main__":
    unittest.main()
