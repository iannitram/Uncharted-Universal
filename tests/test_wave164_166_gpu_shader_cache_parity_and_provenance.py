#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for check_wave164_166_gpu_shader_cache_parity_and_provenance.py and C++20 shader env/cache parity.
# How it fits: Run with python3 -m unittest tests/test_wave164_166_gpu_shader_cache_parity_and_provenance.py.
# What to read next: tools/check_wave164_166_gpu_shader_cache_parity_and_provenance.py.
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools/check_wave164_166_gpu_shader_cache_parity_and_provenance.py"

SPEC = importlib.util.spec_from_file_location("check_wave164_166", TOOL_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def _check_map(result: dict) -> dict[str, bool]:
    return {c["id"]: c["ok"] for c in result["checks"]}


class TestWave164To166Audit(unittest.TestCase):
    def _make_copy(self, tmp: str) -> Path:
        root = Path(tmp) / "repo"
        rel_files = [
            "gpu/shim/bbport_shader_env.h",
            "gpu/shim/bbport_nan_guard.h",
            "gpu/shim/bbport_focus_fix.h",
            "gpu/shim/bbport_shader_preload.h",
            "gpu/shim/bbport_core_boundary.h",
            "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
            "tests/test_nan_guard.cpp",
            "tests/test_shader_preload.cpp",
            "apple/vendor/bbcpu/VENDOR.txt",
            "apple/vendor/bloodborne-recomp/VENDOR.txt",
            "gpu/VENDOR.txt",
            "docs/shadps4-triage.md",
            "docs/wave162-166-imported-bbcpu-range-bbrecomp-alloc-and-shader-cache-parity.md",
        ]
        for rel in rel_files:
            src = REPO_ROOT / rel
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return root

    def _mutate(self, root: Path, rel: str, old: str, new: str) -> None:
        p = root / rel
        text = p.read_text(encoding="utf-8")
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, 1), encoding="utf-8")

    def test_01_live_repo_strict_passes(self) -> None:
        res = MOD.audit(REPO_ROOT, strict=True)
        self.assertTrue(res["ok"], f"Failed checks: {[c for c in res['checks'] if not c['ok']]}")
        self.assertEqual(res["failed"], 0)
        self.assertEqual(res["passed"], res["total"])

    def test_02_cli_strict_exit_zero(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["--repo-root", str(REPO_ROOT), "--strict", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_03_cli_strict_exit_one_on_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = MOD.main(["--repo-root", tmp, "--strict"])
            self.assertEqual(rc, 1)

    def test_04_cli_non_strict_exit_zero_on_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = MOD.main(["--repo-root", tmp])
            self.assertEqual(rc, 0)

    def test_05_missing_shader_env_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            (root / "gpu/shim/bbport_shader_env.h").unlink()
            self.assertFalse(_check_map(MOD.audit(root))["shader_env_exists"])

    def test_06_missing_focus_fix_constant_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_shader_env.h",
                'inline constexpr const char* FocusFix = "BB_FOCUS_FIX";',
                "",
            )
            self.assertFalse(_check_map(MOD.audit(root))["shader_env_new_constants"])

    def test_07_missing_prep_compile_constant_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_shader_env.h",
                'inline constexpr const char* PrepCompile = "BB_PREP_COMPILE";',
                "",
            )
            self.assertFalse(_check_map(MOD.audit(root))["shader_env_new_constants"])

    def test_08_missing_parse_nan_guard_mode_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_shader_env.h",
                "inline constexpr int ParseNanGuardMode(const char* raw) noexcept",
                "inline int OldNanMode(const char* raw)",
            )
            self.assertFalse(_check_map(MOD.audit(root))["shader_env_nan_guard_mode"])

    def test_09_nan_guard_raw_getenv_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_nan_guard.h",
                "BbShaderEnv::ParseEnvNanGuardMode()",
                'std::getenv("BB_NAN_GUARD") ? 0 : 1',
            )
            self.assertFalse(_check_map(MOD.audit(root))["nan_guard_delegates_to_shader_env"])

    def test_10_focus_fix_raw_getenv_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_focus_fix.h",
                "BbShaderEnv::ParseEnvBoolToggle(BbShaderEnv::FocusFix, true)",
                'std::getenv("BB_FOCUS_FIX") != nullptr',
            )
            self.assertFalse(_check_map(MOD.audit(root))["focus_fix_delegates_to_shader_env"])

    def test_11_preload_missing_nan_clamp_flag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_shader_preload.h",
                "inline constexpr u64 NanGuardClampInf = 1ull << 9;",
                "",
            )
            self.assertFalse(_check_map(MOD.audit(root))["preload_wave164_feature_flags"])

    def test_12_preload_missing_focus_fix_flag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shim/bbport_shader_preload.h",
                "inline constexpr u64 FocusFix = 1ull << 10;",
                "",
            )
            self.assertFalse(_check_map(MOD.audit(root))["preload_wave164_feature_flags"])

    def test_13_pipeline_cache_raw_interp_int_fix_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
                "std::getenv(BbShaderEnv::InterpIntFix)",
                'std::getenv("BB_INTERP_INT_FIX")',
            )
            self.assertFalse(_check_map(MOD.audit(root))["pipeline_cache_uses_shader_env"])

    def test_14_pipeline_cache_raw_prep_compile_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
                "std::getenv(BbShaderEnv::PrepCompile)",
                'std::getenv("BB_PREP_COMPILE")',
            )
            self.assertFalse(_check_map(MOD.audit(root))["pipeline_cache_uses_shader_env"])

    def test_15_pipeline_cache_missing_include_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_cache.cpp",
                '#include "bbport_shader_env.h"\n',
                "",
            )
            self.assertFalse(_check_map(MOD.audit(root))["pipeline_cache_uses_shader_env"])

    def test_16_core_boundary_missing_shader_env_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            p = root / "gpu/shim/bbport_core_boundary.h"
            p.write_text(p.read_text(encoding="utf-8").replace('"bbport_shader_env.h"', ""), encoding="utf-8")
            self.assertFalse(_check_map(MOD.audit(root))["core_boundary_allows_shader_env"])

    def test_17_test_nan_guard_missing_assertion_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            p = root / "tests/test_nan_guard.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("BbNanGuard::ParseNanGuardMode(", "OldMode("), encoding="utf-8")
            self.assertFalse(_check_map(MOD.audit(root))["test_nan_guard_wave164"])

    def test_18_test_shader_preload_missing_parity_test_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            p = root / "tests/test_shader_preload.cpp"
            p.write_text(p.read_text(encoding="utf-8").replace("TestNanGuardAndFocusFixFlagParity()", "OldTest()"), encoding="utf-8")
            self.assertFalse(_check_map(MOD.audit(root))["test_shader_preload_wave164"])

    def test_19_bbcpu_vendor_missing_wave162_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(root, "apple/vendor/bbcpu/VENDOR.txt", "Wave 162 (#928)", "Wave 999")
            self.assertFalse(_check_map(MOD.audit(root))["bbcpu_vendor_wave162"])

    def test_20_bbrecomp_vendor_missing_wave163_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(root, "apple/vendor/bloodborne-recomp/VENDOR.txt", "Wave 163 (#929)", "Wave 999")
            self.assertFalse(_check_map(MOD.audit(root))["bbrecomp_vendor_wave163"])

    def test_21_gpu_vendor_missing_wave164_165_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(root, "gpu/VENDOR.txt", "Wave 164-165 (#978, #905, #895)", "Wave 999")
            self.assertFalse(_check_map(MOD.audit(root))["gpu_vendor_wave164_165"])

    def test_22_triage_missing_wave164_165_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            self._mutate(root, "docs/shadps4-triage.md", "Wave 164–165 (`#978`, `#905`, `#895`)", "Wave 999")
            self.assertFalse(_check_map(MOD.audit(root))["shadps4_triage_wave164_165"])

    def test_23_wave_doc_missing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_copy(tmp)
            (root / "docs/wave162-166-imported-bbcpu-range-bbrecomp-alloc-and-shader-cache-parity.md").unlink()
            self.assertFalse(_check_map(MOD.audit(root))["wave162_166_doc_exists"])

    def test_24_spdx_header_and_no_forbidden_licences(self) -> None:
        tool_text = TOOL_PATH.read_text(encoding="utf-8")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-only", tool_text)
        forbidden = ("GPL-3", "AGPL", "LGPL-3", "Apache-2.0", "bbnet20")
        for rel in (
            "gpu/shim/bbport_shader_env.h",
            "gpu/shim/bbport_nan_guard.h",
            "gpu/shim/bbport_focus_fix.h",
            "gpu/shim/bbport_shader_preload.h",
            "docs/wave162-166-imported-bbcpu-range-bbrecomp-alloc-and-shader-cache-parity.md",
            "tools/check_wave164_166_gpu_shader_cache_parity_and_provenance.py",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            for bad in forbidden:
                self.assertNotIn(bad, text, f"Forbidden token {bad!r} found in {rel}")

    def test_25_cpp20_behavioral_shader_env_and_preload_parity(self) -> None:
        gpp = shutil.which("g++")
        if gpp is None:
            self.skipTest("g++ not available in environment")
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            common = tdir / "common"
            common.mkdir()
            (common / "types.h").write_text(
                "#pragma once\n#include <cstdint>\n"
                "using u8 = std::uint8_t;\nusing u16 = std::uint16_t;\n"
                "using u32 = std::uint32_t;\nusing u64 = std::uint64_t;\n",
                encoding="utf-8",
            )
            (common / "serdes.h").write_text(
                "#pragma once\n#include <cstddef>\n#include <string>\n#include <vector>\n"
                "#include \"common/types.h\"\n"
                "namespace Serialization {\n"
                "struct Archive { std::vector<u8> buf; std::vector<u8> TakeOff() { return std::move(buf); } };\n"
                "struct Writer { explicit Writer(Archive&) {} template <typename T> void Write(const T&) {} "
                "void Write(const void*, std::size_t) {} };\n"
                "struct Reader { explicit Reader(Archive&) {} template <typename T> bool TryRead(T&) { return false; } "
                "bool TryRead(void*, std::size_t) { return false; } bool TryRead(std::string&, std::size_t) { return false; } };\n"
                "}\n",
                encoding="utf-8",
            )
            harness = tdir / "harness.cpp"
            harness.write_text(
                '#include <cassert>\n#include <cstdlib>\n'
                '#include "bbport_shader_env.h"\n#include "bbport_nan_guard.h"\n'
                '#include "bbport_focus_fix.h"\n#include "bbport_shader_preload.h"\n'
                'int main() {\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode(nullptr) == 1);\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode("") == 1);\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode(" 0 ") == 0);\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode(" 2 ") == 2);\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode("00") == 1);\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode("20") == 1);\n'
                '  static_assert(BbShaderEnv::ParseNanGuardMode(" 2 \\n") == 2);\n'
                '  setenv("BB_NAN_GUARD", " 0 ", 1);\n'
                '  auto f0 = BbShaderPreload::CurrentFeatureFlags();\n'
                '  assert((f0 & BbShaderPreload::FeatureFlag::NanGuard) == 0);\n'
                '  assert((f0 & BbShaderPreload::FeatureFlag::NanGuardClampInf) == 0);\n'
                '  setenv("BB_NAN_GUARD", "1", 1);\n'
                '  auto f1 = BbShaderPreload::CurrentFeatureFlags();\n'
                '  assert((f1 & BbShaderPreload::FeatureFlag::NanGuard) != 0);\n'
                '  assert((f1 & BbShaderPreload::FeatureFlag::NanGuardClampInf) == 0);\n'
                '  setenv("BB_NAN_GUARD", " 2 ", 1);\n'
                '  auto f2 = BbShaderPreload::CurrentFeatureFlags();\n'
                '  assert((f2 & BbShaderPreload::FeatureFlag::NanGuard) != 0);\n'
                '  assert((f2 & BbShaderPreload::FeatureFlag::NanGuardClampInf) != 0);\n'
                '  setenv("BB_FOCUS_FIX", " 0 ", 1);\n'
                '  assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::FocusFix) == 0);\n'
                '  setenv("BB_FOCUS_FIX", "1", 1);\n'
                '  assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::FocusFix) != 0);\n'
                '  assert(BbFocusFix::FocusFixEnabled());\n'
                '  assert(BbFocusFix::FocusCentreShader(0x9f801363u));\n'
                '  assert(!BbFocusFix::FocusCentreShader(0x11111111u));\n'
                '  setenv("BB_INTERP_INT_FIX", " 1 ", 1);\n'
                '  assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::InterpIntFix) != 0);\n'
                '  setenv("BB_INTERP_INT_FIX", " 0 ", 1);\n'
                '  assert((BbShaderPreload::CurrentFeatureFlags() & BbShaderPreload::FeatureFlag::InterpIntFix) == 0);\n'
                '  assert(BbShaderEnv::ParseBoolToggle(" 1 ", false));\n'
                '  assert(!BbShaderEnv::ParseBoolToggle(" 0 ", true));\n'
                '  return 0;\n'
                '}\n',
                encoding="utf-8",
            )
            exe = tdir / "harness"
            comp = subprocess.run(
                [gpp, "-std=c++20", "-Wall", "-Wextra", "-I", str(tdir), "-I", str(REPO_ROOT / "gpu/shim"), str(harness), "-o", str(exe)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, f"g++ failed:\n{comp.stderr}")
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, f"harness failed:\n{run.stderr}")


if __name__ == "__main__":
    unittest.main()
