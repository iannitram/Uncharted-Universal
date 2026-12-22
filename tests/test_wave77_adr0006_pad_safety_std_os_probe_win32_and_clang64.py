# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Tests all 7 Wave 8 invariants and CLI behaviors of check_wave77_adr0006_pad_safety_std_os_probe_win32_and_clang64.py.
# How it fits: Loads the auditor via importlib inside isolated temp dirs with zero external deps or skips.
# What to read next: tools/check_wave77_adr0006_pad_safety_std_os_probe_win32_and_clang64.py and docs/wave77-m18-relay-apple-recomp-safety-stage317e-and-win32-plan.md.
from __future__ import annotations

import contextlib, importlib.util, io, json, sys, tempfile, unittest
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_wave77_adr0006_pad_safety_std_os_probe_win32_and_clang64.py"


def _load():
    spec = importlib.util.spec_from_file_location("w77_w8", MOD_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load()


def _w(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _clean(root: Path) -> None:
    _w(root, "docs/apple/metal-peers.md", "Lumen Metal\n")
    _w(root, "docs/apple/peer-findings-2026-11.md", "Metal peer\n")
    for rel in MOD.PAD_FILES:
        _w(root, rel, "// SAFETY: ok\npub fn h() {}\n")
    _w(root, "crates/runtime/src/os.rs", "ok\n")
    for rel in MOD.AGNOSTIC_MODULES:
        _w(root, rel, "ok\n")
    _w(root, "src/probe.c", "int probe(void){return 0;}\n")
    for rel in ("crates/runtime/src/loader/entry.rs", "crates/runtime/src/loader/cli.rs", "crates/runtime/src/loader/game_patches.rs"):
        _w(root, rel, "ok\n")
    _w(root, "crates/runtime/src/loader/patches.rs", "BBPATCH2\n")
    _w(root, "crates/runtime/c/uncharted_run_main.c", "uncharted_run\n")
    _w(root, "crates/runtime/cbindgen.toml", 'exclude = ["_WIN32"]\n')
    _w(root, "msys2-env.sh", "CLANG64\n")
    _w(root, "packaging/windows/README.md", "CLANG64 x86_64-pc-windows-gnullvm\n")
    _w(root, "build.sh", "CLANG64 x86_64-pc-windows-gnullvm\n")
    _w(root, "gpu/CMakeLists.txt", "cmake_minimum_required(VERSION 3.20)\n")


class TestW77W8(unittest.TestCase):
    def _audit(self, mutate=None):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _clean(r)
            if mutate:
                mutate(r)
            return MOD.audit_repo(r)

    def test_01_clean_passes(self):
        rep = self._audit()
        self.assertEqual((rep["wave"], rep["issues"], rep["ok"], rep["clean"], rep["total_findings"]), (77, [834, 829, 827, 619, 877, 911, 639], True, True, 0))

    def test_02_run_audit_alias(self):
        self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_03_834_case_insensitive(self):
        def mut(r):
            _w(r, "docs/apple/metal-peers.md", "LUMEN METAL\n")
            _w(r, "docs/apple/peer-findings-2026-11.md", "METAL PEER\n")
        self.assertEqual(self._audit(mut)["by_issue"]["834"], 0)

    def test_04_834_missing_tokens(self):
        rep = self._audit(lambda r: _w(r, "docs/apple/metal-peers.md", "none\n"))
        self.assertEqual(rep["by_issue"]["834"], 2)

    def test_05_834_missing_file(self):
        rep = self._audit(lambda r: (r / "docs/apple/peer-findings-2026-11.md").unlink())
        self.assertEqual(rep["by_issue"]["834"], 1)

    def test_06_829_missing_safety(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/pad/hooks.rs", "pub fn h(){}\n"))
        self.assertTrue(any("// SAFETY:" in f["message"] for f in rep["findings"]))

    def test_07_829_forbidden_transmute(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/pad/u2sniper.rs", "// SAFETY: x\ntransmute::<usize, &mut u8>(0)\n"))
        self.assertTrue(any("transmute" in f["message"] for f in rep["findings"]))

    def test_08_829_forbidden_marker(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/pad/hooks.rs", "// SAFETY: x\nUNSAFE_NO_SAFETY_MARKER\n"))
        self.assertTrue(any("UNSAFE_NO_SAFETY_MARKER" in f["message"] for f in rep["findings"]))

    def test_09_827_missing_os_rs(self):
        rep = self._audit(lambda r: (r / "crates/runtime/src/os.rs").unlink())
        self.assertEqual(rep["by_issue"]["827"], 1)

    def test_10_827_empty_module(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/fiber.rs", "  "))
        self.assertEqual(rep["by_issue"]["827"], 1)

    def test_11_827_std_os_windows(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/kernel.rs", "use std::os::windows::io;\n"))
        self.assertTrue(any("std::os::windows" in f["message"] for f in rep["findings"]))

    def test_12_827_std_os_unix(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/time.rs", "use std::os::unix::ffi;\n"))
        self.assertTrue(any("std::os::unix" in f["message"] for f in rep["findings"]))

    def test_13_619_extra_c_file(self):
        rep = self._audit(lambda r: _w(r, "src/legacy.c", "int x;\n"))
        self.assertTrue(any("legacy.c" in f["message"] for f in rep["findings"]))

    def test_14_619_nested_c_ignored(self):
        rep = self._audit(lambda r: _w(r, "src/sub/helper.c", "int x;\n"))
        self.assertEqual(rep["by_issue"]["619"], 0)

    def test_15_619_missing_loader_files(self):
        def mut(r):
            (r / "crates/runtime/src/loader/entry.rs").unlink()
            _w(r, "crates/runtime/src/loader/cli.rs", "")
        self.assertEqual(self._audit(mut)["by_issue"]["619"], 2)

    def test_16_877_missing_run_symbol(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/c/uncharted_run_main.c", "int main(){}\n"))
        self.assertTrue(any("uncharted_run" in f["message"] for f in rep["findings"]))

    def test_17_877_cbindgen_missing_tokens(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/cbindgen.toml", "language='C'\n"))
        self.assertEqual(rep["by_issue"]["877"], 2)

    def test_18_911_missing_bbpatch2(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/loader/patches.rs", "OLD\n"))
        self.assertTrue(any("BBPATCH2" in f["message"] for f in rep["findings"]))

    def test_19_911_empty_game_patches(self):
        rep = self._audit(lambda r: _w(r, "crates/runtime/src/loader/game_patches.rs", "\n"))
        self.assertEqual(rep["by_issue"]["911"], 1)

    def test_20_639_msys2_missing_clang64(self):
        rep = self._audit(lambda r: _w(r, "msys2-env.sh", "MINGW64\n"))
        self.assertTrue(any("msys2-env.sh" in f["path"] for f in rep["findings"]))

    def test_21_639_readme_build_missing_tokens(self):
        def mut(r):
            _w(r, "packaging/windows/README.md", "CLANG64\n")
            _w(r, "build.sh", "x86_64-pc-windows-gnullvm\n")
        self.assertEqual(self._audit(mut)["by_issue"]["639"], 2)

    def test_22_639_empty_gpu_cmake(self):
        rep = self._audit(lambda r: _w(r, "gpu/CMakeLists.txt", ""))
        self.assertTrue(any("gpu/CMakeLists.txt" in f["path"] for f in rep["findings"]))

    def test_23_invalid_utf8_error(self):
        rep = self._audit(lambda r: (r / "crates/runtime/src/abi.rs").write_bytes(b"\x80\x81"))
        self.assertTrue(any("failed to read file" in f["message"] for f in rep["findings"]))

    def test_24_cli_json_and_flags(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _clean(r)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MOD.main(["--repo-root", str(r), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["clean"])
            (r / "gpu/CMakeLists.txt").unlink()
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = MOD.main(["--root", str(r), "--json"])
            self.assertEqual(rc2, 1)


if __name__ == "__main__":
    unittest.main()
