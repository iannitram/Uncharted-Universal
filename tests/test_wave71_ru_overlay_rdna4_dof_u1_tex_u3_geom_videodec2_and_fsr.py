# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 71 Wave 4 static auditor across a clean fixture, live repo checkout, CLI flags, #23 headers, and negative mutations.
# How it fits: Pairs with tools/check_wave71_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py using only Python standard library modules.
# What to read next: tools/check_wave71_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py and docs/wave71-russian-overlay-rdna4-dof-videodec2-fsr31-and-acceptance-plan.md.
"""Unit tests for the Wave 71 Wave 4 static auditor (24 test methods)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

LIVE_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = LIVE_ROOT / "tools" / "check_wave71_ru_overlay_rdna4_dof_u1_tex_u3_geom_videodec2_and_fsr.py"

_SPEC = importlib.util.spec_from_file_location("check_wave71_w4_mod", AUDITOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
AUDITOR = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = AUDITOR
_SPEC.loader.exec_module(AUDITOR)

FIXTURE_FILES: dict[str, str] = {
    "gpu/shim/bbport_overlay.cpp": 'const char* l = getenv("BB_LANGUAGE"); // "8"\n',
    "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp": "// FSR4 fsr4\n",
    "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp": "// fsr4 vkCreate\n",
    "tools/fetch_fsr4_assets.sh": "#!/bin/sh\nmkdir -p fsr4_shaders\n",
    "crates/core/src/tune.rs": "pub struct Tune {}\npub fn tune() {}\n",
    "crates/core/src/run_env.rs": "BB_TINY_READBACK\nBB_READBACK_SMALL_BUFFERS\nBB_SCALAR_COPY64_DEFER\n",
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h": "struct PresetScale {};\nconstexpr PresetScale kPresetScales[] = {};\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": "void Draw(); void Dispatch();\n",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": "void DeferGuestCopy();\n",
    "gpu/shadps4/video_core/texture_cache/tile_manager.cpp": "class TileManager {}; void Detile();\n",
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": "class TextureCache {}; void FindImage();\n",
    "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h": "namespace LiverpoolToVK {}\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": "void BuildVertexInputDescriptors(bool abort_on_unknown);\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": "// VertexInput BuildVertexInputDescriptors\n",
    "gpu/VENDOR.txt": "shadPS4 GPL-2.0\n",
    "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp": "// videodec2 AVCodec\n",
    "packaging/licence_check.py": 'P = "mingw-w64-clang-x86_64-"\ndef short_name(x): return x\n',
    "packaging/windows/build_ffmpeg.sh": "#!/bin/sh\n# LGPL-2.1\n",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp": "layout(local_size_x = 8) in;\nconst float M = 65504.0;\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp": "// TemporalUpscaler taa_sharpen RCAS\n",
}


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _make_clean_fixture(root: Path) -> None:
    for rel_path, content in FIXTURE_FILES.items():
        _write(root, rel_path, content)
    for locale in AUDITOR.EXPECTED_LOCALES:
        _write(root, f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po", f'"Language: {locale}\\n"\n')


class TestWave71Wave4Auditor(unittest.TestCase):
    def _audit(self, mutate=None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_fixture(root)
            if mutate is not None:
                mutate(root)
            return AUDITOR.audit_repo(root)

    def _cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(argv)
        return code, buf.getvalue()

    def test_01_clean_synthetic_fixture(self) -> None:
        r = self._audit()
        self.assertEqual(r["wave"], 71)
        self.assertEqual(r["issues"], [70, 144, 129, 128, 63, 64, 108])
        self.assertEqual((r["total_findings"], r["error_count"], r["warning_count"]), (0, 0, 0))
        self.assertTrue(r["ok"] and r["clean"])

    def test_02_live_repo_clean_when_present(self) -> None:
        if not (LIVE_ROOT / "Cargo.toml").is_file():
            self.skipTest("Not running inside a full repository checkout")
        r = AUDITOR.audit_repo(LIVE_ROOT)
        self.assertEqual(r["error_count"], 0, msg=json.dumps(r["findings"], indent=2))
        self.assertTrue(r["ok"] and r["clean"])

    def test_03_teaching_header_present(self) -> None:
        lines = AUDITOR_PATH.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
        self.assertIn("What it does:", lines[1])
        self.assertIn("How it fits:", lines[2])
        self.assertIn("What to read next:", lines[3])

    def test_04_json_schema_keys(self) -> None:
        r = self._audit()
        expected = {"wave", "issues", "total_findings", "error_count", "warning_count", "ok", "clean", "by_issue", "findings"}
        self.assertEqual(set(r.keys()), expected)
        self.assertEqual(set(r["by_issue"].keys()), {str(i) for i in AUDITOR.ISSUES})

    def test_05_cli_root_json_clean_exit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _make_clean_fixture(Path(tmp))
            code, out = self._cli(["--root", tmp, "--json", "--strict"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["clean"])

    def test_06_cli_repo_root_alias_fail_exit_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self._cli(["--repo-root", tmp, "--json"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["ok"])
        self.assertGreater(data["error_count"], 0)

    def test_07_cli_text_output_strict_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self._cli(["--root", tmp, "--strict"])
        self.assertEqual(code, 1)
        self.assertIn("Wave 71 audit:", out)

    def test_08_issue_70_missing_bb_language(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shim/bbport_overlay.cpp", "// stripped\n"))
        self.assertGreaterEqual(r["by_issue"]["70"], 2)

    def test_09_issue_70_missing_lang_dir(self) -> None:
        def mutate(d: Path) -> None:
            for p in sorted((d / "app/lang").rglob("*"), reverse=True):
                p.unlink() if p.is_file() else p.rmdir()
            (d / "app/lang").rmdir()
        self.assertEqual(self._audit(mutate)["by_issue"]["70"], 1)

    def test_10_issue_70_bad_po_locale_header(self) -> None:
        r = self._audit(lambda d: _write(d, "app/lang/de/LC_MESSAGES/uncharted-app.po", "Language: en\n"))
        self.assertEqual(r["by_issue"]["70"], 1)

    def test_11_issue_144_missing_fsr4_shaders_token(self) -> None:
        r = self._audit(lambda d: _write(d, "tools/fetch_fsr4_assets.sh", "#!/bin/sh\necho ok\n"))
        self.assertEqual(r["by_issue"]["144"], 1)

    def test_12_issue_144_missing_vk_fsr4_file(self) -> None:
        r = self._audit(lambda d: (d / "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp").unlink())
        self.assertEqual(r["by_issue"]["144"], 1)

    def test_13_issue_144_empty_tune_rs(self) -> None:
        r = self._audit(lambda d: _write(d, "crates/core/src/tune.rs", "   \n"))
        self.assertEqual(r["by_issue"]["144"], 1)

    def test_14_issue_129_missing_readback_env(self) -> None:
        r = self._audit(lambda d: _write(d, "crates/core/src/run_env.rs", "// none\n"))
        self.assertEqual(r["by_issue"]["129"], 3)

    def test_15_issue_129_missing_preset_scales(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h", "int x;\n"))
        self.assertEqual(r["by_issue"]["129"], 2)

    def test_16_issue_128_missing_detile_token(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/texture_cache/tile_manager.cpp", "TileManager\n"))
        self.assertEqual(r["by_issue"]["128"], 1)

    def test_17_issue_128_missing_liverpool_to_vk(self) -> None:
        r = self._audit(lambda d: (d / "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h").unlink())
        self.assertEqual(r["by_issue"]["128"], 1)

    def test_18_issue_63_missing_abort_on_unknown(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h", "BuildVertexInputDescriptors\n"))
        self.assertEqual(r["by_issue"]["63"], 1)

    def test_19_issue_63_empty_draw_prep(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp", ""))
        self.assertEqual(r["by_issue"]["63"], 1)

    def test_20_issue_64_missing_licence_prefix(self) -> None:
        r = self._audit(lambda d: _write(d, "packaging/licence_check.py", "def short_name(p): return p\n"))
        self.assertEqual(r["by_issue"]["64"], 1)

    def test_21_issue_64_missing_lgpl_ffmpeg(self) -> None:
        r = self._audit(lambda d: _write(d, "packaging/windows/build_ffmpeg.sh", "#!/bin/sh\n"))
        self.assertEqual(r["by_issue"]["64"], 1)

    def test_22_issue_108_missing_fp16_clamp(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", "local_size_x = 8\n"))
        self.assertEqual(r["by_issue"]["108"], 1)

    def test_23_issue_108_missing_local_size(self) -> None:
        r = self._audit(lambda d: _write(d, "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", "65504.0\n"))
        self.assertEqual(r["by_issue"]["108"], 1)

    def test_24_issue_108_missing_temporal_upscaler(self) -> None:
        r = self._audit(lambda d: (d / "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp").unlink())
        self.assertEqual(r["by_issue"]["108"], 1)


if __name__ == "__main__":
    unittest.main()
