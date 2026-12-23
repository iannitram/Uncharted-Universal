# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Cross-crate static parity guards for pad tokens (#937), game executables (#938), save sync (#941), and benchmark validation (#943).
# How it fits: Executed by tools/ci_unittest.py to verify crates/core, crates/runtime, android/apk, and app/ stay aligned.
# What to read next: crates/core/src/tune.rs and app/src/vm/settings.rs.
"""Cross-crate static parity guards for audit issues #937, #938, #941, and #943.

Pure Python stdlib, cross-platform (no bash or toolchain dependency).
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parent.parent


def _read(relpath: str) -> str:
    path = ROOT / relpath
    if not path.is_file():
        raise AssertionError(f"Expected repository file is missing: {relpath}")
    return path.read_text(encoding="utf-8")


def _extract_executable_map(source: str, label: str) -> dict[str, str]:
    fn_match = re.search(
        r"pub\s+(?:const\s+)?fn\s+executable\s*\([^)]*\)\s*->\s*&'static\s+str\s*\{(.*?)\n    \}",
        source,
        re.DOTALL,
    )
    if fn_match is None:
        raise AssertionError(f"Could not find executable() function in {label}")
    entries = dict(re.findall(r"(?:Game|Self)::(U[123])\s*=>\s*\"([^\"]+)\"", fn_match.group(1)))
    if set(entries.keys()) != {"U1", "U2", "U3"}:
        raise AssertionError(f"Incomplete executable() mapping in {label}: {entries}")
    return entries


class TestPadTokenParity937(unittest.TestCase):
    """#937: playtest::PAD_BUTTON_TOKENS must match runtime pad/read.rs BB_PAD_FILE tokens."""

    def test_pad_button_tokens_match_runtime_names_and_touchpad_tokens(self) -> None:
        playtest_src = _read("crates/core/src/playtest.rs")
        pad_read_src = _read("crates/runtime/src/pad/read.rs")

        core_block = re.search(
            r"const\s+PAD_BUTTON_TOKENS\s*:\s*&\s*\[\s*&str\s*\]\s*=\s*&\[(.*?)\];",
            playtest_src,
            re.DOTALL,
        )
        self.assertIsNotNone(core_block, "Missing PAD_BUTTON_TOKENS in crates/core/src/playtest.rs")
        core_tokens = re.findall(r'"([a-z0-9_]+)"', core_block.group(1))
        self.assertGreater(len(core_tokens), 0, "PAD_BUTTON_TOKENS parsed empty")
        self.assertEqual(len(core_tokens), len(set(core_tokens)), "Duplicate entries in PAD_BUTTON_TOKENS")

        names_block = re.search(
            r"const\s+NAMES\s*:\s*\[\s*\(&str,\s*u32\)\s*;\s*16\s*\]\s*=\s*\[(.*?)\];",
            pad_read_src,
            re.DOTALL,
        )
        self.assertIsNotNone(names_block, "Missing NAMES table in crates/runtime/src/pad/read.rs")
        runtime_names = re.findall(r'\(\s*"([a-z0-9_]+)"\s*,', names_block.group(1))
        self.assertEqual(len(runtime_names), 16, f"Expected 16 NAMES entries, got {runtime_names}")

        extra_tokens = set(
            re.findall(r'\btoken\s*==\s*"(replay|touchpad_(?:left|right))"', pad_read_src)
        )
        self.assertEqual(
            extra_tokens,
            {"replay", "touchpad_left", "touchpad_right"},
            "Expected replay, touchpad_left, and touchpad_right handling in crates/runtime/src/pad/read.rs",
        )

        self.assertEqual(
            set(core_tokens),
            set(runtime_names) | extra_tokens,
            "Drift between playtest::PAD_BUTTON_TOKENS and pad/read.rs BB_PAD_FILE tokens",
        )


class TestGameMetadataParity938(unittest.TestCase):
    """#938: crates/core/src/games.rs and android/apk/src/game.rs must agree on executables."""

    def test_executable_mapping_matches_desktop_and_android(self) -> None:
        core_src = _read("crates/core/src/games.rs")
        android_src = _read("android/apk/src/game.rs")

        core_map = _extract_executable_map(core_src, "crates/core/src/games.rs")
        android_map = _extract_executable_map(android_src, "android/apk/src/game.rs")

        self.assertEqual(
            core_map,
            android_map,
            f"Executable mismatch between core ({core_map}) and android ({android_map})",
        )
        self.assertEqual(
            core_map,
            {
                "U1": "eboot.bin",
                "U2": "big2-ps4_Shipping.elf",
                "U3": "big3-ps4_Shipping.elf",
            },
        )


class TestSavesBackupUpdateParity941(unittest.TestCase):
    """#941: backup.rs and update.rs must share saves::is_synced filtering contract."""

    def test_backup_and_update_delegate_to_saves_is_synced(self) -> None:
        saves_src = _read("crates/core/src/saves.rs")
        backup_src = _read("crates/core/src/backup.rs")
        update_src = _read("crates/core/src/update.rs")

        self.assertRegex(saves_src, r"\bpub\s+fn\s+is_synced\s*\(")
        self.assertRegex(backup_src, r"\bpub\s+const\s+KEEP\s*:\s*usize\s*=\s*10\s*;")
        self.assertRegex(backup_src, r"\bpub\s+fn\s+backup_saves\s*\(")
        self.assertRegex(backup_src, r"(?:\bsaves::)?is_synced\s*\(")
        self.assertRegex(update_src, r"(?:\bsaves::)?is_synced\s*\(")


class TestTuneSettingsParity943(unittest.TestCase):
    """#943: tune::parse_bench_summary (added in PR #1153) and app/src/vm/settings.rs parity.

    Verifies tune::parse_bench_summary extracts BB_VBLANK_HZ, BB_RESOLUTION, and
    BB_UPSCALE_QUALITY and that app/src/vm/settings.rs::bench_from_reports delegates
    directly to tune::parse_bench_summary (#943).
    """

    MATCH_KEYS = ("BB_VBLANK_HZ", "BB_RESOLUTION", "BB_UPSCALE_QUALITY")

    def test_tune_exposes_bench_summary_contract(self) -> None:
        tune_src = _read("crates/core/src/tune.rs")

        self.assertRegex(tune_src, r"\bpub\s+struct\s+BenchReport\b")
        self.assertRegex(tune_src, r"\bpub\s+struct\s+BenchSummary\b")
        self.assertRegex(tune_src, r"\bpub\s+fn\s+parse_bench\s*\(")

        summary_fn = re.search(
            r"pub\s+fn\s+parse_bench_summary\s*\([^)]*\)\s*->\s*Result<BenchSummary>\s*\{(.*?)\n\}",
            tune_src,
            re.DOTALL,
        )
        self.assertIsNotNone(summary_fn, "Missing parse_bench_summary in crates/core/src/tune.rs")
        body = summary_fn.group(1)
        self.assertIn("parse_bench(json)?", body)
        for key in self.MATCH_KEYS:
            self.assertIn(f'"{key}"', body, f"parse_bench_summary missing key {key}")

    def test_settings_vm_uses_same_card_matching_keys_and_upscaler_labels(self) -> None:
        settings_src = _read("app/src/vm/settings.rs")

        self.assertIn("tune::parse_bench_summary(", settings_src)
        for field in ("s.vblank_hz", "s.resolution", "s.upscale_quality"):
            self.assertIn(field, settings_src, f"app/src/vm/settings.rs missing {field}")
        for upscaler in ("fsr411", "xess"):
            self.assertIn(f'"{upscaler}"', settings_src, f"app/src/vm/settings.rs missing upscaler {upscaler}")


if __name__ == "__main__":
    unittest.main()
