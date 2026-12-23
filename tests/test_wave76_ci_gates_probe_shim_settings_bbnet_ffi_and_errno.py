# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for Wave 76 Wave 3 auditor (issues 913, 1014, 1000, 963, 959, 953, 938).
# How it fits: Loads tools/check_wave76_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py via importlib with sys.modules registration first.
# What to read next: tools/check_wave76_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/check_wave76_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py"
spec = importlib.util.spec_from_file_location("check_wave76_w3", TOOL)
assert spec and spec.loader
MOD = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = MOD
spec.loader.exec_module(MOD)


def _w(base: Path, rel: str, text: str) -> None:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _seed(base: Path) -> None:
    _w(base, "tools/ci_unittest.py", "CONCRETE_PLATFORMS resolve_expected_skips linux windows macos")
    _w(base, "tools/expected-test-skips.json", json.dumps({"linux": [], "windows": [], "macos": []}))
    _w(base, "tools/check_no_game_data.sh", ".zip .tar.gz 4f153d1d 7f434e54")
    _w(base, "crates/runtime/src/loader.rs", " ".join(f"pub mod {m};" for m in ("cli", "entry", "fault", "hooks", "image", "patches")))
    _w(base, "crates/runtime/c/uncharted_run_main.c", "UnchartedRunHooks")
    _w(base, "crates/runtime/src/loader/entry.rs", "pub fn bbgpu_init() {}")
    _w(base, "src/probe.c", "int main(void){return 0;}")
    _w(base, "gpu/shim/bbport_settings.h", "Upscaler Preset FrameGen DeviceProfile struct Values")
    _w(base, "gpu/shim/bbport_settings.cpp", 'std::getenv("BB_CONFIG")')
    _w(base, "gpu/bbnet/bbnet_glue.cpp", "bbnet_configure bbnet_register")
    _w(base, "gpu/CMakeLists.txt", "bbnet/bbnet_glue.cpp bbport_settings.cpp\nadd_library(atrac9 STATIC LibAtrac9/C/src/*.c)")
    _w(base, "crates/runtime/src/services.rs", "online_symbol BB_ONLINE crate::savedata::runtime_savedata_pick crate::file::ffi sceAppContentAddcontMount sceAppContentAddcontEnqueueDownload sceAppContentDownloadDataGetAvailableSpaceKb NET_ERRNO sceNetErrnoLoc")
    _w(base, "crates/runtime/src/savedata.rs", "runtime_savedata_pick")
    _w(base, "crates/runtime/src/file.rs", "pub mod ffi {}")
    _w(base, "crates/runtime/src/kernel.rs", "GUEST_ERRNO")
    _w(base, "crates/runtime/src/file/guest.rs", "runtime_errno() ERRNO")
    _w(base, "crates/core/src/dump.rs", "PS4_SELF_MAGIC")
    _w(base, "crates/core/src/prepare.rs", "BOOT_MAGIC Image load_image")
    _w(base, "crates/core/src/link.rs", "crate::prepare")
    _w(base, "crates/recomp/src/pipeline.rs", "uncharted_core::link::RecompInputs")


class Wave76Wave3Tests(unittest.TestCase):
    def _repo(self) -> Path:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        b = Path(td.name)
        _seed(b)
        return b

    def test_clean_repo_passes(self) -> None:
        r = MOD.audit_repo(self._repo())
        self.assertTrue(r["ok"] and r["clean"])
        self.assertEqual((r["total_findings"], r["error_count"], r["warning_count"]), (0, 0, 0))

    def test_api_contract_and_alias(self) -> None:
        self.assertEqual((MOD.WAVE, MOD.ISSUES), (76, (913, 1014, 1000, 963, 959, 953, 938)))
        self.assertIs(MOD.run_audit, MOD.audit_repo)
        r = MOD.run_audit(self._repo())
        self.assertEqual(set(r["by_issue"]), {str(i) for i in MOD.ISSUES})

    def test_cli_json_and_strict_flags(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(self._repo()), "--json", "--strict"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["clean"])

    def test_cli_root_alias_failure(self) -> None:
        b = self._repo()
        (b / "src/probe.c").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(b)])
        self.assertEqual(rc, 1)
        self.assertIn("#1014", buf.getvalue())

    def test_913_ci_unittest_missing_token(self) -> None:
        b = self._repo()
        _w(b, "tools/ci_unittest.py", "pass")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["913"], 5)

    def test_913_expected_skips_invalid_json(self) -> None:
        b = self._repo()
        _w(b, "tools/expected-test-skips.json", "{bad")
        r = MOD.audit_repo(b)
        self.assertTrue(any(x["issue"] == 913 and "invalid JSON" in x["message"] for x in r["findings"]))

    def test_913_expected_skips_wrong_structure(self) -> None:
        b = self._repo()
        _w(b, "tools/expected-test-skips.json", json.dumps({"linux": "x", "windows": []}))
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["913"], 2)

    def test_913_no_game_data_missing_token(self) -> None:
        b = self._repo()
        _w(b, "tools/check_no_game_data.sh", "echo ok")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["913"], 4)

    def test_1014_loader_rs_missing_pub_mod(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/src/loader.rs", "pub mod cli;")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1014"], 5)

    def test_1014_uncharted_run_main_missing_hooks(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/c/uncharted_run_main.c", "int main(){}")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1014"], 1)

    def test_1014_entry_rs_forbids_allow_unused_variables(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/src/loader/entry.rs", "#![allow(unused_variables)]\npub fn bbgpu_init(){}")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1014"], 1)

    def test_1014_missing_or_empty_probe_c(self) -> None:
        b = self._repo()
        _w(b, "src/probe.c", "  \n")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1014"], 1)

    def test_1000_settings_header_missing_token(self) -> None:
        b = self._repo()
        _w(b, "gpu/shim/bbport_settings.h", "struct Values")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1000"], 4)

    def test_1000_settings_cpp_missing_bb_config_or_has_trunc(self) -> None:
        b = self._repo()
        _w(b, "gpu/shim/bbport_settings.cpp", "std::ios::trunc")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1000"], 2)

    def test_1000_bbnet_glue_missing_symbol(self) -> None:
        b = self._repo()
        _w(b, "gpu/bbnet/bbnet_glue.cpp", "//")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1000"], 2)

    def test_1000_cmake_missing_sources(self) -> None:
        b = self._repo()
        _w(b, "gpu/CMakeLists.txt", "add_library(atrac9 STATIC LibAtrac9/C/src/*.c)")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["1000"], 2)

    def test_963_services_missing_online_tokens(self) -> None:
        b = self._repo()
        p = b / "crates/runtime/src/services.rs"
        p.write_text(p.read_text(encoding="utf-8").replace("online_symbol", "x").replace("BB_ONLINE", "y"), encoding="utf-8")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["963"], 2)

    def test_963_cmake_atrac9_duplicate_or_missing_glob(self) -> None:
        b = self._repo()
        _w(b, "gpu/CMakeLists.txt", "bbnet/bbnet_glue.cpp bbport_settings.cpp\nadd_library(atrac9 STATIC a)\nadd_library(atrac9 STATIC b)")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["963"], 2)

    def test_959_services_savedata_file_invariants(self) -> None:
        b = self._repo()
        (b / "crates/runtime/src/file.rs").unlink()
        p = b / "crates/runtime/src/services.rs"
        p.write_text(p.read_text(encoding="utf-8").replace("sceAppContentAddcontMount", "x"), encoding="utf-8")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["959"], 2)

    def test_953_errno_invariants(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/src/kernel.rs", "//")
        _w(b, "crates/runtime/src/file/guest.rs", "//")
        p = b / "crates/runtime/src/services.rs"
        p.write_text(p.read_text(encoding="utf-8").replace("NET_ERRNO", "x").replace("sceNetErrnoLoc", "y"), encoding="utf-8")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["953"], 5)

    def test_938_dump_and_prepare_invariants(self) -> None:
        b = self._repo()
        _w(b, "crates/core/src/dump.rs", "//")
        _w(b, "crates/core/src/prepare.rs", "//")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["938"], 4)

    def test_938_link_and_pipeline_missing_required(self) -> None:
        b = self._repo()
        _w(b, "crates/core/src/link.rs", "//")
        _w(b, "crates/recomp/src/pipeline.rs", "//")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["938"], 2)

    def test_938_pipeline_forbids_legacy_hashes(self) -> None:
        b = self._repo()
        _w(b, "crates/recomp/src/pipeline.rs", "uncharted_core::link::RecompInputs 0x1d3d154f 4f153d1d")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["938"], 2)

    def test_unreadable_utf8_file_emits_error(self) -> None:
        b = self._repo()
        (b / "src/probe.c").write_bytes(b"\xff\xfe")
        r = MOD.audit_repo(b)
        self.assertTrue(any(x["issue"] == 1014 and "cannot read file" in x["message"] for x in r["findings"]))


if __name__ == "__main__":
    unittest.main()
