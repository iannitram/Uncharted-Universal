# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for tools/check_core_runtime_parity.py (#937, #941).

Pure Python stdlib, cross-platform (no bash or toolchain dependency).
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "check_core_runtime_parity.py"

BASE_NAMES_16 = [
    ("cross", "0x4000"),
    ("circle", "0x2000"),
    ("square", "0x8000"),
    ("triangle", "0x1000"),
    ("l1", "0x0400"),
    ("r1", "0x0800"),
    ("l2", "0x0100"),
    ("r2", "0x0200"),
    ("l3", "0x0002"),
    ("r3", "0x0004"),
    ("options", "0x0008"),
    ("up", "0x0010"),
    ("right", "0x0020"),
    ("down", "0x0040"),
    ("left", "0x0080"),
    ("touchpad", "0x100000"),
]


def _make_playtest_rs(tokens: list[str]) -> str:
    body = ",\n    ".join(f'"{tok}"' for tok in tokens)
    return f"const PAD_BUTTON_TOKENS: &[&str] = &[\n    {body},\n];\n"


def _make_pad_read_rs(
    names: list[tuple[str, str]],
    *,
    touchpad_tokens: tuple[str, ...] = ("touchpad_left", "touchpad_right"),
) -> str:
    entries = ",\n    ".join(f'("{name}", {mask})' for name, mask in names)
    tp_lines = "\n    ".join(f'if token == "{tok}" {{}}' for tok in touchpad_tokens)
    return (
        f"const NAMES: [(&str, u32); {len(names)}] = [\n    {entries},\n];\n"
        f"fn parse(token: &str) {{\n    {tp_lines}\n}}\n"
    )


def _write_file(base: Path, relpath: str, content: str) -> None:
    target = base / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCoreRuntimeParityTool(unittest.TestCase):
    """Tests for synthetic fixtures and live repository parity checks."""

    def _populate_matching_pad_repo(self, base: Path) -> None:
        all_tokens = [name for name, _ in BASE_NAMES_16] + [
            "touchpad_left",
            "touchpad_right",
        ]
        _write_file(base, "crates/core/src/playtest.rs", _make_playtest_rs(all_tokens))
        _write_file(base, "crates/runtime/src/pad/read.rs", _make_pad_read_rs(BASE_NAMES_16))

    def _populate_matching_saves_repo(self, base: Path, *, with_pages_io: bool = True) -> None:
        _write_file(
            base,
            "crates/core/src/saves.rs",
            "pub enum SaveLayout { PerGameSlots }\n"
            "pub fn split_saves() {}\n"
            "pub fn is_synced(name: &str) -> bool { !name.is_empty() }\n",
        )
        _write_file(
            base,
            "crates/core/src/backup.rs",
            "pub fn backup() { let _ = saves::is_synced(\"a\"); }\n",
        )
        _write_file(
            base,
            "crates/core/src/update.rs",
            "pub fn check() { let _ = is_synced(\"b\"); }\n",
        )
        if with_pages_io:
            _write_file(
                base,
                "app/src/pages_io.rs",
                "pub fn render() { let _ = saves::is_synced(\"c\"); }\n",
            )

    def test_pad_tokens_matching_fixture_exits_0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._populate_matching_pad_repo(base)
            proc = _run_tool("--repo-root", str(base), "--check-pad-tokens", "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["exit_code"], 0)
            self.assertEqual(list(payload["checks"].keys()), ["pad_tokens"])
            pad = payload["checks"]["pad_tokens"]
            self.assertTrue(pad["ok"])
            self.assertEqual(pad["core_only"], [])
            self.assertEqual(pad["runtime_only"], [])
            self.assertEqual(pad["core_duplicates"], [])
            self.assertEqual(pad["runtime_names_count"], 16)
            self.assertEqual(pad["touchpad_tokens"], ["touchpad_left", "touchpad_right"])

    def test_pad_tokens_drift_exits_1_with_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tokens = [name for name, _ in BASE_NAMES_16 if name != "options"] + [
                "touchpad_left",
                "touchpad_right",
                "share",
            ]
            _write_file(base, "crates/core/src/playtest.rs", _make_playtest_rs(tokens))
            _write_file(base, "crates/runtime/src/pad/read.rs", _make_pad_read_rs(BASE_NAMES_16))
            proc = _run_tool("--repo-root", str(base), "--check-pad-tokens", "--json")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertFalse(payload["ok"])
            pad = payload["checks"]["pad_tokens"]
            self.assertEqual(pad["core_only"], ["share"])
            self.assertEqual(pad["runtime_only"], ["options"])

    def test_pad_tokens_missing_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proc = _run_tool("--repo-root", str(base), "--check-pad-tokens", "--json")
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["exit_code"], 2)
            self.assertIn("missing_files", payload["checks"]["pad_tokens"])

    def test_pad_tokens_parse_error_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_file(base, "crates/core/src/playtest.rs", "// missing constant\n")
            _write_file(base, "crates/runtime/src/pad/read.rs", _make_pad_read_rs(BASE_NAMES_16))
            proc = _run_tool("--repo-root", str(base), "--check-pad-tokens", "--json")
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["exit_code"], 2)
            self.assertIn("error", payload["checks"]["pad_tokens"])

    def test_saves_matching_fixture_exits_0_and_reports_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._populate_matching_saves_repo(base, with_pages_io=True)
            proc = _run_tool("--repo-root", str(base), "--check-saves", "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            saves = payload["checks"]["saves"]
            self.assertTrue(saves["saves_defines_is_synced"])
            self.assertTrue(saves["backup_calls_is_synced"])
            self.assertTrue(saves["update_calls_is_synced"])
            self.assertTrue(saves["pages_io_present"])
            self.assertTrue(saves["pages_io_calls_is_synced"])
            self.assertTrue(saves["info"]["split_saves_present"])
            self.assertTrue(saves["info"]["save_layout_present"])

    def test_saves_optional_pages_io_absent_still_exits_0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._populate_matching_saves_repo(base, with_pages_io=False)
            proc = _run_tool("--repo-root", str(base), "--check-saves", "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            saves = json.loads(proc.stdout)["checks"]["saves"]
            self.assertFalse(saves["pages_io_present"])
            self.assertIsNone(saves["pages_io_calls_is_synced"])

    def test_saves_drift_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_file(base, "crates/core/src/saves.rs", "pub fn is_synced() -> bool { true }\n")
            _write_file(base, "crates/core/src/backup.rs", "pub fn backup() {}\n")
            _write_file(base, "crates/core/src/update.rs", "pub fn check() {}\n")
            proc = _run_tool("--repo-root", str(base), "--check-saves", "--json")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            saves = payload["checks"]["saves"]
            self.assertFalse(saves["backup_calls_is_synced"])
            self.assertFalse(saves["update_calls_is_synced"])
            self.assertEqual(len(saves["contract_errors"]), 2)

    def test_saves_missing_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_file(base, "crates/core/src/saves.rs", "pub fn is_synced() -> bool { true }\n")
            proc = _run_tool("--repo-root", str(base), "--check-saves", "--json")
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["exit_code"], 2)
            self.assertIn("crates/core/src/backup.rs", payload["checks"]["saves"]["missing_files"])

    def test_default_runs_both_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._populate_matching_pad_repo(base)
            self._populate_matching_saves_repo(base)
            proc = _run_tool("--repo-root", str(base), "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(set(payload["checks"].keys()), {"pad_tokens", "saves"})

    def test_live_repo_passes_both_checks(self) -> None:
        proc = _run_tool("--check-pad-tokens", "--check-saves")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("[PASS] pad_tokens", proc.stdout)
        self.assertIn("[PASS] saves", proc.stdout)


if __name__ == "__main__":
    unittest.main()
