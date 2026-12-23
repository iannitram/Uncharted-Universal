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
    / "check_wave65_apple_adr0006_safety_portability_stage317e_and_win32.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "check_wave65_apple_adr0006_safety_portability_stage317e_and_win32",
    _AUDITOR_PATH,
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    # #834
    _write(
        root,
        "docs/apple/feasibility-211.md",
        "Superseded by ADR 0006: SideStore unsigned .ipa, Route A lumen-emu, tests/apple_metal/.\n",
    )
    _write(
        root,
        "docs/apple/peer-findings-2026-11.md",
        "See PEERS.md and macgametest/nathan-drake-collection-macos.\n",
    )
    _write(
        root,
        "docs/apple/metal-peers.md",
        "See PEERS.md and macgametest/nathan-drake-collection-macos. renderer_metal is Route B fallback; Route A is lumen-emu.\n",
    )
    _write(
        root,
        "docs/apple/metal-renderer-inventory.md",
        "renderer_metal is Route B stop-rule fallback superseded by Route A (lumen-emu).\n",
    )

    # #829
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "// SAFETY: caller guarantees guest frame pointer is valid.\nunsafe { u2sniper::on_frame(); }\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "// SAFETY: pointer dereference stays within mapped guest memory.\nunsafe { core::ptr::read_volatile(ptr) }\n",
    )

    # #827
    _write(root, "crates/runtime/src/file.rs", "use crate::os;\n")
    _write(root, "crates/runtime/src/file/tests.rs", "use crate::os;\n")
    _write(root, "crates/runtime/src/trophy.rs", "use crate::os;\n")
    _write(
        root,
        "crates/recomp/src/guard.rs",
        "#[cfg(unix)]\nfn make_link() { std::os::unix::fs::symlink(\"a\", \"b\"); }\n",
    )

    # #619
    _write(root, "crates/runtime/src/benchmark.rs", "pub fn record() {}\n")
    _write(
        root,
        "crates/runtime/src/os.rs",
        "pub fn bb_setjmp() {}\npub fn bb_longjmp() {}\npub fn pread() {}\npub fn pwrite() {}\n",
    )
    _write(root, "gpu/CMakeLists.txt", "add_executable(uncharted-run)\n")

    # #877
    _write(
        root,
        "crates/runtime/cbindgen.toml",
        '[defines]\n"target_os = windows" = "_WIN32"\n',
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        "\n".join(
            [
                "#if defined(__linux__) || defined(_WIN32)",
                "void runtime_thread_tcb_offset(void);",
                "void runtime_thread_attach_host(void);",
                "int runtime_errno(void);",
                "void runtime_set_guest_fpu(void);",
                "void runtime_thread_spawn(void);",
                "void runtime_ndgi_set(void);",
                "#endif",
            ]
        )
        + "\n",
    )
    _write(
        root,
        "crates/runtime/tests/header.rs",
        '#[test] fn checks_win32() { assert!(hdr.contains("_WIN32")); }\n',
    )

    # #911
    _write(
        root,
        "packaging/linux/package.sh",
        "#!/bin/sh\nUNCHARTED_GPU_BUILD=1 cmake --build out # links libbbgpu\n",
    )
    _write(
        root,
        "crates/cli/src/commands.rs",
        'fn resolve_runtime() -> &\'static str { "bin/uncharted-run.exe" }\n',
    )
    _write(
        root,
        "crates/runtime/build.rs",
        "// -no-pie mallopt M_ARENA_MAX M_MMAP_THRESHOLD MiniDumpWriteDump BB_STRICT_HANDLES\nfn main() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/loader/mod.rs",
        "\n".join(
            [
                "// TEB stack bounds gs:[0x08] / gs:[0x10]",
                "fn patch_collection_skip() {}",
                "fn patch_eop_tick_wait() {}",
                "fn patch_job_sleep() {}",
                "fn patch_null_binding_handler() {}",
                "fn patch_job_lock_wait() {}",
                "fn patch_u1_sticky() {}",
                "fn patch_job_descriptor_guard() {}",
            ]
        )
        + "\n",
    )

    # #639
    _write(
        root,
        "packaging/windows/package.sh",
        "\n".join(
            [
                "#!/bin/sh",
                'cp out/uncharted-run.exe "$dest/bin/uncharted-run.exe"',
                'ldd "$dest/bin/uncharted-run.exe" | grep -E "vulkan-1.dll|SDL3"',
            ]
        )
        + "\n",
    )


class Wave65Wave3AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _make_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_baseline_clean_tree(self) -> None:
        self.assertEqual(_MOD.audit_repo(self.root), [])
        report = _MOD.build_report(self.root)
        self.assertTrue(report["clean"])
        self.assertEqual(report["total_findings"], 0)

    # #834
    def test_834_unmarked_stale_feasibility_claim(self) -> None:
        _write(
            self.root,
            "docs/apple/feasibility-211.md",
            "Install is by the owner's own provisioning (Xcode signing over a cable).\n",
        )
        findings = _MOD.check_issue_834(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("Unmarked stale claim", msgs)
        self.assertIn("ADR 0006", msgs)

    def test_834_missing_macgametest_and_route_b(self) -> None:
        _write(self.root, "docs/apple/peer-findings-2026-11.md", "truwa/nathan-drake-collection-macos\n")
        _write(self.root, "docs/apple/metal-renderer-inventory.md", "metal notes\n")
        findings = _MOD.check_issue_834(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("macgametest/nathan-drake-collection-macos", msgs)
        self.assertIn("Route B", msgs)

    def test_834_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_834(self.root), [])

    # #829
    def test_829_missing_safety_in_hooks(self) -> None:
        _write(self.root, "crates/runtime/src/pad/hooks.rs", "fn a() {\n  unsafe { f(); }\n}\n")
        findings = _MOD.check_issue_829(self.root)
        self.assertEqual(len(findings), 1)
        self.assertIn("hooks.rs", findings[0].file)

    def test_829_missing_safety_in_u2sniper(self) -> None:
        _write(self.root, "crates/runtime/src/pad/u2sniper.rs", "fn b() {\n  unsafe { g(); }\n}\n")
        findings = _MOD.check_issue_829(self.root)
        self.assertEqual(len(findings), 1)
        self.assertIn("u2sniper.rs", findings[0].file)

    def test_829_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_829(self.root), [])

    # #827
    def test_827_direct_std_os_in_runtime_files(self) -> None:
        _write(self.root, "crates/runtime/src/file.rs", "use std::os::unix::fs::MetadataExt;\n")
        _write(self.root, "crates/runtime/src/trophy.rs", "use std::os::unix::ffi::OsStrExt;\n")
        findings = _MOD.check_issue_827(self.root)
        self.assertEqual(len(findings), 2)

    def test_827_unguarded_symlink_in_recomp_guard(self) -> None:
        _write(
            self.root,
            "crates/recomp/src/guard.rs",
            'fn make_link() { std::os::unix::fs::symlink("a", "b"); }\n',
        )
        findings = _MOD.check_issue_827(self.root)
        self.assertTrue(any("#[cfg(unix)]" in f.message for f in findings))

    def test_827_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_827(self.root), [])

    # #619
    def test_619_legacy_c_files_still_present(self) -> None:
        _write(self.root, "src/runtime_memory.c", "// legacy\n")
        _write(self.root, "src/runtime.h", "// legacy\n")
        findings = _MOD.check_issue_619(self.root)
        self.assertEqual(len(findings), 2)

    def test_619_cmake_links_legacy_c_and_missing_setjmp(self) -> None:
        _write(self.root, "gpu/CMakeLists.txt", "add_executable(uncharted-run src/cpu_patch.c)\n")
        _write(self.root, "crates/runtime/src/os.rs", "pub fn noop() {}\n")
        findings = _MOD.check_issue_619(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("src/*.c", msgs)
        self.assertIn("bb_setjmp", msgs)

    def test_619_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_619(self.root), [])

    # #877
    def test_877_c_entry_without_m20_ruling(self) -> None:
        _write(self.root, "crates/runtime/c/uncharted_run_main.c", "int main(void) { return 0; }\n")
        findings = _MOD.check_issue_877(self.root)
        self.assertTrue(any("M20" in f.message for f in findings))

    def test_877_missing_win32_cbindgen_and_header_guard(self) -> None:
        _write(self.root, "crates/runtime/cbindgen.toml", "[defines]\n")
        _write(self.root, "crates/runtime/include/uncharted_runtime.h", "#if defined(__linux__)\n#endif\n")
        findings = _MOD.check_issue_877(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("_WIN32", msgs)
        self.assertIn("runtime_thread_tcb_offset", msgs)

    def test_877_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_877(self.root), [])

    # #911
    def test_911_probe_c_and_bb_probe_reference(self) -> None:
        _write(self.root, "src/probe.c", "int main(void) {}\n")
        _write(self.root, "crates/cli/src/commands.rs", 'fn resolve_runtime() { "bin/bb-probe.exe"; }\n')
        findings = _MOD.check_issue_911(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("probe.c", msgs)
        self.assertIn("bb-probe", msgs)

    def test_911_missing_gameplay_patch(self) -> None:
        _write(self.root, "crates/runtime/src/loader/mod.rs", "fn patch_collection_skip() {}\n")
        findings = _MOD.check_issue_911(self.root)
        self.assertTrue(any("patch_job_descriptor_guard" in f.message for f in findings))

    def test_911_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_911(self.root), [])

    # #639
    def test_639_cargo_stub_copied_instead_of_clang64_out(self) -> None:
        _write(
            self.root,
            "packaging/windows/package.sh",
            "cp target/release/uncharted-run.exe $dest/uncharted-run.exe\n",
        )
        findings = _MOD.check_issue_639(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("out/uncharted-run.exe", msgs)
        self.assertIn("unlinked cargo", msgs)

    def test_639_missing_ldd_vulkan_and_resolve_runtime_path(self) -> None:
        _write(
            self.root,
            "packaging/windows/package.sh",
            'cp out/uncharted-run.exe "$dest/bin/uncharted-run.exe"\n',
        )
        _write(self.root, "crates/cli/src/commands.rs", 'fn resolve_runtime() { "uncharted-run.exe"; }\n')
        findings = _MOD.check_issue_639(self.root)
        msgs = " ".join(f.message for f in findings)
        self.assertIn("ldd", msgs)
        self.assertIn("vulkan-1.dll", msgs)
        self.assertIn("bin/uncharted-run.exe", msgs)

    def test_639_clean(self) -> None:
        self.assertEqual(_MOD.check_issue_639(self.root), [])

    # CLI contract tests
    def test_cli_json_report_output(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 65)
        self.assertEqual(payload["issues"], list(_MOD.ISSUES))
        self.assertTrue(payload["clean"])

    def test_cli_strict_exit_codes_and_issues_contract(self) -> None:
        self.assertEqual(_MOD.ISSUES, (834, 829, 827, 619, 877, 911, 639))
        (self.root / "packaging/windows/package.sh").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _MOD.main(["--root", str(self.root), "--strict", "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["wave"], 65)
        self.assertFalse(payload["clean"])
        self.assertGreaterEqual(payload["error_count"], 1)


if __name__ == "__main__":
    unittest.main()
