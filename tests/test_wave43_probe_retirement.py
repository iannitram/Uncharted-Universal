#!/usr/bin/env python3
"""Unit tests for tools/check_probe_retirement.py and docs/probe-retirement-plan.md (Wave 2, Refs #1014)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_probe_retirement.py"
PLAN_PATH = REPO_ROOT / "docs" / "probe-retirement-plan.md"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_probe_retirement", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {TOOL_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = MOD.main(argv)
    return code, buf.getvalue()


class TestProbeRetirement(unittest.TestCase):
    def _write_clean_retired_repo(self, root: Path) -> None:
        _write(
            root,
            "crates/runtime/src/lib.rs",
            """
            //! Clean runtime crate root.
            pub mod loader;
            """,
        )
        _write(
            root,
            "crates/runtime/src/loader/entry.rs",
            """
            pub fn title_from_sfo<'a>(title: &'a str) -> &'a str {
                let _ = br#"uncharted"#;
                title
            }
            """,
        )

    def test_retired_clean_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_clean_retired_repo(root)

            code, output = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            report = json.loads(output)
            self.assertFalse(report["probe_c_present"])
            self.assertEqual(report["total_findings"], 0)
            self.assertEqual(report["findings"], [])
            self.assertIn("src/probe.c", report["missing_files"])
            self.assertEqual(
                report["counts"],
                {"probe_duplication": 0, "probe_hooks": 0, "legacy_hygiene": 0},
            )

    def test_unretired_repo_triggers_all_seven_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "src/probe.c",
                """
                #include <stdint.h>
                const int ONE_MILLION = 1'000'000;
                static int sfo_value(void) { return 0; }
                static int apply_patches(void) { return 0; }
                static int movbe_decode(void) { return 0; }
                static int runtime_fault_recover(void) { return 0; }
                static void *find_masked(const char *pat) { return 0; }
                static void *find_pattern(const char *pat) { return 0; }
                static void *find_unique_pattern(const char *pat) { return 0; }
                static void install_guest_hooks(void) {
                    void *thunk = VirtualAlloc(0, 4096, 0x3000, 0x40);
                    (void)thunk;
                }
                /* Formerly in runtime_fault.c */
                const char *fallback_name = "Bloodborne";
                const char *script = "run.sh";
                """,
            )
            _write(
                root,
                "crates/runtime/src/lib.rs",
                """
                #![allow(unused_variables)]
                pub mod loader;
                """,
            )
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                """
                // Migrated from runtime_thread.c and runtime_fiber.c
                pub enum RestartPlan { RunSh, Direct }
                pub fn plan() -> RestartPlan {
                    let _ = "bb-probe";
                    let _ = "Bloodborne";
                    RestartPlan::RunSh
                }
                """,
            )

            strict_code, strict_out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(strict_code, 1)
            report = json.loads(strict_out)
            self.assertTrue(report["probe_c_present"])
            self.assertEqual(report["total_findings"], 7)

            found_ids = {f["id"] for f in report["findings"]}
            self.assertEqual(
                found_ids,
                {
                    "probe_duplicate_logic",
                    "probe_multiple_pattern_scanners",
                    "probe_inline_virtual_alloc_thunk",
                    "stale_run_sh_restart",
                    "stale_deleted_c_refs",
                    "stale_bloodborne_fallback",
                    "crate_wide_allow_unused_variables",
                },
            )
            self.assertEqual(
                report["counts"],
                {"probe_duplication": 1, "probe_hooks": 2, "legacy_hygiene": 4},
            )

            non_strict_code, _ = _run_cli(["--repo-root", str(root), "--json"])
            self.assertEqual(non_strict_code, 0)

    def test_commented_out_symbols_do_not_trigger_code_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "src/probe.c",
                """
                // sfo_value apply_patches movbe_decode runtime_fault_recover
                /* /* nested */ find_masked() {} find_pattern() {} */
                static void install_guest_hooks(void) {
                    /* VirtualAlloc(0, 4096, 0, 0); */
                    const char quote = '\\'';
                    const int n = 1'000'000;
                    (void)quote;
                    (void)n;
                }
                // "run.sh" "bb-probe" "Bloodborne"
                """,
            )
            _write(
                root,
                "crates/runtime/src/lib.rs",
                """
                // #![allow(unused_variables)]
                pub fn lifetime_ok<'a>(x: &'a str) -> &'a str {
                    let _ = r#"not a RestartPlan::RunSh either"#;
                    x
                }
                """,
            )
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                """
                // "Bloodborne"
                pub fn ok() -> char { 'x' }
                """,
            )

            code, output = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            report = json.loads(output)
            self.assertEqual(report["total_findings"], 0, msg=output)
            self.assertEqual(code, 0)

    def test_plan_doc_headings_and_invalid_repo_root(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing plan doc: {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
        for heading in (
            "## 1. Remaining src/probe.c Gap Inventory",
            "## 2. Rust Cutover Mapping",
            "## 3. Phased Retirement Sequence",
            "## 4. Automated Verification",
        ):
            self.assertIn(heading, text)

        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist"
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                code = MOD.main(["--repo-root", str(missing)])
            self.assertEqual(code, 2)

    def test_live_repo_non_strict_json_smoke(self) -> None:
        code, output = _run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(code, 0)
        report = json.loads(output)
        self.assertIsInstance(report["probe_c_present"], bool)
        self.assertIsInstance(report["findings"], list)
        self.assertIsInstance(report["missing_files"], list)
        self.assertEqual(report["total_findings"], len(report["findings"]))
        self.assertEqual(
            sum(report["counts"].values()),
            report["total_findings"],
        )


if __name__ == "__main__":
    unittest.main()
