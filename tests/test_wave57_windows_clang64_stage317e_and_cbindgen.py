# Teaching guide — What it does: Unit tests for tools/check_wave57_windows_clang64_stage317e_and_cbindgen.py covering clean repos, every negative finding code, non-strict CLI mode, and source hygiene.
# How it fits: Loaded by ci_unittest.py to guarantee Wave 57 Wave 3 Windows CLANG64/Stage 3.17e/cbindgen checker behavior without invoking external processes.
# What to read next: tools/check_wave57_windows_clang64_stage317e_and_cbindgen.py and docs/wave57-apple-arm64-ios-static-and-win32-clang64-plan.md.
#
# License: GPL-2.0-only

"""Unit tests for Wave 57 Wave 3 Windows CLANG64/Stage 3.17e/cbindgen static checker."""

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

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave57_windows_clang64_stage317e_and_cbindgen.py"
PLAN_PATH = REPO_ROOT / "docs" / "wave57-apple-arm64-ios-static-and-win32-clang64-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave57_windows_clang64_stage317e_and_cbindgen",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "packaging/windows/package.sh",
        'CARGO_TARGET_DIR="$PWD/target-pkg"\n'
        'cargo build --release --target x86_64-pc-windows-gnullvm\n'
        'cp out/uncharted-run.exe "$STAGE/bin/uncharted-run.exe"\n'
        'ldd "$STAGE/bin/uncharted-run.exe"\n'
        'python3 tools/rust_licences.py --target x86_64-pc-windows-gnullvm\n',
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        "export UNCHARTED_GPU_BUILD=1\n"
        "cargo build --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        "packaging/linux/package.sh",
        "export UNCHARTED_GPU_BUILD=1\n",
    )
    _write(
        root,
        "crates/cli/src/commands.rs",
        'fn resolve_runtime() -> &str {\n'
        '    let preferred = "bin/uncharted-run.exe";\n'
        '    let _legacy = "bin/bb-probe.exe";\n'
        "    preferred\n}\n",
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "env:\n  CARGO_BUILD_JOBS: 2\n"
        "run: cargo test --workspace --target x86_64-pc-windows-gnullvm\n",
    )
    _write(
        root,
        "packaging/windows/README.md",
        "Run with CARGO_BUILD_JOBS=2 to avoid OOM.\n",
    )
    _write(
        root,
        "Cargo.toml",
        '[workspace]\nmembers = ["crates/runtime"]\n'
        '[profile.dev.package."*"]\ndebug = 0\n',
    )
    _write(
        root,
        "gpu/CMakeLists.txt",
        "# Clean CMakeLists without legacy src/*.c or probe.c\n",
    )
    _write(
        root,
        "build.sh",
        "#!/usr/bin/env bash\necho clean build\n",
    )
    _write(
        root,
        "crates/runtime/src/benchmark.rs",
        "pub fn bb_bench_start() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/compat.rs",
        "pub extern \"C\" fn bb_setjmp() -> i32 { 0 }\n"
        "pub extern \"C\" fn bb_longjmp() {}\n",
    )
    _write(
        root,
        "crates/runtime/cbindgen.toml",
        '[defines]\n"target_os = windows" = "_WIN32"\n',
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        "#if defined(__linux__) || defined(_WIN32)\n"
        "uint64_t runtime_thread_tcb_offset(void);\n"
        "#endif\n",
    )
    _write(
        root,
        "crates/runtime/tests/header.rs",
        '#[test]\nfn has_win32_guard() { assert!(include_str!("../include/uncharted_runtime.h").contains("_WIN32")); }\n',
    )
    _write(
        root,
        "crates/runtime/build.rs",
        'fn main() { println!("cargo:rustc-link-arg=-no-pie"); }\n',
    )
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        "pub fn setup_mem() { /* mallopt M_ARENA_MAX M_MMAP_THRESHOLD */ }\n"
        "pub fn apply_patches() {\n"
        "    patch_collection_skip();\n"
        "    patch_eop_tick_wait();\n"
        "    patch_job_sleep();\n"
        "    patch_null_binding_handler();\n"
        "    patch_job_lock_wait();\n"
        "    patch_u1_sticky();\n"
        "    patch_job_descriptor_guard();\n"
        "}\n",
    )
    _write(
        root,
        "crates/runtime/src/loader/fault.rs",
        "pub fn vectored_fault() {\n"
        "    // GetModuleHandleEx BB_STRICT_HANDLES MiniDumpWriteDump crash.dmp\n"
        "}\n",
    )


class TestWave57WindowsClang64Stage317eAndCbindgen(unittest.TestCase):
    def _run_strict(self, root: Path) -> tuple[int, dict]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
        return rc, json.loads(buf.getvalue())

    def test_01_metadata_constants(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 57)
        self.assertEqual(CHECKER.ISSUES, [639, 641, 626, 628, 619, 877, 911])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_02_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 0)
            self.assertTrue(report["passed"])
            self.assertEqual(report["finding_count"], 0)

    def test_03_win_zip_cargo_stub_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "packaging/windows/package.sh", "CARGO_TARGET_DIR=t\ncp target/release/uncharted-run.exe uncharted-run.exe\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("WIN_ZIP_CARGO_FACE_INSTEAD_OF_CLANG64", [f["code"] for f in report["findings"]])

    def test_04_win_zip_missing_ldd_scan_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "packaging/windows/package.sh",
                "CARGO_TARGET_DIR=t\ncp out/uncharted-run.exe bin/uncharted-run.exe\nx86_64-pc-windows-gnullvm\n",
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("WIN_ZIP_CARGO_FACE_INSTEAD_OF_CLANG64", [f["code"] for f in report["findings"]])

    def test_05_cli_resolve_runtime_prefers_bb_probe_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/cli/src/commands.rs",
                'fn resolve_runtime() -> &str { let a = "bin/bb-probe.exe"; let b = "bin/uncharted-run.exe"; a }\n',
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("CLI_RESOLVE_RUNTIME_PREFERS_BB_PROBE", [f["code"] for f in report["findings"]])

    def test_06_win_faces_msvc_target_drift_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "packaging/rust_faces.sh",
                "export UNCHARTED_GPU_BUILD=1\nexport CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS=-Copt-level=2\n",
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("WIN_FACES_MSVC_TARGET_DRIFT", [f["code"] for f in report["findings"]])

    def test_07_win_faces_msvc_drift_waived_by_owner_ruling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "packaging/rust_faces.sh", "export UNCHARTED_GPU_BUILD=1\nwindows-msvc\n")
            _write(root, "SPEC.md", "Explicit owner MSVC ruling applies.\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 0)
            self.assertNotIn("WIN_FACES_MSVC_TARGET_DRIFT", [f["code"] for f in report["findings"]])

    def test_08_gnullvm_oom_jobs_cap_exceeded_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, ".github/workflows/check.yml", "CARGO_BUILD_JOBS=8\ncargo test --workspace --target x86_64-pc-windows-gnullvm\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("GNULLVM_TEST_OOM_UNBOUNDED_JOBS", [f["code"] for f in report["findings"]])

    def test_09_gnullvm_oom_uncapped_without_debug_cap_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, ".github/workflows/check.yml", "cargo test --workspace --target x86_64-pc-windows-gnullvm\n")
            _write(root, "packaging/windows/README.md", "Build instructions.\n")
            _write(root, "Cargo.toml", "[workspace]\nmembers = []\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("GNULLVM_TEST_OOM_UNBOUNDED_JOBS", [f["code"] for f in report["findings"]])

    def test_10_win_package_shared_target_dir_race_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "packaging/windows/package.sh",
                "cp out/uncharted-run.exe bin/uncharted-run.exe\nldd bin/uncharted-run.exe\nx86_64-pc-windows-gnullvm\n",
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("WIN_PACKAGE_SHARED_TARGET_DIR_RACE", [f["code"] for f in report["findings"]])

    def test_11_stage317e_legacy_src_c_present_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "src/runtime_memory.c", "void old_mem(void) {}\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("STAGE317E_LEGACY_SRC_C_PRESENT_OR_LINKED", [f["code"] for f in report["findings"]])

    def test_12_stage317e_legacy_src_c_linked_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "gpu/CMakeLists.txt", "target_sources(uncharted-run PRIVATE src/compat_win.c)\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("STAGE317E_LEGACY_SRC_C_PRESENT_OR_LINKED", [f["code"] for f in report["findings"]])

    def test_13_stage317e_rust_setjmp_missing_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/compat.rs", "pub fn noop() {}\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("STAGE317E_RUST_SETJMP_OR_BENCH_MISSING", [f["code"] for f in report["findings"]])

    def test_14_win_uncharted_run_c_main_shipped_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/c/uncharted_run_main.c", "int main(void) { return 0; }\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("WIN_UNCHARTED_RUN_C_MAIN_SHIPPED", [f["code"] for f in report["findings"]])

    def test_15_win_uncharted_run_c_main_waived_by_m20_ruling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/c/uncharted_run_main.c", "int main(void) { return 0; }\n")
            _write(root, "SPEC.md", "M20 ADR ruling keeps C entry shim.\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 0)
            self.assertNotIn("WIN_UNCHARTED_RUN_C_MAIN_SHIPPED", [f["code"] for f in report["findings"]])

    def test_16_cbindgen_missing_win32_define_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/cbindgen.toml", "[defines]\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("CBINDGEN_MISSING_WIN32_DEFINE_OR_GUARDS", [f["code"] for f in report["findings"]])

    def test_17_cbindgen_linux_only_header_guard_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/include/uncharted_runtime.h",
                "#if defined(__linux__) && defined(__x86_64__)\nuint64_t runtime_thread_tcb_offset(void);\n#endif\n",
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("CBINDGEN_MISSING_WIN32_DEFINE_OR_GUARDS", [f["code"] for f in report["findings"]])

    def test_18_probe_c_unretired_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "src/probe.c", "int main(void) { return 0; }\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("PROBE_C_DUAL_LOADER_OR_LINUX_NO_GPU", [f["code"] for f in report["findings"]])

    def test_19_probe_c_missing_linux_gpu_flag_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "packaging/linux/package.sh", "#!/usr/bin/env bash\necho ok\n")
            _write(root, "packaging/rust_faces.sh", "cargo build --target x86_64-pc-windows-gnullvm\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("PROBE_C_DUAL_LOADER_OR_LINUX_NO_GPU", [f["code"] for f in report["findings"]])

    def test_20_probe_c_missing_one_of_7_patches_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                "pub fn setup_mem() { /* mallopt M_ARENA_MAX M_MMAP_THRESHOLD */ }\n"
                "pub fn apply_patches() {\n"
                "    patch_collection_skip();\n"
                "    patch_eop_tick_wait();\n"
                "    patch_job_sleep();\n"
                "    patch_null_binding_handler();\n"
                "    patch_job_lock_wait();\n"
                "    patch_u1_sticky();\n"
                "}\n",
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("PROBE_C_MISSING_HOST_PARITY_OR_7_PATCHES", [f["code"] for f in report["findings"]])

    def test_21_nonstrict_cli_returns_zero_on_repo_root(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["wave"], 57)
        self.assertEqual(report["schema_version"], 1)
        self.assertIn("findings", report)

    def test_22_source_hygiene_and_teaching_guides(self) -> None:
        bad_gpl = "GPL-" + "3.0"
        bad_dvd = "dvdroot" + "_ps4"
        bad_sub = "sub" + "process"
        cusa_re = re.compile("CU" + "SA" + r"\d{5}")
        for path in (CHECKER_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))
            self.assertNotIn(bad_gpl, text)
            self.assertNotIn(bad_dvd, text)
            self.assertNotIn(bad_sub, text)
            self.assertIsNone(cusa_re.search(text))
        if PLAN_PATH.is_file():
            plan_text = PLAN_PATH.read_text(encoding="utf-8")
            self.assertNotIn(bad_gpl, plan_text)
            self.assertNotIn(bad_dvd, plan_text)
            self.assertIsNone(cusa_re.search(plan_text))


if __name__ == "__main__":
    unittest.main()
