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
    / "check_wave65_peers_apple_vendor_dedup_arm64_hle_and_ios_static.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "check_wave65_peers_apple_vendor_dedup_arm64_hle_and_ios_static",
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


def _build_clean_tree(root: Path) -> None:
    _write(
        root,
        "PEERS.md",
        "# Peers\n"
        "## Imported code\n"
        "- #427 imported/closed\n"
        "- #450 imported/closed\n"
        "- Wozzardman/shadp2p (GPL-2.0-only)\n"
        "- IFreemz/shadPS4-Bloodborne-DLSS-FSR (MIT)\n",
    )
    _write(
        root,
        "gpu/VENDOR.txt",
        "Wozzardman/shadp2p\nIFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        '#include "bb_stubs.h"\n#include "elf64_loader.h"\nint main(void) { return 0; }\n',
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        '#include "elf64_loader.h"\nvoid scan_elf(void) {}\n',
    )
    _write(
        root,
        "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
        "extern void *runtime_low_map(void);\n",
    )
    _write(
        root,
        "tests/recomp/host.c",
        'extern void *runtime_low_map(void);\n#include "elf64_loader.h"\n',
    )
    _write(
        root,
        "tests/apple_nojit/backend_bbcpu.c",
        "void *runtime_low_map(void) { return 0; }\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/cpu_internal.h",
        "#pragma once\nstatic inline int cc_of(int op) { return op; }\n",
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/interp.c",
        '#include "cpu_internal.h"\n',
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
        '#if !BB_NO_JIT\n#include "cpu_internal.h"\n#endif\n',
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/record.c",
        '#include "cpu_internal.h"\n',
    )
    _write(
        root,
        "apple/vendor/bbcpu/src/cpu/recomp.c",
        "void bb_recomp_init(void) {}\n",
    )
    _write(
        root,
        "crates/recomp/build.rs",
        "// skip jit_arm64.c on aarch64-apple-ios\n",
    )
    _write(
        root,
        "crates/runtime/src/abi.rs",
        "macro_rules! guest { () => {}; }\npub fn runtime_resolve() {}\n",
    )
    _write(
        root,
        "crates/runtime/src/lib.rs",
        "pub mod content;\npub mod sync;\n",
    )
    _write(
        root,
        "crates/runtime/src/memory.rs",
        "// memory::abi supports macos and ios over AppleHost\n",
    )
    for rel in (
        "crates/runtime/src/pad.rs",
        "crates/runtime/src/ajm.rs",
        "crates/runtime/src/audio.rs",
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/rtc.rs",
        "crates/runtime/src/time.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/savedata/guest.rs",
    ):
        _write(root, rel, "guest!();\npub fn runtime_mod_resolve() {}\n")
    for rel in (
        "crates/runtime/src/pad/hooks.rs",
        "crates/runtime/src/pad/u2sniper.rs",
    ):
        _write(root, rel, "// bbcpu_set_trap_handler BbGuestRegs android_fex\n")
    _write(
        root,
        "crates/runtime/src/loader/entry.rs",
        "// Apple aarch64 BbHostArgs bbcpu_hostcall -> runtime_resolve\n",
    )
    _write(
        root,
        "crates/runtime/src/memory/apple.rs",
        '#[no_mangle] pub unsafe extern "C" fn runtime_low_map() {}\n'
        "pub static runtime_disabled_optimizations: u64 = 0;\n"
        "pub static runtime_disabled_optimizations2: u64 = 0;\n",
    )
    _write(
        root,
        "apple/build_ios.sh",
        "#!/usr/bin/env bash\n"
        "# links libuu_bbcpu.a libuu_zydis.a -framework GameController SDL3 libgame_aot.a\n",
    )
    _write(
        root,
        "apple/check_ios.sh",
        "#!/usr/bin/env bash\n"
        "# verify static .a archive linkage and thin ipa\n",
    )
    _write(
        root,
        "packaging/rust_faces.sh",
        "#!/usr/bin/env bash\n"
        "# links libuu_bbcpu.a libuu_zydis.a -framework GameController SDL3\n",
    )
    _write(
        root,
        "docs/apple/signing.md",
        "# Signing\nHardened Runtime: BB_NO_JIT default or com.apple.security.cs.allow-jit\n",
    )
    _write(
        root,
        "crates/recomp/src/pipeline.rs",
        "// arm64-apple-ios15.0 iphonesimulator xcrun --sdk iphoneos --show-sdk-path libtool -static\n",
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        "// resolve and pass BB_RECOMP_LIB on macOS\n",
    )
    _write(
        root,
        "packaging/macos/bundle.sh",
        "#!/usr/bin/env bash\n"
        "# bundle uu-recomp and set BB_RECOMP_LIB\n",
    )
    _write(
        root,
        "crates/core/src/recipe.rs",
        "// SideStore .ipa + Dropbox GameAssetManifest staging\n",
    )
    pre_aot = (
        "dump::check();\n"
        "games::check_revision();\n"
        "uses_own_eboot();\n"
        "link_modules();\n"
        "render_size::patch_image();\n"
        "patches::compile();\n"
        "bbcpu_recomp_hash();\n"
    )
    _write(root, "crates/core/src/prepare.rs", pre_aot)
    _write(root, "crates/recomp/src/main.rs", pre_aot)
    _write(
        root,
        "crates/recomp/src/tools.rs",
        "// std::env::current_exe() bundle-relative lookup\n",
    )


class TestWave65Wave5Auditor(unittest.TestCase):
    def test_baseline_clean_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.audit_repo(root), [])
            report = _MOD.build_report(root)
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)

    def test_issue_847_flags_partial_427_heading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "PEERS.md",
                "## Shader scalar and conversion imports (#427, partial)\n"
                "## Imported code\n"
                "- #427 #450 imported\n"
                "- Wozzardman/shadp2p\n"
                "- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
            )
            findings = _MOD.check_issue_847(root)
            self.assertTrue(any("partial" in f.message for f in findings))

    def test_issue_847_flags_missing_imported_repos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(root, "PEERS.md", "# Peers\n## Imported code\n- #427 #450 closed\n")
            findings = _MOD.check_issue_847(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_issue_847_clean_when_provenance_matches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_847(root), [])

    def test_issue_929_flags_duplicate_runtime_low_map(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                "void *runtime_low_map(void) { return 0; }\n",
            )
            findings = _MOD.check_issue_929(root)
            self.assertTrue(any("runtime_low_map" in f.message for f in findings))

    def test_issue_929_flags_duplicate_elf64_structs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
                "typedef struct { int a; } Elf64_Ehdr;\n",
            )
            _write(
                root,
                "tests/recomp/host.c",
                "typedef struct { int a; } Elf64_Ehdr;\n",
            )
            findings = _MOD.check_issue_929(root)
            self.assertTrue(any("Elf64_Ehdr" in f.message for f in findings))

    def test_issue_929_clean_when_deduplicated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_929(root), [])

    def test_issue_928_flags_duplicate_cc_of_and_leftovers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/interp.c",
                "static int cc_of(int x) { return x; }\n",
            )
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/recomp.c",
                'void bb_recomp_init(void) { /* hooked_NN "Sickroom" */ }\n',
            )
            findings = _MOD.check_issue_928(root)
            self.assertTrue(any("cc_of" in f.message for f in findings))
            self.assertTrue(any("hooked_NN" in f.message for f in findings))

    def test_issue_928_flags_ungated_ios_jit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
                '#include "cpu_internal.h"\n',
            )
            _write(root, "crates/recomp/build.rs", "// unconditional build\n")
            findings = _MOD.check_issue_928(root)
            self.assertTrue(any("BB_NO_JIT" in f.message for f in findings))

    def test_issue_928_clean_when_shared_and_gated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_928(root), [])

    def test_issue_880_flags_none_runtime_resolve_and_gated_mod(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/abi.rs",
                '#[cfg(not(target_arch = "x86_64"))]\npub fn runtime_resolve() -> Option<usize> { None }\n',
            )
            _write(
                root,
                "crates/runtime/src/lib.rs",
                '#[cfg(target_arch = "x86_64")]\npub mod content;\npub mod sync;\n',
            )
            findings = _MOD.check_issue_880(root)
            self.assertTrue(any("None" in f.message for f in findings))
            self.assertTrue(any("content" in f.message for f in findings))

    def test_issue_880_flags_missing_guest_macro_and_win64_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/pad.rs",
                'extern "sysv64" fn pad_fn() {}\n',
            )
            _write(
                root,
                "crates/runtime/src/pad/hooks.rs",
                'extern "win64" fn hook() {}\n',
            )
            findings = _MOD.check_issue_880(root)
            self.assertTrue(any(f.file == "crates/runtime/src/pad.rs" for f in findings))
            self.assertTrue(any(f.file == "crates/runtime/src/pad/hooks.rs" for f in findings))

    def test_issue_880_clean_when_cross_arch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_880(root), [])

    def test_issue_878_flags_exit_3_stub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/runtime/src/loader/entry.rs",
                "std::process::exit(3);\n",
            )
            findings = _MOD.check_issue_878(root)
            self.assertTrue(any("exit(3)" in f.message for f in findings))

    def test_issue_878_flags_missing_gamecontroller_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/build_ios.sh",
                "# links libuu_bbcpu.a libuu_zydis.a SDL3 libgame_aot.a\n",
            )
            findings = _MOD.check_issue_878(root)
            self.assertTrue(any("GameController" in f.message for f in findings))

    def test_issue_878_clean_when_bridge_and_links_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_878(root), [])

    def test_issue_874_flags_missing_ios_static_archive_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/recomp/src/pipeline.rs",
                "// clang -dynamiclib out.dylib\n",
            )
            findings = _MOD.check_issue_874(root)
            self.assertGreaterEqual(len(findings), 2)

    def test_issue_874_flags_embedded_dylib_in_frameworks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "apple/check_ios.sh",
                "# .a check Frameworks/libaot.dylib\n",
            )
            findings = _MOD.check_issue_874(root)
            self.assertTrue(any("Frameworks" in f.message for f in findings))

    def test_issue_874_clean_when_static_archive_wired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_874(root), [])

    def test_issue_873_flags_obsolete_install_by_cable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/core/src/recipe.rs",
                "// INSTALL_BY_CABLE: install by cable\n",
            )
            findings = _MOD.check_issue_873(root)
            self.assertTrue(any("INSTALL_BY_CABLE" in f.message for f in findings))

    def test_issue_873_flags_patch_after_hash_ordering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            _write(
                root,
                "crates/core/src/prepare.rs",
                "dump::check();\ngames::check_revision();\nuses_own_eboot();\n"
                "link_modules();\nbbcpu_recomp_hash();\nrender_size::patch_image();\npatches::compile();\n",
            )
            findings = _MOD.check_issue_873(root)
            self.assertTrue(any("BEFORE" in f.message for f in findings))

    def test_issue_873_clean_when_gates_ordered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            self.assertEqual(_MOD.check_issue_873(root), [])

    def test_cli_json_report_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], 65)
            self.assertEqual(payload["issues"], list(_MOD.ISSUES))
            self.assertTrue(payload["clean"])

    def test_cli_strict_exit_codes_and_issues_contract(self) -> None:
        self.assertEqual(_MOD.ISSUES, (847, 929, 928, 880, 878, 874, 873))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)
            # Warning-only finding: drop repo name from gpu/VENDOR.txt
            _write(root, "gpu/VENDOR.txt", "Wozzardman/shadp2p\n")
            buf_normal = io.StringIO()
            with contextlib.redirect_stdout(buf_normal):
                rc_normal = _MOD.main(["--root", str(root), "--json"])
            self.assertEqual(rc_normal, 0)
            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = _MOD.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
