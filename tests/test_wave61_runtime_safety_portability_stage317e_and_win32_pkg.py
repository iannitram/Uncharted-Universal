# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 61 Wave 2 auditor.
# How it fits: Verifies clean baselines, drift mutations, Rust lifetime brace scanning, CLI flags, and hygiene.
# What to read next: tools/check_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py
#
# License: GPL-2.0-only
"""Unit tests for Wave 61 Wave 2 auditor."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

WAVE_DIR = Path(__file__).resolve().parents[1]
TOOLS_DIR = WAVE_DIR / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_wave61_runtime_safety_portability_stage317e_and_win32_pkg as mod  # noqa: E402

FORBIDDEN_TITLE_ID_RE = re.compile(r"CU" + r"SA\d{5}")
FORBIDDEN_DUMP_ROOT_RE = re.compile(r"dvdroot_" + r"ps4")


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        """pub fn install<'a>(state: &'a mut u32) {
    // SAFETY: state is exclusively borrowed for 'a and properly aligned.
    unsafe {
        *state = 1;
    }
}
""",
    )
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        """pub fn on_frame<'static>(ptr: *mut u8) -> &'static str {
    unsafe {
        // SAFETY: caller guarantees ptr is valid for a single byte write.
        if !ptr.is_null() {
            *ptr = 0;
        }
    }
    "ok"
}
""",
    )
    _write(root, "crates/runtime/src/file.rs", "pub fn open_guest(path: &str) -> &str { path }\n")
    _write(root, "crates/runtime/src/file/tests.rs", "pub fn dummy() {}\n")
    _write(root, "crates/runtime/src/trophy.rs", "pub fn unlock() {}\n")
    _write(root, "crates/recomp/src/guard.rs", "pub fn enter() {}\n")
    _write(
        root,
        "crates/runtime/src/os.rs",
        """use std::os::raw::c_int;
pub fn bb_setjmp() -> c_int { 0 }
pub fn bb_longjmp() {}
pub fn pread() -> c_int { 0 }
pub fn pwrite() -> c_int { 0 }
pub fn vectored_fault() {}
pub fn minidump_ref() -> &'static str { "MiniDumpWriteDump 16 MiB TEB" }
""",
    )
    _write(root, "crates/runtime/src/fiber.rs", "pub fn switch_fiber() {}\n")
    _write(root, "crates/runtime/src/benchmark.rs", "pub fn run_benchmark() {}\n")
    _write(
        root,
        "gpu/CMakeLists.txt",
        """# Boundary for uncharted_run_main.c
add_definitions(-DUNCHARTED_GPU_BUILD=1)
set(LINUX_FLAGS "-no-pie mallopt")
""",
    )
    _write(
        root,
        "crates/runtime/cbindgen.toml",
        '[defines]\n"target_os = windows" = "_WIN32"\n',
    )
    win_exports = "\n".join(
        [f"void bb_fiber_export_{i}(void);" for i in range(8)]
        + [f"void bb_thread_export_{i}(void);" for i in range(8)]
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        f"#pragma once\n#if defined(_WIN32)\n{win_exports}\n#endif\n",
    )
    _write(
        root,
        "crates/runtime/tests/header.rs",
        '#[test]\nfn has_win32_exports() { let _ = "_WIN32"; }\n',
    )
    patches_src = "\n".join(f"pub fn {p}() {{}}" for p in mod.GAMEPLAY_PATCHES)
    _write(
        root,
        "crates/core/src/patches.rs",
        patches_src + "\n#[test]\nfn test_eop_matcher_rust() {}\n",
    )
    _write(
        root,
        "packaging/windows/package.sh",
        """#!/usr/bin/env bash
cargo build --release --target x86_64-pc-windows-gnullvm
cp out/uncharted-run.exe bin/uncharted-run.exe
ldd bin/uncharted-run.exe
echo "check vulkan-1.dll and --probe"
""",
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        """#!/usr/bin/env bash
cargo build --release --target x86_64-pc-windows-gnullvm
""",
    )
    _write(
        root,
        "packaging/windows/rust_licences.py",
        'TARGET = "x86_64-pc-windows-gnullvm"\n',
    )
    _write(
        root,
        "crates/cli/src/commands.rs",
        'pub fn resolve_runtime() -> &\'static str { "bin/uncharted-run.exe" }\n',
    )


class TestWave61Wave2Auditor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _build_clean_repo(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clean_baseline_has_zero_findings(self) -> None:
        self.assertEqual(mod.audit_repo(self.root), [])

    def test_issues_tuple_matches_wave2_contract(self) -> None:
        self.assertEqual(mod.ISSUES, (829, 827, 619, 877, 911, 639, 641))

    def test_829_flags_unannotated_unsafe_block_in_hooks(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/hooks.rs",
            "pub fn bad(p: *mut u8) { unsafe { *p = 1; } }\n",
        )
        findings = mod.audit_repo(self.root, (829,))
        self.assertEqual(len(findings), 1)
        self.assertIn("hooks.rs", findings[0].file)

    def test_829_flags_unannotated_unsafe_block_in_u2sniper(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/u2sniper.rs",
            "pub fn on_frame(p: *mut u8) {\n    unsafe {\n        *p = 2;\n    }\n}\n",
        )
        findings = mod.audit_repo(self.root, (829,))
        self.assertEqual(len(findings), 1)
        self.assertIn("u2sniper.rs", findings[0].file)

    def test_829_accepts_inner_line_safety_comment(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/pad/u2sniper.rs",
            "pub fn ok(p: *mut u8) { unsafe {\n    // SAFETY: checked non-null.\n    *p = 3;\n} }\n",
        )
        self.assertEqual(mod.audit_repo(self.root, (829,)), [])

    def test_829_brace_scanner_handles_rust_lifetimes_and_raw_strings(self) -> None:
        sample = """fn f<'a, 'static>(x: &'a mut str) {
    let s = r#"not a brace } here"#;
    let c = '}';
    // comment with }
    /* block with } */
    let _ = (x, s, c);
}"""
        open_idx = sample.index("{")
        body = mod._extract_braced_body(sample, open_idx)
        self.assertIn('r#"not a brace } here"#', body)
        self.assertTrue(body.rstrip().endswith("let _ = (x, s, c);"))

    def test_827_flags_std_os_in_file_rs(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/file.rs",
            "use std::os::unix::fs::OpenOptionsExt;\n",
        )
        findings = mod.audit_repo(self.root, (827,))
        self.assertEqual(len(findings), 1)
        self.assertIn("std::os::unix::fs::OpenOptionsExt", findings[0].message)

    def test_827_flags_std_os_in_general_crate_file(self) -> None:
        _write(
            self.root,
            "crates/core/src/extra.rs",
            "use std::os::fd::AsRawFd;\n",
        )
        findings = mod.audit_repo(self.root, (827,))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].file, "crates/core/src/extra.rs")

    def test_827_allows_std_os_in_os_rs_platform_and_steam(self) -> None:
        _write(self.root, "crates/runtime/src/platform/win.rs", "use std::os::windows::ffi::OsStrExt;\n")
        _write(self.root, "crates/steam/src/lib.rs", "use std::os::unix::ffi::OsStrExt;\n")
        self.assertEqual(mod.audit_repo(self.root, (827,)), [])

    def test_827_ignores_std_os_inside_comments_and_strings(self) -> None:
        _write(
            self.root,
            "crates/runtime/src/file.rs",
            '// avoid std::os::unix\npub const NOTE: &str = "std::os::raw";\n',
        )
        self.assertEqual(mod.audit_repo(self.root, (827,)), [])

    def test_619_flags_lingering_c_runtime_files(self) -> None:
        _write(self.root, "src/runtime_memory.c", "void old() {}\n")
        _write(self.root, "src/compat_win.c", "void old_win() {}\n")
        findings = mod.audit_repo(self.root, (619,))
        files = {f.file for f in findings}
        self.assertIn("src/runtime_memory.c", files)
        self.assertIn("src/compat_win.c", files)

    def test_619_flags_missing_win32_compat_symbols(self) -> None:
        _write(self.root, "crates/runtime/src/os.rs", "pub fn empty() {}\n")
        findings = mod.audit_repo(self.root, (619,))
        self.assertGreaterEqual(len(findings), 4)

    def test_877_flags_missing_cbindgen_win32_mapping(self) -> None:
        _write(self.root, "crates/runtime/cbindgen.toml", "[defines]\n")
        findings = mod.audit_repo(self.root, (877,))
        self.assertTrue(any("cbindgen.toml" in f.file for f in findings))

    def test_877_flags_fewer_than_16_win32_exports(self) -> None:
        _write(
            self.root,
            "crates/runtime/include/uncharted_runtime.h",
            "#if defined(_WIN32)\nvoid bb_fiber_only(void);\n#endif\n",
        )
        findings = mod.audit_repo(self.root, (877,))
        self.assertTrue(any("16" in f.message for f in findings))

    def test_877_flags_missing_header_test_win32_assertion(self) -> None:
        _write(self.root, "crates/runtime/tests/header.rs", "#[test]\nfn basic() {}\n")
        findings = mod.audit_repo(self.root, (877,))
        self.assertTrue(any("header.rs" in f.file for f in findings))

    def test_911_flags_lingering_probe_and_gpu_capabilities_c(self) -> None:
        _write(self.root, "src/probe.c", "int main() { return 0; }\n")
        _write(self.root, "tools/gpu_capabilities.c", "int cap() { return 0; }\n")
        findings = mod.audit_repo(self.root, (911,))
        files = {f.file for f in findings}
        self.assertIn("src/probe.c", files)
        self.assertIn("tools/gpu_capabilities.c", files)

    def test_911_flags_missing_gameplay_patch_and_eop_matcher_test(self) -> None:
        _write(self.root, "crates/core/src/patches.rs", "pub fn patch_collection_skip() {}\n")
        findings = mod.audit_repo(self.root, (911,))
        msgs = "\n".join(f.message for f in findings)
        self.assertIn("patch_u1_sticky", msgs)
        self.assertIn("EOP matcher", msgs)

    def test_639_flags_staging_stub_target_release_exe(self) -> None:
        _write(
            self.root,
            "packaging/windows/package.sh",
            "cp target/release/uncharted-run.exe bin/uncharted-run.exe\nldd bin/uncharted-run.exe\n--probe\n",
        )
        findings = mod.audit_repo(self.root, (639,))
        self.assertTrue(any("stub" in f.message for f in findings))

    def test_639_flags_missing_ldd_or_probe_check(self) -> None:
        _write(
            self.root,
            "packaging/windows/package.sh",
            "cp out/uncharted-run.exe bin/uncharted-run.exe\n",
        )
        findings = mod.audit_repo(self.root, (639,))
        self.assertGreaterEqual(len(findings), 2)

    def test_641_flags_missing_gnullvm_target_or_msvc_fallback(self) -> None:
        _write(
            self.root,
            "packaging/windows/package.sh",
            "cargo build --target x86_64-pc-windows-msvc\n",
        )
        findings = mod.audit_repo(self.root, (641,))
        msgs = "\n".join(f.message for f in findings)
        self.assertIn("gnullvm", msgs)
        self.assertIn("msvc", msgs)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--repo-root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["findings"], [])

        _write(self.root, "src/probe.c", "// drift\n")
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = mod.main(["--repo-root", str(self.root), "--json", "--strict"])
        self.assertEqual(rc2, 1)
        self.assertEqual(len(json.loads(buf2.getvalue())["findings"]), 1)

    def test_cli_issues_filter_subset(self) -> None:
        _write(self.root, "src/probe.c", "// #911 drift\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--repo-root", str(self.root), "--issues", "829,827", "--strict"])
        self.assertEqual(rc, 0)

    def test_teaching_guide_header_present_on_wave2_files(self) -> None:
        for rel in (
            "tools/check_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py",
            "tests/test_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py",
        ):
            lines = (WAVE_DIR / rel).read_text(encoding="utf-8").splitlines()[:5]
            self.assertEqual(len(lines), 5)
            self.assertTrue(lines[0].startswith("# Teaching guide"))
            self.assertEqual(lines[4], "# License: GPL-2.0-only")

    def test_plan_doc_coverage_and_zero_forbidden_tokens(self) -> None:
        plan_path = WAVE_DIR / "docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md"
        plan = plan_path.read_text(encoding="utf-8")
        for issue in mod.ISSUES:
            self.assertIn(f"#{issue}", plan)
        for rel in (
            "docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md",
            "tools/check_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py",
            "tests/test_wave61_runtime_safety_portability_stage317e_and_win32_pkg.py",
        ):
            text = (WAVE_DIR / rel).read_text(encoding="utf-8")
            self.assertIsNone(FORBIDDEN_TITLE_ID_RE.search(text), rel)
            self.assertIsNone(FORBIDDEN_DUMP_ROOT_RE.search(text), rel)


if __name__ == "__main__":
    unittest.main()
