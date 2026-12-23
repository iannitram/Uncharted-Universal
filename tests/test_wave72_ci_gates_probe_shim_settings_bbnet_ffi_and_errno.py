# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for Wave 72 Wave 3 static auditor (#913..#938).
# How it fits: Executed by unittest / ci_unittest.py; imports tools/check_wave72_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py.
# What to read next: tools/check_wave72_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py.

from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

_STAGE = Path(__file__).resolve().parents[1]
_REPO = Path(os.environ.get("UNCHARTED_TEST_REPO_ROOT", str(_STAGE))).resolve()
_SPEC = importlib.util.spec_from_file_location("check_wave72_w3", _STAGE / "tools/check_wave72_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py")
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _w(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _fx(root: Path) -> None:
    _w(root, "tools/ci_unittest.py", "CONCRETE_PLATFORMS resolve_expected_skips linux windows macos\n")
    _w(root, "tools/expected-test-skips.json", json.dumps({"linux": [], "windows": [], "macos": []}))
    _w(root, "tools/check_no_game_data.sh", ".zip .tar.gz .tgz 4f153d1d 7f434e54\n")
    _w(root, "crates/runtime/src/loader.rs", "\n".join(f"pub mod {m};" for m in ("cli", "entry", "fault", "hooks", "image", "patches")))
    _w(root, "crates/runtime/c/uncharted_run_main.c", "UnchartedRunHooks\n")
    for n in ("entry.rs", "image.rs", "patches.rs"):
        _w(root, f"crates/runtime/src/loader/{n}", "// ok\n")
    _w(root, "gpu/shim/bbport_settings.h", "enum Upscaler enum Preset enum FrameGen enum DeviceProfile struct Values\n")
    _w(root, "gpu/shim/bbport_settings.cpp", 'std::getenv("BB_CONFIG");\n')
    _w(root, "gpu/bbnet/bbnet_glue.cpp", 'extern "C" void bbnet_configure() {}\nextern "C" void bbnet_register() {}\n')
    _w(root, "gpu/CMakeLists.txt", "bbnet/bbnet_glue.cpp bbport_settings.cpp\nLibAtrac9/C/src/*.c\nadd_library(atrac9 STATIC x)\n")
    _w(root, "crates/runtime/src/services.rs",
       'BB_ONLINE pub fn online_symbol() "sceNet" "sceNp" "sceNpTrophy" "sceNpCommerce"\n'
       "static NET_ERRNO: AtomicI32 = AtomicI32::new(0); sceNetErrnoLoc\n"
       "crate::savedata::runtime_savedata_pick crate::file::ffi\n"
       "sceAppContentAddcontMount sceAppContentAddcontEnqueueDownload sceAppContentDownloadDataGetAvailableSpaceKb\n")
    _w(root, "crates/runtime/src/savedata.rs", "// ok\n")
    _w(root, "crates/runtime/src/file.rs", "// ok\n")
    _w(root, "crates/runtime/src/kernel.rs", "static GUEST_ERRNO: i32 = 0;\n")
    _w(root, "crates/runtime/src/file/guest.rs", "fn runtime_errno() static ERRNO: i32 = 0;\n")
    _w(root, "crates/core/src/dump.rs", "PS4_SELF_MAGIC\n")
    _w(root, "crates/core/src/prepare.rs", "pub const BOOT_MAGIC: u8 = 0; pub struct Image {} pub fn load_image() {}\n")
    _w(root, "crates/core/src/link.rs", "use crate::prepare::{load_image, ProgramHeader, BOOT_MAGIC, MAX_IMAGE_BYTES};\n")
    _w(root, "crates/core/src/patches.rs", "// ok\n")
    _w(root, "crates/recomp/src/lib.rs", "// ok\n")
    _w(root, "crates/recomp/src/pipeline.rs", "use uncharted_core::link::RecompInputs;\n")


class TestWave72Wave3(unittest.TestCase):
    def _mut(self, fn, rel: str, text: str) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _fx(r)
            _w(r, rel, text)
            return fn(r)

    def test_live_repo_clean(self) -> None:
        rep = _MOD.run_audit(_REPO)
        self.assertTrue(rep["clean"], rep)
        self.assertEqual((rep["error_count"], rep["warning_count"]), (0, 0))

    def test_cli_strict_json_live(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = _MOD.main(["--repo-root", str(_REPO), "--strict", "--json"])
        self.assertEqual(rc, 0)
        d = json.loads(buf.getvalue())
        self.assertEqual((d["wave"], d["track"], len(d["results"])), (72, "wave3-neon", 7))
        self.assertEqual(d["issues"], [913, 1014, 1000, 963, 959, 953, 938])

    def test_cli_text_live(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = _MOD.main(["--repo-root", str(_REPO)])
        self.assertEqual(rc, 0)
        self.assertIn("Summary: clean=True", buf.getvalue())

    def test_cli_missing_root_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _MOD.main(["--repo-root", td, "--json"])
            self.assertEqual(rc, 1)
            self.assertFalse(json.loads(buf.getvalue())["clean"])

    def test_schema_keys(self) -> None:
        for item in _MOD.run_audit(_REPO)["results"]:
            for k in ("issue", "status", "errors", "warnings", "error_count", "warning_count", "notes"):
                self.assertIn(k, item)

    def test_fixture_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _fx(Path(td))
            self.assertTrue(_MOD.run_audit(Path(td))["clean"])

    def test_913_invalid_skips_json(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_913, "tools/expected-test-skips.json", "{bad")["status"], "failed")

    def test_913_missing_os_keys(self) -> None:
        self.assertGreaterEqual(self._mut(_MOD.check_issue_913, "tools/expected-test-skips.json", '{"linux": []}')["error_count"], 2)

    def test_913_missing_archive_check(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_913, "tools/check_no_game_data.sh", "#!/bin/sh\n")["status"], "failed")

    def test_1014_missing_loader_submod(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_1014, "crates/runtime/src/loader.rs", "pub mod cli;\n")["status"], "failed")

    def test_1014_allow_unused_variables_fails(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_1014, "crates/runtime/src/loader/entry.rs", "#![allow(unused_variables)]\n")["status"], "failed")

    def test_1014_probe_c_note_not_error(self) -> None:
        r = self._mut(_MOD.check_issue_1014, "src/probe.c", "int main(){return 0;}\n")
        self.assertEqual(r["status"], "ok")
        self.assertTrue(any("probe.c" in n for n in r["notes"]))

    def test_1000_missing_values_struct(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_1000, "gpu/shim/bbport_settings.h", "enum Upscaler;\n")["status"], "failed")

    def test_1000_destructive_ini(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_1000, "gpu/shim/bbport_settings.cpp", "BB_CONFIG truncate bbport.ini\n")["status"], "failed")

    def test_1000_missing_bbnet_register(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_1000, "gpu/bbnet/bbnet_glue.cpp", 'extern "C" void bbnet_configure(){}\n')["status"], "failed")

    def test_963_duplicate_atrac9(self) -> None:
        txt = "add_library(atrac9 STATIC a)\nadd_library(atrac9 STATIC b)\nLibAtrac9/C/src/*.c\n"
        self.assertEqual(self._mut(_MOD.check_issue_963, "gpu/CMakeLists.txt", txt)["status"], "failed")

    def test_963_missing_online_symbol(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_963, "crates/runtime/src/services.rs", "//")["status"], "failed")

    def test_959_missing_appcontent(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_959, "crates/runtime/src/services.rs", "crate::savedata::runtime_savedata_pick crate::file::ffi")["status"], "failed")

    def test_959_missing_savedata_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _fx(r)
            (r / "crates/runtime/src/savedata.rs").unlink()
            self.assertEqual(_MOD.check_issue_959(r)["status"], "failed")

    def test_953_missing_guest_errno(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_953, "crates/runtime/src/kernel.rs", "//")["status"], "failed")

    def test_953_missing_net_errno(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_953, "crates/runtime/src/services.rs", "//")["status"], "failed")

    def test_938_missing_link_reuse(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_938, "crates/core/src/link.rs", "//")["status"], "failed")

    def test_938_duplicate_self_magic(self) -> None:
        txt = "use uncharted_core::link::RecompInputs;\nconst M:[u8;4]=[0x4f, 0x15, 0x3d, 0x1d];\n"
        self.assertEqual(self._mut(_MOD.check_issue_938, "crates/recomp/src/pipeline.rs", txt)["status"], "failed")

    def test_938_missing_dump_magic(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_938, "crates/core/src/dump.rs", "//")["status"], "failed")


if __name__ == "__main__":
    unittest.main()
