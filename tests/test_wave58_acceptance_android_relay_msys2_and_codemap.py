# Teaching guide — What it does: Verifies Wave 58 Wave 5 acceptance, Android save-relay, MSYS2 hygiene, and code-map auditor across synthetic passing/failing fixtures, CLI modes, and source hygiene.
# How it fits: Pure stdlib unittest suite (24 tests) for tools/check_wave58_acceptance_android_relay_msys2_and_codemap.py.
# What to read next: tools/check_wave58_acceptance_android_relay_msys2_and_codemap.py and docs/wave58-campaign-soak-acceptance-and-platform-hygiene-plan.md.
#
# License: GPL-2.0-only
"""Unit tests for Wave 58 Wave 5 auditor (#77, #78, #250, #851, #930, #823, #828)."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave58_acceptance_android_relay_msys2_and_codemap.py"
PLAN_DOC_PATH = REPO_ROOT / "docs" / "wave58-campaign-soak-acceptance-and-platform-hygiene-plan.md"

_FORBIDDEN_LICENSE = "GPL-" + "3.0"
_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
_DVDROOT_TOKEN = "dvdroot_" + "ps4"
_FORBIDDEN_PROC_TOKEN = "sub" + "process"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave58_acceptance_android_relay_msys2_and_codemap", CHECKER_PATH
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


def _codes(result: dict) -> set[str]:
    return {item["code"] for item in result["findings"]}


def _build_clean_repo(root: Path) -> None:
    # #77 & #78
    _write(
        root,
        "crates/core/src/logs.rs",
        "// playthrough.jsonl fields: build, game, location, preset, avg_fps, assertions\n",
    )
    _write(
        root,
        "docs/handheld-acceptance.md",
        "# Handheld Acceptance\n"
        "- BB_FRAME_STATS=1\n"
        "- Mid-game save reload verified\n"
        "- U2 blockers: #109, #62\n"
        "- U3 blockers: #63, #64\n",
    )

    # #250
    _write(
        root,
        "android/components.lock.json",
        json.dumps(
            {
                "save-relay": {
                    "version": "v1.0.0-rc.3",
                    "upstream_commit": "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50",
                    "build_from_source": True,
                    "cargo_flags": "--no-default-features --features ffi --target aarch64-linux-android",
                }
            },
            indent=2,
        ),
    )
    _write(
        root,
        "android/apk/AndroidManifest.xml.in",
        '<provider android:name=".SharedTokenProvider" android:authorities="${PROVIDER_AUTHORITY}" />\n',
    )
    for idx in (1, 2, 3):
        _write(
            root,
            f"packaging/save-relay/uncharted-{idx}.json",
            json.dumps({"provider_authority": f"org.uncharted.u{idx}.token"}),
        )
    _write(root, "android/scripts/build_apks.sh", "#!/usr/bin/env bash\n# builds save-relay\n")
    _write(root, "android/apk/native/save_relay_jni.c", "// active JNI bridge\n")

    # #851
    _write(root, "android/apk/src/driver.rs", "// per-game package via manifest template\n")
    _write(root, "android/README.md", "# Android\nIncludes save-relay 3-APK layout.\n")
    _write(root, "android/apk/README.md", "# Android APKs\nThree thin per-game APKs.\n")

    # #930
    _write(
        root,
        "packaging/windows/msys2-clang64-deps.txt",
        "make\nnasm\nmingw-w64-clang-x86_64-cmake\n",
    )
    _write(
        root,
        ".github/workflows/build.yml",
        "# installs packages from packaging/windows/msys2-clang64-deps.txt\n",
    )
    _write(
        root,
        ".github/workflows/check.yml",
        "# installs packages from packaging/windows/msys2-clang64-deps.txt\n",
    )
    _write(
        root,
        "packaging/windows/README.md",
        "Package list lives in `packaging/windows/msys2-clang64-deps.txt`.\n",
    )

    # #823 & #828
    _write(root, "crates/core/src/launch.rs", "// Launch pipeline helpers.\n")
    _write(root, "crates/cli/src/main.rs", "// Usage: bbcli <run|playtest>\n")
    _write(root, "crates/core/src/lib.rs", "// Core crate library root.\n")
    _write(root, "crates/runtime/src/lib.rs", "// Runtime crate library root.\n")
    _write(root, "crates/runtime/Cargo.toml", '[package]\nname = "bb-runtime"\n')
    _write(root, "crates/runtime/src/memory/linux.rs", "// Linux memory fault handler.\n")
    _write(root, "crates/runtime/src/memory.rs", "// Memory management root.\n")
    _write(
        root,
        "docs/code-map.md",
        "# Code Map\n"
        "- crates/core/tests/hub_bundle.rs\n"
        "- crates/core/tests/hub_service.rs\n"
        "- crates/core/tests/hub_discover.rs\n"
        "- app/src/vm/about.rs\n"
        "- app/src/vm/fleet.rs\n"
        "- app/src/vm/mod.rs\n",
    )


class TestWave58AcceptanceAndroidRelayMsys2AndCodemap(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_checker()

    def test_metadata_constants(self) -> None:
        self.assertEqual(self.mod.SCHEMA_VERSION, 1)
        self.assertEqual(self.mod.WAVE, 58)
        self.assertEqual(self.mod.ISSUES, [77, 78, 250, 851, 930, 823, 828])
        self.assertEqual(self.mod.CHECKER_ISSUES, self.mod.ISSUES)

    def test_source_hygiene_and_teaching_headers(self) -> None:
        for path in (CHECKER_PATH, Path(__file__)):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does:"))
            self.assertTrue(lines[1].startswith("# How it fits:"))
            self.assertTrue(lines[2].startswith("# What to read next:"))
            self.assertEqual(lines[3], "#")
            self.assertEqual(lines[4], "# License: GPL-2.0-only")
            text = "\n".join(lines)
            self.assertNotIn(_FORBIDDEN_PROC_TOKEN, text)
            self.assertNotIn(_FORBIDDEN_LICENSE, text)
            self.assertIsNone(_TITLE_ID_RE.search(text))
            self.assertNotIn(_DVDROOT_TOKEN, text)
        plan_text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        self.assertNotIn(_FORBIDDEN_LICENSE, plan_text)
        self.assertIsNone(_TITLE_ID_RE.search(plan_text))
        self.assertNotIn(_DVDROOT_TOKEN, plan_text)

    def test_live_repo_non_strict_report_mode(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.main(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["wave"], 58)
        self.assertEqual(report["issues"], [77, 78, 250, 851, 930, 823, 828])

    def test_empty_repo_non_strict_zero_and_strict_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_report = self.mod.main(["--repo-root", tmp, "--json"])
            self.assertEqual(rc_report, 0)
            rep = json.loads(buf.getvalue())
            self.assertFalse(rep["passed"])
            self.assertGreater(rep["finding_count"], 0)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_strict = self.mod.main(["--repo-root", tmp, "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_passing_synthetic_repo_strict_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["finding_count"], 0)

    def test_77_flags_missing_playthrough_jsonl_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/logs.rs", "// playthrough.jsonl build game\n")
            res = self.mod.check_77_mu2_handheld_acceptance_playthrough_contract(root)
            self.assertIn("MU2_PLAYTHROUGH_JSONL_FIELD_MISSING", _codes(res))

    def test_77_flags_missing_u2_acceptance_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "docs/handheld-acceptance.md", "# Acceptance\n- BB_FRAME_STATS=1\n")
            res = self.mod.check_77_mu2_handheld_acceptance_playthrough_contract(root)
            self.assertIn("MU2_ACCEPTANCE_READINESS_MISSING", _codes(res))

    def test_78_flags_missing_playthrough_jsonl_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/logs.rs", "// empty\n")
            res = self.mod.check_78_mu3_handheld_acceptance_playthrough_contract(root)
            self.assertIn("MU3_PLAYTHROUGH_JSONL_FIELD_MISSING", _codes(res))

    def test_78_flags_missing_u3_acceptance_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/handheld-acceptance.md",
                "# Acceptance\n- BB_FRAME_STATS=1\n- save reload\n- U2: #109, #62\n",
            )
            res = self.mod.check_78_mu3_handheld_acceptance_playthrough_contract(root)
            self.assertIn("MU3_ACCEPTANCE_READINESS_MISSING", _codes(res))

    def test_250_flags_save_relay_lock_commit_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "android/components.lock.json",
                json.dumps(
                    {
                        "save-relay": {
                            "version": "v1.0.0-rc.2",
                            "upstream_commit": "0000000",
                            "build_from_source": False,
                            "cargo_flags": "",
                        }
                    }
                ),
            )
            res = self.mod.check_250_android_705_save_relay_3apk_and_jni_lock(root)
            self.assertIn("ANDROID_SAVE_RELAY_LOCK_DRIFT", _codes(res))

    def test_250_flags_duplicate_apk_authority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "packaging/save-relay/uncharted-2.json",
                json.dumps({"provider_authority": "org.uncharted.u1.token"}),
            )
            res = self.mod.check_250_android_705_save_relay_3apk_and_jni_lock(root)
            self.assertIn("ANDROID_SAVE_RELAY_MANIFEST_OR_AUTHORITY_DRIFT", _codes(res))

    def test_250_flags_missing_active_jni_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            (root / "android/apk/native/save_relay_jni.c").unlink()
            res = self.mod.check_250_android_705_save_relay_3apk_and_jni_lock(root)
            self.assertIn("ANDROID_SAVE_RELAY_JNI_MISSING", _codes(res))

    def test_250_flags_unretired_legacy_save_relay_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "android/save_relay_bridge.cpp", "// legacy bridge\n")
            res = self.mod.check_250_android_705_save_relay_3apk_and_jni_lock(root)
            self.assertIn("ANDROID_LEGACY_SAVE_RELAY_BRIDGE_UNRETIRED", _codes(res))

    def test_851_flags_orphaned_single_apk_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "android/apk/AndroidManifest.xml",
                '<manifest package="org.uncharted.universal"><data android:scheme="uncharted-u1"/></manifest>\n',
            )
            res = self.mod.check_851_orphaned_single_apk_manifest_and_docs_cleanup(root)
            self.assertIn("ANDROID_ORPHANED_SINGLE_APK_MANIFEST", _codes(res))

    def test_851_flags_stale_driver_package_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "android/apk/src/driver.rs", '// "org.uncharted.universal"\n')
            res = self.mod.check_851_orphaned_single_apk_manifest_and_docs_cleanup(root)
            self.assertIn("ANDROID_DRIVER_STALE_PACKAGE_PATH", _codes(res))

    def test_851_flags_android_readme_missing_save_relay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "android/README.md", "# Android\n")
            res = self.mod.check_851_orphaned_single_apk_manifest_and_docs_cleanup(root)
            self.assertIn("ANDROID_README_MISSING_SAVE_RELAY", _codes(res))

    def test_851_flags_android_apk_readme_stale_stages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "android/apk/README.md", "Planned in Stages 7.04-7.06.\n")
            res = self.mod.check_851_orphaned_single_apk_manifest_and_docs_cleanup(root)
            self.assertIn("ANDROID_APK_README_STALE_STAGES", _codes(res))

    def test_930_flags_missing_shared_msys2_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            (root / "packaging/windows/msys2-clang64-deps.txt").unlink()
            res = self.mod.check_930_msys2_clang64_pacman_deps_single_source(root)
            self.assertIn("MSYS2_SHARED_DEPS_MANIFEST_MISSING", _codes(res))

    def test_930_flags_divergent_inline_pacman_in_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                ".github/workflows/build.yml",
                "run: pacman -S --needed mingw-w64-clang-x86_64-cmake\n",
            )
            res = self.mod.check_930_msys2_clang64_pacman_deps_single_source(root)
            self.assertIn("MSYS2_CI_OR_DOCS_DRIFT", _codes(res))

    def test_823_flags_stale_launch_rs_docstrings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/launch.rs",
                "// calls the second trait Game\n// Not here yet: BB_RESTART_COMMAND\n"
                "// see run.py and runtime_services.c\n",
            )
            res = self.mod.check_823_stale_launch_cli_docstrings_and_hub_discover_codemap(root)
            self.assertIn("LAUNCH_RS_STALE_DOCSTRING", _codes(res))

    def test_823_flags_missing_playtest_and_hub_discover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/cli/src/main.rs", "// Usage: bbcli <run>\n")
            _write(root, "docs/code-map.md", "- hub_bundle.rs\n- hub_service.rs\n")
            res = self.mod.check_823_stale_launch_cli_docstrings_and_hub_discover_codemap(root)
            codes = _codes(res)
            self.assertIn("CLI_MAIN_MISSING_PLAYTEST_USAGE", codes)
            self.assertIn("CODEMAP_MISSING_HUB_DISCOVER", codes)

    def test_828_flags_stale_core_lib_docstrings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/lib.rs",
                "//! The Slint app (`app/`, planned)\n//! Pure Rust, no dependencies\n#![allow(unused_variables)]\n",
            )
            res = self.mod.check_828_stale_core_runtime_root_docstrings_and_app_vm_codemap(root)
            self.assertIn("CORE_LIB_STALE_DOCSTRING", _codes(res))

    def test_828_flags_stale_runtime_docstrings_and_app_vm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/lib.rs",
                "//! guest savedata ABI and loader are still pending\n//! no game loader yet\n//! # Remaining planned modules\n",
            )
            _write(root, "crates/runtime/Cargo.toml", "# Only `--probe` is built\n")
            _write(root, "crates/runtime/src/memory/linux.rs", "// src/runtime_fault.c\n")
            _write(root, "crates/runtime/src/memory.rs", "// macOS and iOS build the table only\n")
            _write(root, "docs/code-map.md", "# Code Map\n")
            res = self.mod.check_828_stale_core_runtime_root_docstrings_and_app_vm_codemap(root)
            codes = _codes(res)
            self.assertIn("RUNTIME_ROOT_STALE_DOCSTRING", codes)
            self.assertIn("CODEMAP_MISSING_APP_VM_FILES", codes)

    def test_format_text_output_lists_all_wave5_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.main(["--repo-root", str(root)])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            for issue in (77, 78, 250, 851, 930, 823, 828):
                self.assertIn(f"#{issue}", out)


if __name__ == "__main__":
    unittest.main()
