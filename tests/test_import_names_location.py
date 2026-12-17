# Teaching guide — What it does: Verifies generated/shared import name tables stay in their expected runtime locations.
# How it fits: Run by python -m unittest discover -s tests; coordinates with crates/runtime/build.rs.
# What to read next: crates/runtime/build.rs and docs/code-map.md.
"""Regression checks for #910: import_names.inc relocated from src/ into crates/runtime/data/."""
import importlib.util
from pathlib import Path
import re
import struct
import unittest

from paths import ROOT


RELOCATED = ROOT / "crates/runtime/data/import_names.inc"
LEGACY = ROOT / "src/import_names.inc"
ENTRY_RE = re.compile(r'^\{"([^"]+)","([^"]+)"\},$')


def load_import_names_tool():
    tool_path = ROOT / "tools/import_names.py"
    spec = importlib.util.spec_from_file_location("uu_tool_import_names", tool_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ImportNamesLocationTests(unittest.TestCase):
    def test_import_names_inc_lives_under_crates_runtime_data_not_src(self):
        self.assertFalse(LEGACY.exists(), "src/import_names.inc must be relocated before M20 src/ deletion")
        self.assertTrue(RELOCATED.is_file(), "crates/runtime/data/import_names.inc must exist")

        nids = []
        for lineno, raw in enumerate(RELOCATED.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line.startswith("{"):
                continue
            match = ENTRY_RE.match(line)
            self.assertIsNotNone(match, f"{RELOCATED}:{lineno}: malformed entry {line!r}")
            nids.append(match.group(1))
        self.assertGreater(len(nids), 900)
        self.assertEqual(len(nids), len(set(nids)), "Duplicate NIDs in import_names.inc")

    def test_consumers_point_to_crates_runtime_data_and_never_src(self):
        self_path = Path(__file__).resolve()
        offenders = []
        for folder in ("src", "crates", "tools", "tests", "packaging", "app"):
            base = ROOT / folder
            if not base.exists():
                continue
            for path in sorted(base.rglob("*")):
                if not path.is_file() or path.resolve() == self_path:
                    continue
                if path.suffix not in {".rs", ".c", ".h", ".cpp", ".hpp", ".py", ".sh", ".toml"}:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                if (
                    "src/import_names.inc" in text
                    or "'src' / 'import_names.inc'" in text
                    or '"src" / "import_names.inc"' in text
                ):
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [], f"Stale src/import_names.inc references: {offenders}")

        build_rs = (ROOT / "crates/runtime/build.rs").read_text(encoding="utf-8")
        abi_rs = (ROOT / "crates/runtime/src/abi.rs").read_text(encoding="utf-8")
        memory_rs = (ROOT / "crates/runtime/src/memory.rs").read_text(encoding="utf-8")
        got_import_py = (ROOT / "tools/got_import.py").read_text(encoding="utf-8")

        self.assertIn('data/import_names.inc', build_rs)
        self.assertIn('include_str!("../data/import_names.inc")', abi_rs)
        self.assertIn('include_str!("../data/import_names.inc")', memory_rs)
        self.assertIn('crates/runtime/data/import_names.inc', got_import_py)

    def test_import_names_tool_runs_without_deleted_scripts_dir(self):
        tool = load_import_names_tool()
        self.assertEqual(tool.INC, RELOCATED)

        # Synthetic BBPROBE2 image with 1 segment and 2 scoped import names.
        names_blob = b"NewNid00001#p#J\x00".ljust(128, b"\x00") + b"bzQExy189ZI#q#q\x00".ljust(128, b"\x00")
        bbprobe2 = (
            b"BBPROBE2"
            + struct.pack("<QQQQQQ", 0x4000, 0, 1, 0, 2, 0)
            + struct.pack("<QQQ", 0, 0x4000, 5)
            + names_blob
        )
        self.assertEqual(tool.boot_import_names(bbprobe2), ["NewNid00001#p#J", "bzQExy189ZI#q#q"])

        # Synthetic BBPROBE5 image with 1 linked module, 1 native binding, 1 segment, and 1 import name.
        one_name = b"AnotherNid2#q#q\x00".ljust(128, b"\x00")
        bbprobe5 = (
            b"BBPROBE5"
            + struct.pack("<QQQQQQ", 0x8000, 0, 1, 0, 1, 0)
            + struct.pack("<Q", 0)  # procparam
            + struct.pack("<QQQQ", 0, 0, 0, 1)  # main_tls
            + struct.pack("<Q", 1)  # module_count
            + struct.pack("<QQQQQQQ", 0x4000, 0x4000, 0x4000, 0, 0, 0, 0)  # LinkedModule
            + struct.pack("<Q", 1)  # nb
            + struct.pack("<QQQ", 0, 0x4000, 1)  # binding
            + struct.pack("<QQQ", 0, 0x8000, 5)  # segment
            + one_name
        )
        self.assertEqual(tool.boot_import_names(bbprobe5), ["AnotherNid2#q#q"])

        aerolib = 'STUB("NewNid00001", sceTestNewSymbol)\nSTUB("bzQExy189ZI", _init_env)\n'
        existing = '{"bzQExy189ZI#q#q","_init_env"},\n'
        added = tool.collect_new_entries(aerolib, existing, ["NewNid00001#p#J", "bzQExy189ZI#q#q"])
        self.assertEqual(added, ['{"NewNid00001#p#J","sceTestNewSymbol"},'])


if __name__ == "__main__":
    unittest.main()
