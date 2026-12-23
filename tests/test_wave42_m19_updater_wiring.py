"""Unit tests for Wave 4 M19 save-preserving updater wiring auditor (Refs #872)."""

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

import check_m19_updater_wiring as checker  # noqa: E402


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class TestM19UpdaterWiring(unittest.TestCase):
    def test_fully_wired_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "packaging" / "linux" / "package.sh",
                "#!/usr/bin/env bash\n"
                "touch \"$OUT/LINUX_BUILD\"\n"
                "touch \"$OUT/NO_UPDATE_CHECK\"\n",
            )
            _write(
                root / "install.sh",
                "#!/usr/bin/env bash\n"
                "# old ref: spacepepperoni/uncharted_Linux\n"
                "REPO=\"iannitram/Uncharted-Universal\"\n",
            )
            _write(
                root / "app" / "src" / "work.rs",
                "pub fn check_updates() {\n"
                "    let _a = \"LINUX_BUILD\";\n"
                "    let _b = \"NO_UPDATE_CHECK\";\n"
                "    let _ = unchanged::noop();\n"
                "    let _ = update::update(cfg);\n"
                "}\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "commands" / "hub.rs",
                "pub fn pull() {\n"
                "    update::update(|| {\n"
                "        setup::install_all_pulled();\n"
                "    });\n"
                "}\n",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json", "--strict"])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(payload["findings"], [])
            self.assertGreaterEqual(len(payload["production_update_callers"]), 1)
            self.assertGreaterEqual(len(payload["marker_readers"]["LINUX_BUILD"]), 1)
            self.assertGreaterEqual(
                len(payload["marker_readers"]["NO_UPDATE_CHECK"]), 1
            )

    def test_all_five_findings_detected_and_fail_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "packaging" / "linux" / "package.sh",
                "#!/usr/bin/env bash\n"
                "touch \"$OUT/LINUX_BUILD\"\n"
                "touch \"$OUT/NO_UPDATE_CHECK\"\n",
            )
            _write(
                root / "install.sh",
                "#!/usr/bin/env bash\n"
                "URL=\"https://github.com/spacepepperoni/uncharted_Linux/releases\"\n",
            )
            _write(
                root / "app" / "src" / "work.rs",
                "pub fn run<'a>(s: &'a str) -> char {\n"
                "    let _ = r#\"update::update(ignored)\"#;\n"
                "    /* nested /* update::update(ignored) */ comment */\n"
                "    let _c = 'x';\n"
                "    let _e = '\\n';\n"
                "    'x'\n"
                "}\n"
                "#[cfg(test)]\n"
                "mod tests {\n"
                "    fn only_in_test() {\n"
                "        update::update(123);\n"
                "        let _ = \"LINUX_BUILD\";\n"
                "        let _ = \"NO_UPDATE_CHECK\";\n"
                "    }\n"
                "}\n",
            )
            _write(
                root / "crates" / "cli" / "src" / "commands" / "hub.rs",
                "pub fn pull() {\n"
                "    setup::install_all_pulled();\n"
                "}\n",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--root", str(root), "--json", "--strict"])

            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            finding_ids = {f["id"] for f in payload["findings"]}
            expected = {
                "missing_production_update_caller",
                "orphaned_marker_linux_build",
                "orphaned_marker_no_update_check",
                "stale_install_sh_repo_slug",
                "hub_pull_unguarded_overwrite",
            }
            self.assertEqual(finding_ids, expected)
            self.assertEqual(payload["total_findings"], 5)
            self.assertEqual(payload["production_update_callers"], [])

    def test_plan_doc_exists_with_required_headings(self) -> None:
        plan_path = REPO_ROOT / "docs" / "m19-updater-wiring-plan.md"
        self.assertTrue(plan_path.is_file(), f"Missing {plan_path}")
        text = plan_path.read_text(encoding="utf-8")
        for heading in (
            "## 1. M19 Updater Gap Inventory",
            "## 2. Phased Wiring Sequence",
            "## 3. Save-Preservation & Rollback Invariants",
            "## 4. Automated Verification",
        ):
            self.assertIn(heading, text)

    def test_empty_repo_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["total_findings"], 0)
            self.assertIn("install.sh", payload["missing_files"])
            self.assertIn("packaging/linux/package.sh", payload["missing_files"])
            self.assertIn("crates/cli/src/commands/hub.rs", payload["missing_files"])

    def test_live_repo_non_strict_smoke_check(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = checker.main(["--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertIn("production_update_callers", payload)
        self.assertIn("marker_readers", payload)
        self.assertIn("LINUX_BUILD", payload["marker_readers"])
        self.assertIn("NO_UPDATE_CHECK", payload["marker_readers"])
        self.assertIn("findings", payload)
        self.assertIn("missing_files", payload)
        self.assertEqual(payload["total_findings"], len(payload["findings"]))


if __name__ == "__main__":
    unittest.main()
