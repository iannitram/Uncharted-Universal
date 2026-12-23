# Teaching guide — What it does: Unit tests for Wave 53 Apple vendored dedup, ARM64 HLE, and iOS static archive checker and plan doc.
# How it fits: Wave Train 23 (Wave 53, Wave 2) stdlib-only unittest suite for #929, #928, #880, #878, #874, #873 (GPL-2.0-only).
# What to read next: tools/check_wave53_apple_vendor_arm64_hle_and_ios_static.py and docs/wave53-apple-arm64-hle-and-win32-clang64-plan.md.

"""In-process unittest suite for check_wave53_apple_vendor_arm64_hle_and_ios_static."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave53_apple_vendor_arm64_hle_and_ios_static.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave53-apple-arm64-hle-and-win32-clang64-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_wave53_apple_vendor_arm64_hle_and_ios_static", CHECKER_PATH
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


def _all_codes(report: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


def _populate_clean_repo(root: Path) -> None:
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        '#include "bbcpu_low_map_stub.h"\n#if !defined(BB_NO_JIT)\nint hooked_00(void) { return 0; }\n#endif\n',
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        '#include "shared_elf64.h"\nint scan_entry(void) { return 0; }\n',
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
        "#if !defined(BB_NO_JIT) || !BB_NO_JIT\nvoid jit_emit(void) {}\n#endif\n",
    )
    _write(
        root,
        "crates/runtime/src/abi.rs",
        "pub fn runtime_resolve(nid: u64) -> Option<usize> { Some(nid as usize) }\n",
    )
    _write(
        root,
        "crates/runtime/src/memory.rs",
        '#[cfg(any(target_os = "macos", target_os = "ios"))]\npub mod abi { pub fn runtime_low_map() {} }\n',
    )
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        "pub fn run_apple() -> i32 { 0 }\n",
    )
    _write(
        root,
        "crates/recomp/src/pipeline.rs",
        'pub const FLAGS: &[&str] = &["-dynamiclib", "-target", "arm64-apple-ios15.0", "-isysroot", "ar rcs out.a"];\n',
    )
    _write(
        root,
        "apple/build_ios.sh",
        "#!/usr/bin/env bash\nclang libuncharted_runtime.a libuu_bbcpu.a -framework GameController\n",
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "pub fn recipe_for_ios() -> &'static [&'static str] { &[\"SIDESTORE_IPA\", \"DROPBOX_STAGE\"] }\n",
    )
    _write(
        root,
        "crates/recomp/src/main.rs",
        "fn main() { check_revision(); render_size(); patches(); pipeline::run(); }\n",
    )


class TestWave53AppleVendorArm64HleAndIosStatic(unittest.TestCase):
    def setUp(self) -> None:
        self.checker = _load_checker()

    def test_module_metadata_and_plan_doc(self) -> None:
        self.assertEqual(self.checker.SCHEMA_VERSION, 1)
        self.assertEqual(self.checker.WAVE, 53)
        self.assertEqual(self.checker.ISSUES, [929, 928, 880, 878, 874, 873])
        self.assertEqual(self.checker.CHECKER_ISSUES, self.checker.ISSUES)

        self.assertTrue(PLAN_DOC_PATH.is_file(), f"Missing plan doc: {PLAN_DOC_PATH}")
        plan_text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for issue in (929, 928, 880, 878, 874, 873, 639, 641, 626, 628, 619, 877, 911):
            self.assertIn(f"#{issue}", plan_text)
        self.assertNotIn(_FORBIDDEN_LICENSE, plan_text)
        self.assertNotIn(_FORBIDDEN_LICENSE, CHECKER_PATH.read_text(encoding="utf-8"))

    def test_count_duplicate_c_symbol_defs_helper(self) -> None:
        texts = {
            "a.c": "void *runtime_low_map(void) { return 0; }\ntypedef struct { unsigned char e_ident[16]; } Elf64_Ehdr;\n",
            "b.c": "void *runtime_low_map(void) { return 0; }\ntypedef struct Elf64_Ehdr_s { int x; } Elf64_Ehdr;\n",
            "c.c": "extern void *runtime_low_map(void);\n",
        }
        self.assertEqual(
            self.checker.count_duplicate_c_symbol_defs(texts, "runtime_low_map"),
            ["a.c", "b.c"],
        )
        self.assertEqual(
            self.checker.count_duplicate_c_symbol_defs(texts, "Elf64_Ehdr"),
            ["a.c", "b.c"],
        )

    def test_clean_synthetic_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            report = self.checker.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(len(report["checks"]), 4)

    def test_flags_duplicate_runtime_low_map_and_elf64_headers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            stub = (
                "void *runtime_low_map(void) { return 0; }\n"
                "typedef struct { int a; } Elf64_Ehdr;\n"
            )
            _write(root, "tests/recomp/host.c", stub)
            _write(root, "tests/apple_nojit/backend_bbcpu.c", stub)
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("DUPLICATE_RUNTIME_LOW_MAP_STUBS", codes)
            self.assertIn("DUPLICATE_C_ELF64_HEADERS", codes)

    def test_flags_unconditional_bloodborne_hooks_and_jit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
                "int hooked_00(void) { return 0; }\n",
            )
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
                "void jit_emit(void) {}\n",
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("UNCONDITIONAL_BLOODBORNE_HOOKED_STUBS", codes)
            self.assertGreaterEqual(report["finding_count"], 2)

    def test_flags_arm64_abi_memory_and_exit_code_3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/abi.rs",
                '#[cfg(not(target_arch = "x86_64"))]\npub fn runtime_resolve(_nid: u64) -> Option<usize> { None }\n',
            )
            _write(root, "crates/runtime/src/memory.rs", "pub fn init() {}\n")
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                "pub fn run() { std::process::exit(3); }\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("ABI_RUNTIME_RESOLVE_X86_ONLY", codes)
            self.assertIn("APPLE_MEMORY_ABI_MISSING_LOW_MAP_EXPORT", codes)
            self.assertIn("LOADER_ENTRY_NON_X86_EXIT_CODE_3", codes)

    def test_flags_dylib_only_pipeline_and_missing_bbcpu_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/recomp/src/pipeline.rs",
                'pub const FLAGS: &[&str] = &["-dynamiclib"];\n',
            )
            _write(
                root,
                "apple/build_ios.sh",
                "#!/usr/bin/env bash\nclang libuncharted_runtime.a\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("RECOMP_PIPELINE_DYLIB_ONLY_NO_STATIC_ARCHIVE", codes)
            self.assertIn("BUILD_IOS_MISSING_BBCPU_LINK", codes)

    def test_flags_stale_ios_cable_recipe_and_missing_prepatch_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            _write(
                root,
                "crates/core/src/recipe.rs",
                "pub const IOS: &[&str] = &[BUILD_IOS_APP, INSTALL_BY_CABLE];\n",
            )
            _write(
                root,
                "crates/recomp/src/main.rs",
                "fn main() { pipeline::run(); }\n",
            )
            codes = _all_codes(self.checker.audit_repo(root))
            self.assertIn("IOS_RECIPE_STALE_CABLE_INSTALL", codes)
            self.assertIn("RECOMP_BYPASSES_REVISION_AND_PREPATCH_GATES", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])

            _write(root, "crates/core/src/recipe.rs", "INSTALL_BY_CABLE\n")
            buf_non_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_non_strict):
                rc_non_strict = self.checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)
            self.assertFalse(json.loads(buf_strict.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
