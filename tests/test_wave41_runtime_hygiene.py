#!/usr/bin/env python3
"""Unit tests for tools/check_runtime_hygiene.py (Wave 4, Refs #830, #953)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools import check_runtime_hygiene as hygiene  # noqa: E402


def _write_file(root: Path, rel_path: str, content: str) -> Path:
    full = root / rel_path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    return full


def _run_cli(args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = hygiene.main(args)
    return code, buf.getvalue()


class TestRuntimeHygiene(unittest.TestCase):
    def test_clean_runtime_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/runtime/src/lib.rs",
                "pub fn init() -> i32 {\n    0\n}\n",
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            self.assertEqual(data["stale_refs"], [])
            self.assertEqual(data["errno_tls_defs"], [])
            self.assertEqual(data["error_base_sites"], [])
            self.assertFalse(data["split_errno_tls"])
            self.assertEqual(data["total_findings"], 0)

    def test_stale_references_caught_with_exact_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/runtime/src/notes.rs",
                "\n".join(
                    [
                        "/// Replaced logic from scripts/patches.py",
                        "pub fn run() {",
                        '    let _msg = "legacy compat_win.c helper";',
                        "}",
                    ]
                )
                + "\n",
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 1)
            data = json.loads(output)
            self.assertEqual(len(data["stale_refs"]), 2)
            self.assertEqual(data["stale_refs"][0]["file"], "crates/runtime/src/notes.rs")
            self.assertEqual(data["stale_refs"][0]["line"], 1)
            self.assertEqual(data["stale_refs"][0]["token"], "scripts/patches.py")
            self.assertEqual(data["stale_refs"][1]["line"], 3)
            self.assertEqual(data["stale_refs"][1]["token"], "compat_win.c")
            self.assertFalse(data["split_errno_tls"])
            self.assertEqual(data["total_findings"], 2)

    def test_split_errno_tls_detected_and_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/runtime/src/thread.rs",
                "\n".join(
                    [
                        "use std::cell::Cell;",
                        "thread_local! {",
                        "    static ERRNO: Cell<i32> = const { Cell::new(0) };",
                        "}",
                    ]
                )
                + "\n",
            )
            _write_file(
                root,
                "crates/runtime/src/file/guest.rs",
                "\n".join(
                    [
                        "use std::cell::Cell;",
                        "thread_local! {",
                        "    static ERRNO: Cell<i32> = const { Cell::new(0) };",
                        "}",
                    ]
                )
                + "\n",
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 1)
            data = json.loads(output)
            self.assertTrue(data["split_errno_tls"])
            self.assertEqual(len(data["errno_tls_defs"]), 2)
            files = {d["file"] for d in data["errno_tls_defs"]}
            self.assertEqual(
                files,
                {"crates/runtime/src/thread.rs", "crates/runtime/src/file/guest.rs"},
            )
            self.assertEqual(data["total_findings"], 1)

    def test_single_shared_kernel_errno_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/runtime/src/kernel.rs",
                "\n".join(
                    [
                        "use std::cell::Cell;",
                        "thread_local! {",
                        "    static ERRNO: Cell<i32> = const { Cell::new(0) };",
                        "}",
                        'pub extern "C" fn runtime_errno() -> i32 {',
                        "    ERRNO.with(|e| e.get())",
                        "}",
                    ]
                )
                + "\n",
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            self.assertFalse(data["split_errno_tls"])
            self.assertEqual(len(data["errno_tls_defs"]), 2)
            self.assertEqual(data["total_findings"], 0)

    def test_error_base_sites_detected_and_comments_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(
                root,
                "crates/runtime/src/thread.rs",
                "\n".join(
                    [
                        "// ignored 0x8002_0000 in line comment",
                        "/* ignored 0x80020000 in block comment */",
                        "pub const ERR_BASE_A: u32 = 0x8002_0000;",
                        "pub const ERR_BASE_B: u32 = 0x80020000;",
                        "pub const ERR_BASE_UPPER: u32 = 0X8002_0000;",
                    ]
                )
                + "\n",
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            lines = [site["line"] for site in data["error_base_sites"]]
            self.assertEqual(lines, [3, 4, 5])

    def test_missing_runtime_src_handled_gracefully_and_schema_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            expected_keys = {
                "stale_refs",
                "errno_tls_defs",
                "error_base_sites",
                "split_errno_tls",
                "total_findings",
            }
            self.assertEqual(set(data.keys()), expected_keys)
            self.assertEqual(data["stale_refs"], [])
            self.assertEqual(data["errno_tls_defs"], [])
            self.assertEqual(data["error_base_sites"], [])
            self.assertIs(data["split_errno_tls"], False)
            self.assertEqual(data["total_findings"], 0)


if __name__ == "__main__":
    unittest.main()
