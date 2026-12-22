# Teaching guide — What it does: Unit tests for check_gpu_comments_boundary_and_rules23.py covering Wave 5 checks (#844, #840, #839, #837, #23).
# How it fits: Runs in-process with unittest to verify header extraction, live staging hygiene, defective findings, and clean strict pass.
# What to read next: tools/check_gpu_comments_boundary_and_rules23.py.

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

STAGING_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = STAGING_ROOT / "tools" / "check_gpu_comments_boundary_and_rules23.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_gpu_comments_boundary_and_rules23", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(base: Path, rel: str, content: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _run_cli(checker, argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = checker.main(argv)
    return rc, json.loads(buf.getvalue())


class TestWave50GpuCommentsBoundaryAndRules23(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_extract_allowed_shim_headers(self) -> None:
        sample = (
            "// Boundary allowlist\n"
            '#include "bbport_core_boundary.h"\n'
            '#include "bbport_dlss_policy.h"\n'
            '#include "bbport_stereo.h"\n'
            '// Also mentions "bbport_custom_helper.h"\n'
        )
        headers = self.checker.extract_allowed_shim_headers(sample)
        self.assertEqual(
            headers,
            [
                "bbport_core_boundary.h",
                "bbport_dlss_policy.h",
                "bbport_stereo.h",
                "bbport_custom_helper.h",
            ],
        )

    def test_live_staging_root_report_and_rules23_hygiene(self) -> None:
        rc, report = _run_cli(self.checker, ["--root", str(STAGING_ROOT), "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["checker"], "check_gpu_comments_boundary_and_rules23")
        self.assertEqual(report["issues"], [844, 840, 839, 837, 23])
        self.assertEqual(len(report["checks"]), 4)

        rules_check = next(
            c for c in report["checks"] if c["name"] == "goals_and_rules_23_teaching_and_license_hygiene"
        )
        self.assertEqual(rules_check["finding_count"], len(rules_check["findings"]))
        self.assertEqual(rules_check["ok"], rules_check["finding_count"] == 0)
        wave50_paths = {
            "tools/check_post_wave30_runtime_and_cbindgen.py",
            "tools/check_core_saves_hub_playtest_and_hash_dedup.py",
            "tools/check_android_apk_pipeline_and_bug_template.py",
            "tools/check_gpu_comments_boundary_and_rules23.py",
        }
        wave50_findings = [
            f
            for f in rules_check["findings"]
            if f["path"] in wave50_paths or f["path"].startswith("tests/test_wave50_")
        ]
        self.assertEqual(wave50_findings, [], f"Unexpected Wave 50 rules23 findings: {wave50_findings}")

    def test_defective_synthetic_tree_flags_all_codes_and_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
                "// invoke run.py to rebuild shaders\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// ok\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// ok\n",
            )
            _write(
                root,
                "gpu/shadps4/common/path_util.cpp",
                "// This initializer runs before main\n",
            )
            _write(
                root,
                "gpu/CMakeLists.txt",
                "# trophies stay in the C runtime\n",
            )
            _write(
                root,
                "gpu/shim/bbport_core_boundary.h",
                '#include "bbport_core_boundary.h"\n#include "bbport_dlss_policy.h"\n#include "bbport_stereo.h"\n',
            )
            _write(root, "docs/shadps4-core-delta.md", "# Core delta\nOnly bbport_core_boundary.h listed.\n")
            _write(root, "tools/bad_tool.py", "print('no header')\n")
            _write(
                root,
                "tests/bad_license.py",
                (
                    "# Teaching guide — What it does: demo\n"
                    "# How it fits: demo\n"
                    "# What to read next: demo\n"
                    "# SPDX-License-Identifier: GPL-3.0\n"
                ),
            )

            rc, report = _run_cli(self.checker, ["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            self.assertFalse(report["ok"])
            codes = {f["code"] for f in report["findings"]}
            expected = {
                "gpu_comment_stale_run_py_844",
                "path_util_stale_before_main_comment_840",
                "cmake_stale_c_runtime_trophies_comment_839",
                "cmake_missing_np_trophy_exclusion_839",
                "core_delta_missing_boundary_headers_837",
                "missing_teaching_guide_header_23",
                "forbidden_gplv3_token_23",
            }
            self.assertTrue(expected.issubset(codes), f"Missing codes: {expected - codes}")

    def test_clean_synthetic_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
                "// historical note: former run.py helper was deleted\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// clean\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
                "// clean\n",
            )
            _write(
                root,
                "gpu/shadps4/common/path_util.cpp",
                "// historical: retired init used to run before main\n",
            )
            _write(
                root,
                "gpu/CMakeLists.txt",
                "# Exclude np_trophy and trophy_ui from GPU build\n",
            )
            _write(
                root,
                "gpu/shim/bbport_core_boundary.h",
                '#include "bbport_core_boundary.h"\n#include "bbport_dlss_policy.h"\n#include "bbport_stereo.h"\n',
            )
            _write(
                root,
                "docs/shadps4-core-delta.md",
                "Allowed: bbport_core_boundary.h, bbport_dlss_policy.h, bbport_stereo.h\n",
            )
            _write(
                root,
                "tools/clean_tool.py",
                (
                    "# Teaching guide — What it does: Clean helper.\n"
                    "# How it fits: Synthetic fixture.\n"
                    "# What to read next: README.md.\n"
                    "# SPDX-License-Identifier: GPL-2.0-only\n"
                ),
            )

            rc, report = _run_cli(self.checker, ["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertEqual(report["finding_count"], 0)
            self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
