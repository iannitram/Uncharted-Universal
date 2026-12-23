# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Runs 24 unit tests against check_wave104_106_bbnet_cmake_gating_and_shim_settings_cleanup.py.
# How it fits: Verifies live Train 56 repo pass, synthetic negative mutations for every check, and CLI flags (--strict, --json).
# What to read next: tools/check_wave104_106_bbnet_cmake_gating_and_shim_settings_cleanup.py and docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_wave104_106_bbnet_cmake_gating_and_shim_settings_cleanup.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave104_106", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

VALID_FILES = {
    "gpu/CMakeLists.txt": (
        'option(BB_ONLINE "Build and link shadNet/bbnet online co-op support" OFF)\n'
        "if (BB_ONLINE)\n"
        "  find_package(Protobuf REQUIRED)\n"
        "  find_package(OpenSSL REQUIRED)\n"
        "  set(BBNET_SOURCES foo.cpp)\n"
        "  add_library(bbnet STATIC ${BBNET_SOURCES})\n"
        "  target_link_libraries(bbgpu PUBLIC bbnet)\n"
        "  target_compile_definitions(bbgpu PUBLIC BB_ONLINE=1)\n"
        "endif()\n"
    ),
    "gpu/shim/bbgpu.cpp": (
        "#if defined(BB_ONLINE) && BB_ONLINE\n"
        "bbnet_register();\n"
        "#else\n"
        'extern "C" void bbnet_configure() {}\n'
        "#endif\n"
    ),
    "gpu/shim/bbport_settings.h": (
        "inline constexpr int OutputWidths[] = {\n"
        "    1280, 1920, 2560, 3840, 1600, 1920, 2560, 2560, 2880, 3200, 3440, 5120};\n"
        "inline constexpr int OutputHeights[] = {\n"
        "    720, 1080, 1440, 2160, 900, 1200, 1080, 1600, 1620, 1800, 1440, 2160};\n"
        "inline constexpr int OutputDefault = 1;\n"
    ),
    "gpu/shim/bbport_settings.cpp": "int dummy_settings_impl = 1;\n",
    "gpu/shim/bbport_overlay.cpp": (
        'static const char* outputs[] = {"1280 x 720", "3440 x 1440", "5120 x 2160"};\n'
        "static_assert(int(sizeof(outputs) / sizeof(outputs[0])) == BbSettings::OutputCount);\n"
        "const int output = std::clamp(int(s.output_res), 0, BbSettings::OutputCount - 1);\n"
    ),
    "tests/test_settings_roundtrip.cpp": "s.output_res = 11; // 5120x2160\n",
    "docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md": (
        "# Waves 102-106\n\n| A | B | C |\n| :--- | :--- | :--- |\n| 1 | BB_ONLINE | Catch 1 |\n"
    ),
}


def _make_repo(tmpdir: str, overrides: dict[str, str] | None = None, drop: set[str] | None = None) -> Path:
    root = Path(tmpdir)
    data = dict(VALID_FILES)
    if overrides:
        data.update(overrides)
    for rel, content in data.items():
        if drop and rel in drop:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


class Wave104To106AuditorTests(unittest.TestCase):
    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS (9/9 checks)", buf.getvalue())

    def test_02_live_repo_json_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["passed"], 9)
        self.assertEqual(payload["total"], 9)

    def test_03_synthetic_valid_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = AUDITOR.run_audit(_make_repo(td))
            self.assertTrue(report["clean"])

    def test_04_cmake_missing_bb_online_option_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/CMakeLists.txt": "if (BB_ONLINE)\nendif()\n"})
            self.assertFalse(AUDITOR._check_cmake_bb_online_option(root)[0])

    def test_05_cmake_bbnet_before_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/CMakeLists.txt": "add_library(bbnet STATIC a.cpp)\n" + VALID_FILES["gpu/CMakeLists.txt"]})
            self.assertFalse(AUDITOR._check_cmake_bbnet_deps_inside_guard(root)[0])

    def test_06_cmake_missing_bbgpu_link_inside_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/CMakeLists.txt": VALID_FILES["gpu/CMakeLists.txt"].replace("target_link_libraries(bbgpu PUBLIC bbnet)", "")})
            self.assertFalse(AUDITOR._check_cmake_bbnet_deps_inside_guard(root)[0])

    def test_07_bbgpu_missing_bb_online_ifdef_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbgpu.cpp": 'extern "C" void bbnet_configure() {}\n'})
            self.assertFalse(AUDITOR._check_bbgpu_offline_bbnet_stub(root)[0])

    def test_08_bbgpu_missing_offline_configure_stub_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbgpu.cpp": "#if defined(BB_ONLINE) && BB_ONLINE\n#endif\n"})
            self.assertFalse(AUDITOR._check_bbgpu_offline_bbnet_stub(root)[0])

    def test_09_settings_header_effect_struct_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_settings.h": VALID_FILES["gpu/shim/bbport_settings.h"] + "struct Effect {};\n"})
            self.assertFalse(AUDITOR._check_settings_header_purges_effects_and_lod(root)[0])

    def test_10_settings_header_model_lod_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_settings.h": VALID_FILES["gpu/shim/bbport_settings.h"] + "int model_lod;\n"})
            self.assertFalse(AUDITOR._check_settings_header_purges_effects_and_lod(root)[0])

    def test_11_settings_header_4_resolutions_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_settings.h": "inline constexpr int OutputWidths[] = {1280, 1920, 2560, 3840};\n"})
            self.assertFalse(AUDITOR._check_settings_header_12_resolutions(root)[0])

    def test_12_settings_cpp_cheat_no_death_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_settings.cpp": 'const char* k = "cheat_no_death";\n'})
            self.assertFalse(AUDITOR._check_settings_cpp_purges_bloodborne_keys(root)[0])

    def test_13_settings_cpp_model_lod_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_settings.cpp": "int startup_model_lod = 0;\n"})
            self.assertFalse(AUDITOR._check_settings_cpp_purges_bloodborne_keys(root)[0])

    def test_14_overlay_cpp_missing_5120_label_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_overlay.cpp": VALID_FILES["gpu/shim/bbport_overlay.cpp"].replace('"3440 x 1440", "5120 x 2160"', '"1920 x 1080"')})
            self.assertFalse(AUDITOR._check_overlay_cpp_12_resolutions_and_cleanup(root)[0])

    def test_15_overlay_cpp_missing_static_assert_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_overlay.cpp": VALID_FILES["gpu/shim/bbport_overlay.cpp"].replace("static_assert(int(sizeof(outputs) / sizeof(outputs[0])) == BbSettings::OutputCount);", "")})
            self.assertFalse(AUDITOR._check_overlay_cpp_12_resolutions_and_cleanup(root)[0])

    def test_16_overlay_cpp_residual_effect_count_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_overlay.cpp": VALID_FILES["gpu/shim/bbport_overlay.cpp"] + "// EffectCount\n"})
            self.assertFalse(AUDITOR._check_overlay_cpp_12_resolutions_and_cleanup(root)[0])

    def test_17_roundtrip_test_residual_s_model_lod_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"tests/test_settings_roundtrip.cpp": "s.model_lod = 1;\ns.output_res = 11; // 5120x2160\n"})
            self.assertFalse(AUDITOR._check_roundtrip_test_updated(root)[0])

    def test_18_roundtrip_test_missing_output_res_11_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"tests/test_settings_roundtrip.cpp": "int main() { return 0; }\n"})
            self.assertFalse(AUDITOR._check_roundtrip_test_updated(root)[0])

    def test_19_blueprint_exceeding_4500_bytes_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md": "x" * 4600})
            self.assertFalse(AUDITOR._check_wave102_106_blueprint(root)[0])

    def test_20_blueprint_horizontal_rule_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md": "# Title\n\n---\n\nCatch 1 BB_ONLINE\n"})
            self.assertFalse(AUDITOR._check_wave102_106_blueprint(root)[0])

    def test_21_blueprint_br_tag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md": "# Title\n<br>\nCatch 1 BB_ONLINE\n"})
            self.assertFalse(AUDITOR._check_wave102_106_blueprint(root)[0])

    def test_22_blueprint_table_over_5_cols_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/wave102-106-imported-bbcpu-semantics-bbnet-gating-and-shim-settings.md": "| 1 | 2 | 3 | 4 | 5 | 6 |\nCatch 1 BB_ONLINE\n"})
            self.assertFalse(AUDITOR._check_wave102_106_blueprint(root)[0])

    def test_23_missing_file_strict_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"gpu/CMakeLists.txt"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())

    def test_24_missing_file_json_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"gpu/shim/bbport_settings.h"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])


if __name__ == "__main__":
    unittest.main()
