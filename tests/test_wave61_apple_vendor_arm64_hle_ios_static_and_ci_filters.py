# Teaching guide — What it does: Hermetic unittest suite (24 tests) for Wave 61 Wave 4 Apple/ARM64/bbcpu/CI auditor.
# How it fits: Verifies clean baselines, drift mutations, brace scanning, CLI flags, headers, and zero forbidden tokens.
# What to read next: tools/check_wave61_apple_vendor_arm64_hle_ios_static_and_ci_filters.py.
#
# License: GPL-2.0-only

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

BASE_DIR = Path(__file__).resolve().parent.parent
AUDITOR_PATH = BASE_DIR / "tools" / "check_wave61_apple_vendor_arm64_hle_ios_static_and_ci_filters.py"
PLAN_PATH = BASE_DIR / "docs" / "wave61-apple-arm64-ios-static-android-relay-boot-and-governance-plan.md"

_SPEC = importlib.util.spec_from_file_location("wave61_w4_auditor", AUDITOR_PATH)
assert _SPEC and _SPEC.loader
AUDITOR = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = AUDITOR
_SPEC.loader.exec_module(AUDITOR)


def _write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "vendor/bbrecomp.c", '#include "recomp_stubs.h"\n#include "elf_loader.h"\n#ifndef BB_NO_JIT\nvoid hooked_01(void) {}\n#endif\n')
    _write(root, "vendor/fuzz_recomp.c", '#include "recomp_stubs.h"\n')
    _write(root, "vendor/scan.c", '#include "elf_loader.h"\n')
    _write(root, "tests/recomp/host.c", '#include "recomp_stubs.h"\n#include "elf_loader.h"\n')
    _write(root, "tests/apple_nojit/backend_bbcpu.c", '#include "recomp_stubs.h"\n')
    _write(root, "vendor/interp.c", '#include "x86_helpers.h"\n')
    _write(root, "vendor/jit_arm64.c", "#if !defined(BB_NO_JIT)\nvoid jit_emit(void) {}\n#endif\n")
    _write(root, "vendor/record.c", '#include "x86_helpers.h"\n')
    _write(
        root,
        "crates/runtime/src/abi.rs",
        'pub fn runtime_resolve() {}\nmacro_rules! guest { ($f:ident) => { #[cfg(target_arch = "aarch64")] extern "C" fn $f() {} } }\nstruct AppleHost;\nimpl AppleHost { fn m() { /* memory::abi */ } }\n',
    )
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        "pub struct BbHostArgs;\npub fn runtime_low_map() {}\npub fn runtime_disabled_optimizations() {}\npub fn runtime_disabled_optimizations2() {}\n",
    )
    _write(
        root,
        "apple/build_ios.sh",
        "libuu_bbcpu.a libuu_zydis.a libSDL3 -framework GameController\n",
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        "libuu_bbcpu.a libuu_zydis.a libSDL3 -framework GameController\n",
    )
    _write(
        root,
        "docs/apple/signing.md",
        "macOS Hardened Runtime uses MAP_JIT with com.apple.security.cs.allow-jit.\n",
    )
    _write(
        root,
        "crates/recomp/src/pipeline.rs",
        '// macos uses BB_RECOMP_LIB .dylib; ios uses -target arm64-apple-ios15.0 libuu_recomp.a bb_recomp_init\n',
    )
    _write(
        root,
        "apple/check_ios.sh",
        "if [ -d Frameworks/ ]; then exit 1; fi\notool -L app\n",
    )
    _write(
        root,
        "crates/recomp/src/driver.rs",
        "dump::check();\ngames::check_revision();\nuses_own_eboot();\nlink_modules();\nrender_size::patch_image();\npatches::compile();\nlet h = bbcpu_recomp_hash();\n",
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        'fn recipe_for() -> Vec<&str> { vec!["build ios static archive", "sideload"] }\n',
    )
    common_paths = (
        "on:\n  push:\n    paths:\n"
        "      - crates/runtime/src/**\n"
        "      - crates/runtime/Cargo.toml\n"
        "      - crates/core/**\n"
        "      - Cargo.toml\n"
        "      - Cargo.lock\n"
        "      - apple/**\n"
    )
    _write(root, ".github/workflows/apple-ios.yml", common_paths)
    _write(root, ".github/workflows/apple-gpu.yml", common_paths + "      - gpu/**\n")


class TestWave61Wave4Auditor(unittest.TestCase):
    def test_clean_baseline_has_no_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            self.assertEqual(AUDITOR.audit_repo(root), [])

    def test_issue_929_flags_duplicated_runtime_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "bbrecomp.c", "void *runtime_low_map = 0;\n")
            _write(root, "fuzz_recomp.c", "int bb_image_base;\n")
            _write(root, "tests/recomp/host.c", "void *runtime_low_map = 0;\n")
            _write(root, "tests/apple_nojit/backend_bbcpu.c", "int bb_image_base;\n")
            codes = {f.code for f in AUDITOR.check_issue_929(root)}
            self.assertIn("BBCPU_DUP_RUNTIME_STUBS", codes)

    def test_issue_929_flags_duplicated_elf_parsers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "bbrecomp.c", "Elf64_Ehdr ehdr;\n")
            _write(root, "scan.c", "Elf64_Phdr phdr;\n")
            _write(root, "tests/recomp/host.c", "Elf64_Ehdr eh;\n")
            codes = {f.code for f in AUDITOR.check_issue_929(root)}
            self.assertIn("BBCPU_DUP_ELF_PARSER", codes)

    def test_issue_929_passes_with_shared_loader_and_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "bbrecomp.c", '#include "recomp_stubs.h"\n#include "elf_loader.h"\nElf64_Ehdr e;\n')
            _write(root, "scan.c", '#include "elf_loader.h"\nElf64_Phdr p;\n')
            self.assertEqual(AUDITOR.check_issue_929(root), [])

    def test_issue_928_flags_duplicated_x86_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "interp.c", "int cc_of(int x) { return x; }\n")
            _write(root, "record.c", "int cc_of(int x) { return x; }\n")
            codes = {f.code for f in AUDITOR.check_issue_928(root)}
            self.assertIn("BBCPU_DUP_X86_HELPERS", codes)

    def test_issue_928_flags_ungated_jit_and_bloodborne_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "jit_arm64.c", "void jit_emit(void) {}\n")
            _write(root, "bbrecomp.c", "void hooked_01(void) {}\n#define BB_RECOMP_ANNOTATIONS 1\n")
            codes = {f.code for f in AUDITOR.check_issue_928(root)}
            self.assertIn("BBCPU_UNGATED_JIT_ARM64", codes)
            self.assertIn("BBCPU_UNGATED_BB_HOOKS", codes)

    def test_issue_928_passes_when_bb_no_jit_gates_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "jit_arm64.c", "#ifndef BB_NO_JIT\nvoid jit_emit(void) {}\n#endif\n")
            _write(root, "bbrecomp.c", "#if !defined(BB_NO_JIT)\nvoid hooked_01(void) {}\n#endif\n")
            self.assertEqual(AUDITOR.check_issue_928(root), [])

    def test_issue_880_flags_x86_only_hle_resolver_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/src/hle/mod.rs", '#[cfg(target_arch = "x86_64")]\npub mod audio;\n')
            codes = {f.code for f in AUDITOR.check_issue_880(root)}
            self.assertIn("HLE_X86_ONLY_GATE", codes)

    def test_issue_880_flags_hardcoded_sysv64_in_guest_macro(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/abi.rs",
                'macro_rules! guest { ($f:ident) => { extern "sysv64" fn $f() {} } }\n',
            )
            codes = {f.code for f in AUDITOR.check_issue_880(root)}
            self.assertIn("GUEST_MACRO_HARDCODED_SYSV64", codes)

    def test_issue_880_flags_missing_apple_host_and_trap_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/apple.rs",
                'struct AppleHost;\n#[cfg(target_arch = "x86_64")] fn h() { bbcpu_set_trap_handler(); }\n',
            )
            codes = {f.code for f in AUDITOR.check_issue_880(root)}
            self.assertIn("APPLE_HOST_MISSING_MEMORY_ABI", codes)
            self.assertIn("TRAP_OR_FEX_HOOK_X86_ONLY", codes)

    def test_issue_878_flags_unconditional_stub_exit_3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/src/loader/entry.rs", "pub fn run() -> i32 { return 3; }\n")
            codes = {f.code for f in AUDITOR.check_issue_878(root)}
            self.assertIn("APPLE_ENTRY_STUB_EXIT_3", codes)

    def test_issue_878_flags_missing_bb_host_args_and_runtime_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/src/loader/entry.rs", "pub fn run() -> i32 { 0 }\n")
            codes = {f.code for f in AUDITOR.check_issue_878(root)}
            self.assertIn("APPLE_MISSING_BB_HOST_ARGS", codes)
            self.assertIn("APPLE_MISSING_RUNTIME_EXPORT", codes)

    def test_issue_878_flags_missing_ios_link_flags_and_map_jit_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "apple/build_ios.sh", "echo building\n")
            _write(root, "docs/apple/signing.md", "Uses MAP_JIT with no entitlement note.\n")
            codes = {f.code for f in AUDITOR.check_issue_878(root)}
            self.assertIn("APPLE_MISSING_LINK_DEP", codes)
            self.assertIn("APPLE_MAP_JIT_ENTITLEMENT_MISMATCH", codes)

    def test_issue_874_flags_dylib_only_pipeline_without_ios_static_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/recomp/src/pipeline.rs", 'let out = "libgame.dylib"; // macos\n')
            _write(root, "apple/check_ios.sh", "echo ok\n")
            codes = {f.code for f in AUDITOR.check_issue_874(root)}
            self.assertIn("RECOMP_IOS_STATIC_ARCHIVE_MISSING", codes)
            self.assertIn("RECOMP_MACOS_DYLIB_ENV_MISSING", codes)
            self.assertIn("CHECK_IOS_MISSING_DYLIB_GUARD", codes)

    def test_issue_874_passes_with_ios_static_archive_and_macos_recomp_lib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/recomp/src/pipeline.rs",
                'let t = "-target arm64-apple-ios15.0"; let a = "libuu_recomp.a"; // bb_recomp_init macos BB_RECOMP_LIB\n',
            )
            _write(root, "apple/check_ios.sh", "otool -L app\n")
            self.assertEqual(AUDITOR.check_issue_874(root), [])

    def test_issue_873_flags_bypassed_m11_and_prepatch_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/recomp/src/driver.rs", "let h = bbcpu_recomp_hash();\n")
            codes = {f.code for f in AUDITOR.check_issue_873(root)}
            self.assertIn("RECOMP_BYPASSES_PREPATCH_PARITY", codes)

    def test_issue_873_flags_legacy_ios_recipe_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/core/src/recipe.rs",
                'fn recipe_for() -> Vec<&str> { vec!["build ios app", "install by cable"] }\n',
            )
            codes = {f.code for f in AUDITOR.check_issue_873(root)}
            self.assertIn("IOS_RECIPE_LEGACY_PLACEHOLDER", codes)

    def test_issue_695_flags_missing_apple_workflow_path_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, ".github/workflows/apple-ios.yml", "on:\n  push:\n    paths:\n      - apple/**\n")
            _write(root, ".github/workflows/apple-gpu.yml", "on:\n  push:\n")
            codes = {f.code for f in AUDITOR.check_issue_695(root)}
            self.assertIn("APPLE_CI_MISSING_PATH_TRIGGER", codes)
            self.assertIn("APPLE_CI_MISSING_PATHS_BLOCK", codes)

    def test_issue_695_passes_when_workflows_and_doc_cover_required_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, ".github/workflows/apple-ios.yml", "on:\n  push:\n    paths:\n      - apple/**\n")
            _write(root, ".github/workflows/apple-gpu.yml", "on:\n  push:\n    paths:\n      - gpu/**\n")
            _write(
                root,
                "docs/ci-workflows-unblock-patch.md",
                "crates/runtime/src/** crates/runtime/Cargo.toml crates/core/** Cargo.toml Cargo.lock apple/** gpu/**\n",
            )
            self.assertEqual(AUDITOR.check_issue_695(root), [])

    def test_brace_scanner_handles_rust_lifetimes_and_comments(self) -> None:
        src = (
            "fn demo<'a>(x: &'a mut str) {\n"
            "    // }\n"
            "    /* } { */\n"
            '    let s = "}";\n'
            '    let r = r#"}"#;\n'
            "    let c = '}';\n"
            "    let esc = '\\'';\n"
            "    let ok = true;\n"
            "}"
        )
        body = AUDITOR._extract_braced_body(src, src.index("{"))
        self.assertIn("let ok = true;", body)
        self.assertIn("let esc", body)

    def test_cli_json_and_strict_and_issues_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "crates/runtime/src/loader/entry.rs", "pub fn run() -> i32 { return 3; }\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--issues", "878", "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["issues"], [878])
            self.assertGreater(payload["count"], 0)

    def test_teaching_guide_header_lines_1_to_5(self) -> None:
        for path in (AUDITOR_PATH, Path(__file__).resolve()):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide"), msg=str(path))
            self.assertTrue(lines[1].startswith("# How it fits:"), msg=str(path))
            self.assertTrue(lines[2].startswith("# What to read next:"), msg=str(path))
            self.assertEqual(lines[3], "#", msg=str(path))
            self.assertEqual(lines[4], "# License: GPL-2.0-only", msg=str(path))

    def test_plan_doc_covers_all_14_issues(self) -> None:
        text = PLAN_PATH.read_text(encoding="utf-8")
        for issue in (929, 928, 880, 878, 874, 873, 695, 916, 852, 917, 620, 821, 671, 23):
            self.assertIn(f"#{issue}", text, msg=f"Plan doc missing #{issue}")

    def test_no_forbidden_game_data_tokens_in_wave61_files(self) -> None:
        title_re = re.compile("CU" + "SA" + r"\d{5}")
        dump_tok = "dvdroot_" + "ps4"
        for path in (AUDITOR_PATH, PLAN_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(title_re.search(text), msg=f"Forbidden title ID in {path}")
            self.assertNotIn(dump_tok, text, msg=f"Forbidden dump root token in {path}")


if __name__ == "__main__":
    unittest.main()
