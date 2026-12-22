# Teaching guide — What it does: Unit tests for check_android_apk_pipeline_and_bug_template.py and its Wave 4 plan doc.
# How it fits: Runs in-process with unittest and temp directories to verify report/strict exit codes and all #820/#848/#821 finding codes.
# What to read next: tools/check_android_apk_pipeline_and_bug_template.py and docs/android-apk-pipeline-and-bug-template-plan.md.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

STAGING_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = STAGING_ROOT / "tools" / "check_android_apk_pipeline_and_bug_template.py"
PLAN_DOC_PATH = STAGING_ROOT / "docs" / "android-apk-pipeline-and-bug-template-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_android_apk_pipeline_and_bug_template", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(checker, argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = checker.main(argv)
    return rc, json.loads(buf.getvalue())


class TestWave50AndroidApkPipelineAndBugTemplate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_plan_doc_contains_required_tokens(self) -> None:
        self.assertTrue(PLAN_DOC_PATH.is_file(), f"Missing plan doc: {PLAN_DOC_PATH}")
        text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for token in (
            "#820",
            "#848",
            "#821",
            "slint::android::init",
            "Home.java",
            "android_bridge.cpp",
            "Tensor",
            "Mali",
            "spacepepperoni/uncharted_Linux",
            "Copy log for GitHub",
        ):
            self.assertIn(token, text, f"Plan doc missing token: {token}")

    def test_live_staging_root_report_mode_exits_zero(self) -> None:
        rc, report = _run_cli(self.checker, ["--root", str(STAGING_ROOT), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["checker"], "check_android_apk_pipeline_and_bug_template")
        self.assertEqual(report["issues"], [820, 848, 821])
        self.assertEqual(len(report["checks"]), 3)
        self.assertIn("finding_count", report)
        self.assertIn("ok", report)

    def test_defective_synthetic_tree_flags_all_codes_and_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/apk/Cargo.toml", '[package]\nname = "uncharted-apk"\n')
            _write(
                root,
                "android/apk/README.md",
                "Uses slint::android::init and arrives in Stages 7.04–7.06.\n",
            )
            _write(
                root,
                "PIPELINE.md",
                "Linux/Windows retain the legacy C/C++/Python path; skeleton CLI (every command still says not built); adoption is still planned.\nTarget: android (ARM64 / Adreno).\n",
            )
            _write(
                root,
                "docs/ARCHITECTURE.md",
                "UI is GTK4 on Linux and Tkinter on Windows.\n",
            )
            _write(
                root,
                ".github/ISSUE_TEMPLATE/bug_report.yml",
                "title: Bug in the Linux port\nbody:\n  - label: Advanced -> Copy log for GitHub\n",
            )
            _write(
                root,
                "install.sh",
                'repo=spacepepperoni/uncharted_Linux\nExec="$appimage" --report\n',
            )
            _write(root, "shell.nix", "native_probe/run.sh\n")
            _write(root, "packaging/linux/build_dlss.sh", "launcher/uncharted_launcher.py\n")

            rc, report = _run_cli(self.checker, ["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            self.assertFalse(report["ok"])
            codes = {f["code"] for f in report["findings"]}
            expected = {
                "apk_readme_false_slint_claim_820",
                "apk_readme_stale_future_stages_704_706_820",
                "apk_readme_omits_shipped_java_jni_layers_820",
                "pipeline_stale_skeleton_or_c_python_claim_848",
                "pipeline_omits_tensor_mali_848",
                "architecture_stale_gtk_tk_or_deleted_c_848",
                "bug_report_stale_python_advanced_tab_821",
                "install_sh_spacepepperoni_or_unhandled_report_821",
                "nix_or_dlss_deleted_launcher_refs_821",
            }
            self.assertTrue(expected.issubset(codes), f"Missing codes: {expected - codes}")

    def test_missing_required_files_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, report = _run_cli(self.checker, ["--root", tmp, "--json", "--strict"])
            self.assertEqual(rc, 1)
            codes = {f["code"] for f in report["findings"]}
            self.assertIn("android_apk_readme_missing", codes)
            self.assertIn("pipeline_md_missing", codes)
            self.assertIn("bug_report_template_missing", codes)

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "android/apk/Cargo.toml", '[package]\nname = "uncharted-apk"\n')
            _write(
                root,
                "android/apk/README.md",
                (
                    "Uses Java Activity classes (Home.java, Screen.java) rather than Slint.\n"
                    "Native rendering lives in android_bridge.cpp with src/display.rs and src/save_relay.rs.\n"
                ),
            )
            _write(
                root,
                "PIPELINE.md",
                "Unified Rust/native pipeline. Targets: android (ARM64 / Adreno, Google Tensor / ARM Mali).\n",
            )
            _write(root, "docs/ARCHITECTURE.md", "Unified Rust/native architecture post-3.17e.\n")
            _write(
                root,
                ".github/ISSUE_TEMPLATE/bug_report.yml",
                "name: Bug report\ndescription: Report an issue in Uncharted Universal.\n",
            )
            _write(root, "install.sh", "repo=iannitram/Uncharted-Universal\n")
            _write(root, "shell.nix", "# Nix dev shell\n")
            _write(root, "packaging/linux/build_dlss.sh", "# DLSS build script\n")

            rc, report = _run_cli(self.checker, ["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertEqual(report["finding_count"], 0)
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
