# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Tests Wave 9 invariants for Wave 77 auditor across 24 unittest cases.
# How it fits: Loads tools/check_wave77_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py via importlib.
# What to read next: tools/check_wave77_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOL_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave77_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("wave77_wave9_auditor", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MOD = _load_module()


def _valid_files() -> dict[str, str]:
    return {
        "packaging/windows/package.sh": "rust_faces.sh\nrust_licences.py\n",
        "packaging/rust_faces.sh": "uncharted-app uncharted-universal uncharted-run\n",
        "packaging/rust_licences.py": "# checks AGPL copyleft terms\n",
        "gpu/third_party/sirit/include/sirit/sirit.h": "Id OpNClamp(Id x, Id a, Id b);\n",
        "gpu/third_party/sirit/src/instructions/extension.cpp": "GLSLstd450NClamp\n",
        "tests/test_op_nclamp.cpp": "int main() { return 0; }\n",
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h": "// SPDX-License-Identifier: GPL-2.0-only\n",
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp": "// SPDX-License-Identifier: GPL-2.0-only\n",
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp": "// SPDX-License-Identifier: GPL-2.0-only\n",
        "gpu/shadps4/video_core/amdgpu/pm4_cmds.h": "// SPDX-License-Identifier: GPL-2.0-only\n",
        "gpu/shadps4/video_core/texture_cache/sampler.h": "// SPDX-License-Identifier: GPL-2.0-only\n",
        "gpu/shim/common/logging/log.h": "#include <fmt/core.h>\n",
        "gpu/shadps4/common/logging/log.h": "#pragma once\n",
        "gpu/shadps4/common/serdes.h": "bool TryRead();\n",
        "gpu/shadps4/common/slot_vector.h": "void SlotVectorReservePages();\n",
        "gpu/shadps4/common/lru_cache.h": "#pragma once\n",
        "docs/apple/metal-renderer-inventory.md": "# Metal inventory\n",
        "tests/test_flip_handback.cpp": "int main() { return 0; }\n",
        "gpu/shim/bbport_movie.h": "#pragma once\n",
        "tests/test_movie_scaling.cpp": "int main() { return 0; }\n",
        "gpu/CMakeLists.txt": (
            "op-nclamp-test\n"
            "shim/common/logging/log.cpp\n"
            "lru-cache-test\n"
            "flip-handback-test\n"
            "movie-scaling-test\n"
        ),
        "build.sh": "flip-handback-test\nmovie-scaling-test\n",
    }


class TestWave77Wave9Auditor(unittest.TestCase):
    def _make_repo(self, overrides: dict[str, str | None] | None = None) -> tempfile.TemporaryDirectory:
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        data = _valid_files()
        if overrides:
            for key, val in overrides.items():
                if val is None:
                    data.pop(key, None)
                else:
                    data[key] = val
        for rel_path, content in data.items():
            dest = root / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        return td

    def _issue_paths(self, report: dict, issue: int) -> set[str]:
        return {item["path"] for item in report["findings"] if item["issue"] == issue}

    def test_constants_and_alias(self) -> None:
        self.assertEqual(MOD.WAVE, 77)
        self.assertEqual(MOD.ISSUES, (641, 845, 843, 842, 841, 592, 675))
        self.assertIs(MOD.run_audit, MOD.audit_repo)

    def test_clean_repo_report_shape(self) -> None:
        with self._make_repo() as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["wave"], 77)
        self.assertEqual(report["issues"], [641, 845, 843, 842, 841, 592, 675])
        self.assertEqual(report["total_findings"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertTrue(report["ok"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["findings"], [])
        self.assertEqual(set(report["by_issue"].keys()), {str(i) for i in MOD.ISSUES})

    def test_641_missing_package_refs(self) -> None:
        with self._make_repo({"packaging/windows/package.sh": "echo ok\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["641"], 2)
        self.assertIn("packaging/windows/package.sh", self._issue_paths(report, 641))

    def test_641_missing_rust_faces_crates(self) -> None:
        with self._make_repo({"packaging/rust_faces.sh": "uncharted-app\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["641"], 2)

    def test_641_rust_licences_empty(self) -> None:
        with self._make_repo({"packaging/rust_licences.py": "   \n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["641"], 1)

    def test_641_rust_licences_missing_terms(self) -> None:
        with self._make_repo({"packaging/rust_licences.py": "print('mit only')\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["641"], 1)

    def test_641_rust_licences_accepts_copyleft(self) -> None:
        with self._make_repo({"packaging/rust_licences.py": "# check Copyleft\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertTrue(report["clean"])

    def test_845_missing_op_nclamp_decl(self) -> None:
        with self._make_repo(
            {"gpu/third_party/sirit/include/sirit/sirit.h": "class Module {};\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["845"], 1)

    def test_845_missing_glsl_extension(self) -> None:
        with self._make_repo(
            {"gpu/third_party/sirit/src/instructions/extension.cpp": "// none\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["845"], 1)

    def test_845_empty_test_and_missing_cmake_target(self) -> None:
        cmake = _valid_files()["gpu/CMakeLists.txt"].replace("op-nclamp-test\n", "")
        with self._make_repo(
            {"tests/test_op_nclamp.cpp": "", "gpu/CMakeLists.txt": cmake}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["845"], 2)

    def test_843_missing_spdx_header(self) -> None:
        with self._make_repo(
            {"gpu/shadps4/video_core/host_shaders/taa_sharpen.comp": "#version 450\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["843"], 1)

    def test_843_missing_spdx_file(self) -> None:
        with self._make_repo(
            {"gpu/shadps4/video_core/amdgpu/pm4_cmds.h": None}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["843"], 1)

    def test_842_shim_log_forbids_spdlog(self) -> None:
        with self._make_repo(
            {"gpu/shim/common/logging/log.h": "#include <fmt/core.h>\n#include <spdlog/spdlog.h>\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["842"], 1)

    def test_842_shim_log_requires_fmt(self) -> None:
        with self._make_repo({"gpu/shim/common/logging/log.h": "#pragma once\n"}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["842"], 1)

    def test_842_cmake_rejects_shadps4_log_cpp(self) -> None:
        cmake = _valid_files()["gpu/CMakeLists.txt"] + "shadps4/common/logging/log.cpp\n"
        with self._make_repo({"gpu/CMakeLists.txt": cmake}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["842"], 1)

    def test_842_empty_shadps4_log_h(self) -> None:
        with self._make_repo({"gpu/shadps4/common/logging/log.h": ""}) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["842"], 1)

    def test_841_missing_serdes_and_slot_tokens(self) -> None:
        with self._make_repo(
            {
                "gpu/shadps4/common/serdes.h": "// no token\n",
                "gpu/shadps4/common/slot_vector.h": "// no token\n",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["841"], 2)

    def test_841_missing_lru_and_inventory(self) -> None:
        with self._make_repo(
            {
                "gpu/shadps4/common/lru_cache.h": None,
                "docs/apple/metal-renderer-inventory.md": "  ",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["841"], 2)

    def test_592_missing_flip_test_refs(self) -> None:
        cmake = _valid_files()["gpu/CMakeLists.txt"].replace("flip-handback-test\n", "")
        with self._make_repo(
            {
                "tests/test_flip_handback.cpp": "",
                "gpu/CMakeLists.txt": cmake,
                "build.sh": "movie-scaling-test\n",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["592"], 3)

    def test_675_missing_movie_scaling_artifacts(self) -> None:
        with self._make_repo(
            {
                "gpu/shim/bbport_movie.h": None,
                "tests/test_movie_scaling.cpp": " ",
            }
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["675"], 2)

    def test_675_missing_build_and_cmake_refs(self) -> None:
        cmake = _valid_files()["gpu/CMakeLists.txt"].replace("movie-scaling-test\n", "")
        with self._make_repo(
            {"gpu/CMakeLists.txt": cmake, "build.sh": "flip-handback-test\n"}
        ) as root_dir:
            report = MOD.audit_repo(Path(root_dir))
        self.assertEqual(report["by_issue"]["675"], 2)

    def test_invalid_utf8_emits_error(self) -> None:
        with self._make_repo() as root_dir:
            bad = Path(root_dir) / "packaging/rust_licences.py"
            bad.write_bytes(b"\xff\xfe\x00\x80")
            report = MOD.audit_repo(Path(root_dir))
        self.assertGreater(report["error_count"], 0)
        self.assertIn("packaging/rust_licences.py", self._issue_paths(report, 641))

    def test_cli_json_and_repo_root_alias(self) -> None:
        with self._make_repo() as root_dir:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MOD.main(["--repo-root", root_dir, "--json", "--strict"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["clean"])
        self.assertEqual(parsed["wave"], 77)

    def test_cli_returns_nonzero_on_error(self) -> None:
        with self._make_repo({"build.sh": ""}) as root_dir:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MOD.main(["--root", root_dir])
        self.assertEqual(rc, 1)
        self.assertIn("ERROR", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
