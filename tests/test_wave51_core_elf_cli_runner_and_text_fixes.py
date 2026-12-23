# Teaching guide — What it does: Verifies the Wave 51 core ELF/SELF dedup, CLI RuntimeRunner/Cx unification, stub-era test guards, and text-fixes checker in-process.
# How it fits: Pure Python 3 stdlib unittest suite (Train 21, Wave 3) covering issues #938, #931, #925, #932, and #671 without subprocesses.
# What to read next: tools/check_core_elf_cli_runner_and_text_fixes.py and docs/wave-trains-status.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_core_elf_cli_runner_and_text_fixes.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_core_elf_cli_runner_and_text_fixes",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


class CoreElfCliRunnerAndTextFixesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_compare_xml_extension_matchers_helper(self) -> None:
        result = self.checker.compare_xml_extension_matchers(
            ["a.xml", "patch.XML", "cheat.Xml", "notes.txt", "b.xml"]
        )
        self.assertEqual(
            result,
            {
                "case_sensitive_xml": ["a.xml", "b.xml"],
                "case_insensitive_only": ["patch.XML", "cheat.Xml"],
            },
        )

    def test_live_staging_root_report_mode_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.checker.main(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["wave"], 51)
        self.assertEqual(report["issues"], [938, 931, 925, 932, 671])
        self.assertEqual(report["schema_version"], 1)

    def test_defective_synthetic_tree_triggers_all_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/core/src/prepare.rs",
                'const PREFIX: &str = "BB_GAME_DIR_";\n'
                "const TAG: u64 = DT_SCE_JMPREL;\n"
                "const PLAIN: u64 = 0x800;\n"
                'let install_json = dir.join("install.json");\n'
                "write_atomic(&install_json, data);\n",
            )
            _write(
                root,
                "crates/core/src/setup.rs",
                'const PREFIX: &str = "BB_GAME_DIR_";\n',
            )
            _write(
                root,
                "crates/core/src/link.rs",
                "const TAG: u64 = PT_SCE_DYNLIBDATA;\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "pub fn eboot_segments() {}\n",
            )
            _write(
                root,
                "crates/core/src/dump.rs",
                "const PLAIN: u64 = 0x800;\n",
            )
            _write(
                root,
                "crates/cli/src/commands.rs",
                "struct RuntimeRunner;\n"
                "fn read_selection() {}\n",
            )
            _write(
                root,
                "crates/cli/src/setup.rs",
                "pub struct Cx;\n"
                "fn close_steam() {}\n",
            )
            _write(
                root,
                "app/src/work.rs",
                "fn close_steam() {}\n",
            )
            _write(
                root,
                "crates/cli/tests/cli.rs",
                "const ACCEPTED: i32 = 0; // 1 | 3 NOT_BUILT\n"
                "struct TempDir;\n",
            )
            _write(
                root,
                "crates/cli/tests/hub_loopback.rs",
                "struct TempDir;\n",
            )
            _write(
                root,
                "src/probe.c",
                'fprintf(stderr, "run prepare.py first\\n");\n',
            )
            _write(
                root,
                "packaging/windows/README-Uncharted.txt",
                "This build needs the 1.02 update folder.\n",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            report = json.loads(buf.getvalue())
            codes = _all_codes(report)
            expected = {
                "duplicated_bb_game_dir_lookup_938",
                "orphaned_patches_eboot_segments_938",
                "duplicated_self_plain_or_sce_dynamic_parser_938",
                "duplicate_cli_runtime_runner_wrapper_931",
                "divergent_patches_xml_scanner_931",
                "cli_setup_bypasses_ctx_or_duplicates_close_steam_925",
                "cli_test_accepts_not_built_status3_932",
                "duplicated_cli_test_tempdir_scaffolding_932",
                "prepare_file_count_excludes_install_json_671",
                "probe_error_names_deleted_prepare_py_671",
                "windows_readme_claims_102_update_folder_671",
            }
            self.assertEqual(codes, expected)

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/core/src/prepare.rs",
                "use crate::setup::find_game_dir;\n"
                "use crate::patches::eboot_segments;\n"
                "use crate::elf::parse_sce_dyn;\n"
                "pub fn run() {\n"
                "    let _ = (find_game_dir(), eboot_segments(), parse_sce_dyn());\n"
                '    let install_json = dir.join("install.json");\n'
                "    write_atomic(&install_json, data);\n"
                "    files += 1;\n"
                "}\n",
            )
            _write(
                root,
                "crates/core/src/setup.rs",
                'pub fn find_game_dir() -> &\'static str { "BB_GAME_DIR_" }\n',
            )
            _write(
                root,
                "crates/core/src/link.rs",
                "use crate::elf::parse_sce_dyn;\n"
                "pub fn link() { let _ = parse_sce_dyn(); }\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "pub fn eboot_segments() {}\n",
            )
            _write(
                root,
                "crates/core/src/dump.rs",
                "pub fn is_plain_self(flags: u64) -> bool { flags != 0 }\n",
            )
            _write(
                root,
                "crates/cli/src/commands.rs",
                "use uncharted_core::patches;\n"
                "pub fn show() { let _ = patches::load; }\n",
            )
            _write(
                root,
                "crates/cli/src/setup.rs",
                "use uncharted_core::launch::Ctx;\n"
                "pub fn run(_ctx: &Ctx) {}\n",
            )
            _write(
                root,
                "app/src/work.rs",
                "pub fn close_steam() {}\n",
            )
            _write(
                root,
                "crates/cli/tests/cli.rs",
                "mod common;\n"
                "fn smoke() { let _ = common::temp_dir(); }\n",
            )
            _write(
                root,
                "crates/cli/tests/hub_loopback.rs",
                "mod common;\n"
                "fn smoke() { let _ = common::temp_dir(); }\n",
            )
            _write(
                root,
                "src/probe.c",
                'fprintf(stderr, "run uncharted prepare first\\n");\n',
            )
            _write(
                root,
                "packaging/windows/README-Uncharted.txt",
                "Provide your own prepared game dump.\n",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
