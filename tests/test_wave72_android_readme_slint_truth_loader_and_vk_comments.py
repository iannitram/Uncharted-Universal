# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for Wave 72 Wave 2 static auditor (#819..#844).
# How it fits: Executed by unittest / ci_unittest.py; imports tools/check_wave72_android_readme_slint_truth_loader_and_vk_comments.py.
# What to read next: tools/check_wave72_android_readme_slint_truth_loader_and_vk_comments.py.

from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

_STAGE = Path(__file__).resolve().parents[1]
_REPO = Path(os.environ.get("UNCHARTED_TEST_REPO_ROOT", str(_STAGE))).resolve()
_SPEC = importlib.util.spec_from_file_location("check_wave72_w2", _STAGE / "tools/check_wave72_android_readme_slint_truth_loader_and_vk_comments.py")
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)


def _w(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _fx(root: Path) -> None:
    _w(root, "android/README.md", "components.lock.json patches/ LICENSES.md scripts/build_dependencies.sh "
       "scripts/setup_ndk_sdk.sh scripts/verify_fex_smoke.sh scripts/test_preflight_and_setup.sh synthetic/\n")
    _w(root, "android/components.lock.json", json.dumps({"host": {"abi": "arm64-v8a"}, "components": [
        {"name": n} for n in ("fex", "mesa-turnip", "libadrenotools", "sdl3")]}))
    _w(root, "android/apk/AndroidManifest.xml.in", "@PACKAGE_NAME@ android.hardware.vulkan.version org.uncharted.universal.Home\n")
    _w(root, "android/apk/README.md", "AndroidManifest.xml.in src/entry.rs arm64-v8a\n")
    _w(root, "android/apk/Cargo.toml", '[package]\nname="d"\ndescription="Slint adapter"\n')
    _w(root, "android/apk/src/entry.rs", 'pub extern "C" fn uncharted_apk_compiled_game_key(){}\n'
       'pub extern "C" fn uncharted_apk_first_boot_prompt_text(){}\n')
    _w(root, "app/ui/app.slint", "export component AppWindow inherits Window {}\n")
    for n, b in (("cli.rs", "bbgpu_init"), ("entry.rs", "pub fn bbgpu_init(){}"), ("fault.rs", ""),
                 ("hooks.rs", ""), ("image.rs", ""), ("patches.rs", 'b"BBPATCH2"')):
        _w(root, f"crates/runtime/src/loader/{n}", b)
    _w(root, "crates/core/src/patches.rs", 'b"BBPATCH2"')
    _w(root, "crates/core/src/link.rs", "// loader/image.rs")
    for n, b in (("lib.rs", ""), ("display.rs", ""), ("services.rs", ""), ("savedata.rs", ""),
                 ("trophy.rs", "pub fn create_context(){} pub fn create_handle(){} pub fn register(){}")):
        _w(root, f"crates/runtime/src/{n}", b)
    _w(root, "gpu/CMakeLists.txt", 'list(FILTER BBNET_SOURCES EXCLUDE REGEX "np_profile_dialog/")\nadd_library(bbnet STATIC ${BBNET_SOURCES})\n')
    _w(root, "gpu/shadps4/common/path_util.cpp", 'BuildUserPaths() std::getenv("BB_GPU_USER_DIR"); '
       'UserPaths() { static std::unordered_map<PathType, fs::path> paths = BuildUserPaths(); return paths; } '
       'GetUserPath(PathType p) { return UserPaths().at(p); }')
    _w(root, "crates/core/src/run_env.rs", "MAX_BENCHMARK_SECONDS pub fn benchmark_seconds() pub fn fix_defaults() BB_TINY_READBACK")
    _w(root, "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", 'std::getenv("BB_COPY_MERGE_KB") std::getenv("BB_SC_LOG")')
    _w(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", 'std::getenv("BB_CONST_CHECK") std::getenv("BB_DRAW_PIPE") std::getenv("BB_PENDING_NOTE_FIX")')
    _w(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", 'std::getenv("BB_GC_PRESSURE_PERCENT") std::getenv("BB_TINY_READBACK")')


class TestWave72Wave2(unittest.TestCase):
    def _mut(self, fn, rel: str, text: str) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            _fx(r)
            _w(r, rel, text)
            return fn(r)

    def test_live_repo_clean(self) -> None:
        rep = _MOD.run_audit(_REPO)
        self.assertTrue(rep["clean"], rep)
        self.assertEqual((rep["error_count"], rep["warning_count"]), (0, 0))

    def test_cli_strict_json_live(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = _MOD.main(["--repo-root", str(_REPO), "--strict", "--json"])
        self.assertEqual(rc, 0)
        d = json.loads(buf.getvalue())
        self.assertEqual((d["wave"], d["track"], len(d["results"])), (72, "wave2-neon", 7))
        self.assertEqual(d["issues"], [819, 820, 824, 830, 839, 840, 844])

    def test_cli_text_live(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = _MOD.main(["--repo-root", str(_REPO)])
        self.assertEqual(rc, 0)
        self.assertIn("Summary: clean=True", buf.getvalue())

    def test_cli_missing_root_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _MOD.main(["--repo-root", td, "--json"])
            self.assertEqual(rc, 1)
            self.assertFalse(json.loads(buf.getvalue())["clean"])

    def test_schema_keys(self) -> None:
        for item in _MOD.run_audit(_REPO)["results"]:
            for k in ("issue", "status", "errors", "warnings", "error_count", "warning_count", "notes"):
                self.assertIn(k, item)

    def test_fixture_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _fx(Path(td))
            self.assertTrue(_MOD.run_audit(Path(td))["clean"])

    def test_819_missing_readme_entry(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_819, "android/README.md", "components.lock.json")["status"], "failed")

    def test_819_invalid_lock_json(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_819, "android/components.lock.json", "{bad")["status"], "failed")

    def test_819_missing_lock_components(self) -> None:
        r = self._mut(_MOD.check_issue_819, "android/components.lock.json", json.dumps({"host": {"abi": "arm64-v8a"}, "components": []}))
        self.assertGreaterEqual(r["error_count"], 4)

    def test_819_missing_manifest_placeholder(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_819, "android/apk/AndroidManifest.xml.in", "<m/>")["status"], "failed")

    def test_820_slint_dep_fails(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_820, "android/apk/Cargo.toml", '[dependencies]\nslint = "1.9"\n')["status"], "failed")

    def test_820_slint_description_ok(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _fx(Path(td))
            self.assertEqual(_MOD.check_issue_820(Path(td))["status"], "ok")

    def test_820_missing_app_slint(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_820, "app/ui/app.slint", "//")["status"], "failed")

    def test_824_missing_bbpatch2(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_824, "crates/runtime/src/loader/patches.rs", "//")["status"], "failed")

    def test_824_missing_bbgpu_init(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_824, "crates/runtime/src/loader/entry.rs", "//")["status"], "failed")

    def test_830_bbport_py_fails(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_830, "crates/runtime/src/services.rs", "// bbport.py")["status"], "failed")

    def test_830_uncharted_run_py_fails(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_830, "crates/runtime/src/display.rs", "// uncharted_run.py")["status"], "failed")

    def test_839_missing_bbnet_filter(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_839, "gpu/CMakeLists.txt", "add_library(bbnet STATIC a.cpp)\n")["status"], "failed")

    def test_839_np_trophy_in_bbnet(self) -> None:
        txt = 'list(FILTER BBNET_SOURCES EXCLUDE REGEX "x")\nadd_library(bbnet STATIC np_trophy.cpp)\n'
        self.assertEqual(self._mut(_MOD.check_issue_839, "gpu/CMakeLists.txt", txt)["status"], "failed")

    def test_839_missing_trophy_register(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_839, "crates/runtime/src/trophy.rs", "pub fn create_context(){}")["status"], "failed")

    def test_840_missing_build_user_paths(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_840, "gpu/shadps4/common/path_util.cpp", "//")["status"], "failed")

    def test_840_global_static_init(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_840, "gpu/shadps4/common/path_util.cpp",
                                   'static auto g = BuildUserPaths(); std::getenv("BB_GPU_USER_DIR");')["status"], "failed")

    def test_844_missing_fix_defaults(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_844, "crates/core/src/run_env.rs", "MAX_BENCHMARK_SECONDS")["status"], "failed")

    def test_844_missing_vk_getenv(self) -> None:
        self.assertEqual(self._mut(_MOD.check_issue_844, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "//")["status"], "failed")


if __name__ == "__main__":
    unittest.main()
