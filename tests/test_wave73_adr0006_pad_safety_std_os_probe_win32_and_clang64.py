# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies Wave 73 Wave 3 auditor contracts across 24 unit tests.
# How it fits: Loads the auditor in-process with zero skips and exercises live or synthetic fixtures.
# What to read next: tools/check_wave73_adr0006_pad_safety_std_os_probe_win32_and_clang64.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parents[1]
TOOL_PATH = BASE_DIR / "tools" / "check_wave73_adr0006_pad_safety_std_os_probe_win32_and_clang64.py"
SPEC = importlib.util.spec_from_file_location("check_wave73_w3", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _seed_clean_repo(root: Path) -> None:
    _write(root, "docs/apple/metal-peers.md", "Lumen Metal notes (read-only license review).\n")
    _write(root, "docs/apple/peer-findings-2026-11.md", "Metal peer findings and license notes.\n")
    for rel in ("crates/runtime/src/pad/hooks.rs", "crates/runtime/src/pad/u2sniper.rs"):
        _write(root, rel, "// SAFETY: validated pointer\nunsafe { }\n")
    _write(root, "crates/runtime/src/os.rs", "pub fn noop() {}\n")
    for rel in MOD.AGNOSTIC_RUNTIME_FILES:
        _write(root, rel, "pub fn stub() {}\n")
    for rel in MOD.TRACKED_UNIX_FILES:
        _write(root, rel, "pub fn stub() {}\n")
    _write(root, "src/probe.c", "int main(void) { return 0; }\n")
    _write(root, "crates/runtime/src/loader/entry.rs", "pub fn entry() {}\n")
    _write(root, "crates/runtime/src/loader/cli.rs", "pub fn cli() {}\n")
    _write(root, "crates/runtime/c/uncharted_run_main.c", "extern int uncharted_run(int, char **);\n")
    _write(root, "crates/runtime/cbindgen.toml", "[defines]\n\"target_os = windows\" = \"_WIN32\"\nexclude = [\"bench\"]\n")
    _write(root, "crates/runtime/src/loader/patches.rs", 'pub const MAGIC: &str = "BBPATCH2";\n')
    _write(root, "crates/runtime/src/loader/game_patches.rs", "pub fn apply() {}\n")
    _write(root, "msys2-env.sh", "export MSYSTEM=CLANG64\n")
    _write(root, "packaging/windows/README.md", "CLANG64 x86_64-pc-windows-gnullvm\n")
    _write(root, "build.sh", "CLANG64 x86_64-pc-windows-gnullvm\n")
    _write(root, "gpu/CMakeLists.txt", "# x86_64-pc-windows-gnullvm\n")


class TestWave73Wave3(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _seed_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _errors(self) -> list[MOD.Finding]:
        return [f for f in MOD.audit_repo(self.root) if f.severity == "error"]

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(argv)
        return rc, buf.getvalue()

    def test_01_clean_baseline_zero_findings(self) -> None:
        self.assertEqual(MOD.audit_repo(self.root), [])

    def test_02_missing_peer_doc_error(self) -> None:
        (self.root / "docs/apple/metal-peers.md").unlink()
        self.assertTrue(any(f.issue == "#834" for f in self._errors()))

    def test_03_peer_doc_missing_keywords(self) -> None:
        _write(self.root, "docs/apple/metal-peers.md", "unrelated notes\n")
        errs = [f for f in self._errors() if f.issue == "#834"]
        self.assertEqual(len(errs), 2)

    def test_04_peer_doc_missing_license_hygiene(self) -> None:
        _write(self.root, "docs/apple/peer-findings-2026-11.md", "Metal peer summary.\n")
        self.assertTrue(any(f.issue == "#834" and "license" in f.message for f in self._errors()))

    def test_05_pad_missing_file_error(self) -> None:
        (self.root / "crates/runtime/src/pad/hooks.rs").unlink()
        self.assertTrue(any(f.issue == "#829" and "hooks.rs" in f.path for f in self._errors()))

    def test_06_pad_sentinel_marker_error(self) -> None:
        _write(self.root, "crates/runtime/src/pad/hooks.rs", "// SAFETY: ok\n// UNSAFE_NO_SAFETY_MARKER\n")
        self.assertTrue(any(f.issue == "#829" and "sentinel" in f.message for f in self._errors()))

    def test_07_pad_transmute_ub_error(self) -> None:
        _write(self.root, "crates/runtime/src/pad/u2sniper.rs", "// SAFETY: bad\nlet _ = transmute::<usize, &mut u8>(0);\n")
        self.assertTrue(any(f.issue == "#829" and "transmute" in f.message for f in self._errors()))

    def test_08_pad_no_safety_comment_error(self) -> None:
        _write(self.root, "crates/runtime/src/pad/hooks.rs", "unsafe { }\n")
        self.assertTrue(any(f.issue == "#829" and "SAFETY" in f.message for f in self._errors()))

    def test_09_pad_excess_unsafe_info_only(self) -> None:
        _write(self.root, "crates/runtime/src/pad/hooks.rs", "// SAFETY: one\nunsafe { }\nunsafe { }\n")
        findings = MOD.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.issue == "#829" and f.severity == "info" for f in findings))

    def test_10_missing_os_shim_error(self) -> None:
        (self.root / "crates/runtime/src/os.rs").unlink()
        self.assertTrue(any(f.issue == "#827" and "os.rs" in f.path for f in self._errors()))

    def test_11_agnostic_windows_import_error(self) -> None:
        _write(self.root, "crates/runtime/src/audio.rs", "use std::os::windows::ffi::OsStrExt;\n")
        self.assertTrue(any(f.issue == "#827" and "audio.rs" in f.path for f in self._errors()))

    def test_12_agnostic_unguarded_unix_import_error(self) -> None:
        _write(self.root, "crates/runtime/src/time.rs", "use std::os::unix::ffi::OsStrExt;\n")
        self.assertTrue(any(f.issue == "#827" and "time.rs" in f.path for f in self._errors()))

    def test_13_tracked_unix_guarded_info_only(self) -> None:
        _write(self.root, "crates/runtime/src/file.rs", "#[cfg(unix)]\nuse std::os::unix::ffi::OsStrExt;\n")
        findings = MOD.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.issue == "#827" and f.severity == "info" for f in findings))

    def test_14_tracked_unix_unguarded_error(self) -> None:
        _write(self.root, "crates/runtime/src/trophy.rs", "use std::os::unix::ffi::OsStrExt;\n")
        self.assertTrue(any(f.issue == "#827" and "trophy.rs" in f.path for f in self._errors()))

    def test_15_extra_src_c_file_error(self) -> None:
        _write(self.root, "src/legacy.c", "int x = 0;\n")
        self.assertTrue(any(f.issue == "#619" and "legacy.c" in f.path for f in self._errors()))

    def test_16_missing_loader_module_error(self) -> None:
        (self.root / "crates/runtime/src/loader/cli.rs").unlink()
        self.assertTrue(any(f.issue == "#619" and "cli.rs" in f.path for f in self._errors()))

    def test_17_win32_entry_missing_symbol(self) -> None:
        _write(self.root, "crates/runtime/c/uncharted_run_main.c", "int main(void) { return 0; }\n")
        self.assertTrue(any(f.issue == "#877" and "uncharted_run" in f.message for f in self._errors()))

    def test_18_cbindgen_missing_defines_and_exclude(self) -> None:
        _write(self.root, "crates/runtime/cbindgen.toml", "language = \"C\"\n")
        errs = [f for f in self._errors() if f.issue == "#877"]
        self.assertEqual(len(errs), 2)

    def test_19_patches_missing_bbpatch2_error(self) -> None:
        _write(self.root, "crates/runtime/src/loader/patches.rs", "pub const MAGIC: &str = \"OLD\";\n")
        self.assertTrue(any(f.issue == "#911" and "BBPATCH2" in f.message for f in self._errors()))

    def test_20_missing_game_patches_error(self) -> None:
        (self.root / "crates/runtime/src/loader/game_patches.rs").unlink()
        self.assertTrue(any(f.issue == "#911" and "game_patches.rs" in f.path for f in self._errors()))

    def test_21_clang64_missing_triple_error(self) -> None:
        _write(self.root, "gpu/CMakeLists.txt", "project(gpu)\n")
        self.assertTrue(any(f.issue == "#639" and "CMakeLists.txt" in f.path for f in self._errors()))

    def test_22_clang64_missing_file_error(self) -> None:
        (self.root / "msys2-env.sh").unlink()
        self.assertTrue(any(f.issue == "#639" and "msys2-env.sh" in f.path for f in self._errors()))

    def test_23_cli_json_contract_and_aliases(self) -> None:
        rc1, out1 = self._run_cli(["--repo-root", str(self.root), "--strict", "--json"])
        rc2, out2 = self._run_cli(["--root", str(self.root), "--strict", "--json"])
        self.assertEqual((rc1, rc2), (0, 0))
        data = json.loads(out1)
        self.assertEqual(data, json.loads(out2))
        self.assertEqual(data["wave"], 73)
        self.assertEqual(data["issues"], list(MOD.ISSUES))
        self.assertTrue(data["clean"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["error_count"], 0)
        self.assertEqual(data["warning_count"], 0)
        self.assertEqual(len(data["checks"]), 7)

    def test_24_live_or_clean_root_passes_strict(self) -> None:
        target = BASE_DIR if (BASE_DIR / "Cargo.toml").is_file() else self.root
        rc, out = self._run_cli(["--repo-root", str(target), "--strict", "--json"])
        data = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertTrue(data["clean"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
