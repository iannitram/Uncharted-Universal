# Teaching guide — What it does: Verifies check_shadps4_triage_mods_docs_and_acceptance.py across live, defective, and clean trees.
# How it fits: Unit test suite for Wave Train 19 Wave 5; runs via unittest using importlib and checker.main() without subprocesses.
# What to read next: tools/check_shadps4_triage_mods_docs_and_acceptance.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_shadps4_triage_mods_docs_and_acceptance.py"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_shadps4_triage_mods_docs_and_acceptance",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_checker_json(checker: Any, args: list[str]) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = checker.main(list(args))
    return code, json.loads(buf.getvalue())


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_defective_fixture(root: Path) -> None:
    _write(
        root,
        "docs/shadps4-triage.md",
        "# Triage\n"
        "screenshot and ImGui overlay removed as a port trim\n"
        "#4818 pending upstream\n"
        "See runtime_file.c for file IO.\n",
    )
    _write(
        root,
        "docs/MODS.md",
        "# Mods\nUse dvdroot_ps4 for CUSA03173 with bash run.sh --dump.\n",
    )
    _write(
        root,
        "docs/continue-screen.md",
        "# Continue\nStatus: waiting for the owner's 'approved' in the Python launcher.\n",
    )
    _write(
        root,
        "docs/keyboard-prompts.md",
        "# Keyboard\nHandled in runtime_pad.c with Tk keysym.\n\n## Steam Deck buttons (Linux fork)\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        "pub fn init_logs() {}\n",
    )


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "docs/shadps4-triage.md",
        "# Triage\n"
        "BbOverlay and DumpRaw are active.\n"
        "vk_instance.cpp tracks device creation.\n"
        "Deleted historical runtime_file.c was replaced by crates/runtime.\n",
    )
    _write(
        root,
        "docs/MODS.md",
        "# Mods\nPlace compatible mod folders inside the configured mods directory.\n",
    )
    _write(
        root,
        "docs/ru/MODS.md",
        "# Моды\nПоместите совместимые моды в каталог модов.\n",
    )
    _write(
        root,
        "docs/continue-screen.md",
        "# Continue\nRendered by the native Rust launcher.\n",
    )
    _write(
        root,
        "docs/keyboard-prompts.md",
        "# Keyboard\nHandled in crates/runtime/src/pad.rs using SDL3 scancodes.\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        'pub const PLAYTHROUGH_LOG: &str = "playthrough.jsonl";\n',
    )
    _write(
        root,
        "docs/playthrough-u2.md",
        "# Playthrough U2 Checklist\n",
    )
    _write(
        root,
        "docs/playthrough-u3.md",
        "# Playthrough U3 Checklist\n",
    )


class TestWave49Shadps4TriageModsDocsAndAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_live_repo_report_mode_exits_zero_with_valid_schema(self) -> None:
        code, report = _run_checker_json(
            self.checker,
            ["--root", str(REPO_ROOT), "--json"],
        )
        self.assertEqual(code, 0)
        self.assertEqual(report["issues"], [838, 832, 77, 78])
        self.assertEqual(
            [c["id"] for c in report["checks"]],
            [
                "shadps4_triage_doc_accuracy_838",
                "mods_continue_keyboard_docs_drift_832",
                "m_u2_m_u3_playthrough_acceptance_77_78",
            ],
        )

    def test_defective_synthetic_tree_flags_all_expected_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)

            report_code, report = _run_checker_json(
                self.checker,
                ["--root", str(root), "--json"],
            )
            self.assertEqual(report_code, 0)

            strict_code, strict_report = _run_checker_json(
                self.checker,
                ["--root", str(root), "--json", "--strict"],
            )
            self.assertEqual(strict_code, 1)

            expected_codes = {
                "triage_false_imgui_capture_removed_claim",
                "triage_stale_4818_pending_claim",
                "triage_missing_vk_instance_entry",
                "triage_stale_deleted_runtime_file_c",
                "mods_doc_bloodborne_or_broken_cli_drift",
                "continue_screen_stale_draft_or_python_launcher",
                "keyboard_prompts_stale_c_or_tk_drift",
                "missing_playthrough_jsonl_logger",
                "missing_u2_playthrough_checklist_77",
                "missing_u3_playthrough_checklist_78",
            }
            actual_codes = {f["code"] for f in strict_report["findings"]}
            self.assertTrue(
                expected_codes.issubset(actual_codes),
                f"Missing finding codes: {expected_codes - actual_codes}",
            )
            self.assertEqual(report["finding_count"], strict_report["finding_count"])

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)

            code, report = _run_checker_json(
                self.checker,
                ["--root", str(root), "--json", "--strict"],
            )
            self.assertEqual(code, 0)
            self.assertEqual(report["finding_count"], 0)
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
