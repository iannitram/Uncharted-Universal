# Teaching guide — What it does: Tests Wave 59 Wave 5 Android docs, runtime comments, CMake, and CI gate checker.
# How it fits: Executed by ci_unittest.py to guarantee all 13 finding codes and CLI exit contracts stay intact.
# What to read next: tools/check_wave59_android_docs_runtime_comments_cmake_and_ci_gates.py and docs/wave59-core-cli-dedup-android-docs-and-codemap-hygiene-plan.md
#
# License: GPL-2.0-only
import contextlib
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = (
    REPO_ROOT
    / "tools"
    / "check_wave59_android_docs_runtime_comments_cmake_and_ci_gates.py"
)
TEST_PATH = Path(__file__).resolve()
PLAN_PATH = (
    REPO_ROOT
    / "docs"
    / "wave59-core-cli-dedup-android-docs-and-codemap-hygiene-plan.md"
)


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave59_android_docs_runtime_comments_cmake_and_ci_gates",
        CHECKER_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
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
        "android/README.md",
        "# Android\n"
        "- save-relay in components.lock.json\n"
        "- Thin APKs in android/apk/ via build_apks.sh and stage_dropbox_game.sh\n"
        "- Bridges: driver_loader, fex_bridge, save_relay_jni\n"
        "- Tests: test_save_relay\n",
    )
    _write(
        root,
        "android/apk/Cargo.toml",
        '[package]\nname = "uncharted-apk"\nversion = "0.1.0"\n[dependencies]\n',
    )
    _write(
        root,
        "android/apk/README.md",
        "# APK\n"
        "Native Java/JNI UI: Home.java (java/org/uncharted), android_bridge.cpp, "
        "save_relay_jni.c, src/display.rs, src/save_relay.rs, res/.\n",
    )
    _write(
        root,
        "ROADMAP.md",
        "# Roadmap\nAndroid ships with native Java/JNI UI.\n",
    )
    _write(
        root,
        "crates/core/src/patches.rs",
        "// BBPATCH2 binary format consumed by crates/runtime/src/loader (runtime::loader, MAX_PATCH_BYTES).\n",
    )
    _write(
        root,
        "crates/core/src/link.rs",
        "// BBPROBE5 format verified by crates/runtime/src/loader (runtime::loader/patches.rs).\n",
    )
    for rel in (
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/display.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/time.rs",
    ):
        _write(root, rel, "// Rust runtime module.\n")
    _write(
        root,
        "gpu/CMakeLists.txt",
        "# Trophies are implemented in crates/runtime.\n",
    )
    _write(
        root,
        "docs/code-map.md",
        "# Code Map\n"
        "- gpu/ bbnet excludes np_trophy and trophy_ui.\n"
        "- #646 path_util.cpp initializes BB_GPU_USER_DIR on first use.\n",
    )
    _write(
        root,
        "gpu/shadps4/common/path_util.cpp",
        "// BuildUserPaths runs on first use via bbgpu_init using BB_GPU_USER_DIR.\n",
    )
    _write(
        root,
        "tools/ci_unittest.py",
        'PLATFORMS = ("linux", "windows", "macos")\n',
    )
    _write(
        root,
        "tools/expected-test-skips.json",
        json.dumps({"linux": [], "windows": [], "macos": []}),
    )
    _write(
        root,
        "tools/check_no_game_data.sh",
        '#!/usr/bin/env bash\n# Supports .zip .app .ipa .tar.gz\n',
    )
    _write(
        root,
        ".github/workflows/build.yml",
        "steps:\n"
        "  - run: tools/check_no_game_data.sh uncharted-windows.zip\n"
        "  - run: tools/check_no_game_data.sh uncharted-linux.tar.gz\n"
        "  - run: tools/check_no_game_data.sh uncharted-macos.zip\n",
    )


class TestWave59Wave5AndroidDocsAndCiGates(unittest.TestCase):
    def _run_cli(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = CHECKER.main(argv)
        return code, json.loads(buf.getvalue())

    def test_metadata_constants(self):
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 59)
        self.assertEqual(
            CHECKER.CHECKER_NAME,
            "check_wave59_android_docs_runtime_comments_cmake_and_ci_gates",
        )
        self.assertEqual(CHECKER.ISSUES, [819, 820, 824, 830, 839, 840, 913])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

    def test_teaching_header_and_hygiene(self):
        forbidden_tokens = [
            "sub" + "process",
            "GPL-" + "3.0",
            "dvdroot_" + "ps4",
        ]
        title_id_re = re.compile("CUSA" + r"\d{5}")
        for py_path in (CHECKER_PATH, TEST_PATH):
            lines = py_path.read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(lines), 5)
            self.assertTrue(lines[0].startswith("# Teaching guide — What it does: "))
            self.assertTrue(lines[1].startswith("# How it fits: "))
            self.assertTrue(lines[2].startswith("# What to read next: "))
            self.assertEqual(lines[3], "#")
            self.assertEqual(lines[4], "# License: GPL-2.0-only")
            text = "\n".join(lines)
            for token in forbidden_tokens:
                self.assertNotIn(token, text, f"Forbidden token in {py_path}")
            self.assertIsNone(title_id_re.search(text), f"Title ID in {py_path}")
        if PLAN_PATH.is_file():
            plan_text = PLAN_PATH.read_text(encoding="utf-8")
            for token in forbidden_tokens:
                self.assertNotIn(token, plan_text, f"Forbidden token in {PLAN_PATH}")
            self.assertIsNone(title_id_re.search(plan_text), f"Title ID in {PLAN_PATH}")

    def test_live_repo_non_strict_exits_zero(self):
        code, report = self._run_cli(["--repo-root", str(REPO_ROOT), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(report["wave"], 59)
        self.assertEqual(report["issues"], [819, 820, 824, 830, 839, 840, 913])

    def test_empty_repo_non_strict_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report = self._run_cli(["--repo-root", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertFalse(report["passed"])
            self.assertGreater(report["finding_count"], 0)

    def test_empty_repo_strict_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report = self._run_cli(["--repo-root", tmp, "--strict"])
            self.assertEqual(code, 1)
            self.assertFalse(report["passed"])

    def test_clean_synthetic_repo_strict_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            code, report = self._run_cli(["--repo-root", str(root), "--strict", "--json"])
            self.assertEqual(code, 0)
            self.assertTrue(report["passed"])
            self.assertEqual(report["finding_count"], 0)

    def test_819_flags_missing_save_relay_or_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "android/README.md",
                "# Android\ndriver_loader fex_bridge save_relay_jni test_save_relay\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("ANDROID_README_MISSING_LOCK_OR_SCRIPTS", codes)

    def test_819_flags_missing_bridges_or_test_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "android/README.md",
                "# Android\nsave-relay components.lock.json android/apk/ build_apks.sh stage_dropbox_game.sh\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("ANDROID_README_MISSING_BRIDGES_OR_TESTS", codes)

    def test_820_flags_false_slint_android_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "android/apk/README.md",
                "# APK\nCalls slint::android::init.\n"
                "Home.java android_bridge.cpp save_relay_jni.c src/display.rs src/save_relay.rs res/\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("ANDROID_APK_FALSE_SLINT_CLAIM", codes)

    def test_820_flags_stale_stages_future_tense(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "ROADMAP.md",
                "# Roadmap\nAndroid packaging arrives in Stages 7.04–7.06.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("ANDROID_APK_FALSE_SLINT_CLAIM", codes)

    def test_820_flags_omitted_shipped_apk_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "android/apk/README.md", "# APK\nNative Android package.\n")
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("ANDROID_APK_README_OMITS_SHIPPED_LAYERS", codes)

    def test_824_flags_probe_only_patches_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/core/src/patches.rs",
                "// Consumed only by src/probe.c.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("PATCHES_OR_LINK_PROBE_ONLY_COMMENT", codes)

    def test_824_flags_missing_loader_attr_in_link_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(root, "crates/core/src/link.rs", "// BBPROBE5 header format.\n")
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("PATCHES_OR_LINK_PROBE_ONLY_COMMENT", codes)

    def test_830_flags_deleted_py_ref_in_trophy_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/trophy.rs",
                "// See scripts/trophies.py for formatting.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("RUNTIME_STALE_DELETED_PY_REF", codes)

    def test_830_flags_deleted_py_ref_in_services_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/services.rs",
                "// STOP: run scripts/mods.py or run.py first.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("RUNTIME_STALE_DELETED_PY_REF", codes)

    def test_830_flags_deleted_c_ref_in_kernel_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/kernel.rs",
                "// Mirrors runtime_thread.c until the thread module is Rust.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("RUNTIME_STALE_DELETED_C_OR_ERRNO_CLAIM", codes)

    def test_830_flags_stale_errno_claim_in_file_guest_rs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "crates/runtime/src/file/guest.rs",
                "// Note: the guest errno path is not implemented yet.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("RUNTIME_STALE_DELETED_C_OR_ERRNO_CLAIM", codes)

    def test_839_flags_stale_cmake_trophy_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/CMakeLists.txt",
                "# Trophies and the system dialogs stay in the C runtime.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CMAKE_STALE_C_RUNTIME_TROPHY_COMMENT", codes)

    def test_839_flags_missing_np_trophy_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/code-map.md",
                "# Code Map\n- #646 path_util.cpp initializes BB_GPU_USER_DIR.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CODEMAP_MISSING_NP_TROPHY_EXCLUSION", codes)

    def test_840_flags_stale_pre_main_path_util_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "gpu/shadps4/common/path_util.cpp",
                "// this runs before main and reads run.py settings.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("PATH_UTIL_STALE_PRE_MAIN_RUN_PY_COMMENT", codes)

    def test_840_flags_missing_646_codemap_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "docs/code-map.md",
                "# Code Map\n- gpu/ bbnet excludes np_trophy and trophy_ui.\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CODEMAP_MISSING_646_PATH_UTIL_NOTE", codes)

    def test_913_flags_linux_locked_ci_unittest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "tools/ci_unittest.py",
                "parser.add_argument('--platform', choices=('linux',))\n",
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CI_UNITTEST_LINUX_LOCKED", codes)

    def test_913_flags_missing_platform_skips_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "tools/expected-test-skips.json",
                json.dumps({"linux": []}),
            )
            codes = {f["code"] for f in CHECKER.run_audit(root)["findings"]}
            self.assertIn("CI_UNITTEST_LINUX_LOCKED", codes)

    def test_913_flags_incomplete_release_no_game_data_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            _write(
                root,
                "tools/check_no_game_data.sh",
                "#!/usr/bin/env bash\n# Supports .zip only\n",
            )
            _write(
                root,
                ".github/workflows/build.yml",
                "steps:\n  - run: tools/check_no_game_data.sh uncharted-macos.zip\n",
            )
            findings = CHECKER.run_audit(root)["findings"]
            gate_findings = [
                f for f in findings if f["code"] == "RELEASE_NO_GAME_DATA_GATE_INCOMPLETE"
            ]
            self.assertEqual(len(gate_findings), 2)


if __name__ == "__main__":
    unittest.main()
