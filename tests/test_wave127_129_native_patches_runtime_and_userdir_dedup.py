# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Hermetic unit tests (24 cases) for tools/check_wave127_129_native_patches_runtime_and_userdir_dedup.py.
# How it fits: Verifies live repo compliance, synthetic repo baseline, and negative mutations for every Wave 127-129 invariant.
# What to read next: tools/check_wave127_129_native_patches_runtime_and_userdir_dedup.py.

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
SCRIPT_PATH = REPO_ROOT / "tools" / "check_wave127_129_native_patches_runtime_and_userdir_dedup.py"

SPEC = importlib.util.spec_from_file_location("check_wave127_129", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)


def _write_synthetic(root: Path) -> None:
    files = {
        "crates/core/src/setup.rs": (
            "pub fn read_patch_selection(path: &Path) -> Result<Selection> {\n"
            "    serde_json::from_str(text.strip_prefix('\\u{feff}').unwrap_or(&text))\n"
            "}\n"
        ),
        "crates/core/src/launch.rs": (
            "pub fn beside_exe(exe: &Path, name: &str) -> PathBuf { todo!() }\n"
            "pub fn resolve_runtime_program(exe: &Path, os: Os) -> PathBuf {\n"
            '    let c = dir.join("bin").join(bin_name);\n'
            "    if c.is_file() { return c; }\n"
            "    beside_exe(exe, \"uncharted-run\")\n"
            "}\n"
        ),
        "crates/core/src/saves.rs": (
            "pub fn resolve_user_dir_with_override<F>(os: Os, vars: &Vars, install: &Path, mut lookup: F) -> Result<PathBuf> {\n"
            '    if let Some(custom) = lookup("BB_USER_DIR") {\n'
            "        let trimmed = custom.trim();\n"
            "        if !trimmed.is_empty() { return Ok(PathBuf::from(trimmed)); }\n"
            "    }\n"
            "    user_dir(os, vars, install)\n"
            "}\n"
        ),
        "crates/cli/src/commands.rs": (
            "fn update() {\n"
            "    let user_dir = core(\"update\", saves::resolve_user_dir_with_override(ctx.os, &v, &install, |n| ctx.var(n)))?;\n"
            "}\n"
            "fn play_plan() {\n"
            "    let user_dir = saves::resolve_user_dir_with_override(ctx.os, &vars, &install, |n| ctx.var(n))?;\n"
            "}\n"
            "fn resolve_runtime(exe: &Path, os: Os) -> PathBuf {\n"
            "    uncharted_core::launch::resolve_runtime_program(exe, os)\n"
            "}\n"
            "fn beside(exe: &Path, name: &str) -> PathBuf {\n"
            "    uncharted_core::launch::beside_exe(exe, name)\n"
            "}\n"
            "pub fn read_selection(path: &Path) -> Result<Selection> {\n"
            "    uncharted_core::setup::read_patch_selection(path)\n"
            "}\n"
            "fn next_fn() {}\n"
        ),
        "crates/cli/src/commands/hub.rs": (
            "let save_root = uncharted_core::saves::resolve_user_dir_with_override(ctx.os, v, &install, |n| ctx.var(n));\n"
        ),
        "crates/cli/src/commands/tests.rs": (
            "fn play_plan_trims_bb_user_dir_and_falls_back_on_whitespace() {}\n"
            "fn hub_install_pulled_preserving_saves_falls_back_on_whitespace_bb_user_dir() {}\n"
        ),
        "app/src/pages_io.rs": (
            "pub fn probe_path() -> PathBuf {\n"
            "    uncharted_core::launch::resolve_runtime_program(&exe, Os::current())\n"
            "}\n"
            "pub fn cli_path() -> PathBuf {\n"
            '    uncharted_core::launch::beside_exe(&exe, "uncharted-universal")\n'
            "}\n"
        ),
        "app/src/load.rs": (
            "pub fn user_dir(os: Os, vars: &Vars, install: &Path) -> Result<PathBuf> {\n"
            "    saves::resolve_user_dir_with_override(os, vars, install, |n| std::env::var(n).ok())\n"
            "}\n"
        ),
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class TestWave127129Auditor(unittest.TestCase):
    def _with_synth(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        _write_synthetic(root)
        return tmp, root

    def _result_map(self, root: Path) -> dict[str, bool]:
        report = MOD.audit(root)
        return {item["name"]: item["passed"] for item in report["checks"]}

    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = MOD.main(["--root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(code, 0, buf.getvalue())
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(data["check_count"], 9)

    def test_02_synthetic_clean_repo_passes(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            self.assertTrue(MOD.audit(root)["ok"])

    def test_03_setup_missing_read_patch_selection_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            (root / "crates/core/src/setup.rs").write_text("", encoding="utf-8")
            self.assertFalse(self._result_map(root)["setup_read_patch_selection_single_bom"])

    def test_04_setup_missing_strip_prefix_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/core/src/setup.rs"
            p.write_text("pub fn read_patch_selection(path: &Path) -> Result<Selection> {}\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["setup_read_patch_selection_single_bom"])

    def test_05_setup_trim_start_matches_forbidden(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/core/src/setup.rs"
            p.write_text(p.read_text(encoding="utf-8") + "// trim_start_matches('\\u{feff}')\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["setup_read_patch_selection_single_bom"])

    def test_06_commands_read_selection_missing_delegation_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/cli/src/commands.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("uncharted_core::setup::read_patch_selection(path)", "Ok(Selection::default())"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["commands_read_selection_delegates"])

    def test_07_commands_read_selection_duplicate_serde_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/cli/src/commands.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("uncharted_core::setup::read_patch_selection(path)", "uncharted_core::setup::read_patch_selection(path); serde_json::from_str(\"{}\")"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["commands_read_selection_delegates"])

    def test_08_launch_missing_beside_exe_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/core/src/launch.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("pub fn beside_exe", "fn beside_exe"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["launch_exe_resolution_helpers"])

    def test_09_launch_missing_is_file_check_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/core/src/launch.rs"
            p.write_text(p.read_text(encoding="utf-8").replace(".is_file()", ".exists()"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["launch_exe_resolution_helpers"])

    def test_10_commands_runtime_missing_delegation_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/cli/src/commands.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("uncharted_core::launch::resolve_runtime_program(exe, os)", "PathBuf::new()"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["commands_runtime_and_beside_delegate"])

    def test_11_commands_runtime_duplicate_bin_lookup_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/cli/src/commands.rs"
            p.write_text(p.read_text(encoding="utf-8") + 'let _ = dir.join("bin").join(bin_name);\n', encoding="utf-8")
            self.assertFalse(self._result_map(root)["commands_runtime_and_beside_delegate"])

    def test_12_pages_io_missing_probe_delegation_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "app/src/pages_io.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("uncharted_core::launch::resolve_runtime_program(", "PathBuf::from("), encoding="utf-8")
            self.assertFalse(self._result_map(root)["pages_io_delegates_and_no_tr"])

    def test_13_pages_io_missing_cli_delegation_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "app/src/pages_io.rs"
            p.write_text(p.read_text(encoding="utf-8").replace('uncharted_core::launch::beside_exe(&exe, "uncharted-universal")', "PathBuf::new()"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["pages_io_delegates_and_no_tr"])

    def test_14_pages_io_forbidden_tr_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "app/src/pages_io.rs"
            p.write_text(p.read_text(encoding="utf-8") + '// texts.tr("x")\n', encoding="utf-8")
            self.assertFalse(self._result_map(root)["pages_io_delegates_and_no_tr"])

    def test_15_saves_missing_trim_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/core/src/saves.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("custom.trim()", "custom.as_str()"), encoding="utf-8")
            self.assertFalse(self._result_map(root)["saves_resolve_user_dir_with_override"])

    def test_16_load_rs_missing_delegation_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "app/src/load.rs"
            p.write_text("pub fn user_dir() { saves::user_dir(os, vars, install) }\n", encoding="utf-8")
            self.assertFalse(self._result_map(root)["load_rs_delegates_user_dir_and_no_tr"])

    def test_17_load_rs_raw_env_var_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "app/src/load.rs"
            p.write_text(p.read_text(encoding="utf-8") + 'let _ = std::env::var("BB_USER_DIR");\n', encoding="utf-8")
            self.assertFalse(self._result_map(root)["load_rs_delegates_user_dir_and_no_tr"])

    def test_18_load_rs_forbidden_tr_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "app/src/load.rs"
            p.write_text(p.read_text(encoding="utf-8") + '// @tr("x")\n', encoding="utf-8")
            self.assertFalse(self._result_map(root)["load_rs_delegates_user_dir_and_no_tr"])

    def test_19_cli_single_user_dir_call_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/cli/src/commands.rs"
            p.write_text(p.read_text(encoding="utf-8").replace("saves::resolve_user_dir_with_override(", "saves::user_dir(", 1), encoding="utf-8")
            self.assertFalse(self._result_map(root)["cli_delegates_user_dir"])

    def test_20_hub_missing_user_dir_delegation_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            (root / "crates/cli/src/commands/hub.rs").write_text("", encoding="utf-8")
            self.assertFalse(self._result_map(root)["cli_delegates_user_dir"])

    def test_21_cli_raw_bb_user_dir_map_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            p = root / "crates/cli/src/commands.rs"
            p.write_text(p.read_text(encoding="utf-8") + 'ctx.var("BB_USER_DIR").map(PathBuf::from)\n', encoding="utf-8")
            self.assertFalse(self._result_map(root)["cli_delegates_user_dir"])

    def test_22_cli_missing_unit_tests_fails(self) -> None:
        tmp, root = self._with_synth()
        with tmp:
            (root / "crates/cli/src/commands/tests.rs").write_text("", encoding="utf-8")
            self.assertFalse(self._result_map(root)["cli_user_dir_unit_tests"])

    def test_23_missing_file_is_caught_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = MOD.audit(Path(tmp))
            self.assertFalse(report["ok"])
            self.assertEqual(report["check_count"], 9)

    def test_24_cli_repo_root_flag_and_strict_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = MOD.main(["--repo-root", tmp, "--strict", "--json"])
            self.assertEqual(code, 1)
            self.assertFalse(json.loads(buf.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
