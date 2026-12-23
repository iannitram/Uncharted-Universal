# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Wave 67 Wave 4 auditor (24 tests)."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = (
    REPO_ROOT
    / "tools/check_wave67_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("wave67_wave4_auditor", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_module()


def _write_file(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_valid_fixture(root: Path) -> None:
    _write_file(
        root,
        "gpu/shim/bbport_overlay.cpp",
        'const char* language = std::getenv("BB_LANGUAGE"); return language && std::strcmp(language, "8") == 0;\n',
    )
    for loc in AUDITOR.EXPECTED_LOCALES:
        _write_file(
            root,
            f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po",
            f'msgid ""\nmsgstr ""\n"Language: {loc}\\n"\n',
        )
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp", "// fsr4\n")
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp", "// fsr411\n")
    _write_file(root, "tools/fetch_fsr4_assets.sh", "#!/usr/bin/env bash\n")
    _write_file(root, "crates/core/src/tune.rs", "// tune\n")
    _write_file(
        root,
        "crates/core/src/run_env.rs",
        "BB_TINY_READBACK BB_READBACK_SMALL_BUFFERS BB_SCALAR_COPY64_DEFER\n",
    )
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h", "#pragma once\n")
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", "// raster\n")
    _write_file(root, "gpu/shadps4/video_core/texture_cache/tile_manager.cpp", "// tile\n")
    _write_file(root, "gpu/shadps4/video_core/texture_cache/texture_cache.cpp", "// tex\n")
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h", "#pragma once\n")
    _write_file(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
        "bool BuildVertexInputDescriptors(bool abort_on_unknown = true);\n",
    )
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp", "// draw\n")
    _write_file(root, "gpu/VENDOR.txt", "vendor\n")
    _write_file(root, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp", "// vdec2\n")
    _write_file(
        root,
        "packaging/licence_check.py",
        "PACMAN_PREFIX = 'mingw-w64-clang-x86_64-'\ndef short_name(p): return p\n",
    )
    _write_file(root, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", "void main() {}\n")
    _write_file(root, "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp", "// taa\n")


class Wave67Wave4AuditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _build_valid_fixture(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_live_repo_passes_all_checks(self) -> None:
        results = AUDITOR.run_all_checks(REPO_ROOT)
        self.assertEqual(results, {k: [] for k in ("#70", "#144", "#129", "#128", "#63", "#64", "#108")})

    def test_02_synthetic_fixture_passes_all_checks(self) -> None:
        results = AUDITOR.run_all_checks(self.root)
        self.assertTrue(all(not v for v in results.values()))

    def test_03_issue_70_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_70(self.root), [])

    def test_04_issue_70_fails_without_bb_language(self) -> None:
        _write_file(self.root, "gpu/shim/bbport_overlay.cpp", 'return "8";\n')
        self.assertTrue(any("BB_LANGUAGE" in e for e in AUDITOR.check_issue_70(self.root)))

    def test_05_issue_70_fails_when_locale_catalog_missing(self) -> None:
        (self.root / "app/lang/de/LC_MESSAGES/uncharted-app.po").unlink()
        self.assertTrue(any("de/LC_MESSAGES" in e for e in AUDITOR.check_issue_70(self.root)))

    def test_06_issue_70_fails_when_lang_dir_missing(self) -> None:
        for loc in AUDITOR.EXPECTED_LOCALES:
            (self.root / f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po").unlink()
            (self.root / f"app/lang/{loc}/LC_MESSAGES").rmdir()
            (self.root / f"app/lang/{loc}").rmdir()
        (self.root / "app/lang").rmdir()
        self.assertTrue(any("missing directory: app/lang" in e for e in AUDITOR.check_issue_70(self.root)))

    def test_07_issue_144_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_144(self.root), [])

    def test_08_issue_144_fails_when_vk_fsr4_missing(self) -> None:
        (self.root / "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp").unlink()
        self.assertTrue(any("vk_fsr4.cpp" in e for e in AUDITOR.check_issue_144(self.root)))

    def test_09_issue_144_fails_when_fetch_script_empty(self) -> None:
        _write_file(self.root, "tools/fetch_fsr4_assets.sh", "   \n")
        self.assertTrue(any("empty file" in e for e in AUDITOR.check_issue_144(self.root)))

    def test_10_issue_129_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_129(self.root), [])

    def test_11_issue_129_fails_without_tiny_readback(self) -> None:
        _write_file(self.root, "crates/core/src/run_env.rs", "BB_READBACK_SMALL_BUFFERS BB_SCALAR_COPY64_DEFER\n")
        self.assertTrue(any("BB_TINY_READBACK" in e for e in AUDITOR.check_issue_129(self.root)))

    def test_12_issue_129_fails_when_scene_resolution_missing(self) -> None:
        (self.root / "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h").unlink()
        self.assertTrue(any("scene_resolution.h" in e for e in AUDITOR.check_issue_129(self.root)))

    def test_13_issue_128_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_128(self.root), [])

    def test_14_issue_128_fails_when_tile_manager_missing(self) -> None:
        (self.root / "gpu/shadps4/video_core/texture_cache/tile_manager.cpp").unlink()
        self.assertTrue(any("tile_manager.cpp" in e for e in AUDITOR.check_issue_128(self.root)))

    def test_15_issue_63_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_63(self.root), [])

    def test_16_issue_63_fails_without_abort_on_unknown(self) -> None:
        _write_file(
            self.root,
            "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h",
            "bool BuildVertexInputDescriptors();\n",
        )
        self.assertTrue(any("abort_on_unknown" in e for e in AUDITOR.check_issue_63(self.root)))

    def test_17_issue_64_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_64(self.root), [])

    def test_18_issue_64_fails_without_vendor_manifest(self) -> None:
        (self.root / "gpu/VENDOR.txt").unlink()
        self.assertTrue(any("gpu/VENDOR.txt" in e for e in AUDITOR.check_issue_64(self.root)))

    def test_19_issue_64_fails_without_licence_short_name(self) -> None:
        _write_file(self.root, "packaging/licence_check.py", "PACMAN_PREFIX = 'mingw-w64-clang-x86_64-'\n")
        self.assertTrue(any("short_name" in e for e in AUDITOR.check_issue_64(self.root)))

    def test_20_issue_108_passes_on_valid_fixture(self) -> None:
        self.assertEqual(AUDITOR.check_issue_108(self.root), [])

    def test_21_issue_108_fails_when_taa_sharpen_missing(self) -> None:
        (self.root / "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp").unlink()
        self.assertTrue(any("taa_sharpen.comp" in e for e in AUDITOR.check_issue_108(self.root)))

    def test_22_cli_json_returns_zero_on_pass(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(self.root), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])

    def test_23_cli_json_returns_one_on_failure(self) -> None:
        (self.root / "gpu/VENDOR.txt").unlink()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = AUDITOR.main(["--repo-root", str(self.root), "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["issues"]["#64"])

    def test_24_standing_rules_hygiene(self) -> None:
        expected_header = "# SPDX-License-Identifier: GPL-2.0-only"
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.splitlines()[0], expected_header)
            self.assertNotIn("GPL" + "-3", text)
            self.assertNotIn("sub" + "process", text)
            self.assertNotIn("dvdroot_" + "ps4", text)
            self.assertNotIn("bloodborne-" + "native", text)


if __name__ == "__main__":
    unittest.main()
