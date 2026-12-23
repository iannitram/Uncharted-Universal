# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave64_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "check_wave64_ci_gates_probe_shim_settings_bbnet_ffi_and_errno",
    _AUDITOR_PATH,
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(
        root,
        "tools/ci_unittest.py",
        'PLATFORMS = ("linux", "windows", "macos")\n# --platform\n',
    )
    _write(
        root,
        "tools/expected-test-skips.json",
        json.dumps({"linux": [], "windows": [], "macos": []}),
    )
    _write(
        root,
        "tools/check_no_game_data.sh",
        '#!/usr/bin/env bash\n# Inspects .zip and .tar.gz archives\n',
    )
    _write(
        root,
        ".github/workflows/build.yml",
        "\n".join(
            [
                "steps:",
                "  - run: bash tools/check_no_game_data.sh uncharted-windows.zip",
                "  - run: bash tools/check_no_game_data.sh uncharted-linux.tar.gz",
                "  - run: bash tools/check_no_game_data.sh uncharted-macos.zip",
            ]
        ),
    )
    _write(root, "crates/runtime/src/loader/entry.rs", "pub fn enter() {}\n")
    _write(root, "crates/runtime/src/lib.rs", "pub mod loader;\n")
    _write(root, "crates/runtime/src/services.rs", "fn invitation_term() { dialog_term(); }\n")
    _write(root, "crates/runtime/src/content.rs", "pub fn sceAppContentInitialize() {}\n")
    _write(root, "crates/runtime/src/abi/host.rs", "pub fn resolve_chain() {}\npub fn report_modules() {}\n")
    _write(
        root,
        "crates/runtime/src/kernel.rs",
        "thread_local! { pub static ERRNO: i32 = 0; }\npub const ORBIS_KERNEL_ERROR_BASE: u32 = 0x8002_0000;\n",
    )
    _write(root, "crates/runtime/src/file/guest.rs", "use crate::kernel::errno_slot;\n")
    _write(root, "crates/runtime/src/file.rs", "use crate::kernel::ORBIS_KERNEL_ERROR_BASE;\n")
    _write(root, "crates/runtime/src/sync.rs", "use crate::kernel::ORBIS_KERNEL_ERROR_BASE;\n")
    _write(root, "gpu/shim/bbport_settings.h", "#pragma once\n")
    _write(
        root,
        "gpu/shim/bbport_settings.cpp",
        "static const int OutputWidths[] = {1280, 1920, 2560, 3440, 3840, 4096, 4480, 5120};\n",
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "\n".join(
            [
                'option(BB_ONLINE "Enable online bbnet support" OFF)',
                "if(BB_ONLINE)",
                "  add_library(bbnet STATIC)",
                "endif()",
                "add_library(LibAtrac9 STATIC)",
            ]
        ),
    )
    _write(root, "crates/cli/src/setup.rs", "pub fn dump_folder() { uncharted_core::game_dir(); }\n")
    _write(root, "crates/core/src/games.rs", "pub struct Game;\n")
    _write(root, "android/apk/src/game.rs", "pub use uncharted_core::games::Game;\n")
    _write(root, "crates/core/src/elf.rs", "pub fn parse_elf64() {}\n")
    _write(root, "crates/core/src/prepare.rs", "use crate::elf::parse_elf64;\n")
    _write(root, "crates/core/src/link.rs", "use crate::elf::parse_elf64;\n")
    _write(root, "crates/core/src/patches.rs", "use crate::elf::parse_elf64;\n")
    _write(root, "crates/core/src/dump.rs", "use crate::elf::parse_elf64;\n")


class TestWave64CiGatesAndRuntime(unittest.TestCase):
    def test_baseline_clean_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.audit_repo(root), [])
            report = _MOD.build_report(root)
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)

    def test_issue_913_missing_platform_flag_and_os_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "tools/ci_unittest.py", "def main(): pass\n")
            _write(root, "tools/expected-test-skips.json", '{"linux": []}')
            findings = _MOD.check_issue_913(root)
            files = {f.file for f in findings}
            self.assertIn("tools/ci_unittest.py", files)
            self.assertIn("tools/expected-test-skips.json", files)

    def test_issue_913_archive_gate_missing_tar_gz_and_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "tools/check_no_game_data.sh", "# only .zip\n")
            _write(root, ".github/workflows/build.yml", "steps: []\n")
            findings = _MOD.check_issue_913(root)
            files = {f.file for f in findings}
            self.assertIn("tools/check_no_game_data.sh", files)
            self.assertIn(".github/workflows/build.yml", files)

    def test_issue_913_multi_platform_ci_gates_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_913(root), [])

    def test_issue_1014_probe_c_exists_and_restart_plan_run_sh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "src/probe.c", "int main(void) { return 0; }\n")
            _write(root, "app/src/restart.rs", "enum P { x } // RestartPlan::RunSh\n")
            findings = _MOD.check_issue_1014(root)
            files = {f.file for f in findings}
            self.assertIn("src/probe.c", files)
            self.assertIn("app/src/restart.rs", files)

    def test_issue_1014_bloodborne_fallback_and_crate_allow_unused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/runtime/src/loader/entry.rs", "#![allow(unused_variables)]\n")
            _write(root, "crates/runtime/src/lib.rs", 'pub const DEFAULT_TITLE: &str = "Bloodborne";\n')
            findings = _MOD.check_issue_1014(root)
            self.assertEqual(len(findings), 2)

    def test_issue_1014_retired_probe_and_clean_entry_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_1014(root), [])

    def test_issue_1000_duplicate_profile_and_truncated_resolutions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_settings.cpp",
                "void DetectDeviceProfile() {}\nstatic const int OutputWidths[] = {1280, 1920, 2560, 3840};\n",
            )
            findings = _MOD.check_issue_1000(root)
            msgs = " ".join(f.message for f in findings)
            self.assertIn("DetectDeviceProfile", msgs)
            self.assertIn("5120", msgs)

    def test_issue_1000_unsupported_vblank_destructive_ini_and_dead_effects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "gpu/shim/bbport_settings.cpp",
                "if (vblank_hz == 45) {} // StereoAnaglyph cheat_no_death tweak_no_rally model_lod overwrite bbport.ini 5120\n",
            )
            findings = _MOD.check_issue_1000(root)
            self.assertEqual(len(findings), 6)

    def test_issue_1000_converged_settings_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_1000(root), [])

    def test_issue_963_bbnet_not_gated_behind_bb_online_off(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "gpu/CMakeLists.txt", "add_library(bbnet STATIC)\nadd_library(LibAtrac9 STATIC)\n")
            findings = _MOD.check_issue_963(root)
            self.assertEqual(len(findings), 2)

    def test_issue_963_duplicate_bb_probe_and_libatrac9_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "\n".join(
                    [
                        'option(BB_ONLINE "Online" OFF)',
                        "if(BB_ONLINE)",
                        "endif()",
                        "add_executable(bb-probe probe.c)",
                        "add_library(LibAtrac9 STATIC)",
                        "add_library(LibAtrac9 STATIC)",
                        "add_library(LibAtrac9 STATIC)",
                    ]
                ),
            )
            findings = _MOD.check_issue_963(root)
            self.assertEqual(len(findings), 2)

    def test_issue_963_gated_cmake_dedup_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_963(root), [])

    def test_issue_959_intra_crate_extern_c_roundtrips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                'extern "C" { fn runtime_savedata_pick(); fn playgo_chunk_count(); }\n',
            )
            findings = _MOD.check_issue_959(root)
            self.assertEqual(len(findings), 2)

    def test_issue_959_split_appcontent_invitation_term_and_host_dups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "fn sceAppContentMount() {}\nfn invitation_term() { custom_close(); }\n",
            )
            _write(
                root,
                "crates/runtime/src/abi/host.rs",
                "fn resolve_chain() {}\nfn resolve_chain() {}\nfn report_modules() {}\nfn report_modules() {}\n",
            )
            findings = _MOD.check_issue_959(root)
            self.assertEqual(len(findings), 4)

    def test_issue_959_unified_rust_calls_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_959(root), [])

    def test_issue_953_split_errno_tls_slots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/runtime/src/file/guest.rs", "thread_local! { static ERRNO: i32 = 0; }\n")
            findings = _MOD.check_issue_953(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("Split", findings[0].message)

    def test_issue_953_duplicated_freebsd_errno_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/runtime/src/file.rs", "const ORBIS_KERNEL_ERROR_BASE: u32 = 0x8002_0000;\n")
            _write(root, "crates/runtime/src/sync.rs", "let e = 0x8002_0000 + code;\n")
            findings = _MOD.check_issue_953(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("Duplicated", findings[0].message)

    def test_issue_953_single_errno_slot_and_shared_helper_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_953(root), [])

    def test_issue_938_duplicated_game_dir_and_android_game_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/cli/src/setup.rs", 'let _ = std::env::var("BB_GAME_DIR_U1");\n')
            _write(root, "android/apk/src/game.rs", "pub struct LocalGame;\n")
            findings = _MOD.check_issue_938(root)
            files = {f.file for f in findings}
            self.assertIn("crates/cli/src/setup.rs", files)
            self.assertIn("android/apk/src/game.rs", files)

    def test_issue_938_four_way_elf_self_parser_duplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            _write(root, "crates/core/src/prepare.rs", "fn parse_elf64() {}\n")
            _write(root, "crates/core/src/link.rs", "fn parse_self() {}\n")
            _write(root, "crates/core/src/patches.rs", "fn eboot_segments() {}\n")
            _write(root, "crates/core/src/dump.rs", "fn self_is_plain() {}\n")
            findings = _MOD.check_issue_938(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("Duplicated SCE ELF64/SELF parsing", findings[0].message)

    def test_issue_938_centralized_game_and_elf_parser_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(_MOD.check_issue_938(root), [])

    def test_cli_json_report_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], 64)
            self.assertEqual(payload["issues"], list(_MOD.ISSUES))
            self.assertTrue(payload["clean"])

    def test_cli_strict_exit_codes_and_issues_contract(self) -> None:
        self.assertEqual(_MOD.ISSUES, (913, 1014, 1000, 963, 959, 953, 938))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertGreater(payload["total_findings"], 0)
            self.assertFalse(payload["clean"])


if __name__ == "__main__":
    unittest.main()
