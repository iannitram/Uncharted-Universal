# Teaching guide — What it does: Unit tests for tools/check_stage317e_and_win32_cbindgen.py and docs/stage-317e-win32-cbindgen-plan.md (Refs #619, #877, #911).
# How it fits: Verifies Wave Train 16 Wave 2 checks against the live repo and synthetic defective/clean fixtures.
# What to read next: tools/check_stage317e_and_win32_cbindgen.py and docs/stage-317e-win32-cbindgen-plan.md.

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_stage317e_and_win32_cbindgen.py"
PLAN_PATH = REPO_ROOT / "docs" / "stage-317e-win32-cbindgen-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_stage317e_and_win32_cbindgen", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(root, "src/probe.c", "int main(void) { return 0; }\n")
    _write(root, "src/runtime_memory.c", "// orphan\n")
    _write(root, "src/runtime.h", "// legacy header\n")
    _write(
        root,
        "gpu/CMakeLists.txt",
        "add_executable(uncharted-run ../crates/runtime/c/uncharted_run_main.c ../src/runtime_benchmark.c)\n",
    )
    _write(root, "crates/runtime/c/uncharted_run_main.c", "int main(void) { return 0; }\n")
    _write(root, "crates/runtime/src/bin/uncharted-run.rs", "fn main() {}\n")
    _write(
        root,
        "crates/runtime/cbindgen.toml",
        '[defines]\n"target_arch = x86_64" = "__x86_64__"\n"target_os = linux" = "__linux__"\n',
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        "#if (defined(__linux__) && defined(__x86_64__))\n"
        "uint32_t runtime_thread_tcb_offset(void);\n"
        "#endif\n"
        "#if (defined(__linux__) && defined(__x86_64__))\n"
        "void runtime_ndgi_set(int open);\n"
        "#endif\n",
    )
    _write(
        root,
        "crates/runtime/tests/header.rs",
        "#[test] fn header_matches() { assert!(true); }\n",
    )


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "gpu/CMakeLists.txt",
        "# pure-Rust uncharted-run target\n",
    )
    _write(root, "crates/runtime/src/bin/uncharted-run.rs", "fn main() {}\n")
    _write(
        root,
        "crates/runtime/cbindgen.toml",
        '[defines]\n"target_arch = x86_64" = "__x86_64__"\n'
        '"target_os = linux" = "__linux__"\n"target_os = windows" = "_WIN32"\n',
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        "#if ((defined(__linux__) || defined(_WIN32)) && defined(__x86_64__))\n"
        "uint32_t runtime_thread_tcb_offset(void);\n"
        "#endif\n"
        "#if ((defined(__linux__) || defined(_WIN32)) && defined(__x86_64__))\n"
        "void runtime_ndgi_set(int open);\n"
        "#endif\n",
    )
    _write(
        root,
        "crates/runtime/tests/header.rs",
        '#[test] fn header_checks_win32() { assert!(text.contains("_WIN32")); }\n',
    )


class Stage317eAndWin32CbindgenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_plan_document_covers_required_tokens(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), f"Missing plan doc: {PLAN_PATH}")
        text = PLAN_PATH.read_text(encoding="utf-8")
        for token in (
            "#619",
            "#877",
            "#911",
            "src/probe.c",
            "uncharted_run_main.c",
            "cbindgen.toml",
            "_WIN32",
            "runtime_thread_tcb_offset",
            "runtime_ndgi_set",
            "header.rs",
        ):
            self.assertIn(token, text, f"Plan doc missing expected token: {token}")

    def test_live_repo_report_mode_exits_zero_with_schema(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [619, 877, 911])
        self.assertIn(payload["status"], {"clean", "findings"})
        for key in ("src_retirement", "win_c_entrypoint", "cbindgen_win32"):
            self.assertIn(key, payload["checks"])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_flags_all_findings_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.checker.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            checks = {item["check"] for item in report["findings"]}
            self.assertIn("orphan_src_c_present", checks)
            self.assertIn("uncharted_run_links_src_c", checks)
            self.assertIn("probe_c_still_present", checks)
            self.assertIn("windows_uncharted_run_uses_c_main", checks)
            self.assertIn("cbindgen_missing_win32_define", checks)
            self.assertIn("header_missing_win32_guard", checks)
            self.assertIn("header_test_missing_win32_check", checks)

            code_default, _ = self._run_cli("--root", str(root))
            self.assertEqual(code_default, 0)

            code_strict, out_strict = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code_strict, 1)
            self.assertEqual(json.loads(out_strict)["finding_count"], report["finding_count"])

    def test_clean_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            code, out = self._run_cli("--root", str(root), "--json", "--strict")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "clean")
            self.assertEqual(payload["finding_count"], 0)


if __name__ == "__main__":
    sys.exit(unittest.main())
