# Teaching guide — What it does: Unit tests for tools/check_apple_metal_and_ios_firstboot.py (Refs #408, #409, #252, #523).
# How it fits: Verifies Wave Train 17 Wave 3 checks in report mode, defective fixtures (including bbnet20 and game payloads), and clean fixtures.
# What to read next: tools/check_apple_metal_and_ios_firstboot.py and packaging/save-relay/upstream.json.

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_apple_metal_and_ios_firstboot.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_apple_metal_and_ios_firstboot", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_defective_tree(root: Path) -> None:
    _write(root, "apple/bad_vendor.c", "// forbidden bbnet20 GPL-3.0 reference\n")
    _write(root, "apple/ios/App/Main.swift", "// missing first-boot prompt and resume\n")
    _write(root, "apple/ios/eboot.bin", "fake game binary\n")
    _write(root, "packaging/macos/bundle.sh", "#!/usr/bin/env bash\n# missing bundle notice copy\n")
    _write(root, "tools/write_ci_manifest.py", "PLATFORMS = ['linux', 'windows']\n")
    _write(root, "apple/export_ipas.sh", "#!/usr/bin/env bash\n# missing dropbox path\n")
    _write(root, "packaging/save-relay/upstream.json", '{"tag": "v0.9.0"}\n')


def _build_clean_tree(root: Path) -> None:
    _write(root, "apple/metal_probe.m", "// Stage 8.04 Metal C-ABI probe\n")
    _write(
        root,
        "packaging/macos/bundle.sh",
        "#!/usr/bin/env bash\nmkdir -p \"$APP/Contents/Resources/licenses/\"\n",
    )
    _write(root, "tools/write_ci_manifest.py", "PLATFORMS = ['linux', 'windows', 'macos']\n")
    _write(
        root,
        "apple/export_ipas.sh",
        "#!/usr/bin/env bash\nDEST=\"$HOME/Dropbox/_transfers/Uncharted-Universal/ios\"\n",
    )
    _write(root, "packaging/save-relay/upstream.json", '{"tag": "v1.0.0-rc.3"}\n')
    for game in ("uncharted-1.json", "uncharted-2.json", "uncharted-3.json"):
        _write(root, f"packaging/save-relay/{game}", f'{{"game": "{game}"}}\n')
    _write(
        root,
        "apple/ios/App/FirstBoot.swift",
        'let prompt = "Would you like to download the rest of the game files?"\n'
        '// Resumable .part download with HTTP Range header and SHA-256 verification\n',
    )


class AppleMetalAndIosFirstbootTests(unittest.TestCase):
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
        self.assertEqual(payload["issues"], [408, 409, 252, 523])
        self.assertIn(payload["status"], {"clean", "findings"})
        for key in ("metal_804", "apple_release_805", "mac_save_relay_903", "ios_firstboot_813"):
            self.assertIn(key, payload["checks"])
        self.assertEqual(payload["finding_count"], len(payload["findings"]))

    def test_defective_fixture_flags_all_checks_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            report = self.checker.audit_repo(root)
            self.assertEqual(report["status"], "findings")
            checks = {item["check"] for item in report["findings"]}
            self.assertIn("forbidden_gpl3_or_bbnet20", checks)
            self.assertIn("missing_metal_renderer_reference", checks)
            self.assertIn("ci_manifest_missing_macos", checks)
            self.assertIn("export_ipas_missing_dropbox_target", checks)
            self.assertIn("missing_save_relay_game_manifests", checks)
            self.assertIn("save_relay_pin_mismatch", checks)
            self.assertIn("macos_bundle_missing_licenses_wiring", checks)
            self.assertIn("ios_missing_firstboot_prompt", checks)
            self.assertIn("ios_missing_resumable_download", checks)
            self.assertIn("apple_contains_game_payload", checks)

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
