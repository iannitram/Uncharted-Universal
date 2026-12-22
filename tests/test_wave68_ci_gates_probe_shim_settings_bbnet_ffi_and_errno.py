# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 68 Wave 3 auditor (24 tests)."""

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

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave68_ci_gates_probe_shim_settings_bbnet_ffi_and_errno.py"

_SPEC = importlib.util.spec_from_file_location("wave68_w3_tool", TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
TOOL = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = TOOL
_SPEC.loader.exec_module(TOOL)

_FORBIDDEN_LITERALS: tuple[str, ...] = (
    "GPL" + "-3",
    "sub" + "process",
    "bloodborne" + "-native",
    "dvdroot" + "_ps4",
    "@t" + "r(",
    ".t" + "r(",
)
_TITLE_ID_RE = re.compile("CU" + "SA" + r"\d{5}")


def _make_synthetic_wave3_root(root: Path) -> None:
    files = {
        "tools/ci_unittest.py": "# --platform linux windows macos\n",
        "tools/expected-test-skips.json": '{"linux": [], "windows": [], "macos": []}\n',
        "tools/check_no_game_data.sh": "#!/bin/sh\n# checks .zip and .tar.gz\n",
        "crates/runtime/src/loader.rs": "// loader module\n",
        "crates/runtime/c/uncharted_run_main.c": "int main(void) { return 0; }\n",
        "crates/runtime/src/loader/entry.rs": "// entry\n",
        "crates/runtime/src/loader/image.rs": "// image\n",
        "crates/runtime/src/loader/patches.rs": "// patches\n",
        "crates/runtime/src/lib.rs": "// lib\n",
        "gpu/shim/bbport_settings.h": "// bbport settings header\n",
        "gpu/shim/bbport_settings.cpp": "// bbport settings impl\n",
        "gpu/bbnet/bbnet_glue.cpp": "// bbnet glue\n",
        "gpu/CMakeLists.txt": (
            "add_library(LibAtrac9 STATIC atrac9.c)\n"
            "add_library(bbnet STATIC bbnet/bbnet_glue.cpp)\n"
        ),
        "crates/runtime/src/services.rs": (
            "// BB_ONLINE\n"
            "pub fn online_symbol(s: &str) -> bool { s.starts_with(\"sceNet\") || s.starts_with(\"sceHttp\") }\n"
            "static NET_ERRNO: AtomicI32 = AtomicI32::new(0);\n"
            "// sceNetErrnoLoc\n"
            "// sceAppContentAddcontMount sceAppContentDownloadDataGetAvailableSpaceKb\n"
        ),
        "crates/runtime/src/savedata.rs": "// savedata\n",
        "crates/runtime/src/file.rs": "// file\n",
        "crates/runtime/src/file/guest.rs": (
            "thread_local! { static ERRNO: std::cell::Cell<i32> = const { std::cell::Cell::new(0) }; }\n"
        ),
        "crates/runtime/src/kernel.rs": "// kernel\n",
        "crates/core/src/dump.rs": "// ELF64 SELF reader\n",
        "crates/core/src/prepare.rs": "// ELF SELF prepare\n",
        "crates/core/src/link.rs": "// link\n",
        "crates/core/src/patches.rs": "// patches\n",
        "crates/recomp/src/lib.rs": "// recomp lib\n",
        "crates/recomp/src/pipeline.rs": "// ELF64 SELF pipeline\n",
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave68Wave3Tests(unittest.TestCase):
    def test_01_live_repo_all_ok(self) -> None:
        if not (REPO_ROOT / "tools" / "ci_unittest.py").is_file():
            self.skipTest("staging-only root without tools/ci_unittest.py")
        report = TOOL.run_all_checks(REPO_ROOT)
        self.assertEqual(report["wave"], "68-neon-wave3")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["error_count"], 0)

    def test_02_synthetic_root_all_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            report = TOOL.run_all_checks(root)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(len(report["issues"]), 7)

    def test_03_issue_913_missing_ci_unittest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "tools" / "ci_unittest.py").unlink()
            res = TOOL.check_issue_913(root)
            self.assertEqual(res["status"], "failed")

    def test_04_issue_913_missing_os_in_expected_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "tools" / "expected-test-skips.json").write_text('{"linux": []}', encoding="utf-8")
            res = TOOL.check_issue_913(root)
            self.assertEqual(res["status"], "failed")
            self.assertGreaterEqual(res["error_count"], 2)

    def test_05_issue_913_missing_archive_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "tools" / "check_no_game_data.sh").write_text("#!/bin/sh\n# .zip only\n", encoding="utf-8")
            res = TOOL.check_issue_913(root)
            self.assertEqual(res["status"], "failed")

    def test_06_issue_1014_missing_loader_rs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "loader.rs").unlink()
            res = TOOL.check_issue_1014(root)
            self.assertEqual(res["status"], "failed")

    def test_07_issue_1014_missing_uncharted_run_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "c" / "uncharted_run_main.c").unlink()
            res = TOOL.check_issue_1014(root)
            self.assertEqual(res["status"], "failed")

    def test_08_issue_1014_allow_unused_variables_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "loader" / "entry.rs").write_text(
                "#![allow(unused_variables)]\n", encoding="utf-8"
            )
            res = TOOL.check_issue_1014(root)
            self.assertEqual(res["status"], "failed")

    def test_09_issue_1000_missing_settings_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "gpu" / "shim" / "bbport_settings.h").unlink()
            res = TOOL.check_issue_1000(root)
            self.assertEqual(res["status"], "failed")

    def test_10_issue_1000_destructive_ini_overwrite_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "gpu" / "shim" / "bbport_settings.cpp").write_text(
                "// overwrite bbport.ini on boot\n", encoding="utf-8"
            )
            res = TOOL.check_issue_1000(root)
            self.assertEqual(res["status"], "failed")

    def test_11_issue_1000_missing_bbnet_glue_in_cmake(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "gpu" / "CMakeLists.txt").write_text("add_library(LibAtrac9 STATIC a.c)\n", encoding="utf-8")
            res = TOOL.check_issue_1000(root)
            self.assertEqual(res["status"], "failed")

    def test_12_issue_963_missing_online_symbol(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "services.rs").write_text(
                "// BB_ONLINE sceNet sceHttp\n", encoding="utf-8"
            )
            res = TOOL.check_issue_963(root)
            self.assertEqual(res["status"], "failed")

    def test_13_issue_963_missing_bb_online_in_services(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "services.rs").write_text(
                "pub fn online_symbol(_: &str) -> bool { false } // sceNet sceHttp\n", encoding="utf-8"
            )
            res = TOOL.check_issue_963(root)
            self.assertEqual(res["status"], "failed")

    def test_14_issue_963_duplicate_libatrac9_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "gpu" / "CMakeLists.txt").write_text(
                "add_library(LibAtrac9 STATIC a.c)\nadd_library(LibAtrac9 STATIC b.c)\n", encoding="utf-8"
            )
            res = TOOL.check_issue_963(root)
            self.assertEqual(res["status"], "failed")

    def test_15_issue_959_intracrate_extern_c_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "savedata.rs").write_text(
                'extern "C" { fn runtime_savedata_pick(); }\n', encoding="utf-8"
            )
            res = TOOL.check_issue_959(root)
            self.assertEqual(res["status"], "failed")

    def test_16_issue_959_missing_appcontent_symbol(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "services.rs").write_text("// none\n", encoding="utf-8")
            res = TOOL.check_issue_959(root)
            self.assertEqual(res["status"], "failed")

    def test_17_issue_959_missing_savedata_or_file_rs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "file.rs").unlink()
            res = TOOL.check_issue_959(root)
            self.assertEqual(res["status"], "failed")

    def test_18_issue_953_duplicate_errno_tls_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "kernel.rs").write_text(
                "thread_local! { static ERRNO: std::cell::Cell<i32> = const { std::cell::Cell::new(0) }; }\n",
                encoding="utf-8",
            )
            res = TOOL.check_issue_953(root)
            self.assertEqual(res["status"], "failed")

    def test_19_issue_953_missing_net_errno_slot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "runtime" / "src" / "services.rs").write_text("// sceNetErrnoLoc\n", encoding="utf-8")
            res = TOOL.check_issue_953(root)
            self.assertEqual(res["status"], "failed")

    def test_20_issue_938_missing_elf_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "core" / "src" / "dump.rs").write_text("// empty\n", encoding="utf-8")
            res = TOOL.check_issue_938(root)
            self.assertEqual(res["status"], "failed")

    def test_21_issue_938_duplicated_elf_self_helpers_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "crates" / "core" / "src" / "dump.rs").write_text(
                "// ELF64 SELF\nfn parse_self() {}\n", encoding="utf-8"
            )
            (root / "crates" / "core" / "src" / "prepare.rs").write_text(
                "// ELF64 SELF\nfn parse_self() {}\n", encoding="utf-8"
            )
            res = TOOL.check_issue_938(root)
            self.assertEqual(res["status"], "failed")

    def test_22_cli_json_exit_0_on_clean_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["error_count"], 0)

    def test_23_cli_json_exit_1_on_failed_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave3_root(root)
            (root / "tools" / "ci_unittest.py").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = TOOL.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "failed")
            self.assertGreater(payload["error_count"], 0)

    def test_24_hygiene_spdx_and_no_forbidden_literals(self) -> None:
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.splitlines()[0] == "# SPDX-License-Identifier: GPL-2.0-only")
            for forbidden in _FORBIDDEN_LITERALS:
                self.assertNotIn(forbidden, text, f"Forbidden literal found in {path.name}")
            self.assertIsNone(_TITLE_ID_RE.search(text), f"Raw title ID found in {path.name}")


if __name__ == "__main__":
    unittest.main()
