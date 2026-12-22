# Teaching guide — What it does: Unit tests for tools/check_apple_gamecontroller_and_prompts.py (Refs #410, #441).
# How it fits: Verifies Wave Train 16 Wave 3 checks against the live repo and synthetic defective/clean fixtures.
# What to read next: tools/check_apple_gamecontroller_and_prompts.py and crates/runtime/src/pad/apple.rs.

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_apple_gamecontroller_and_prompts.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_apple_gamecontroller_and_prompts", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(root, "apple/build_ios.sh", "clang libuncharted_runtime.a\n")
    _write(root, "packaging/macos/bundle.sh", "echo bundling mac app\n")
    _write(root, "apple/ios/App/TitleViewController.swift", "import UIKit\nclass TitleViewController {}\n")
    _write(root, "apple/assets/forbidden_sheet.dds", "DDS ")
    _write(
        root,
        "crates/runtime/src/pad.rs",
        '#[cfg(target_arch = "x86_64")]\npub fn poll() {}\n',
    )
    _write(
        root,
        "crates/runtime/src/pad/apple.rs",
        "// placeholder stub without controller framework classes\n",
    )
    _write(root, "crates/core/src/lib.rs", "pub fn noop() {}\n")


def _build_clean_tree(root: Path) -> None:
    _write(root, "apple/build_ios.sh", "clang -framework GameController libuncharted_runtime.a\n")
    _write(root, "packaging/macos/bundle.sh", "clang -framework GameController\n")
    _write(
        root,
        "apple/ios/App/TitleViewController.swift",
        "import UIKit\nimport GameController\n"
        "// GCControllerDidConnect / GCControllerDidDisconnect\n",
    )
    _write(
        root,
        "crates/runtime/src/pad.rs",
        '#[cfg(any(target_os = "macos", target_os = "ios"))]\npub mod apple;\n',
    )
    _write(
        root,
        "crates/runtime/src/pad/apple.rs",
        'pub enum PromptFamily { Xbox, PlayStation, Nintendo }\n'
        '// GCController: "GCXboxGamepad", "GCDualShockGamepad", "GCDualSenseGamepad", Switch Pro / Joy-Con\n',
    )
    _write(
        root,
        "crates/core/src/settings.rs",
        "pub enum PromptStyle { Auto, Xbox, PlayStation, Nintendo }\n",
    )


class AppleGameControllerAndPromptsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(list(args))
        return code, buf.getvalue()

    def test_live_repo_report_mode_exits_zero_with_schema(self) -> None:
        code, out = self._run_cli("--root", str(REPO_ROOT), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [410, 441])
        self.assertIn(payload["status"], {"clean", "findings"})
        for key in (
            "gamecontroller_linkage",
            "pad_apple_backend",
            "ios_touch_and_nav",
            "prompt_families_and_m9",
        ):
            self.assertIn(key, payload["checks"])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_flags_all_findings_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.checker.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            checks = {item["check"] for item in report["findings"]}
            self.assertIn("build_ios_missing_gamecontroller_link", checks)
            self.assertIn("macos_bundle_missing_gamecontroller_link", checks)
            self.assertIn("apple_sources_missing_gamecontroller_import", checks)
            self.assertIn("pad_x86_gated_without_apple_target", checks)
            self.assertIn("pad_apple_model_missing", checks)
            self.assertIn("ios_missing_gc_hotplug_listener", checks)
            self.assertIn("missing_gc_prompt_classes", checks)
            self.assertIn("missing_switch_prompt_family", checks)
            self.assertIn("missing_manual_prompt_override", checks)
            self.assertIn("m9_game_art_in_apple_tree", checks)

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
