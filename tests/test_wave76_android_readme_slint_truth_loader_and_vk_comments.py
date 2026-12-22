# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: 24 unit tests for Wave 76 Wave 2 auditor (issues 819, 820, 824, 830, 839, 840, 844).
# How it fits: Loads tools/check_wave76_android_readme_slint_truth_loader_and_vk_comments.py via importlib with sys.modules registration first.
# What to read next: tools/check_wave76_android_readme_slint_truth_loader_and_vk_comments.py.
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/check_wave76_android_readme_slint_truth_loader_and_vk_comments.py"
spec = importlib.util.spec_from_file_location("check_wave76_w2", TOOL)
assert spec and spec.loader
MOD = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = MOD
spec.loader.exec_module(MOD)


def _w(base: Path, rel: str, text: str) -> None:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _seed(base: Path) -> None:
    _w(base, "android/README.md", "components.lock.json patches/ LICENSES.md scripts/build_dependencies.sh scripts/setup_ndk_sdk.sh scripts/verify_fex_smoke.sh scripts/test_preflight_and_setup.sh synthetic/")
    _w(base, "android/components.lock.json", json.dumps({"abi": "arm64-v8a", "c": ["fex", "mesa-turnip", "libadrenotools", "sdl3"]}))
    _w(base, "android/apk/AndroidManifest.xml.in", "@PACKAGE_NAME@ android.hardware.vulkan.version org.uncharted.universal.Home")
    _w(base, "android/apk/README.md", "AndroidManifest.xml.in src/entry.rs arm64-v8a")
    _w(base, "android/apk/Cargo.toml", '[package]\nname="apk"\ndescription="slint"\n[dependencies]\nlog="0.4"\n[build-dependencies]\ncc="1"\n')
    _w(base, "android/apk/src/entry.rs", "uncharted_apk_compiled_game_key uncharted_apk_first_boot_prompt_text")
    _w(base, "app/ui/app.slint", "export component AppWindow inherits Window {}")
    for s, extra in (("cli", "bbgpu_init();"), ("entry", "pub fn bbgpu_init() {}"), ("fault", "ok"), ("hooks", "ok"), ("image", "ok"), ("patches", "BBPATCH2")):
        _w(base, f"crates/runtime/src/loader/{s}.rs", extra)
    _w(base, "crates/core/src/patches.rs", "BBPATCH2")
    _w(base, "crates/core/src/link.rs", "pub fn link_all() {}")
    for s in ("lib", "display", "services", "savedata", "trophy"):
        _w(base, f"crates/runtime/src/{s}.rs", "create_context create_handle register" if s == "trophy" else "// ok")
    _w(base, "gpu/CMakeLists.txt", "add_library(bbnet STATIC x) EXCLUDE REGEX")
    _w(base, "gpu/shadps4/common/path_util.cpp", "BuildUserPaths BB_GPU_USER_DIR UserPaths() GetUserPath")
    _w(base, "crates/core/src/run_env.rs", "MAX_BENCHMARK_SECONDS benchmark_seconds fix_defaults BB_TINY_READBACK")
    _w(base, "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", "BB_COPY_MERGE_KB BB_SC_LOG")
    _w(base, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "BB_CONST_CHECK BB_DRAW_PIPE BB_PENDING_NOTE_FIX")
    _w(base, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "BB_GC_PRESSURE_PERCENT BB_TINY_READBACK")


class Wave76Wave2Tests(unittest.TestCase):
    def _repo(self) -> Path:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        b = Path(td.name)
        _seed(b)
        return b

    def test_clean_repo_passes(self) -> None:
        r = MOD.audit_repo(self._repo())
        self.assertTrue(r["ok"] and r["clean"])
        self.assertEqual((r["total_findings"], r["error_count"], r["warning_count"]), (0, 0, 0))

    def test_api_contract_and_alias(self) -> None:
        self.assertEqual((MOD.WAVE, MOD.ISSUES), (76, (819, 820, 824, 830, 839, 840, 844)))
        self.assertIs(MOD.run_audit, MOD.audit_repo)
        r = MOD.run_audit(self._repo())
        self.assertEqual(set(r["by_issue"]), {str(i) for i in MOD.ISSUES})

    def test_cli_json_and_strict_flags(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--root", str(self._repo()), "--json", "--strict"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["clean"])

    def test_cli_root_alias_failure(self) -> None:
        b = self._repo()
        (b / "android/README.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(b)])
        self.assertEqual(rc, 1)
        self.assertIn("#819", buf.getvalue())

    def test_819_missing_android_readme(self) -> None:
        b = self._repo()
        (b / "android/README.md").unlink()
        self.assertGreaterEqual(MOD.audit_repo(b)["by_issue"]["819"], 1)

    def test_819_readme_missing_token(self) -> None:
        b = self._repo()
        _w(b, "android/README.md", "components.lock.json patches/ LICENSES.md")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["819"], 5)

    def test_819_components_lock_invalid_json(self) -> None:
        b = self._repo()
        _w(b, "android/components.lock.json", "{bad")
        r = MOD.audit_repo(b)
        self.assertTrue(any(x["issue"] == 819 and "invalid JSON" in x["message"] for x in r["findings"]))

    def test_819_components_lock_missing_token(self) -> None:
        b = self._repo()
        _w(b, "android/components.lock.json", json.dumps({"abi": "arm64-v8a"}))
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["819"], 4)

    def test_819_manifest_missing_token(self) -> None:
        b = self._repo()
        _w(b, "android/apk/AndroidManifest.xml.in", "<manifest/>")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["819"], 3)

    def test_820_apk_readme_missing_token(self) -> None:
        b = self._repo()
        _w(b, "android/apk/README.md", "arm64-v8a")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["820"], 2)

    def test_820_cargo_toml_slint_in_dependencies(self) -> None:
        b = self._repo()
        _w(b, "android/apk/Cargo.toml", '[package]\nname="a"\n[dev-dependencies]\nslint="1"\n')
        r = MOD.audit_repo(b)
        self.assertEqual(r["by_issue"]["820"], 1)

    def test_820_cargo_toml_slint_allowed_in_package_description(self) -> None:
        b = self._repo()
        _w(b, "android/apk/Cargo.toml", '[package]\nname="a"\nslint="x"\n[dependencies]\nlog="1"\n')
        self.assertTrue(MOD.audit_repo(b)["clean"])

    def test_820_entry_rs_missing_symbol(self) -> None:
        b = self._repo()
        _w(b, "android/apk/src/entry.rs", "fn main(){}")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["820"], 2)

    def test_820_app_slint_missing_component(self) -> None:
        b = self._repo()
        _w(b, "app/ui/app.slint", "component Other {}")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["820"], 1)

    def test_824_missing_loader_file(self) -> None:
        b = self._repo()
        (b / "crates/runtime/src/loader/fault.rs").unlink()
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["824"], 1)

    def test_824_missing_bbpatch2_marker(self) -> None:
        b = self._repo()
        _w(b, "crates/core/src/patches.rs", "//")
        _w(b, "crates/runtime/src/loader/patches.rs", "//")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["824"], 2)

    def test_824_missing_bbgpu_init_or_link_rs(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/src/loader/cli.rs", "fn r(){}")
        _w(b, "crates/runtime/src/loader/entry.rs", "fn i(){}")
        _w(b, "crates/core/src/link.rs", "  \n")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["824"], 3)

    def test_830_missing_runtime_file(self) -> None:
        b = self._repo()
        (b / "crates/runtime/src/savedata.rs").unlink()
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["830"], 1)

    def test_830_forbidden_bbport_or_uncharted_run(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/src/lib.rs", "// bbport.py")
        _w(b, "crates/runtime/src/display.rs", "// uncharted_run.py")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["830"], 2)

    def test_839_cmake_missing_bbnet_or_exclude(self) -> None:
        b = self._repo()
        _w(b, "gpu/CMakeLists.txt", "#")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["839"], 2)

    def test_839_trophy_missing_symbol(self) -> None:
        b = self._repo()
        _w(b, "crates/runtime/src/trophy.rs", "create_context")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["839"], 2)

    def test_840_path_util_missing_token(self) -> None:
        b = self._repo()
        _w(b, "gpu/shadps4/common/path_util.cpp", "void BuildUserPaths(){}")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["840"], 3)

    def test_844_run_env_and_vk_tokens_missing(self) -> None:
        b = self._repo()
        _w(b, "crates/core/src/run_env.rs", "MAX_BENCHMARK_SECONDS")
        for p in ("renderer_vulkan/vk_shader_hle.cpp", "renderer_vulkan/vk_rasterizer.cpp", "texture_cache/texture_cache.cpp"):
            _w(b, f"gpu/shadps4/video_core/{p}", "//")
        self.assertEqual(MOD.audit_repo(b)["by_issue"]["844"], 10)

    def test_unreadable_utf8_file_emits_error(self) -> None:
        b = self._repo()
        (b / "gpu/shadps4/common/path_util.cpp").write_bytes(b"\xff\xfe")
        r = MOD.audit_repo(b)
        self.assertTrue(any(x["issue"] == 840 and "cannot read file" in x["message"] for x in r["findings"]))


if __name__ == "__main__":
    unittest.main()
