# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 69 Wave 4 auditor across positive baselines, info deltas, negative mutations, and CLI modes.
# Teaching guide — How it fits: Loads tools/check_wave69_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py via importlib against synthetic temp repos.
# Teaching guide — What to read next: tools/check_wave69_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py and docs/wave69-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

AUDITOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "tools"
    / "check_wave69_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py"
)


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave69_w4", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()
SPDX = "// SPDX-License-Identifier: GPL-2.0-only\n"
BBPORT_SPDX = SPDX + "// bbport: local delta\n"

BASELINE_FILES: dict[str, str] = {
    "packaging/rust_faces.sh": (
        "FACES=(uncharted-app uncharted-universal uncharted-run)\n"
    ),
    "packaging/windows/package.sh": (
        "source packaging/rust_faces.sh\npython3 packaging/rust_licences.py\n"
    ),
    "packaging/rust_licences.py": (
        "DENY_FAMILY = ('gpl', 'agpl')\n"
        "def reject_copyleft(expr):\n"
        "    return any(tok in expr.lower() for tok in DENY_FAMILY)\n"
    ),
    "gpu/third_party/sirit/include/sirit/sirit.h": (
        SPDX + "Id OpNClamp(Id type, Id x, Id min_val, Id max_val);\n"
    ),
    "gpu/third_party/sirit/src/instructions/extension.cpp": (
        SPDX + "Id Module::OpNClamp() { return GLSLstd450NClamp; }\n"
    ),
    "tests/test_op_nclamp.cpp": SPDX + "int main() { return 0; }\n",
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h": BBPORT_SPDX,
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp": BBPORT_SPDX,
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp": BBPORT_SPDX,
    "gpu/shadps4/video_core/amdgpu/pm4_cmds.h": BBPORT_SPDX,
    "gpu/shadps4/video_core/texture_cache/sampler.h": BBPORT_SPDX,
    "gpu/shim/common/logging/log.h": SPDX + "#include <fmt/format.h>\n",
    "gpu/shadps4/common/logging/log.h": SPDX + "void LogInit();\n",
    "gpu/shadps4/common/serdes.h": SPDX + "bool TryRead();\n",
    "gpu/shadps4/common/slot_vector.h": SPDX + "void SlotVectorReservePages();\n",
    "gpu/shadps4/common/lru_cache.h": SPDX + "class LruCache {};\n",
    "docs/apple/metal-renderer-inventory.md": "# Metal Renderer Inventory\n",
    "tests/test_flip_handback.cpp": SPDX + "int main() { return 0; }\n",
    "gpu/shim/bbport_movie.h": SPDX + "constexpr int kMovieW = 1835;\n",
    "tests/test_movie_scaling.cpp": SPDX + "int main() { return 0; }\n",
    "gpu/CMakeLists.txt": (
        "add_library(bbgpu shim/common/logging/log.cpp)\n"
        "target_include_directories(bbgpu PRIVATE shim ${BB_SHADPS4_CORE_DIR})\n"
        "add_executable(op-nclamp-test ../tests/test_op_nclamp.cpp)\n"
        "add_executable(lru-cache-test ../tests/test_lru_cache.cpp)\n"
        "add_executable(flip-handback-test ../tests/test_flip_handback.cpp)\n"
        "add_executable(movie-scaling-test ../tests/test_movie_scaling.cpp)\n"
    ),
    "build.sh": (
        "if [[ \"$1\" == \"--test\" ]]; then\n"
        "  ./flip-handback-test\n"
        "  ./movie-scaling-test\n"
        "fi\n"
    ),
}


class Wave69Wave4Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for rel, content in BASELINE_FILES.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, rel: str, content: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def _remove(self, rel: str) -> None:
        (self.root / rel).unlink()

    def _errors(self, issue: str | None = None) -> list:
        found = AUDITOR.audit_repo(self.root)
        return [
            f
            for f in found
            if f.severity == "error" and (issue is None or f.issue == issue)
        ]

    def _run_cli(self, *extra: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(["--root", str(self.root), *extra])
        return code, buf.getvalue()

    def test_01_baseline_has_zero_findings(self) -> None:
        self.assertEqual(AUDITOR.audit_repo(self.root), [])

    def test_02_641_missing_face_errors(self) -> None:
        self._write("packaging/rust_faces.sh", "FACES=(uncharted-app uncharted-run)\n")
        self.assertTrue(self._errors("#641"))

    def test_03_641_missing_source_rust_faces_errors(self) -> None:
        self._write("packaging/windows/package.sh", "python3 packaging/rust_licences.py\n")
        self.assertTrue(self._errors("#641"))

    def test_04_641_missing_rust_licences_call_errors(self) -> None:
        self._write("packaging/windows/package.sh", "source packaging/rust_faces.sh\n")
        self.assertTrue(self._errors("#641"))

    def test_05_641_missing_copyleft_gate_errors(self) -> None:
        self._write("packaging/rust_licences.py", "def check(x): return True\n")
        self.assertTrue(self._errors("#641"))

    def test_06_845_missing_op_nclamp_declaration_errors(self) -> None:
        self._write("gpu/third_party/sirit/include/sirit/sirit.h", SPDX)
        self.assertTrue(self._errors("#845"))

    def test_07_845_missing_glsl_std450_nclamp_errors(self) -> None:
        self._write(
            "gpu/third_party/sirit/src/instructions/extension.cpp",
            SPDX + "Id Module::OpNClamp() { return 0; }\n",
        )
        self.assertTrue(self._errors("#845"))

    def test_08_845_missing_op_nclamp_test_target_errors(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace("op-nclamp-test", "other-t")
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(self._errors("#845"))

    def test_09_843_missing_taa_sharpen_shader_errors(self) -> None:
        self._remove("gpu/shadps4/video_core/host_shaders/taa_sharpen.comp")
        self.assertTrue(self._errors("#843"))

    def test_10_843_missing_spdx_header_errors(self) -> None:
        self._write("gpu/shadps4/video_core/texture_cache/sampler.h", "// bbport: ok\n")
        self.assertTrue(self._errors("#843"))

    def test_11_843_missing_bbport_marker_emits_info_only(self) -> None:
        self._write("gpu/shadps4/video_core/amdgpu/pm4_cmds.h", SPDX)
        found = [f for f in AUDITOR.audit_repo(self.root) if f.issue == "#843"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, "info")

    def test_12_842_shim_logger_with_spdlog_errors(self) -> None:
        self._write(
            "gpu/shim/common/logging/log.h",
            SPDX + "#include <fmt/format.h>\n#include <spdlog/spdlog.h>\n",
        )
        self.assertTrue(self._errors("#842"))

    def test_13_842_include_order_reversed_errors(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace(
            "PRIVATE shim ${BB_SHADPS4_CORE_DIR}",
            "PRIVATE ${BB_SHADPS4_CORE_DIR} shim",
        )
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(self._errors("#842"))

    def test_14_842_compiling_shadps4_log_cpp_errors(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace(
            "shim/common/logging/log.cpp",
            "shim/common/logging/log.cpp shadps4/common/logging/log.cpp",
        )
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(self._errors("#842"))

    def test_15_842_missing_shim_log_cpp_errors(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace(
            "shim/common/logging/log.cpp",
            "shim/common/other.cpp",
        )
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(self._errors("#842"))

    def test_16_841_missing_try_read_errors(self) -> None:
        self._write("gpu/shadps4/common/serdes.h", SPDX + "bool ReadRaw();\n")
        self.assertTrue(self._errors("#841"))

    def test_17_841_missing_slot_vector_reserve_pages_errors(self) -> None:
        self._write("gpu/shadps4/common/slot_vector.h", SPDX + "void Reserve();\n")
        self.assertTrue(self._errors("#841"))

    def test_18_841_missing_metal_inventory_errors(self) -> None:
        self._remove("docs/apple/metal-renderer-inventory.md")
        self.assertTrue(self._errors("#841"))

    def test_19_841_missing_lru_cache_test_target_errors(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace("lru-cache-test", "x-test")
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(self._errors("#841"))

    def test_20_592_missing_flip_handback_test_errors(self) -> None:
        self._remove("tests/test_flip_handback.cpp")
        self.assertTrue(self._errors("#592"))

    def test_21_592_build_sh_missing_flip_handback_errors(self) -> None:
        self._write("build.sh", "echo --test\n./movie-scaling-test\n")
        self.assertTrue(self._errors("#592"))

    def test_22_675_missing_bbport_movie_header_errors(self) -> None:
        self._remove("gpu/shim/bbport_movie.h")
        self.assertTrue(self._errors("#675"))

    def test_23_675_missing_movie_scaling_target_errors(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace("movie-scaling-test", "m")
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(self._errors("#675"))

    def test_24_cli_json_and_exit_codes(self) -> None:
        code_ok, out_ok = self._run_cli("--json")
        self.assertEqual(code_ok, 0)
        self.assertEqual(json.loads(out_ok), [])

        self._remove("gpu/shim/bbport_movie.h")
        code_err, out_err = self._run_cli("--json")
        self.assertEqual(code_err, 1)
        payload = json.loads(out_err)
        self.assertTrue(any(item["issue"] == "#675" for item in payload))


if __name__ == "__main__":
    unittest.main()
