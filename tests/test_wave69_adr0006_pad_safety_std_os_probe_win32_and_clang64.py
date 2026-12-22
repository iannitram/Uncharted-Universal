# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 69 Wave 3 auditor across 24 positive and negative cases.
# How it fits: Loads the auditor via importlib into sys.modules before running isolated temp-repo mutations.
# What to read next: tools/check_wave69_adr0006_pad_safety_std_os_probe_win32_and_clang64.py for rules.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave69_adr0006_pad_safety_std_os_probe_win32_and_clang64.py"
)
SPEC = importlib.util.spec_from_file_location("wave69_w3_auditor", AUDITOR_PATH)
assert SPEC is not None and SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = AUDITOR
SPEC.loader.exec_module(AUDITOR)


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_valid_repo(root: Path) -> None:
    _write(
        root,
        "docs/apple/metal-peers.md",
        "# Metal Peers\nEvaluated lumen-emu Metal backend under read-only license review.\n",
    )
    _write(
        root,
        "docs/apple/peer-findings-2026-11.md",
        "# Peer Findings 2026-11\nSummary of lumen Metal notes; read-only license hygiene.\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "// SAFETY: validated guest pointer.\nunsafe { let _x = 1; }\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "// SAFETY: bounded slice copy.\nunsafe { let _y = 2; }\n",
    )
    _write(root, "crates/runtime/src/os.rs", "pub fn page_size() -> usize { 4096 }\n")
    for rel in AUDITOR.AGNOSTIC_RUNTIME_FILES:
        _write(root, rel, "pub fn stub() {}\n")
    _write(
        root,
        "crates/runtime/src/file.rs",
        "#[cfg(unix)]\nuse std::os::unix::ffi::OsStrExt;\n",
    )
    _write(
        root,
        "crates/runtime/src/trophy.rs",
        "#[cfg(unix)]\nuse std::os::unix::ffi::OsStrExt;\n",
    )
    _write(root, "src/probe.c", "int probe_entry(void) { return 0; }\n")
    _write(root, "crates/runtime/src/loader/entry.rs", "pub fn run_entry() {}\n")
    _write(root, "crates/runtime/src/loader/cli.rs", "pub fn parse_cli() {}\n")
    _write(
        root,
        "crates/runtime/c/uncharted_run_main.c",
        "extern int uncharted_run(int argc, char **argv);\n",
    )
    _write(
        root,
        "crates/runtime/cbindgen.toml",
        '[defines]\n"target_os = windows" = "_WIN32"\n[export]\nexclude = ["bench_ns"]\n',
    )
    _write(root, "crates/runtime/src/loader/patches.rs", 'pub const FMT: &str = "BBPATCH2";\n')
    _write(root, "crates/runtime/src/loader/game_patches.rs", "pub fn apply_patches() {}\n")
    for rel in AUDITOR.CLANG64_FILES:
        _write(root, rel, "ENV=CLANG64 TARGET=x86_64-pc-windows-gnullvm\n")


class TestWave69Wave3Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _build_valid_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _errors(self) -> list:
        return [f for f in AUDITOR.audit_repo(self.root) if f.severity == "error"]

    def test_01_valid_repo_has_zero_errors(self) -> None:
        self.assertEqual(self._errors(), [])

    def test_02_834_missing_metal_peers_doc(self) -> None:
        (self.root / "docs/apple/metal-peers.md").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#834" and "metal-peers.md" in f.path for f in errs))

    def test_03_834_missing_lumen_keyword(self) -> None:
        _write(self.root, "docs/apple/metal-peers.md", "Metal notes, read-only license.\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#834" and "lumen" in f.message for f in errs))

    def test_04_834_missing_license_hygiene_note(self) -> None:
        _write(self.root, "docs/apple/metal-peers.md", "lumen metal findings only.\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#834" and "license" in f.message for f in errs))

    def test_05_829_missing_hooks_rs(self) -> None:
        (self.root / "crates/runtime/src/pad/hooks.rs").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#829" and "hooks.rs" in f.path for f in errs))

    def test_06_829_zero_safety_comments(self) -> None:
        _write(self.root, "crates/runtime/src/pad/u2sniper.rs", "unsafe { let _a = 1; }\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#829" and "SAFETY:" in f.message for f in errs))

    def test_07_829_transmute_ub_pattern(self) -> None:
        bad = "transmute::<" + "usize, &mut u8>(0)\n// SAFETY: none\n"
        _write(self.root, "crates/runtime/src/pad/hooks.rs", bad)
        errs = self._errors()
        self.assertTrue(any(f.issue == "#829" and "transmute" in f.message for f in errs))

    def test_08_829_no_safety_sentinel(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/hooks.rs",
            "// SAFETY: ok\n// UNSAFE_NO_SAFETY_MARKER\n",
        )
        errs = self._errors()
        self.assertTrue(any(f.issue == "#829" and "UNSAFE_NO_SAFETY_MARKER" in f.message for f in errs))

    def test_09_829_extra_unsafe_reports_info_delta(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/hooks.rs",
            "// SAFETY: one\nunsafe { 1; }\nunsafe { 2; }\n",
        )
        findings = AUDITOR.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.issue == "#829" and f.severity == "info" for f in findings))

    def test_10_827_missing_os_shim(self) -> None:
        (self.root / "crates/runtime/src/os.rs").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#827" and "os.rs" in f.path for f in errs))

    def test_11_827_agnostic_module_imports_windows(self) -> None:
        _write(self.root, "crates/runtime/src/kernel.rs", "use std::os::windows::ffi::OsStrExt;\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#827" and "std::os::windows" in f.message for f in errs))

    def test_12_827_agnostic_module_unguarded_unix(self) -> None:
        _write(self.root, "crates/runtime/src/audio.rs", "use std::os::unix::fs::MetadataExt;\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#827" and "unguarded" in f.message for f in errs))

    def test_13_827_tracked_file_unguarded_unix(self) -> None:
        _write(self.root, "crates/runtime/src/file.rs", "use std::os::unix::ffi::OsStrExt;\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#827" and "file.rs" in f.path for f in errs))

    def test_14_827_tracked_file_guarded_reports_info(self) -> None:
        findings = AUDITOR.audit_repo(self.root)
        self.assertTrue(
            any(f.issue == "#827" and f.severity == "info" and "file.rs" in f.path for f in findings)
        )

    def test_15_619_resurrected_runtime_c_file(self) -> None:
        _write(self.root, "src/runtime_old.c", "int old(void) { return 0; }\n")
        errs = self._errors()
        self.assertTrue(any(f.issue == "#619" and "runtime_old.c" in f.path for f in errs))

    def test_16_619_missing_loader_entry_rs(self) -> None:
        (self.root / "crates/runtime/src/loader/entry.rs").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#619" and "entry.rs" in f.path for f in errs))

    def test_17_877_missing_uncharted_run_main_c(self) -> None:
        (self.root / "crates/runtime/c/uncharted_run_main.c").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#877" and "uncharted_run_main.c" in f.path for f in errs))

    def test_18_877_cbindgen_missing_win32_and_defines(self) -> None:
        _write(self.root, "crates/runtime/cbindgen.toml", '[export]\nexclude = ["bench_ns"]\n')
        errs = self._errors()
        self.assertTrue(any(f.issue == "#877" and "_WIN32" in f.message for f in errs))

    def test_19_877_cbindgen_missing_exclude(self) -> None:
        _write(self.root, "crates/runtime/cbindgen.toml", '[defines]\n"target_os = windows" = "_WIN32"\n')
        errs = self._errors()
        self.assertTrue(any(f.issue == "#877" and "exclude" in f.message for f in errs))

    def test_20_911_missing_bbpatch2_marker(self) -> None:
        _write(self.root, "crates/runtime/src/loader/patches.rs", 'pub const FMT: &str = "OLD";\n')
        errs = self._errors()
        self.assertTrue(any(f.issue == "#911" and "BBPATCH2" in f.message for f in errs))

    def test_21_911_missing_game_patches_rs(self) -> None:
        (self.root / "crates/runtime/src/loader/game_patches.rs").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#911" and "game_patches.rs" in f.path for f in errs))

    def test_22_639_missing_msys2_env_sh(self) -> None:
        (self.root / "msys2-env.sh").unlink()
        errs = self._errors()
        self.assertTrue(any(f.issue == "#639" and "msys2-env.sh" in f.path for f in errs))

    def test_23_639_missing_gnullvm_triple(self) -> None:
        _write(self.root, "gpu/CMakeLists.txt", "# CLANG64 only\n")
        errs = self._errors()
        self.assertTrue(
            any(f.issue == "#639" and "x86_64-pc-windows-gnullvm" in f.message for f in errs)
        )

    def test_24_cli_json_and_exit_codes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(isinstance(parsed, list))
        self.assertTrue(all(item["severity"] == "info" for item in parsed))

        _write(self.root, "src/compat_win.c", "int bad(void) { return 1; }\n")
        buf_err = io.StringIO()
        with contextlib.redirect_stdout(buf_err):
            rc_err = AUDITOR.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc_err, 1)
        data = json.loads(buf_err.getvalue())
        self.assertTrue(any(item["severity"] == "error" and item["issue"] == "#619" for item in data))
        self.assertEqual(set(data[0].keys()), {"issue", "severity", "path", "message"})


if __name__ == "__main__":
    unittest.main()
