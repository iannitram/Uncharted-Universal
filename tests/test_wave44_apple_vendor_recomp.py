#!/usr/bin/env python3
"""Unit tests for tools/check_apple_vendor_recomp.py (Wave 3, Refs #929, #928)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "check_apple_vendor_recomp.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_apple_vendor_recomp", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {TOOL_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = MOD.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestAppleVendorRecomp(unittest.TestCase):
    def _write_clean_repo(self, root: Path) -> None:
        _write(
            root,
            "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
            """
            #include <elf.h>
            #include <stdint.h>
            extern uint64_t bb_image_base;
            void *runtime_low_map(uint64_t size);
            int cc_of(int op) { return op & 0xf; }
            """,
        )
        _write(
            root,
            "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
            """
            #include <stdint.h>
            extern uint64_t bb_image_base;
            void *runtime_low_map(uint64_t size);
            """,
        )
        _write(
            root,
            "tests/recomp/host.c",
            """
            #include <elf.h>
            #include <stdint.h>
            uint64_t bb_image_base = 0;
            void *runtime_low_map(uint64_t size) { (void)size; return 0; }
            """,
        )
        _write(
            root,
            "tests/apple_nojit/backend_bbcpu.c",
            """
            #include <stdint.h>
            extern uint64_t bb_image_base;
            """,
        )
        _write(
            root,
            "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
            """
            #include <elf.h>
            int scan_image(void) { return 0; }
            """,
        )
        _write(
            root,
            "crates/core/src/prepare.rs",
            """
            pub fn load_image<'a>(bytes: &'a [u8]) -> &'a [u8] {
                let marker = r#"clean_prepare_marker"#;
                let _ = marker;
                bytes
            }
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/interp.c",
            """
            int interp_step(void) { return 0; }
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
            """
            int jit_step(void) { return 0; }
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/record.c",
            """
            int record_step(void) { return 0; }
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/recomp.c",
            """
            int recomp_step(void) { return 0; }
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/bbcpu_config.h",
            """
            #pragma once
            #define BBCPU_CLEAN 1
            """,
        )
        _write(
            root,
            "crates/recomp/build.rs",
            """
            fn main() {
                let os = std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
                if os != "ios" {
                    let _jit = "jit_arm64.c";
                }
            }
            """,
        )

    def _write_dirty_repo(self, root: Path) -> None:
        _write(
            root,
            "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
            """
            typedef struct { unsigned char e_ident[16]; } Elf64_Ehdr;
            uint64_t bb_image_base = 0;
            void *runtime_low_map(uint64_t sz) { (void)sz; return 0; }
            int cc_of(int op) { return op; }
            const char *area = "Sickroom";
            """,
        )
        _write(
            root,
            "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
            """
            uint64_t bb_image_base = 0;
            void *runtime_low_map(uint64_t sz) { (void)sz; return 0; }
            """,
        )
        _write(
            root,
            "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
            """
            struct Elf64_Phdr { uint32_t p_type; };
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/interp.c",
            """
            static const int jcc[16] = { 0 };
            """,
        )
        _write(
            root,
            "apple/vendor/bbcpu/src/cpu/bbcpu_config.h",
            """
            #define BB_RECOMP_ANNOTATIONS 1
            void hooked_malloc(void);
            """,
        )
        _write(
            root,
            "crates/recomp/build.rs",
            """
            fn main() {
                let _jit = "jit_arm64.c";
            }
            """,
        )

    def test_clean_synthetic_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_clean_repo(root)
            code, out, err = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, msg=err or out)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(payload["summary"]["total"], 0)
            self.assertEqual(payload["summary"]["by_rule"], {})
            self.assertEqual(payload["findings"], [])
            self.assertEqual(payload["missing_files"], [])

    def test_dirty_synthetic_repo_triggers_all_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_dirty_repo(root)
            code_strict, out_strict, _ = _run_cli(
                ["--repo-root", str(root), "--json", "--strict"]
            )
            self.assertEqual(code_strict, 1)
            payload = json.loads(out_strict)
            rules = {item["rule"] for item in payload["findings"]}
            self.assertEqual(
                rules,
                {
                    "duplicate_runtime_low_map_stubs",
                    "duplicate_elf64_parsers",
                    "duplicate_x86_cc_tables",
                    "ios_unconditional_jit_and_bb_hooks",
                },
            )
            self.assertEqual(payload["total_findings"], payload["summary"]["total"])

            code_nonstrict, out_nonstrict, _ = _run_cli(["--repo-root", str(root), "--json"])
            self.assertEqual(code_nonstrict, 0)
            self.assertEqual(json.loads(out_nonstrict)["total_findings"], payload["total_findings"])

    def test_commented_out_occurrences_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
                """
                // void *runtime_low_map(uint64_t sz) { return 0; }
                /* /* uint64_t bb_image_base = 0; struct Elf64_Ehdr { int x; }; */ */
                // int cc_of(int op) { return op; }
                // hooked_foo BB_RECOMP_ANNOTATIONS Sickroom
                int ok(void) { return 1'000'000; }
                """,
            )
            _write(
                root,
                "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
                """
                /* void *runtime_low_map(uint64_t sz) { return 0; } */
                /* uint64_t bb_image_base = 0; */
                int fuzz_ok(void) { return 0; }
                """,
            )
            _write(
                root,
                "crates/recomp/build.rs",
                """
                // let _jit = "jit_arm64.c";
                /* /* let _other = "jit_arm64.c"; */ */
                fn main() {}
                """,
            )
            code, out, err = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0, msg=err or out)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)

    def test_empty_repo_and_invalid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, out, _ = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["total_findings"], 0)
            self.assertTrue(len(payload["missing_files"]) > 0)

            missing = root / "does_not_exist"
            bad_code, _, bad_err = _run_cli(["--repo-root", str(missing)])
            self.assertEqual(bad_code, 2)
            self.assertTrue(bad_err)

    def test_live_repo_smoke_json(self) -> None:
        code, out, err = _run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(code, 0, msg=err)
        payload = json.loads(out)
        self.assertIn("findings", payload)
        self.assertIn("missing_files", payload)
        self.assertIn("summary", payload)
        self.assertIn("total_findings", payload)
        self.assertIsInstance(payload["findings"], list)
        self.assertIsInstance(payload["missing_files"], list)
        self.assertIsInstance(payload["summary"], dict)
        self.assertIsInstance(payload["summary"]["total"], int)
        self.assertIsInstance(payload["summary"]["by_rule"], dict)
        self.assertEqual(payload["total_findings"], payload["summary"]["total"])


if __name__ == "__main__":
    unittest.main()
