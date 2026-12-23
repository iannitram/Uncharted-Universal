# Teaching guide — What it does: Unit tests for tools/check_recomp_ios_and_prepare_gates.py and docs/apple-recomp-ios-static-plan.md.
# How it fits: Verifies Wave Train 15 Wave 3 regression guards and plan structure for issues #874 and #873.
# What to read next: tools/check_recomp_ios_and_prepare_gates.py and docs/apple-recomp-ios-static-plan.md.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_recomp_ios_and_prepare_gates.py"
PLAN_PATH = REPO_ROOT / "docs" / "apple-recomp-ios-static-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_recomp_ios_and_prepare_gates", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


class RecompIosAndPrepareGatesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_plan_document_covers_required_symbols_and_issues(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing plan doc: {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8")
        for token in (
            "#874",
            "#873",
            "aarch64-apple-ios",
            "libuu_recomp_<game>.a",
            "TARGET_OS_IPHONE",
            "BB_RECOMP_LIB",
            "INSTALL_BY_CABLE",
            "dump::check",
            "games::check_revision",
            "uses_own_eboot",
            "link_modules",
            "render_size",
            "patches",
        ):
            self.assertIn(token, text, f"Plan doc missing expected token: {token}")

    def test_repo_root_report_mode_exits_zero(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [874, 873])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_reports_all_gap_categories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/recomp/src/pipeline.rs",
                'Command::new("clang").arg("-dynamiclib").arg("-o").arg("librecomp.dylib");\n',
            )
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/recomp.c",
                'void *h = dlopen(getenv("BB_RECOMP_LIB"), RTLD_NOW);\n',
            )
            _write(root, "apple/build_ios.sh", "clang libuncharted_runtime.a libsave_relay.a\n")
            _write(root, "apple/check_ios.sh", "echo ok\n")
            _write(root, "crates/core/src/recipe.rs", "const IOS: &[&str] = &[INSTALL_BY_CABLE];\n")
            _write(root, "crates/core/src/prepare.rs", "pub fn prepare() { /* boot-linked.bin */ }\n")
            _write(root, "crates/recomp/src/main.rs", "fn main() { let _ = load_image(&bytes); }\n")

            result = self.checker.audit(root)
            checks = {item["check"] for item in result["findings"]}
            self.assertEqual(
                checks,
                {
                    "pipeline_missing_ios_target",
                    "pipeline_missing_static_archive",
                    "recomp_c_unguarded_dlopen",
                    "build_ios_missing_recomp_archive_link",
                    "check_ios_missing_allowlist_guard",
                    "recipe_obsolete_install_by_cable",
                    "prepare_never_invokes_recomp",
                    "recomp_main_missing_prepare_gates",
                },
            )
            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["finding_count"], 8)

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/recomp/src/pipeline.rs",
                "// aarch64-apple-ios: clang -target arm64-apple-ios15.0 -isysroot $SDK -c\n"
                "// ar rcs libuu_recomp_u1.a obj.o\n",
            )
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/recomp.c",
                "#if !TARGET_OS_IPHONE\nvoid *h = dlopen(getenv(\"BB_RECOMP_LIB\"), RTLD_NOW);\n#endif\n",
            )
            _write(root, "apple/build_ios.sh", "clang libuncharted_runtime.a libsave_relay.a libuu_recomp_u1.a\n")
            _write(root, "apple/check_ios.sh", "allowlist: Info.plist PkgInfo Frameworks\n")
            _write(root, "crates/core/src/recipe.rs", "const IOS: &[&str] = &[STAGE_DROPBOX];\n")
            _write(root, "crates/core/src/prepare.rs", "pub fn prepare() { uncharted_recomp::run(); }\n")
            _write(
                root,
                "crates/recomp/src/main.rs",
                "fn main() {\n"
                "  dump::check();\n"
                "  games::check_revision();\n"
                "  uses_own_eboot();\n"
                "  link_modules();\n"
                "  render_size::patch_image();\n"
                "  patches::compile();\n"
                "}\n",
            )

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["finding_count"], 0)


if __name__ == "__main__":
    sys.exit(unittest.main())
