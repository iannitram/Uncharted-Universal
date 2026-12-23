#!/usr/bin/env python3
"""Unit tests for tools/check_game_metadata_parity.py (Wave 5, Refs #858, #938, #942)."""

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

from tools import check_game_metadata_parity as parity  # noqa: E402


def _write_file(root: Path, rel_path: str, content: str) -> Path:
    full = root / rel_path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    return full


def _run_cli(args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = parity.main(args)
    return code, buf.getvalue()


_MATCHING_CORE = """\
pub fn exe_for(game: Game) -> &'static str {
    match game {
        Game::U1 => "eboot.bin",
        Game::U2 => "big2-ps4_Shipping.elf",
        Game::U3 => "big3-ps4_Shipping.elf",
    }
}
"""

_MATCHING_ANDROID = """\
pub fn executable(id: &str) -> &'static str {
    match id {
        "u1" => "eboot.bin",
        "u2" => "big2-ps4_Shipping.elf",
        "u3" => "big3-ps4_Shipping.elf",
        _ => panic!("unknown game"),
    }
}
"""


class TestGameMetadataParity(unittest.TestCase):
    def test_matching_core_and_android_pass_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/core/src/games.rs", _MATCHING_CORE)
            _write_file(root, "android/apk/src/game.rs", _MATCHING_ANDROID)
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            self.assertEqual(data["games_mismatch"], [])
            expected = {
                "u1": ["eboot.bin"],
                "u2": ["big2-ps4_Shipping.elf"],
                "u3": ["big3-ps4_Shipping.elf"],
            }
            self.assertEqual(data["core_games"], expected)
            self.assertEqual(data["android_games"], expected)

    def test_executable_mismatch_flagged_and_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/core/src/games.rs", _MATCHING_CORE)
            _write_file(
                root,
                "android/apk/src/game.rs",
                _MATCHING_ANDROID.replace("big2-ps4_Shipping.elf", "wrong2.elf"),
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(code, 1)
            data = json.loads(output)
            self.assertEqual(len(data["games_mismatch"]), 1)
            self.assertIn("u2", data["games_mismatch"][0])
            self.assertIn("wrong2.elf", data["games_mismatch"][0])

    def test_missing_url_types_and_download_ffi_pass_strict_fail_strict_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/core/src/games.rs", _MATCHING_CORE)
            _write_file(root, "android/apk/src/game.rs", _MATCHING_ANDROID)
            _write_file(
                root,
                "android/apk/native/save_relay.h",
                "int save_relay_upload(const char *path);\nint save_relay_status(void);\n",
            )
            _write_file(
                root,
                "apple/ios/Info.plist.in",
                "<plist><dict><key>CFBundleName</key><string>App</string></dict></plist>\n",
            )
            strict_code, _ = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(strict_code, 0)

            gaps_code, gaps_out = _run_cli(
                ["--root", str(root), "--json", "--strict-gaps"]
            )
            self.assertEqual(gaps_code, 1)
            data = json.loads(gaps_out)
            self.assertEqual(data["games_mismatch"], [])
            self.assertIs(data["save_relay_download_ffi_present"], False)
            self.assertIs(data["info_plist_url_scheme_present"], False)
            self.assertEqual(len(data["findings"]), 2)

    def test_present_url_types_and_download_ffi_pass_strict_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_file(root, "crates/core/src/games.rs", _MATCHING_CORE)
            _write_file(root, "android/apk/src/game.rs", _MATCHING_ANDROID)
            _write_file(
                root,
                "android/apk/native/save_relay.h",
                "int save_relay_download_chunk(const char *url, const char *dest);\n",
            )
            _write_file(
                root,
                "apple/ios/Info.plist.in",
                "<plist><dict><key>CFBundleURLTypes</key><array/></dict></plist>\n",
            )
            code, output = _run_cli(["--root", str(root), "--json", "--strict-gaps"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            self.assertEqual(data["games_mismatch"], [])
            self.assertIs(data["save_relay_download_ffi_present"], True)
            self.assertIs(data["info_plist_url_scheme_present"], True)
            self.assertEqual(data["findings"], [])

    def test_missing_optional_files_handled_cleanly_and_schema_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, output = _run_cli(["--root", str(root), "--json", "--strict-gaps"])
            self.assertEqual(code, 0)
            data = json.loads(output)
            expected_keys = {
                "core_games",
                "android_games",
                "games_mismatch",
                "save_relay_download_ffi_present",
                "info_plist_url_scheme_present",
                "findings",
            }
            self.assertEqual(set(data.keys()), expected_keys)
            self.assertEqual(data["core_games"], {})
            self.assertEqual(data["android_games"], {})
            self.assertEqual(data["games_mismatch"], [])
            self.assertIsNone(data["save_relay_download_ffi_present"])
            self.assertIsNone(data["info_plist_url_scheme_present"])
            self.assertEqual(data["findings"], [])


if __name__ == "__main__":
    unittest.main()
