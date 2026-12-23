# Teaching guide — What it does: Unit tests for tools/check_wave57_apple_vendor_arm64_hle_and_ios_static.py covering clean repos, every negative finding code, non-strict CLI mode, and source hygiene.
# How it fits: Loaded by ci_unittest.py to guarantee Wave 57 Wave 2 Apple ARM64/iOS static checker behavior without invoking external processes.
# What to read next: tools/check_wave57_apple_vendor_arm64_hle_and_ios_static.py and docs/wave57-apple-arm64-ios-static-and-win32-clang64-plan.md.
#
# License: GPL-2.0-only

"""Unit tests for Wave 57 Wave 2 Apple ARM64/HLE/iOS static checker."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave57_apple_vendor_arm64_hle_and_ios_static.py"
PLAN_PATH = REPO_ROOT / "docs" / "wave57-apple-arm64-ios-static-and-win32-clang64-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave57_apple_vendor_arm64_hle_and_ios_static",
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
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        "extern void *runtime_low_map(void);\n"
        "extern uint64_t bb_image_base;\n"
        '#include "elf64_shared.h"\n',
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        '#include "elf64_shared.h"\n',
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
        "void *runtime_low_map(void) __attribute__((weak)) { return 0; }\n",
    )
    _write(
        root,
        "tests/recomp/host.c",
        "uint64_t bb_image_base = 0;\n"
        "typedef struct { int magic; } Elf64_Ehdr;\n",
    )
    _write(
        root,
        "tests/apple_nojit/backend_bbcpu.c",
        "extern void *runtime_low_map(void);\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/interp.c",
        "static int cc_of(int op) { return op; }\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
        "/* MAP_JIT supported with BB_NO_JIT fallback */\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/record.c",
        '#include "cpu_internal.h"\n',
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/recomp.c",
        "int bbcpu_recomp_load(void) { return bb_recomp_init(); }\n",
    )
    _write(
        root,
        "crates/recomp/build.rs",
        'fn main() {\n    let target_os = std::env::var("CARGO_CFG_TARGET_OS").unwrap();\n'
        '    if target_os != "ios" { println!("jit_arm64.c"); }\n}\n',
    )
    _write(
        root,
        "crates/runtime/src/abi.rs",
        "pub fn runtime_resolve(nid: u64) -> Option<usize> { Some(nid as usize) }\n",
    )
    _write(
        root,
        "crates/runtime/src/lib.rs",
        "pub mod content;\npub mod sync;\n",
    )
    _write(
        root,
        "crates/runtime/src/pad.rs",
        "guest!(fn pad_read() -> i32 { 0 });\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/hooks.rs",
        "guest!(fn pad_hook() -> i32 { 0 });\n",
    )
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "guest!(fn sniper_hook() -> i32 { 0 });\n",
    )
    _write(
        root,
        "crates/runtime/include/uncharted_runtime.h",
        "void *runtime_content_resolve(void);\n"
        "void *runtime_audio_resolve(void);\n",
    )
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        '#[cfg(any(target_os = "macos", target_os = "ios"))]\n'
        "pub fn apple_bbcpu_entry() -> i32 { 0 }\n",
    )
    _write(
        root,
        "crates/runtime/src/memory.rs",
        '#[cfg(any(target_os = "macos", target_os = "ios"))]\n'
        "pub extern \"C\" fn runtime_low_map() -> *mut u8 { core::ptr::null_mut() }\n",
    )
    _write(
        root,
        "crates/runtime/src/memory/apple.rs",
        "pub extern \"C\" fn runtime_disabled_optimizations() -> u32 { 0 }\n",
    )
    _write(
        root,
        "apple/build_ios.sh",
        "link libuu_bbcpu.a libuu_zydis.a -framework GameController SDL3\n",
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        "echo linking SDL3\n",
    )
    _write(
        root,
        "docs/apple/signing.md",
        "# Hardened Runtime\nUse MAP_JIT entitlement or BB_NO_JIT.\n",
    )
    _write(
        root,
        "crates/recomp/src/pipeline.rs",
        'let args = ["-arch", "arm64", "-target", "arm64-apple-ios15.0", "libtool", "-static"];\n',
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        'cmd.env("BB_RECOMP_LIB", "/path/to/recomp.dylib");\n',
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        'export BB_RECOMP_LIB="$APP/Contents/Frameworks/librecomp.dylib"\n',
    )
    _write(
        root,
        "crates/recomp/src/main.rs",
        "games::check_revision();\n"
        "let _ = uses_own_eboot;\n"
        'link_modules(&["libc.prx", "libSceFios2.prx"]);\n'
        "apply_render_size(render_size);\n"
        "apply_patches(&patches);\n",
    )
    _write(
        root,
        "crates/core/src/prepare.rs",
        "pub fn prepare(target: Target) -> GameAssetManifest { let _ = recipe_for(target); todo!() }\n",
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "pub enum Step { StagePayload }\n",
    )
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        "on:\n  push:\n    paths:\n"
        "      - 'crates/runtime/src/**'\n"
        "      - 'crates/core/**'\n"
        "      - 'Cargo.toml'\n"
        "      - 'Cargo.lock'\n",
    )
    _write(
        root,
        ".github/workflows/apple-gpu.yml",
        "on:\n  push:\n    paths:\n"
        "      - 'apple/**'\n"
        "      - 'gpu/**'\n",
    )


class TestWave57AppleVendorArm64HleAndIosStatic(unittest.TestCase):
    def _run_strict(self, root: Path) -> tuple[int, dict]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
        return rc, json.loads(buf.getvalue())

    def test_01_metadata_constants(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 57)
        self.assertEqual(CHECKER.ISSUES, [929, 928, 880, 878, 874, 873, 695])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_02_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 0)
            self.assertTrue(report["passed"])
            self.assertEqual(report["finding_count"], 0)

    def test_03_dup_low_map_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c", "void *runtime_low_map(void) { return 0; }\n")
            _write(root, "tests/apple_nojit/backend_bbcpu.c", "void *runtime_low_map(void) { return 0; }\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("RECOMP_DUP_LOW_MAP_OR_IMAGE_BASE", [f["code"] for f in report["findings"]])

    def test_04_dup_image_base_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c", "uint64_t bb_image_base = 0;\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("RECOMP_DUP_LOW_MAP_OR_IMAGE_BASE", [f["code"] for f in report["findings"]])

    def test_05_dup_elf64_typedef_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/vendor/bloodborne-recomp/tools/recomp/scan.c", "typedef struct { int x; } Elf64_Ehdr;\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("RECOMP_DUP_ELF64_TYPEDEF", [f["code"] for f in report["findings"]])

    def test_06_dup_cc_of_helper_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/record.c", "static int cc_of(int c) { return c; }\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("BBCPU_DUP_CC_OF_HELPER", [f["code"] for f in report["findings"]])

    def test_07_ios_unconditional_jit_tu_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/recomp/build.rs", 'fn main() { cc::Build::new().file("jit_arm64.c"); }\n')
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("BBCPU_IOS_UNCONDITIONAL_JIT_TU", [f["code"] for f in report["findings"]])

    def test_08_bloodborne_hook_leftovers_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/recomp.c", "const char *tag = BB_RECOMP_ANNOTATIONS;\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("BBCPU_BLOODBORNE_HOOK_LEFTOVERS", [f["code"] for f in report["findings"]])

    def test_09_hle_runtime_resolve_x86_only_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/abi.rs",
                '#[cfg(not(target_arch = "x86_64"))]\npub fn runtime_resolve(_nid: u64) -> Option<usize> { None }\n',
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("HLE_RUNTIME_RESOLVE_X86_ONLY", [f["code"] for f in report["findings"]])

    def test_10_hle_lib_x86_only_module_gate_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/lib.rs", '#[cfg(target_arch = "x86_64")]\nmod content;\n')
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("HLE_LIB_X86_ONLY_MODULE_GATE", [f["code"] for f in report["findings"]])

    def test_11_hle_hooks_x86_only_abi_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/pad/hooks.rs", 'extern "win64" fn hook() {}\n')
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("HLE_HOOKS_X86_ONLY_ABI", [f["code"] for f in report["findings"]])

    def test_12_hle_header_resolvers_x86_gated_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/include/uncharted_runtime.h",
                "#if defined(__x86_64__)\nvoid *runtime_content_resolve(void);\n#endif\n",
            )
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("HLE_HEADER_RESOLVERS_X86_GATED", [f["code"] for f in report["findings"]])

    def test_13_apple_entry_exit3_stub_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/loader/entry.rs", "pub fn main() -> ExitCode { ExitCode::from(3) }\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("APPLE_ENTRY_EXIT3_STUB", [f["code"] for f in report["findings"]])

    def test_14_apple_memory_abi_missing_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/runtime/src/memory.rs", "pub fn stub() {}\n")
            _write(root, "crates/runtime/src/memory/apple.rs", "pub fn other() {}\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("APPLE_MEMORY_ABI_MISSING", [f["code"] for f in report["findings"]])

    def test_15_apple_build_missing_gamecontroller_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/build_ios.sh", "link libuu_bbcpu.a libuu_zydis.a\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("APPLE_BUILD_MISSING_BBCPU_OR_GAMECONTROLLER", [f["code"] for f in report["findings"]])

    def test_16_apple_macos_hardened_runtime_conflict_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "docs/apple/signing.md", "# Signing notes without jit policy\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("APPLE_MACOS_HARDENED_RUNTIME_MAP_JIT_CONFLICT", [f["code"] for f in report["findings"]])

    def test_17_recomp_pipeline_dylib_only_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/recomp/src/pipeline.rs", 'let args = ["-dynamiclib", "out.dylib"];\n')
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("RECOMP_PIPELINE_DYLIB_ONLY", [f["code"] for f in report["findings"]])

    def test_18_recomp_c_dlopen_only_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "apple/vendor/bbcpu/src/cpu/recomp.c", "void *h = dlopen(path, 0);\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("RECOMP_C_DLOPEN_ONLY", [f["code"] for f in report["findings"]])

    def test_19_recomp_macos_bb_recomp_lib_unwired_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/launch.rs", "pub fn launch() {}\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("RECOMP_MACOS_BB_RECOMP_LIB_UNWIRED", [f["code"] for f in report["findings"]])

    def test_20_uu_recomp_bypasses_prepatch_gates_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/recomp/src/main.rs", "fn main() { compile(); }\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            self.assertIn("UU_RECOMP_BYPASSES_PREPATCH_GATES", [f["code"] for f in report["findings"]])

    def test_21_prepare_ignores_target_recipe_and_ios_cable_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/prepare.rs", "pub fn prepare() {}\n")
            _write(root, "crates/core/src/recipe.rs", "const STEP: &str = \"install by cable\";\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("PREPARE_IGNORES_TARGET_RECIPE", codes)
            self.assertIn("RECIPE_IOS_OBSOLETE_CABLE_STEP", codes)

    def test_22_apple_ci_workflow_missing_paths_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, ".github/workflows/apple-ios.yml", "on:\n  push:\n    paths:\n      - 'apple/**'\n")
            _write(root, ".github/workflows/apple-gpu.yml", "on:\n  push:\n    paths:\n      - 'docs/**'\n")
            rc, report = self._run_strict(root)
            self.assertEqual(rc, 1)
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("APPLE_IOS_WORKFLOW_MISSING_PATHS", codes)
            self.assertIn("APPLE_GPU_WORKFLOW_MISSING_PATHS", codes)

    def test_23_nonstrict_cli_returns_zero_on_repo_root(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CHECKER.main(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["wave"], 57)
        self.assertEqual(report["schema_version"], 1)
        self.assertIn("findings", report)

    def test_24_source_hygiene_and_teaching_guides(self) -> None:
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
