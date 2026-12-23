"""Unit tests for Wave 5 CLI/app duplication auditor (Refs #931, #925)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_cli_app_duplication as checker  # noqa: E402


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class TestCliAppDuplication(unittest.TestCase):
    def test_deduplicated_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "crates" / "core" / "src" / "launch.rs",
                "pub struct ChildRunner;\n",
            )
            _write(
                root / "crates" / "core" / "src" / "prepare.rs",
                "pub fn read_selection() {}\n"
                "pub fn is_xml(p: &str) -> bool { p.eq_ignore_ascii_case(\"xml\") }\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "commands.rs",
                "pub fn run() { let _ = uncharted_core::prepare::read_selection(); }\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "setup.rs",
                "pub fn init() {}\n",
            )
            _write(
                root / "app" / "src" / "steam.rs",
                "pub fn close_steam() {}\n"
                "pub fn cli_path() {}\n"
                "pub fn probe_path() {}\n"
                "pub fn desktop_relay() {}\n",
            )
            _write(
                root / "app" / "src" / "test_util.rs",
                "pub struct Temp;\n",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json", "--strict"])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(payload["findings"], [])
            self.assertEqual(payload["counts"]["cli_runner_and_patches"], 0)
            self.assertEqual(payload["counts"]["app_cli_helpers"], 0)

    def test_all_seven_findings_detected_and_fail_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "crates" / "core" / "src" / "launch.rs",
                "pub struct ChildRunner;\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "commands.rs",
                "pub struct RuntimeRunner;\n"
                "pub fn read_selection() {}\n"
                "pub fn has_xml(name: &str) -> bool { name.ends_with(\".xml\") }\n",
            )
            _write(
                root / "crates" / "core" / "src" / "prepare.rs",
                "pub fn read_selection() {}\n"
                "pub fn is_xml(name: &str) -> bool { name.ends_with(\".xml\") }\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "setup.rs",
                "struct Cx<'a> { label: &'a str }\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "steam.rs",
                "pub fn close_steam() {}\n",
            )
            _write(
                root / "app" / "src" / "steam.rs",
                "pub fn close_steam() {}\n"
                "pub fn cli_path() {}\n"
                "struct Temp;\n",
            )
            _write(
                root / "app" / "src" / "relay.rs",
                "pub fn desktop_relay() {}\n"
                "pub struct TempDir;\n",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--root", str(root), "--json", "--strict"])

            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            finding_ids = {f["id"] for f in payload["findings"]}
            expected = {
                "cli_runtime_runner_wrapper",
                "duplicate_patch_selection_reader",
                "case_sensitive_xml_extension_check",
                "cli_setup_custom_cx_struct",
                "duplicate_close_steam_fn",
                "duplicate_sibling_binary_lookup",
                "duplicate_app_temp_test_struct",
            }
            self.assertEqual(finding_ids, expected)
            self.assertEqual(payload["total_findings"], 7)
            self.assertEqual(payload["counts"]["cli_runner_and_patches"], 3)
            self.assertEqual(payload["counts"]["app_cli_helpers"], 4)

    def test_commented_out_and_raw_string_code_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "crates" / "core" / "src" / "launch.rs",
                "pub struct ChildRunner;\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "commands.rs",
                "// pub struct RuntimeRunner;\n"
                "/* nested /* name.ends_with(\".xml\") */ comment */\n"
                "pub fn demo<'a>(s: &'a str) -> &'static str {\n"
                "    let _ = r#\"struct RuntimeRunner; fn close_steam() {}\"#;\n"
                "    let _ch = 'x';\n"
                "    \"ok\"\n"
                "}\n",
            )
            _write(
                root / "crates" / "core" / "src" / "prepare.rs",
                "// name.ends_with(\".xml\")\n"
                "pub fn ok() {}\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "setup.rs",
                "/* struct Cx; */\n",
            )
            _write(
                root / "app" / "src" / "a.rs",
                "// pub fn close_steam() {}\n",
            )
            _write(
                root / "app" / "src" / "b.rs",
                "/* pub fn close_steam() {} */\n",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json", "--strict"])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["total_findings"], 0)

    def test_empty_repo_handles_missing_files_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json", "--strict"])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["total_findings"], 0)
            self.assertIn("crates/cli/src/commands.rs", payload["missing_files"])
            self.assertIn("crates/core/src/launch.rs", payload["missing_files"])
            self.assertIn("crates/core/src/prepare.rs", payload["missing_files"])
            self.assertIn("crates/cli/src/setup.rs", payload["missing_files"])

    def test_live_repo_non_strict_smoke_check(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = checker.main(["--json"])

        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertIn("findings", payload)
        self.assertIn("missing_files", payload)
        self.assertIn("counts", payload)
        self.assertIn("cli_runner_and_patches", payload["counts"])
        self.assertIn("app_cli_helpers", payload["counts"])
        self.assertEqual(payload["total_findings"], len(payload["findings"]))


if __name__ == "__main__":
    unittest.main()
