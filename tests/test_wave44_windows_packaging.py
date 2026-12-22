#!/usr/bin/env python3
"""Unit tests for Wave 4 Windows packaging runtime & target-triple auditor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_windows_packaging.py"
PLAN_PATH = REPO_ROOT / "docs" / "windows-packaging-runtime-plan.md"


def _load_module() -> Any:
    spec = importlib.util.spec_from_file_location("check_windows_packaging", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module from {TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_file(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def _run_cli(mod: Any, argv: list[str]) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        rc = mod.main(argv)
    return rc, stdout_buf.getvalue(), stderr_buf.getvalue()


class TestWindowsPackagingAuditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_module()

    def test_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "packaging/windows/package.sh",
                """#!/usr/bin/env bash
set -euo pipefail
TARGET=x86_64-pc-windows-gnullvm
llvm-strip --strip-debug -o "$dest/bin/uncharted-run.exe" out/uncharted-run.exe
ldd "$dest/bin/uncharted-run.exe" "$dest/bin/bb-gpu-capabilities.exe"
""",
            )
            _write_file(
                root,
                "packaging/rust_faces.sh",
                """#!/usr/bin/env bash
cargo build --release --target x86_64-pc-windows-gnullvm
""",
            )
            _write_file(
                root,
                "crates/cli/src/commands.rs",
                """pub fn resolve_runtime<'a>(base: &'a str) -> String {
    let primary = "uncharted-run.exe";
    let fallback = "bb-probe.exe";
    format!("{base}/{primary}:{fallback}")
}
""",
            )

            rc, out, err = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, msg=f"stderr={err} stdout={out}")
            data = json.loads(out)
            self.assertEqual(data["total_findings"], 0)
            self.assertEqual(data["findings"], [])
            self.assertEqual(data["summary"]["total"], 0)
            self.assertEqual(data["summary"]["by_rule"], {})

    def test_dirty_synthetic_repo_triggers_all_four_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "packaging/windows/package.sh",
                """#!/usr/bin/env bash
export CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS="-C target-feature=+crt-static"
rust_host=$(rustc -vV | sed -n 's/^host: //p')
cp target/release/uncharted-run.exe "$dest/"
ldd "$dest/bin/bb-probe.exe"
""",
            )
            _write_file(
                root,
                "packaging/rust_faces.sh",
                """#!/usr/bin/env bash
cargo build --release
""",
            )
            _write_file(
                root,
                "crates/cli/src/commands.rs",
                """pub fn resolve_runtime() -> &'static str {
    let first = "bb-probe.exe";
    let _second = "uncharted-run.exe";
    first
}
""",
            )

            rc_strict, out_strict, _ = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)
            data = json.loads(out_strict)
            rule_ids = {item["rule"] for item in data["findings"]}
            expected = {
                "package_ships_cargo_face_not_clang64_runtime",
                "resolve_runtime_prefers_bb_probe",
                "windows_faces_use_host_msvc_target",
                "rust_faces_omits_windows_target",
            }
            self.assertEqual(rule_ids, expected)
            self.assertEqual(data["total_findings"], len(data["findings"]))
            self.assertEqual(data["summary"]["total"], data["total_findings"])

            rc_nonstrict, _, _ = _run_cli(self.mod, ["--repo-root", str(root), "--json"])
            self.assertEqual(rc_nonstrict, 0)

    def test_comments_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "packaging/windows/package.sh",
                """#!/usr/bin/env bash
# export CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS="-C target-feature=+crt-static"
# rust_host=$(rustc -vV)
# cp target/release/uncharted-run.exe "$dest/"
TARGET=x86_64-pc-windows-gnullvm
cp out/uncharted-run.exe "$dest/bin/uncharted-run.exe"
ldd "$dest/bin/uncharted-run.exe"
""",
            )
            _write_file(
                root,
                "packaging/rust_faces.sh",
                """#!/usr/bin/env bash
cargo build --release --target x86_64-pc-windows-gnullvm
""",
            )
            _write_file(
                root,
                "crates/cli/src/commands.rs",
                """pub fn resolve_runtime<'a>(x: &'a str) -> &'a str {
    // Previously checked "bb-probe.exe" first
    /* "bb-probe" should be ignored in block comments too */
    let _primary = "uncharted-run.exe";
    let _fallback = "bb-probe.exe";
    x
}
""",
            )

            rc, out, _ = _run_cli(self.mod, ["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, msg=out)
            data = json.loads(out)
            self.assertEqual(data["total_findings"], 0)

    def test_plan_doc_and_edge_cases(self) -> None:
        self.assertTrue(PLAN_PATH.is_file(), msg=f"Missing plan doc: {PLAN_PATH}")
        plan_text = PLAN_PATH.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        for heading in (
            "## 1. Windows Runtime Binary Packaging Gap (#639)",
            "## 2. Target-Triple Alignment: MSVC Host vs x86_64-pc-windows-gnullvm (#641)",
            "## 3. Phased Cutover Sequence",
            "## 4. Automated Verification",
        ):
            self.assertIn(heading, plan_text)
        for token in ("#639", "#641", "x86_64-pc-windows-gnullvm", "out/uncharted-run.exe"):
            self.assertIn(token, plan_text)

        # Empty repo returns 0 with missing_files populated
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, _ = _run_cli(self.mod, ["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc, 0)
            data = json.loads(out)
            self.assertEqual(data["total_findings"], 0)
            self.assertGreater(len(data["missing_files"]), 0)

        # Invalid --repo-root returns 2
        with tempfile.TemporaryDirectory() as tmp:
            missing_dir = Path(tmp) / "does-not-exist"
            rc, _, err = _run_cli(self.mod, ["--repo-root", str(missing_dir)])
            self.assertEqual(rc, 2)
            self.assertIn("invalid --repo-root", err)

    def test_live_repo_smoke_json(self) -> None:
        rc, out, _ = _run_cli(self.mod, ["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertIsInstance(data["findings"], list)
        self.assertIsInstance(data["missing_files"], list)
        self.assertIsInstance(data["summary"], dict)
        self.assertIsInstance(data["total_findings"], int)
        self.assertEqual(data["summary"]["total"], data["total_findings"])


if __name__ == "__main__":
    unittest.main()
