# Teaching guide — What it does: Runs 24 unittest checks for the Wave 60 Wave 2 drift auditor.
# How it fits: Executed by ci_unittest.py and python3 -m unittest to verify zero false positives and single-mutation detection.
# What to read next: tools/check_wave60_probe_shim_settings_bbnet_ffi_errno_and_cli_tests.py and docs/wave60-runtime-probe-gpu-wave64-pgo-and-triage-docs-plan.md
#
# License: GPL-2.0-only
"""Unit tests for check_wave60_probe_shim_settings_bbnet_ffi_errno_and_cli_tests."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import check_wave60_probe_shim_settings_bbnet_ffi_errno_and_cli_tests as mod  # noqa: E402


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    """Create a minimal converged Wave 2 fixture tree with zero findings."""
    # #1014: src/probe.c intentionally absent (retired).
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        "use uncharted_core::sfo;\npub fn boot() { let _ = sfo::parse(&[]); }\n",
    )
    _write(
        root,
        "crates/runtime/src/lib.rs",
        "pub mod errno;\npub mod services;\n",
    )
    _write(
        root,
        "crates/runtime/src/services.rs",
        "pub fn load_exec() { let _ = std::env::var(\"BB_LOADEXEC_FILE\"); }\n"
        "pub fn invitation_term() { dialog_term(INVITATION) }\n",
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        "#pragma once\n/* Uncharted Universal runtime header */\n",
    )

    # #1000
    _write(
        root,
        "gpu/shim/bbport_settings.h",
        "#pragma once\nstruct BbSettings { int vblank_hz; };\n",
    )
    _write(
        root,
        "gpu/shim/bbport_settings.cpp",
        "static const int OutputWidths[] = {1280, 1600, 1920, 2560, 2880, 3200, 3840, 5120};\n",
    )
    _write(
        root,
        "tests/test_settings_roundtrip.cpp",
        "int main() { return 0; }\n",
    )

    # #963
    _write(
        root,
        "gpu/CMakeLists.txt",
        "option(BB_ONLINE \"Enable online\" OFF)\n"
        "add_executable(uncharted-run main.cpp)\n"
        "if(BB_ONLINE)\n"
        "  target_link_libraries(bbgpu PUBLIC bbnet)\n"
        "endif()\n"
        "add_library(atrac9 STATIC atrac9.c)\n",
    )
    _write(
        root,
        "gpu/shim/bbgpu.cpp",
        "void init() {\n"
        "#if defined(BB_ONLINE) && BB_ONLINE\n"
        "  bbnet_register();\n"
        "#endif\n"
        "}\n",
    )
    _write(root, "crates/runtime/build.rs", "fn main() {}\n")
    _write(root, "build.sh", "#!/usr/bin/env bash\nset -euo pipefail\n")

    # #959
    _write(root, "crates/runtime/src/trophy.rs", "pub fn init() {}\n")
    _write(root, "crates/runtime/src/pad/hooks.rs", "pub fn install() {}\n")
    _write(root, "crates/runtime/src/pad/host.rs", "pub fn poll() {}\n")
    _write(
        root,
        "crates/runtime/src/content.rs",
        "pub fn sceAppContentAddcontMount() {}\n"
        "pub fn sceAppContentAddcontEnqueueDownload() {}\n"
        "pub fn sceAppContentDownloadDataGetAvailableSpaceKb() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/abi/host.rs",
        "pub fn resolve_chain() {}\npub fn report_modules() {}\n",
    )

    # #953
    _write(
        root,
        "crates/runtime/src/errno.rs",
        "pub const SCE_ERROR_BASE: u32 = 0x8002_0000;\n"
        "pub fn errno_slot() -> *mut i32 { std::ptr::null_mut() }\n"
        "pub fn from_host(c: i32) -> i32 { os::errno_from_win32(c) }\n",
    )
    _write(root, "crates/runtime/src/file/guest.rs", "use crate::errno;\n")
    _write(root, "crates/runtime/src/file.rs", "use crate::errno;\n")
    _write(root, "crates/runtime/src/kernel.rs", "use crate::errno;\n")
    _write(root, "crates/runtime/src/sync.rs", "use crate::errno;\n")

    # #938
    _write(
        root,
        "crates/core/src/prepare.rs",
        "pub fn locate() { let _ = crate::setup::dump_folder(); }\n",
    )
    _write(
        root,
        "crates/core/src/setup.rs",
        "pub fn dump_folder() { let _ = std::env::var(\"BB_GAME_DIR_U1\"); }\n",
    )
    _write(root, "app/src/load.rs", "pub fn start() {}\n")
    _write(
        root,
        "android/apk/src/game.rs",
        "use uncharted_core::games;\npub fn id() {}\n",
    )
    _write(root, "crates/core/src/link.rs", "pub fn link() { let _ = PT_SCE_DYNLIBDATA; }\n")
    _write(root, "crates/core/src/patches.rs", "pub fn apply() {}\n")
    _write(root, "crates/core/src/dump.rs", "pub fn parse_self() { let _ = 0x800; }\n")

    # #932
    _write(root, "crates/cli/tests/common/mod.rs", "pub struct Fixture;\n")
    _write(root, "crates/cli/tests/cli.rs", "mod common;\nfn ok() {}\n")
    _write(root, "crates/cli/tests/hub_loopback.rs", "mod common;\nfn ok() {}\n")
    _write(root, "crates/cli/src/setup.rs", "pub fn run() {}\n")
    _write(root, "crates/cli/src/commands/tests.rs", "fn check_exit() { assert_eq!(0, 0); }\n")


class TestWave60Wave2Auditor(unittest.TestCase):
    """24-test contract and single-mutation regression suite for Wave 2."""

    def test_issues_order_finding_to_dict_and_clean_tree(self) -> None:
        self.assertEqual(mod.ISSUES, (1014, 1000, 963, 959, 953, 938, 932))
        finding = mod.Finding(issue=1014, severity="DRIFT", file="a.rs", message="msg")
        self.assertEqual(
            finding.to_dict(),
            {"issue": 1014, "severity": "DRIFT", "file": "a.rs", "message": "msg"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(mod.audit_root(root), [])

    def test_main_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], list(mod.ISSUES))
            self.assertEqual(payload["finding_count"], 0)
            self.assertEqual(payload["findings"], [])

            # Introduce one DRIFT finding.
            _write(root, "crates/runtime/src/lib.rs", "#![allow(unused_variables)]\n")
            buf_non_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_non_strict):
                rc_non_strict = mod.main(["--root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)
            self.assertGreaterEqual(json.loads(buf_non_strict.getvalue())["finding_count"], 1)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_main_cli_missing_files_emit_drift_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertGreater(payload["finding_count"], 0)
            self.assertTrue(
                all(f["severity"] == "DRIFT" and "missing required file:" in f["message"] for f in payload["findings"])
            )

    # --- Issue #1014 (3 tests) ---
    def test_1014_probe_c_duplicate_symbols_and_virtualalloc(self) -> None:
        cases = (
            ("sfo_value", "int sfo_value() { return 0; }\n", "sfo_value"),
            (
                "virtualalloc",
                "void install_guest_hooks() { #ifdef _WIN32\n VirtualAlloc(0, 0, 0, 0);\n #endif }\n",
                "VirtualAlloc",
            ),
        )
        for name, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "src/probe.c", content)
                findings = mod.check_issue_1014(root)
                self.assertTrue(any(f.issue == 1014 and kw in f.message for f in findings))

    def test_1014_entry_rs_deleted_script_and_bloodborne_leftovers(self) -> None:
        cases = (
            ("run_sh", "pub fn boot() { let _ = RestartPlan::RunSh; }\n", "RunSh"),
            ("bloodborne", 'pub fn title() { let _ = "Bloodborne"; }\n', "Bloodborne"),
            ("psf", r'pub fn sfo() { let _ = "\0PSF"; }' + "\n", "PSF"),
        )
        for name, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "crates/runtime/src/loader/entry.rs", content)
                findings = mod.check_issue_1014(root)
                self.assertTrue(any(f.issue == 1014 and kw in f.message for f in findings))

    def test_1014_lib_services_and_header_leftovers(self) -> None:
        cases = (
            ("lib_allow", "crates/runtime/src/lib.rs", "#![allow(unused_variables)]\n", "unused_variables"),
            ("lib_comment", "crates/runtime/src/lib.rs", "// no game loader yet\n", "no game loader yet"),
            (
                "svc_run_py",
                "crates/runtime/src/services.rs",
                '// BB_LOADEXEC_FILE: run.py sets it\npub fn invitation_term() { dialog_term(INVITATION) }\n',
                "run.py",
            ),
            (
                "hdr_bb",
                "crates/runtime/include/uncharted_runtime.h",
                "// Bloodborne sound flag\n",
                "Bloodborne sound flag",
            ),
        )
        for name, rel, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, rel, content)
                findings = mod.check_issue_1014(root)
                self.assertTrue(any(f.issue == 1014 and kw in f.message for f in findings))

    # --- Issue #1000 (3 tests) ---
    def test_1000_duplicate_profile_and_bbport_ini(self) -> None:
        cases = (
            ("detect_profile", "void DetectDeviceProfile() {}\n", "DetectDeviceProfile"),
            ("bbport_ini", 'const char* p = "bbport.ini";\n', "bbport.ini"),
            ("vblank_45", "if (vblank_hz == 45) {}\n", "vblank_hz == 45"),
        )
        for name, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "gpu/shim/bbport_settings.cpp", content)
                findings = mod.check_issue_1000(root)
                self.assertTrue(any(f.issue == 1000 and kw in f.message for f in findings))

    def test_1000_output_widths_table_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/shim/bbport_settings.cpp",
                "static const int OutputWidths[] = {1280, 1920, 2560, 3840};\n",
            )
            findings = mod.check_issue_1000(root)
            self.assertTrue(any(f.issue == 1000 and "OutputWidths" in f.message for f in findings))

    def test_1000_dead_bloodborne_symbols_and_roundtrip_test(self) -> None:
        cases = (
            ("effects", "gpu/shim/bbport_settings.h", "int Effects[4];\n", "Effects["),
            ("model_lod", "tests/test_settings_roundtrip.cpp", "assert(s.model_lod == 0);\n", "model_lod"),
            ("effect_count", "tests/test_settings_roundtrip.cpp", "assert(EffectCount == 0);\n", "EffectCount"),
        )
        for name, rel, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, rel, content)
                findings = mod.check_issue_1000(root)
                self.assertTrue(any(f.issue == 1000 and kw in f.message for f in findings))

    # --- Issue #963 (3 tests) ---
    def test_963_unconditional_bbnet_link_or_missing_option(self) -> None:
        with self.subTest(case="missing_option"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "gpu/CMakeLists.txt", "add_executable(uncharted-run main.cpp)\n")
            findings = mod.check_issue_963(root)
            self.assertTrue(any(f.issue == 963 and "option(BB_ONLINE" in f.message for f in findings))

        with self.subTest(case="unconditional_link"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                'option(BB_ONLINE "Enable" OFF)\ntarget_link_libraries(bbgpu PUBLIC bbnet)\n',
            )
            findings = mod.check_issue_963(root)
            self.assertTrue(any(f.issue == 963 and "target_link_libraries" in f.message for f in findings))

    def test_963_unconditional_bbnet_register_and_bb_probe(self) -> None:
        with self.subTest(case="bbnet_register"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "gpu/shim/bbgpu.cpp", "void init() { bbnet_register(); }\n")
            findings = mod.check_issue_963(root)
            self.assertTrue(any(f.issue == 963 and "bbnet_register" in f.message for f in findings))

        with self.subTest(case="bb_probe"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                'option(BB_ONLINE "Enable" OFF)\nadd_executable(bb-probe probe.cpp)\n',
            )
            findings = mod.check_issue_963(root)
            self.assertTrue(any(f.issue == 963 and "bb-probe" in f.message for f in findings))

    def test_963_three_way_duplicate_atrac9_and_stack_flags(self) -> None:
        with self.subTest(case="atrac9"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/runtime/build.rs", "fn main() { build_atrac9(); }\n")
            _write(root, "build.sh", "build_atrac9\n")
            findings = mod.check_issue_963(root)
            self.assertTrue(any(f.issue == 963 and "atrac9" in f.message for f in findings))

        with self.subTest(case="stack_flags"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                'option(BB_ONLINE "Enable" OFF)\n# --disable-high-entropy-va\n',
            )
            _write(root, "crates/runtime/build.rs", "fn main() { let _ = 16777216; }\n")
            _write(root, "build.sh", "echo --disable-high-entropy-va\n")
            findings = mod.check_issue_963(root)
            self.assertTrue(any(f.issue == 963 and "stack/ASLR" in f.message for f in findings))

    # --- Issue #959 (3 tests) ---
    def test_959_intracrate_extern_c_and_raw_callbacks(self) -> None:
        cases = (
            ("file_open", 'extern "C" { fn runtime_file_open(); }\n', "runtime_file_open"),
            ("savedata_pick", "pub fn pick() { runtime_savedata_pick(); }\n", "runtime_savedata_pick"),
            ("trophy_bind", "pub fn bind() { runtime_trophy_bind(); }\n", "runtime_trophy_bind"),
        )
        for name, content, kw in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "crates/runtime/src/trophy.rs", content)
                findings = mod.check_issue_959(root)
                self.assertTrue(any(f.issue == 959 and kw in f.message for f in findings))

    def test_959_app_content_split_and_invitation_term_single_line(self) -> None:
        with self.subTest(case="app_content_in_services"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "pub fn sceAppContentAddcontMount() {}\npub fn invitation_term() { dialog_term(INVITATION) }\n",
            )
            findings = mod.check_issue_959(root)
            self.assertTrue(any(f.issue == 959 and "sceAppContentAddcontMount" in f.message for f in findings))

        with self.subTest(case="invitation_term_no_delegate"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "pub fn invitation_term() { custom_term() }\n",
            )
            findings = mod.check_issue_959(root)
            self.assertTrue(any(f.issue == 959 and "invitation_term" in f.message for f in findings))

    def test_959_duplicated_resolve_chain_in_abi_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/abi/host.rs",
                "#[cfg(uncharted_loader)] pub fn resolve_chain() {}\n"
                "#[cfg(not(uncharted_loader))] pub fn resolve_chain() {}\n"
                "pub fn report_modules() {}\n",
            )
            findings = mod.check_issue_959(root)
            self.assertTrue(any(f.issue == 959 and "resolve_chain" in f.message for f in findings))

    # --- Issue #953 (3 tests) ---
    def test_953_missing_canonical_errno_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/runtime/src/errno.rs", "pub const EPERM: i32 = 1;\n")
            findings = mod.check_issue_953(root)
            self.assertTrue(any(f.issue == 953 and "errno_slot" in f.message for f in findings))

    def test_953_duplicate_thread_local_errno_and_private_extern(self) -> None:
        with self.subTest(case="thread_local"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/runtime/src/kernel.rs", "thread_local! { static ERRNO: i32 = 0; }\n")
            findings = mod.check_issue_953(root)
            self.assertTrue(any(f.issue == 953 and "thread_local" in f.message for f in findings))

        with self.subTest(case="private_extern"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/runtime/src/file/guest.rs", 'extern "C" { fn runtime_errno(); }\n')
            findings = mod.check_issue_953(root)
            self.assertTrue(any(f.issue == 953 and "runtime_errno" in f.message for f in findings))

    def test_953_duplicate_mod_errno_and_sce_base(self) -> None:
        with self.subTest(case="mod_errno"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/runtime/src/sync.rs", "mod errno;\n")
            findings = mod.check_issue_953(root)
            self.assertTrue(any(f.issue == 953 and "mod errno" in f.message for f in findings))

        with self.subTest(case="sce_base"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/runtime/src/file.rs", "const BASE: u32 = 0x8002_0000;\n")
            findings = mod.check_issue_953(root)
            self.assertTrue(any(f.issue == 953 and "0x8002_0000" in f.message for f in findings))

    # --- Issue #938 (3 tests) ---
    def test_938_duplicate_bb_game_dir_and_dump_dir(self) -> None:
        with self.subTest(case="bb_game_dir"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/core/src/prepare.rs", 'pub fn locate() { let _ = "BB_GAME_DIR_U1"; }\n')
            findings = mod.check_issue_938(root)
            self.assertTrue(any(f.issue == 938 and "BB_GAME_DIR_" in f.message for f in findings))

        with self.subTest(case="dump_dir"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "app/src/load.rs", "pub fn start(dump_dir: &str) {}\n")
            findings = mod.check_issue_938(root)
            self.assertTrue(any(f.issue == 938 and "dump_dir" in f.message for f in findings))

    def test_938_android_hardcoded_shipping_elf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "android/apk/src/game.rs", 'const E: &str = "big2-ps4_Shipping.elf";\n')
            findings = mod.check_issue_938(root)
            self.assertTrue(any(f.issue == 938 and "Shipping.elf" in f.message for f in findings))

    def test_938_duplicate_dynlib_eboot_segments_and_self_flag(self) -> None:
        with self.subTest(case="dynlib"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/core/src/prepare.rs", "const X: u32 = PT_SCE_DYNLIBDATA;\n")
            findings = mod.check_issue_938(root)
            self.assertTrue(any(f.issue == 938 and "PT_SCE_DYNLIBDATA" in f.message for f in findings))

        with self.subTest(case="eboot_segments"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/core/src/patches.rs", "pub fn eboot_segments() { let _ = EBOOT_BASE; }\n")
            findings = mod.check_issue_938(root)
            self.assertTrue(any(f.issue == 938 and "eboot_segments" in f.message for f in findings))

        with self.subTest(case="self_flag"), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/core/src/prepare.rs", "pub fn self_flags() { let _ = 0x800; }\n")
            findings = mod.check_issue_938(root)
            self.assertTrue(any(f.issue == 938 and "0x800" in f.message for f in findings))

    # --- Issue #932 (3 tests) ---
    def test_932_missing_mod_common_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "crates/cli/tests/cli.rs", "fn ok() {}\n")
            findings = mod.check_issue_932(root)
            self.assertTrue(any(f.issue == 932 and "mod common;" in f.message for f in findings))

    def test_932_duplicate_tempdir_struct(self) -> None:
        for rel in ("crates/cli/tests/cli.rs", "crates/cli/tests/hub_loopback.rs", "crates/cli/src/setup.rs"):
            with self.subTest(file=rel), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                extra = "mod common;\n" if rel.startswith("crates/cli/tests/") else ""
                _write(root, rel, extra + "struct TempDir { path: String }\n")
                findings = mod.check_issue_932(root)
                self.assertTrue(any(f.issue == 932 and "TempDir/Temp" in f.message for f in findings))

    def test_932_stub_era_not_built_exit_code_3(self) -> None:
        cases = (
            ("pipe_3", "assert!(matches!(code, 1 | 3));\n"),
            ("not_built_or", "assert!(code == NOT_BUILT || code == 0);\n"),
        )
        for name, content in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _build_clean_tree(root)
                _write(root, "crates/cli/src/commands/tests.rs", content)
                findings = mod.check_issue_932(root)
                self.assertTrue(any(f.issue == 932 and "NOT_BUILT" in f.message for f in findings))


if __name__ == "__main__":
    unittest.main()
