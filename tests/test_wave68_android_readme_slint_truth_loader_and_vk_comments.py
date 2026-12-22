# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 68 Wave 2 auditor (24 tests)."""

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
TOOL_PATH = REPO_ROOT / "tools" / "check_wave68_android_readme_slint_truth_loader_and_vk_comments.py"

_SPEC = importlib.util.spec_from_file_location("wave68_w2_tool", TOOL_PATH)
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


def _make_synthetic_wave2_root(root: Path) -> None:
    files = {
        "android/README.md": (
            "# Android\n"
            "Uses save-relay pinned in components.lock.json.\n"
            "Templates: AndroidManifest.xml.in under android/apk/ for u1, u2, u3.\n"
            "Build via build_apks.sh with driver_loader, fex_bridge, save_relay_jni.\n"
        ),
        "android/components.lock.json": '{"save-relay": {"ref": "main"}}\n',
        "android/apk/AndroidManifest.xml.in": (
            '<manifest package="@PACKAGE_NAME@"><uses-sdk android:minSdkVersion="33" /></manifest>\n'
        ),
        "android/apk/README.md": (
            "# APK\n"
            "Native Java/JNI UI: Home.java, Screen.java, Relay.java, "
            "android_bridge.cpp, save_relay_jni.c, src/entry.rs, src/display.rs, src/save_relay.rs.\n"
        ),
        "android/apk/Cargo.toml": '[package]\nname = "uncharted-android"\n',
        "android/apk/src/entry.rs": "// entry\n",
        "android/apk/java/org/uncharted/universal/Relay.java": "public class Relay { SaveRelay r; }\n",
        "android/apk/java/org/uncharted/universal/GameActivity.java": "public class GameActivity {}\n",
        "app/ui/app.slint": "export component AppWindow inherits Window {}\n",
        "crates/runtime/src/loader/cli.rs": "//! Teaching guide — cli\n",
        "crates/runtime/src/loader/entry.rs": "//! Teaching guide — entry\npub fn bbgpu_init() {}\n",
        "crates/runtime/src/loader/fault.rs": "//! Teaching guide — fault\n",
        "crates/runtime/src/loader/hooks.rs": "//! Teaching guide — hooks\n",
        "crates/runtime/src/loader/image.rs": "//! Teaching guide — image\n",
        "crates/runtime/src/loader/patches.rs": "//! Teaching guide — patches BBPATCH2\n",
        "crates/runtime/src/lib.rs": "//! Teaching guide — lib\n",
        "crates/runtime/src/display.rs": "//! Teaching guide — display\n",
        "crates/runtime/src/services.rs": "//! Teaching guide — services\n",
        "crates/runtime/src/savedata.rs": "//! Teaching guide — savedata\n",
        "crates/runtime/src/trophy.rs": "//! Teaching guide — trophy\n",
        "gpu/CMakeLists.txt": "add_library(bbnet STATIC bbnet/bbnet_glue.cpp)\n",
        "gpu/shadps4/common/path_util.cpp": (
            "// #646 first-use via bbgpu_init and BB_GPU_USER_DIR\n"
            "static void BuildUserPaths() {}\n"
        ),
        "crates/core/src/run_env.rs": (
            "// BB_JITTER_PS, BB_COPY64_EOP_READBACK, BB_TINY_READBACK\n"
        ),
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class Wave68Wave2Tests(unittest.TestCase):
    def test_01_live_repo_all_ok(self) -> None:
        if not (REPO_ROOT / "android" / "README.md").is_file():
            self.skipTest("staging-only root without android/README.md")
        report = TOOL.run_all_checks(REPO_ROOT)
        self.assertEqual(report["wave"], "68-neon-wave2")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["error_count"], 0)

    def test_02_synthetic_root_all_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            report = TOOL.run_all_checks(root)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(len(report["issues"]), 7)

    def test_03_issue_819_missing_readme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "android" / "README.md").unlink()
            res = TOOL.check_issue_819(root)
            self.assertEqual(res["status"], "failed")
            self.assertGreater(res["error_count"], 0)

    def test_04_issue_819_missing_manifest_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "android" / "apk" / "AndroidManifest.xml.in").write_text("<manifest/>", encoding="utf-8")
            res = TOOL.check_issue_819(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("@PACKAGE_NAME@" in e for e in res["errors"]))

    def test_05_issue_819_missing_save_relay_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "android" / "components.lock.json").write_text("{}", encoding="utf-8")
            res = TOOL.check_issue_819(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("save-relay" in e for e in res["errors"]))

    def test_06_issue_820_stale_slint_android_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            p = root / "android" / "apk" / "README.md"
            p.write_text(p.read_text(encoding="utf-8") + "\nUses slint::android::init\n", encoding="utf-8")
            res = TOOL.check_issue_820(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("slint::android::init" in e for e in res["errors"]))

    def test_07_issue_820_cargo_toml_slint_dep(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "android" / "apk" / "Cargo.toml").write_text('[dependencies]\nslint = "1.0"\n', encoding="utf-8")
            res = TOOL.check_issue_820(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("slint" in e for e in res["errors"]))

    def test_08_issue_820_missing_relay_java_saverelay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "android" / "apk" / "java" / "org" / "uncharted" / "universal" / "Relay.java").write_text(
                "public class Relay {}\n", encoding="utf-8"
            )
            res = TOOL.check_issue_820(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("SaveRelay" in e for e in res["errors"]))

    def test_09_issue_824_missing_loader_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            for p in (root / "crates" / "runtime" / "src" / "loader").glob("*.rs"):
                p.unlink()
            (root / "crates" / "runtime" / "src" / "loader").rmdir()
            res = TOOL.check_issue_824(root)
            self.assertEqual(res["status"], "failed")

    def test_10_issue_824_missing_teaching_guide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "runtime" / "src" / "loader" / "hooks.rs").write_text("// bare\n", encoding="utf-8")
            res = TOOL.check_issue_824(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("hooks.rs" in e for e in res["errors"]))

    def test_11_issue_824_missing_bbpatch2_attribution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "runtime" / "src" / "loader" / "patches.rs").write_text(
                "//! Teaching guide — patches\n", encoding="utf-8"
            )
            res = TOOL.check_issue_824(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("BBPATCH2" in e for e in res["errors"]))

    def test_12_issue_830_missing_module_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "runtime" / "src" / "trophy.rs").unlink()
            res = TOOL.check_issue_830(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("trophy.rs" in e for e in res["errors"]))

    def test_13_issue_830_stale_deleted_c_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "runtime" / "src" / "display.rs").write_text(
                "//! Teaching guide — display\n// see runtime_thread.c\n", encoding="utf-8"
            )
            res = TOOL.check_issue_830(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("deleted C file" in e for e in res["errors"]))

    def test_14_issue_830_stale_not_yet_in_rust_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "runtime" / "src" / "services.rs").write_text(
                "//! Teaching guide — services\n// errno is not yet in Rust\n", encoding="utf-8"
            )
            res = TOOL.check_issue_830(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("not-yet-in-Rust" in e for e in res["errors"]))

    def test_15_issue_839_missing_cmake(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "gpu" / "CMakeLists.txt").unlink()
            res = TOOL.check_issue_839(root)
            self.assertEqual(res["status"], "failed")

    def test_16_issue_839_trophy_compiled_into_bbnet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "gpu" / "CMakeLists.txt").write_text(
                "add_library(bbnet STATIC np_trophy.cpp trophy_ui.cpp)\n", encoding="utf-8"
            )
            res = TOOL.check_issue_839(root)
            self.assertEqual(res["status"], "failed")
            self.assertGreaterEqual(res["error_count"], 2)

    def test_17_issue_839_stale_c_runtime_trophy_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "gpu" / "CMakeLists.txt").write_text(
                "# trophies stay in the C runtime\nadd_library(bbnet STATIC bbnet/bbnet_glue.cpp)\n",
                encoding="utf-8",
            )
            res = TOOL.check_issue_839(root)
            self.assertEqual(res["status"], "failed")

    def test_18_issue_840_missing_build_user_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "gpu" / "shadps4" / "common" / "path_util.cpp").write_text(
                "// #646 bbgpu_init BB_GPU_USER_DIR\n", encoding="utf-8"
            )
            res = TOOL.check_issue_840(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("BuildUserPaths()" in e for e in res["errors"]))

    def test_19_issue_840_missing_issue_646_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "gpu" / "shadps4" / "common" / "path_util.cpp").write_text(
                "// bbgpu_init BB_GPU_USER_DIR\nstatic void BuildUserPaths() {}\n", encoding="utf-8"
            )
            res = TOOL.check_issue_840(root)
            self.assertEqual(res["status"], "failed")
            self.assertTrue(any("#646" in e for e in res["errors"]))

    def test_20_issue_844_missing_env_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "core" / "src" / "run_env.rs").write_text("// BB_JITTER_PS\n", encoding="utf-8")
            res = TOOL.check_issue_844(root)
            self.assertEqual(res["status"], "failed")
            self.assertGreaterEqual(res["error_count"], 2)

    def test_21_issue_844_stale_run_py_ref(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
            (root / "crates" / "core" / "src" / "run_env.rs").write_text(
                "// BB_JITTER_PS BB_COPY64_EOP_READBACK BB_TINY_READBACK run.py\n", encoding="utf-8"
            )
            res = TOOL.check_issue_844(root)
            self.assertEqual(res["status"], "ok")
            self.assertTrue(any("run.py" in n for n in res["notes"]))

    def test_22_cli_json_exit_0_on_clean_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_synthetic_wave2_root(root)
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
            _make_synthetic_wave2_root(root)
            (root / "android" / "README.md").unlink()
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
