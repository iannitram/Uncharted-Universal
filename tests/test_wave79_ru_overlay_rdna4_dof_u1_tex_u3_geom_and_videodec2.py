# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Verifies the Wave 79 Wave 9 auditor against a synthetic clean repository, targeted issue mutations, CLI flags, and repo hygiene rules.
# How it fits: Provides 24 self-contained unittest cases exercising tools/check_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py in-process.
# What to read next: tools/check_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py and docs/wave79-ru-overlay-rdna4-dof-videodec2-fsr31-and-handheld-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = (
    REPO_ROOT
    / "tools"
    / "check_wave79_ru_overlay_rdna4_dof_u1_tex_u3_geom_and_videodec2.py"
)

SPEC = importlib.util.spec_from_file_location("check_wave79_w9", TOOL_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)

LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")

CLEAN_FILES: dict[str, str] = {
    "gpu/shim/bbport_overlay.cpp": 'const char* kLang = "BB_LANGUAGE";\nconst char* kRu = "8";\n',
    "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp": "// FSR4 fsr4 bridge\n",
    "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp": "// fsr4 vkCreatePipeline\n",
    "tools/fetch_fsr4_assets.sh": "#!/usr/bin/env bash\necho fsr4_shaders\n",
    "crates/core/src/tune.rs": "pub struct TuneConfig {}\npub fn default_tune() {}\n",
    "crates/core/src/run_env.rs": (
        "BB_TINY_READBACK\nBB_READBACK_SMALL_BUFFERS\nBB_SCALAR_COPY64_DEFER\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h": (
        "struct PresetScale {};\nconstexpr float kPresetScales[] = {1.0f};\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp": "void Draw(); void Dispatch();\n",
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": "void DeferGuestCopy();\n",
    "gpu/shadps4/video_core/texture_cache/tile_manager.cpp": "class TileManager { void Detile(); };\n",
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp": "class TextureCache { void FindImage(); };\n",
    "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h": "namespace LiverpoolToVK {}\n",
    "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h": (
        "void BuildVertexInputDescriptors(bool abort_on_unknown);\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp": (
        "// VertexInput setup\nBuildVertexInputDescriptors(true);\n"
    ),
    "gpu/VENDOR.txt": "shadPS4 GPL-2.0\n",
    "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp": "// videodec2 AVCodec\n",
    "packaging/licence_check.py": 'PREFIX = "mingw-w64-clang-x86_64-"\nFIELD = "short_name"\n',
    "packaging/windows/build_ffmpeg.sh": "#!/usr/bin/env bash\n# LGPL-2.1\n",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp": (
        "layout(local_size_x = 8) in;\nconst float kMax = 65504.0;\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp": (
        "// taa_sharpen RCAS TemporalUpscaler\n"
    ),
}


def _populate_clean_repo(root: Path) -> None:
    for rel, content in CLEAN_FILES.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for locale in LOCALES:
        po_path = root / f"app/lang/{locale}/LC_MESSAGES/uncharted-app.po"
        po_path.parent.mkdir(parents=True, exist_ok=True)
        po_path.write_text(f'msgid ""\nmsgstr "Language: {locale}\\n"\n', encoding="utf-8")


class TestWave79Wave9Auditor(unittest.TestCase):
    """Test suite for the Wave 79 Wave 9 auditor."""

    def _run_with_mutation(self, mutate_fn) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            mutate_fn(root)
            return MOD.audit_repo(root)

    def _assert_issue_error(self, report: dict, issue: int) -> None:
        self.assertFalse(report["ok"])
        self.assertFalse(report["clean"])
        self.assertGreaterEqual(report["by_issue"][str(issue)], 1)
        self.assertTrue(
            any(f["issue"] == issue and f["severity"] == "error" for f in report["findings"])
        )

    def test_01_clean_repo_passes_strict_and_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            report = MOD.audit_repo(root)
            self.assertEqual(report["wave"], 79)
            self.assertEqual(tuple(report["issues"]), (70, 144, 129, 128, 63, 64, 108))
            self.assertTrue(report["ok"])
            self.assertTrue(report["clean"])
            self.assertEqual(report["total_findings"], 0)
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["warning_count"], 0)
            self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_02_issue_70_missing_overlay(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "gpu/shim/bbport_overlay.cpp").unlink()
        )
        self._assert_issue_error(report, 70)

    def test_03_issue_70_empty_overlay(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "gpu/shim/bbport_overlay.cpp").write_text("   \n", encoding="utf-8")
        )
        self._assert_issue_error(report, 70)

    def test_04_issue_70_missing_language_code_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "gpu/shim/bbport_overlay.cpp").write_text(
                "BB_LANGUAGE\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 70)

    def test_05_issue_70_missing_locale_po_file(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "app/lang/fr/LC_MESSAGES/uncharted-app.po").unlink()
        )
        self._assert_issue_error(report, 70)

    def test_06_issue_70_missing_locale_header_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "app/lang/zh-CN/LC_MESSAGES/uncharted-app.po").write_text(
                'msgid ""\nmsgstr "Language: en\\n"\n', encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 70)

    def test_07_issue_144_missing_vk_fsr4(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/vk_fsr4.cpp").unlink()
        )
        self._assert_issue_error(report, 144)

    def test_08_issue_144_missing_fsr411_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "gpu/shadps4/video_core/renderer_vulkan/fsr411/fsr411.cpp").write_text(
                "fsr4 only\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 144)

    def test_09_issue_144_empty_fetch_script(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "tools/fetch_fsr4_assets.sh").write_text("", encoding="utf-8")
        )
        self._assert_issue_error(report, 144)

    def test_10_issue_144_missing_tune_tokens(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "crates/core/src/tune.rs").write_text(
                "fn private_only() {}\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 144)

    def test_11_issue_129_missing_run_env_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "crates/core/src/run_env.rs").write_text(
                "BB_TINY_READBACK\nBB_READBACK_SMALL_BUFFERS\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 129)

    def test_12_issue_129_missing_scene_resolution(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h"
            ).unlink()
        )
        self._assert_issue_error(report, 129)

    def test_13_issue_129_missing_rasterizer_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
            ).write_text("void Draw();\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 129)

    def test_14_issue_128_missing_tile_manager_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/texture_cache/tile_manager.cpp"
            ).write_text("class TileManager {};\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 128)

    def test_15_issue_128_missing_liverpool_header(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/liverpool_to_vk.h"
            ).unlink()
        )
        self._assert_issue_error(report, 128)

    def test_16_issue_63_missing_vertex_input_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/vk_vertex_input.h"
            ).write_text("void BuildVertexInputDescriptors();\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 63)

    def test_17_issue_63_missing_draw_prep(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp"
            ).unlink()
        )
        self._assert_issue_error(report, 63)

    def test_18_issue_64_missing_vendor_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "gpu/VENDOR.txt").write_text("shadPS4 only\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 64)

    def test_19_issue_64_missing_videodec2_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp"
            ).write_text("// videodec2\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 64)

    def test_20_issue_64_missing_ffmpeg_lgpl_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (r / "packaging/windows/build_ffmpeg.sh").write_text(
                "#!/usr/bin/env bash\n", encoding="utf-8"
            )
        )
        self._assert_issue_error(report, 64)

    def test_21_issue_108_missing_taa_sharpen_token(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp"
            ).write_text("layout(local_size_x = 8) in;\n", encoding="utf-8")
        )
        self._assert_issue_error(report, 108)

    def test_22_issue_108_missing_temporal_upscaler(self) -> None:
        report = self._run_with_mutation(
            lambda r: (
                r / "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp"
            ).unlink()
        )
        self._assert_issue_error(report, 108)

    def test_23_cli_json_strict_and_text_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_repo(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = MOD.main(["--root", str(root), "--strict", "--json"])
            self.assertEqual(rc_clean, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["clean"])
            self.assertEqual(payload["wave"], 79)

            (root / "gpu/VENDOR.txt").unlink()
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(err_buf):
                rc_fail = MOD.main(["--repo-root", str(root)])
            self.assertEqual(rc_fail, 1)
            self.assertIn("#64", err_buf.getvalue())

    def test_24_hygiene_headers_and_forbidden_tokens(self) -> None:
        forbidden = (
            "sub" + "process",
            "GPL" + "-3",
            "src/" + "import_names.inc",
            "bloodborne" + "-native",
            "dvdroot" + "_ps4",
            "/home/" + "deck/",
            "~/" + "Games/",
            "/working" + "_dir/",
            "/t" + "mp/",
        )
        for path in (TOOL_PATH, Path(__file__).resolve()):
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertEqual(lines[0], "# SPDX-License-Identifier: GPL-2.0-only")
            self.assertTrue(lines[1].startswith("# Teaching guide — What it does: "))
            self.assertTrue(lines[2].startswith("# How it fits: "))
            self.assertTrue(lines[3].startswith("# What to read next: "))
            for token in forbidden:
                self.assertNotIn(token, text, f"forbidden token {token!r} in {path}")
