# Teaching guide — What it does: Verifies the Wave 51 runtime ERRNO TLS, `// SAFETY:`, `std::os::*` portability, and docstring hygiene plan doc and checker in-process.
# How it fits: Pure Python 3 stdlib unittest suite (Train 21, Wave 2) covering issues #953, #830, #829, #827, and #824 without subprocesses.
# What to read next: tools/check_runtime_errno_safety_and_portability.py and docs/runtime-errno-safety-and-portability-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_runtime_errno_safety_and_portability.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "runtime-errno-safety-and-portability-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_runtime_errno_safety_and_portability",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


class RuntimeErrnoSafetyAndPortabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_plan_doc_contains_required_tokens(self) -> None:
        self.assertTrue(PLAN_DOC_PATH.is_file())
        text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for token in (
            "#953",
            "#830",
            "#829",
            "#827",
            "#824",
            "errno_slot",
            "0x8002_0000",
            "// SAFETY:",
            "u2sniper.rs",
            "std::os::",
            "runtime::loader",
        ):
            self.assertIn(token, text, f"Missing token {token!r} in plan doc")

    def test_find_undocumented_unsafe_blocks_helper(self) -> None:
        sample = "\n".join(
            [
                "// SAFETY: pointer is valid for the frame lifetime.",
                "unsafe {",
                "    on_frame(image, 1);",
                "}",
                "unsafe { on_frame(image, 0); } // SAFETY: single-threaded hook",
                "// comment referencing unsafe { ignored }",
                "unsafe {",
                "    on_frame(image, 2);",
                "}",
                "let _ = unsafe { 42 };",
            ]
        )
        self.assertEqual(self.checker.find_undocumented_unsafe_blocks(sample), [7, 10])

    def test_live_staging_root_report_mode_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.checker.main(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["wave"], 51)
        self.assertEqual(report["issues"], [953, 830, 829, 827, 824])
        self.assertEqual(report["schema_version"], 1)

    def test_defective_synthetic_tree_triggers_all_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/kernel.rs",
                "pub fn guest_errno(e: i32) -> i32 { 0x8002_0000 | e }\n",
            )
            _write(
                root,
                "crates/runtime/src/file.rs",
                "use std::os::unix::fs::OpenOptionsExt;\n"
                "pub fn from_host_code(e: i32) -> i32 { 0x8002_0000 | e }\n",
            )
            _write(
                root,
                "crates/runtime/src/file/guest.rs",
                "thread_local! { static ERRNO: i32 = 0; }\n"
                "fn runtime_errno() -> i32 { 0 }\n",
            )
            _write(
                root,
                "crates/runtime/src/sync.rs",
                "mod errno { pub const EBUSY: i32 = 0x8002_0010; }\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/hooks.rs",
                "pub fn tick(image: *mut u8) {\n"
                "    unsafe { super::u2sniper::on_frame(image, 1); }\n"
                "}\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/u2sniper.rs",
                "pub unsafe fn on_frame(image: *mut u8, flag: u8) {\n"
                "    unsafe { *image = flag; }\n"
                "}\n",
            )
            _write(
                root,
                "crates/runtime/src/trophy.rs",
                "// See scripts/trophies.py for export.\n"
                "use std::os::unix::fs::PermissionsExt;\n",
            )
            _write(
                root,
                "crates/runtime/src/services.rs",
                "// Mirrors compat_win.c and scripts/mods.py.\n",
            )
            _write(
                root,
                "crates/runtime/src/display.rs",
                "// Launched by run.py and runtime_thread.c.\n",
            )
            _write(
                root,
                "crates/recomp/src/guard.rs",
                "use std::os::unix::fs::symlink;\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "// apply_patches is called by src/probe.c\n",
            )
            _write(
                root,
                "crates/core/src/link.rs",
                "// output is read by src/probe.c\n",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            report = json.loads(buf.getvalue())
            codes = _all_codes(report)
            expected = {
                "split_file_guest_errno_tls_953",
                "triplicated_freebsd_errno_tables_953",
                "undocumented_unsafe_in_pad_hooks_829",
                "undocumented_unsafe_in_pad_u2sniper_829",
                "unrouted_std_os_in_runtime_file_or_trophy_827",
                "undocumented_recomp_guard_std_os_827",
                "stale_deleted_script_or_c_ref_in_runtime_830",
                "core_patches_or_link_omits_runtime_loader_824",
            }
            self.assertEqual(codes, expected)

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "crates/runtime/src/kernel.rs",
                "use crate::errno;\n"
                "pub(crate) fn errno_slot() -> *mut i32 { errno::slot() }\n",
            )
            _write(
                root,
                "crates/runtime/src/file.rs",
                "use crate::errno;\n"
                "pub fn map(e: i32) -> i32 { errno::from_host_code(e) }\n",
            )
            _write(
                root,
                "crates/runtime/src/file/guest.rs",
                "use crate::kernel::errno_slot;\n"
                "pub fn set_err(v: i32) { let _ = (errno_slot, v); }\n",
            )
            _write(
                root,
                "crates/runtime/src/sync.rs",
                "use crate::errno;\n"
                "pub fn busy() -> i32 { errno::EBUSY }\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/hooks.rs",
                "pub fn tick(image: *mut u8) {\n"
                "    // SAFETY: image is mapped for the duration of the frame hook.\n"
                "    unsafe { super::u2sniper::on_frame(image, 1); }\n"
                "}\n",
            )
            _write(
                root,
                "crates/runtime/src/pad/u2sniper.rs",
                "pub unsafe fn on_frame(image: *mut u8, flag: u8) {\n"
                "    // SAFETY: caller guarantees image is non-null and writable.\n"
                "    unsafe { *image = flag; }\n"
                "}\n",
            )
            _write(
                root,
                "crates/runtime/src/trophy.rs",
                "// Replaces the deleted scripts/trophies.py helper.\n",
            )
            _write(
                root,
                "crates/runtime/src/services.rs",
                "// Replaces legacy compat_win.c.\n",
            )
            _write(
                root,
                "crates/runtime/src/display.rs",
                "// Replaced retired run.py wrapper.\n",
            )
            _write(
                root,
                "crates/recomp/src/guard.rs",
                "// Apple-only std::os portability exception for symlink unit test.\n"
                "use std::os::unix::fs::symlink;\n",
            )
            _write(
                root,
                "crates/core/src/patches.rs",
                "// Consumed by crates/runtime::loader (and legacy src/probe.c).\n",
            )
            _write(
                root,
                "crates/core/src/link.rs",
                "// Loaded by crates/runtime::loader (and legacy src/probe.c).\n",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
