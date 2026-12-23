# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Tests the Wave 75 Wave 9 auditor with hermetic synthetic repos.
# How it fits: Covers clean pass, all 7 issue invariants (#70/#144/#129/#128/#63/#64/#108), and CLI flags.
# What to read next: tools/check_wave75_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

MOD_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "check_wave75_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py"
)


def _load():
    spec = importlib.util.spec_from_file_location("wave75_w9", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


AUDITOR = _load()
LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")
VC = "gpu/shadps4/video_core"
RV = f"{VC}/renderer_vulkan"
TC = f"{VC}/texture_cache"


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _make_clean_repo(root: Path) -> None:
    _write(root, "gpu/shim/bbport_overlay.cpp", 'getenv("BB_LANGUAGE"); // "8"\n')
    for loc in LOCALES:
        _write(root, f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po", f'"Language: {loc}\\n"\n')
    _write(root, f"{RV}/vk_fsr4.cpp", "// FSR4 fsr4\n")
    _write(root, f"{RV}/fsr411/fsr411.cpp", "fsr4(); vkCreate();\n")
    _write(root, "tools/fetch_fsr4_assets.sh", "DIR=fsr4_shaders\n")
    _write(root, "crates/core/src/tune.rs", "pub struct T {}\npub fn f() {}\n")
    _write(root, "crates/core/src/run_env.rs", "BB_TINY_READBACK BB_READBACK_SMALL_BUFFERS BB_SCALAR_COPY64_DEFER\n")
    _write(root, f"{RV}/scene_resolution.h", "struct PresetScale {}; kPresetScales\n")
    _write(root, f"{RV}/vk_rasterizer.cpp", "Draw(); Dispatch();\n")
    _write(root, f"{VC}/buffer_cache/buffer_cache.cpp", "void DeferGuestCopy() {}\n")
    _write(root, f"{TC}/tile_manager.cpp", "TileManager Detile\n")
    _write(root, f"{TC}/texture_cache.cpp", "TextureCache FindImage\n")
    _write(root, f"{RV}/liverpool_to_vk.h", "LiverpoolToVK\n")
    _write(root, f"{RV}/vk_vertex_input.h", "BuildVertexInputDescriptors abort_on_unknown\n")
    _write(root, f"{RV}/vk_draw_prep.cpp", "BuildVertexInputDescriptors VertexInput\n")
    _write(root, "gpu/VENDOR.txt", "shadPS4 GPL-2.0\n")
    _write(root, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp", "videodec2 AVCodec\n")
    _write(root, "packaging/licence_check.py", "mingw-w64-clang-x86_64- short_name\n")
    _write(root, "packaging/windows/build_ffmpeg.sh", "# LGPL-2.1\n")
    _write(root, f"{VC}/host_shaders/taa_sharpen.comp", "local_size_x = 8; // 65504.0\n")
    _write(root, f"{RV}/vk_temporal_upscaler.cpp", "taa_sharpen RCAS TemporalUpscaler\n")


class Wave75Wave9AuditorTests(unittest.TestCase):
    def _mut(self, fn) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            fn(root)
            return AUDITOR.audit_repo(root)

    def test_clean_repo_passes(self) -> None:
        r = self._mut(lambda _: None)
        self.assertTrue(r["clean"] and r["ok"])
        self.assertEqual((r["error_count"], r["warning_count"], r["total_findings"]), (0, 0, 0))
        self.assertEqual(r["wave"], 75)
        self.assertEqual(r["issues"], [70, 144, 129, 128, 63, 64, 108])
        self.assertEqual(r["by_issue"], {str(i): 0 for i in (70, 144, 129, 128, 63, 64, 108)})

    def test_constants_match_contract(self) -> None:
        self.assertEqual(AUDITOR.WAVE, 75)
        self.assertEqual(AUDITOR.ISSUES, (70, 144, 129, 128, 63, 64, 108))

    def test_70_missing_bb_language(self) -> None:
        r = self._mut(lambda p: _write(p, "gpu/shim/bbport_overlay.cpp", '"8"'))
        self.assertEqual(r["by_issue"]["70"], 1)
        self.assertFalse(r["ok"])

    def test_70_missing_lang_value_8(self) -> None:
        r = self._mut(lambda p: _write(p, "gpu/shim/bbport_overlay.cpp", "BB_LANGUAGE"))
        self.assertEqual(r["by_issue"]["70"], 1)

    def test_70_missing_lang_dir(self) -> None:
        def fn(p: Path) -> None:
            for loc in LOCALES:
                (p / f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po").unlink()
                (p / f"app/lang/{loc}/LC_MESSAGES").rmdir()
                (p / f"app/lang/{loc}").rmdir()
            (p / "app/lang").rmdir()

        self.assertEqual(self._mut(fn)["by_issue"]["70"], 1)

    def test_70_missing_locale_header(self) -> None:
        r = self._mut(lambda p: _write(p, "app/lang/fr/LC_MESSAGES/uncharted-app.po", "Language: de\n"))
        self.assertEqual(r["by_issue"]["70"], 1)

    def test_144_missing_vk_fsr4_token(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, f"{RV}/vk_fsr4.cpp", "fsr4\n"))["by_issue"]["144"], 1)

    def test_144_missing_fsr411_vkcreate(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, f"{RV}/fsr411/fsr411.cpp", "fsr4\n"))["by_issue"]["144"], 1)

    def test_144_missing_fetch_fsr4_shaders(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, "tools/fetch_fsr4_assets.sh", "echo hi\n"))["by_issue"]["144"], 1)

    def test_144_missing_tune_rs_exports(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, "crates/core/src/tune.rs", "fn priv() {}\n"))["by_issue"]["144"], 2)

    def test_129_missing_run_env_token(self) -> None:
        r = self._mut(lambda p: _write(p, "crates/core/src/run_env.rs", "BB_TINY_READBACK BB_SCALAR_COPY64_DEFER\n"))
        self.assertEqual(r["by_issue"]["129"], 1)

    def test_129_missing_scene_resolution_symbol(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, f"{RV}/scene_resolution.h", "PresetScale\n"))["by_issue"]["129"], 1)

    def test_129_missing_rasterizer_dispatch(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, f"{RV}/vk_rasterizer.cpp", "Draw();\n"))["by_issue"]["129"], 1)

    def test_128_missing_tile_manager_detile(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, f"{TC}/tile_manager.cpp", "TileManager\n"))["by_issue"]["128"], 1)

    def test_128_missing_texture_cache_findimage(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, f"{TC}/texture_cache.cpp", "TextureCache\n"))["by_issue"]["128"], 1)

    def test_128_missing_liverpool_header(self) -> None:
        self.assertEqual(self._mut(lambda p: (p / f"{RV}/liverpool_to_vk.h").unlink())["by_issue"]["128"], 1)

    def test_63_missing_vertex_input_abort(self) -> None:
        r = self._mut(lambda p: _write(p, f"{RV}/vk_vertex_input.h", "BuildVertexInputDescriptors\n"))
        self.assertEqual(r["by_issue"]["63"], 1)

    def test_63_empty_texture_cache(self) -> None:
        r = self._mut(lambda p: _write(p, f"{TC}/texture_cache.cpp", "   \n"))
        self.assertEqual((r["by_issue"]["63"], r["by_issue"]["128"]), (1, 2))

    def test_64_missing_vendor_gpl_token(self) -> None:
        self.assertEqual(self._mut(lambda p: _write(p, "gpu/VENDOR.txt", "shadPS4\n"))["by_issue"]["64"], 1)

    def test_64_missing_videodec2_avcodec(self) -> None:
        r = self._mut(lambda p: _write(p, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp", "videodec2\n"))
        self.assertEqual(r["by_issue"]["64"], 1)

    def test_108_missing_fp16_clamp(self) -> None:
        r = self._mut(lambda p: _write(p, f"{VC}/host_shaders/taa_sharpen.comp", "local_size_x = 8\n"))
        self.assertEqual(r["by_issue"]["108"], 1)

    def test_108_missing_upscaler_rcas(self) -> None:
        r = self._mut(lambda p: _write(p, f"{RV}/vk_temporal_upscaler.cpp", "taa_sharpen TemporalUpscaler\n"))
        self.assertEqual(r["by_issue"]["108"], 1)

    def test_cli_json_strict_clean_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["wave"], 75)

    def test_cli_strict_and_text_mode_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_repo(root)
            (root / "packaging/windows/build_ffmpeg.sh").unlink()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--repo-root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAILED", buf.getvalue())
            self.assertIn("#64", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
