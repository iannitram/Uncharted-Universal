# Teaching guide — What it does: Verifies Wave 56 Wave 2 static auditor for runtime ERRNO TLS, intra-crate FFI, src/probe.c, bbport_settings, BB_ONLINE, pad SAFETY comments, and std::os portability.
# How it fits: Pure stdlib unittest suite for tools/check_wave56_runtime_errno_ffi_probe_and_shim_settings.py under GPL-2.0-only with zero external process calls.
# What to read next: tools/check_wave56_runtime_errno_ffi_probe_and_shim_settings.py and docs/wave56-runtime-convergence-and-gpu-wave64-pgo-plan.md.
"""Unit tests for Wave 56 Wave 2 auditor (issues #953, #959, #1014, #1000, #963, #829, #827)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave56_runtime_errno_ffi_probe_and_shim_settings.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave56-runtime-convergence-and-gpu-wave64-pgo-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_FORBIDDEN_TITLE_RE = re.compile("CUSA" + r"\d{5}")
_FORBIDDEN_DVDROOT = "dvdroot" + "_ps4"
_FORBIDDEN_PROC = "sub" + "process"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave56_runtime_errno_ffi_probe_and_shim_settings",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


def _populate_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/kernel.rs",
        "pub fn errno_slot() -> *mut i32 { std::ptr::null_mut() }\n"
        "pub fn sce_errno(e: i32) -> i32 { 0x8002_0000 | e }\n",
    )
    _write(root, "crates/runtime/src/file.rs", "use crate::kernel::sce_errno;\n")
    _write(root, "crates/runtime/src/file/guest.rs", "use crate::kernel::errno_slot;\n")
    _write(root, "crates/runtime/src/sync.rs", "use crate::kernel::sce_errno;\n")
    _write(
        root,
        "crates/runtime/src/services.rs",
        "pub fn invitation_term() -> i32 { dialog_term(INVITATION) }\n",
    )
    _write(
        root,
        "crates/runtime/src/content.rs",
        "pub fn sceAppContentAddcontMount() {}\n"
        "pub fn sceAppContentAddcontEnqueueDownload() {}\n"
        "pub fn sceAppContentDownloadDataGetAvailableSpaceKb() {}\n",
    )
    _write(root, "crates/runtime/src/trophy.rs", "pub fn trophy_init() {}\n")
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "pub fn read_pad(p: *const u8) -> u8 {\n"
        "    // SAFETY: caller guarantees p is valid and initialized for 1 byte.\n"
        "    unsafe { *p }\n"
        "}\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "pub fn on_frame(p: *mut u32) {\n"
        "    // SAFETY: frame hook guarantees aligned writable u32 pointer.\n"
        "    unsafe { *p = 0; }\n"
        "}\n",
    )
    _write(root, "crates/runtime/src/pad/host.rs", "pub fn host_pad() {}\n")
    _write(
        root,
        "crates/runtime/src/abi/host.rs",
        "pub const MODULE_DESCRIPTORS: &[&str] = &[];\n"
        "pub fn resolve_chain() {}\n"
        "pub fn report_modules() {}\n",
    )
    _write(root, "crates/runtime/src/loader/entry.rs", "pub fn run_entry() {}\n")
    _write(root, "crates/runtime/src/lib.rs", "pub mod kernel;\n")
    _write(
        root,
        "gpu/shim/bbport_settings.h",
        "constexpr int OutputWidths[8] = {1280,1600,1920,2560,2880,3200,3840,5120};\n",
    )
    _write(
        root,
        "gpu/shim/bbport_settings.cpp",
        "// Persists to settings.json\n",
    )
    _write(root, "tests/test_settings_roundtrip.cpp", "int main() { return 0; }\n")
    _write(
        root,
        "gpu/CMakeLists.txt",
        "option(BB_ONLINE \"Enable online play\" OFF)\n"
        "if(BB_ONLINE)\n"
        "  # OpenSSL protobuf miniupnpc\n"
        "endif()\n",
    )
    _write(root, "build.sh", "#!/usr/bin/env bash\n")
    _write(root, "crates/runtime/build.rs", "fn main() {}\n")
    _write(root, "crates/runtime/src/file/tests.rs", "#[test] fn ok() {}\n")
    _write(root, "crates/recomp/src/guard.rs", "pub fn check_guard() {}\n")


class TestWave56RuntimeConvergenceChecker(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(argv)
        return rc, buf.getvalue()

    def test_metadata_and_hygiene(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 56)
        self.assertEqual(self.mod.ISSUES, [953, 959, 1014, 1000, 963, 829, 827])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)
        for path in (CHECKER_PATH, Path(__file__), PLAN_DOC_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
            self.assertIsNone(_FORBIDDEN_TITLE_RE.search(text))
            self.assertNotIn(_FORBIDDEN_DVDROOT, text)
        for path in (CHECKER_PATH, Path(__file__)):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(_FORBIDDEN_PROC, text)
            lines = text.splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))

    def test_live_repo_non_strict_report_exits_zero(self) -> None:
        self.assertTrue(CHECKER_PATH.is_file())
        self.assertTrue(PLAN_DOC_PATH.is_file())
        rc, out = self._run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["wave"], 56)
        self.assertEqual(payload["issues"], [953, 959, 1014, 1000, 963, 829, 827])

    def test_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            rc, out = self._run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["total_findings"], 0)

    def test_empty_repo_non_strict_exits_zero_and_strict_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc_non_strict, out = self._run_cli(["--repo-root", tmp, "--json"])
            self.assertEqual(rc_non_strict, 0)
            self.assertFalse(json.loads(out)["passed"])
            rc_strict, _ = self._run_cli(["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_errno_duplicate_tls_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/file/guest.rs", "thread_local! { static ERRNO: i32 = 0; }\n")
            res = self.mod.audit_errno_tls_and_tables(root)
            self.assertFalse(res["ok"])
            self.assertIn("ERRNO_DUPLICATE_TLS_SLOT", _codes(res))

    def test_errno_duplicated_mapping_table_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/sync.rs", "fn map_e(e: i32) -> i32 { 0x8002_0000 | e }\n")
            res = self.mod.audit_errno_tls_and_tables(root)
            self.assertFalse(res["ok"])
            self.assertIn("ERRNO_DUPLICATED_MAPPING_TABLE", _codes(res))

    def test_errno_delegating_to_kernel_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/file/guest.rs",
                "pub fn runtime_errno() -> *mut i32 { crate::kernel::errno_slot() }\n",
            )
            res = self.mod.audit_errno_tls_and_tables(root)
            self.assertTrue(res["ok"])

    def test_ffi_playgo_and_ndgi_cfg_stubs_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "#[cfg(not(uncharted_loader))]\nfn playgo_chunk_count() -> u32 { 0 }\n"
                "pub fn invitation_term() -> i32 { dialog_term(INVITATION) }\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/hooks.rs",
                "#[cfg(not(uncharted_loader))]\nfn runtime_ndgi_set() {}\n",
            )
            res = self.mod.audit_intra_crate_ffi_and_modules(root)
            self.assertFalse(res["ok"])
            codes = _codes(res)
            self.assertIn("FFI_PLAYGO_CFG_STUB", codes)
            self.assertIn("FFI_NDGI_SET_CFG_STUB", codes)

    def test_ffi_appcontent_and_invitation_term_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "pub fn sceAppContentAddcontMount() {}\n"
                "pub fn invitation_term() -> i32 { STATE = 0; 0 }\n",
            )
            res = self.mod.audit_intra_crate_ffi_and_modules(root)
            codes = _codes(res)
            self.assertIn("FFI_APPCONTENT_IN_SERVICES", codes)
            self.assertIn("FFI_INVITATION_TERM_UNGUARDED", codes)

    def test_ffi_savedata_trophy_benchmark_and_module_table_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                'extern "C" { fn runtime_savedata_pick(); }\n'
                "pub fn invitation_term() -> i32 { dialog_term(INVITATION) }\n",
            )
            _write(root, "crates/runtime/src/trophy.rs", "type UserDirFn = fn() -> i32;\n")
            _write(root, "crates/runtime/src/pad/host.rs", 'extern "C" { fn uncharted_benchmark_pad(); }\n')
            _write(
                root,
                "crates/runtime/src/abi/host.rs",
                "pub fn resolve_chain() {}\npub fn report_modules() {}\n",
            )
            res = self.mod.audit_intra_crate_ffi_and_modules(root)
            codes = _codes(res)
            self.assertIn("FFI_SAVEDATA_PICK_EXTERN", codes)
            self.assertIn("FFI_TROPHY_USERDIRFN", codes)
            self.assertIn("FFI_BENCHMARK_PAD_EXTERN", codes)
            self.assertIn("FFI_DUPLICATED_MODULE_TABLES", codes)

    def test_probe_c_duplication_and_scanners_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "src/probe.c",
                "void sfo_value() {}\n"
                "void apply_patches() {}\n"
                "void find_masked() {}\n"
                "void find_pattern() {}\n"
                "void install_guest_hooks() { VirtualAlloc(0, 4096, 0, 0); }\n",
            )
            res = self.mod.audit_probe_and_leftovers(root)
            codes = _codes(res)
            self.assertIn("PROBE_DUPLICATED_HELPER", codes)
            self.assertIn("PROBE_OVERLAPPING_SCANNERS", codes)
            self.assertIn("PROBE_INLINE_VIRTUALALLOC", codes)

    def test_probe_rust_leftovers_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                'let p = RestartPlan::RunSh; let t = "Bloodborne";\n',
            )
            _write(root, "crates/runtime/src/lib.rs", "#![allow(unused_variables)]\n")
            _write(root, "crates/runtime/src/services.rs", "// run.py sets it\n")
            res = self.mod.audit_probe_and_leftovers(root)
            codes = _codes(res)
            self.assertIn("PROBE_RESTART_RUN_SH", codes)
            self.assertIn("PROBE_BLOODBORNE_FALLBACK", codes)
            self.assertIn("PROBE_CRATE_ALLOW_UNUSED", codes)
            self.assertIn("PROBE_STALE_RUN_PY_COMMENT", codes)

    def test_shim_settings_drift_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_settings.h",
                "int OutputWidths[4] = {};\n"
                "enum { StereoAnaglyph = 4 };\n"
                "int model_lod;\n",
            )
            _write(
                root,
                "gpu/shim/bbport_settings.cpp",
                'if (vblank_hz == 45) {} // bbport.ini\n'
                'const char* Effects[] = {"cheat_no_death"};\n',
            )
            res = self.mod.audit_shim_settings(root)
            codes = _codes(res)
            self.assertIn("SHIM_OUTPUT_WIDTHS_TRUNCATED", codes)
            self.assertIn("SHIM_VBLANK_45_DRIFT", codes)
            self.assertIn("SHIM_STEREO_ANAGLYPH_MISMATCH", codes)
            self.assertIn("SHIM_BBPORT_INI_PERSISTENCE", codes)
            self.assertIn("SHIM_DEAD_BLOODBORNE_EFFECTS", codes)
            self.assertIn("SHIM_DEAD_MODEL_LOD", codes)

    def test_cmake_bbnet_ungated_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "find_package(OpenSSL REQUIRED)\nbbnet_register()\n",
            )
            res = self.mod.audit_cmake_bbonline_and_atrac9(root)
            self.assertIn("CMAKE_BBNET_UNGATED", _codes(res))

    def test_cmake_duplicate_windows_targets_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "option(BB_ONLINE \"online\" OFF)\n"
                "if(BB_ONLINE)\nendif()\n"
                "add_executable(bb-probe a.c)\n"
                "add_executable(uncharted-run a.c)\n"
                "target_link_options(bb-probe PRIVATE --disable-high-entropy-va -Wl,--stack,16777216)\n",
            )
            res = self.mod.audit_cmake_bbonline_and_atrac9(root)
            self.assertIn("CMAKE_DUPLICATE_WINDOWS_TARGETS", _codes(res))

    def test_cmake_atrac9_three_way_duplication_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "gpu/CMakeLists.txt", "option(BB_ONLINE \"\" OFF)\nif(BB_ONLINE)\nendif()\nset(S LibAtrac9/src/decoder.c)\n")
            _write(root, "build.sh", "cc LibAtrac9/src/decoder.c\n")
            _write(root, "crates/runtime/build.rs", 'let f = "LibAtrac9/src/decoder.c";\n')
            res = self.mod.audit_cmake_bbonline_and_atrac9(root)
            self.assertIn("CMAKE_ATRAC9_3WAY_DUP", _codes(res))

    def test_pad_missing_safety_comment_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/pad/u2sniper.rs",
                "pub fn on_frame(p: *mut u32) {\n"
                "    unsafe { *p = 1; }\n"
                "}\n",
            )
            res = self.mod.audit_pad_safety_comments(root)
            self.assertFalse(res["ok"])
            self.assertEqual(res["details"]["missing_safety_count"], 1)
            self.assertIn("PAD_UNSAFE_MISSING_SAFETY", _codes(res))

    def test_pad_safety_comment_within_three_lines_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/pad/u2sniper.rs",
                "pub fn on_frame(p: *mut u32) {\n"
                "    // SAFETY: pointer is aligned and live for frame duration.\n"
                "    // Additional note line 2.\n"
                "    unsafe { *p = 1; }\n"
                "}\n",
            )
            res = self.mod.audit_pad_safety_comments(root)
            self.assertTrue(res["ok"])

    def test_std_os_usage_outside_boundary_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/file.rs", "use std::os::unix::fs::MetadataExt;\n")
            _write(root, "crates/recomp/src/guard.rs", "use std::os::windows::ffi::OsStrExt;\n")
            res = self.mod.audit_std_os_boundary(root)
            self.assertFalse(res["ok"])
            self.assertEqual(res["finding_count"], 2)
            self.assertIn("STD_OS_OUTSIDE_BOUNDARY", _codes(res))

    def test_std_os_in_comment_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/trophy.rs", "// avoid std::os::fd here\n")
            res = self.mod.audit_std_os_boundary(root)
            self.assertTrue(res["ok"])

    def test_strict_cli_fails_when_any_check_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(root, "crates/runtime/src/lib.rs", "#![allow(unused_variables)]\n")
            rc, out = self._run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(out)
            self.assertFalse(payload["passed"])
            self.assertGreaterEqual(payload["total_findings"], 1)


if __name__ == "__main__":
    unittest.main()
