#!/usr/bin/env python3
"""Unit tests for tools/check_runtime_intra_ffi.py (Wave 3, Refs #959)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_runtime_intra_ffi.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_runtime_intra_ffi", TOOL_PATH)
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


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = MOD.main(argv)
    return code, buf.getvalue()


class TestRuntimeIntraFfi(unittest.TestCase):
    def _write_clean_repo(self, root: Path) -> None:
        _write(
            root,
            "crates/runtime/src/services.rs",
            """
            pub fn open_local<'a>(path: &'a str) -> i32 {
                let _ = path;
                0
            }
            pub fn invitation_term(handle: u32) {
                dialog_term(handle);
            }
            """,
        )
        _write(
            root,
            "crates/runtime/src/trophy.rs",
            "pub fn trophy_dir() -> &'static str { \"/tmp/trophies\" }\n",
        )
        _write(
            root,
            "crates/runtime/src/pad/hooks.rs",
            "pub fn set_ndgi(val: u32) { let _ = val; }\n",
        )
        _write(
            root,
            "crates/runtime/src/pad/host.rs",
            "pub fn poll_pad() -> u32 { 0 }\n",
        )
        _write(
            root,
            "crates/runtime/src/abi/host.rs",
            """
            pub fn resolve_chain() {}
            pub fn report_modules() {}
            """,
        )

    def test_clean_repo_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_clean_repo(root)
            code, out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            data = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual(data["total_findings"], 0)
            self.assertEqual(data["counts"], {"intra_ffi": 0, "boundary_duplication": 0})
            self.assertEqual(data["missing_files"], [])

    def test_detects_all_findings_with_accurate_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "\n".join(
                    [
                        'extern "C" {',
                        "    fn runtime_file_open(p: *const u8) -> i32;",
                        "    fn runtime_file_read(fd: i32) -> i32;",
                        "}",
                        "pub fn pick() {",
                        "    unsafe { runtime_savedata_pick(0); }",
                        "}",
                        "pub fn sceAppContentAddcontMount() -> i32 { 0 }",
                        "pub fn invitation_term() {",
                        "    DIALOGS.lock().clear();",
                        "}",
                    ]
                )
                + "\n",
            )
            _write(
                root,
                "crates/runtime/src/trophy.rs",
                "\n".join(
                    [
                        "// header comment",
                        "pub type UserDirFn = extern \"C\" fn() -> *const u8;",
                    ]
                )
                + "\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/hooks.rs",
                "\n".join(
                    [
                        'extern "C" {',
                        "    fn runtime_ndgi_set(v: u32);",
                        "}",
                    ]
                )
                + "\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/host.rs",
                "\n".join(
                    [
                        "pub fn bench() {",
                        "    unsafe { uncharted_benchmark_pad(1); }",
                        "}",
                    ]
                )
                + "\n",
            )
            _write(
                root,
                "crates/runtime/src/abi/host.rs",
                "\n".join(
                    [
                        "pub fn resolve_chain() {}",
                        "pub fn report_modules() {}",
                        "pub fn resolve_chain() {}",
                    ]
                )
                + "\n",
            )

            strict_code, strict_out = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(strict_code, 1)
            data = json.loads(strict_out)

            non_strict_code, _ = _run_cli(["--root", str(root), "--json"])
            self.assertEqual(non_strict_code, 0)

            by_id = {f["id"]: f for f in data["findings"]}
            expected = {
                "services_extern_c_file_io": 2,
                "services_savedata_c_entry": 6,
                "services_split_app_content": 8,
                "services_invitation_term_direct_mutation": 10,
                "trophy_user_dir_fn_indirection": 2,
                "pad_hooks_extern_c_ndgi": 2,
                "pad_host_benchmark_c_entry": 2,
                "abi_host_duplicate_loader_fns": 3,
            }
            self.assertEqual(set(by_id.keys()), set(expected.keys()))
            for fid, expected_line in expected.items():
                self.assertEqual(by_id[fid]["line"], expected_line, f"Line mismatch for {fid}")
            self.assertEqual(data["counts"]["intra_ffi"], 5)
            self.assertEqual(data["counts"]["boundary_duplication"], 3)

    def test_comments_strings_lifetimes_and_raw_strings_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/services.rs",
                """
                /* outer /* nested extern "C" { fn runtime_file_open(); } */ */
                // runtime_savedata_pick();
                pub fn clean<'a>(s: &'a str) -> &'static str {
                    let _brace = '{';
                    let _quote = '"';
                    let _esc = '\\'';
                    let _doc = r#"extern "C" { fn runtime_file_open(); } fn sceAppContentAddcontMount()"#;
                    let _ = (s, "runtime_savedata_pick()");
                    "ok"
                }
                """,
            )
            _write(
                root,
                "crates/runtime/src/trophy.rs",
                "// type UserDirFn = extern \"C\" fn();\npub const MSG: &str = r#\"fn runtime_trophy_bind()\"#;\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/hooks.rs",
                "/* extern \"C\" { fn runtime_ndgi_set(); } */\npub fn ok() {}\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/host.rs",
                'pub const S: &str = "uncharted_benchmark_pad(0)";\n',
            )
            _write(
                root,
                "crates/runtime/src/abi/host.rs",
                """
                // pub fn resolve_chain() {}
                pub fn resolve_chain() {}
                /* pub fn report_modules() {} */
                pub fn report_modules() {}
                """,
            )
            code, out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            data = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual(data["total_findings"], 0)

    def test_missing_files_do_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, out = _run_cli(["--repo-root", str(root), "--json", "--strict"])
            data = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual(data["total_findings"], 0)
            self.assertEqual(len(data["missing_files"]), 5)

    def test_live_repo_non_strict_smoke(self) -> None:
        code, out = _run_cli(["--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertIn("findings", data)
        self.assertIn("missing_files", data)
        self.assertIn("counts", data)
        self.assertIn("total_findings", data)
        self.assertIn("intra_ffi", data["counts"])
        self.assertIn("boundary_duplication", data["counts"])


if __name__ == "__main__":
    unittest.main()
