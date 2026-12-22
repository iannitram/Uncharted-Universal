# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for the Wave 73 Wave 4 auditor across positive baselines, info deltas, negative mutations, and CLI/JSON modes.
# How it fits: Loads tools/check_wave73_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py via importlib against synthetic temp repos and repo root.
# What to read next: tools/check_wave73_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py and docs/wave73-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDITOR_PATH = REPO_ROOT / "tools" / "check_wave73_win32_pkg_sirit_bbport_log_flip_and_movie_scaling.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave73_w4", AUDITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()
SPDX = "// SPDX-License-Identifier: GPL-2.0-only\n"
BBPORT_SPDX = SPDX + "// bbport: local delta\n"

BASELINE_FILES: dict[str, str] = {
    "packaging/rust_faces.sh": "FACES=(uncharted-app uncharted-universal uncharted-run)\n",
    "packaging/windows/package.sh": "source packaging/rust_faces.sh\npython3 packaging/rust_licences.py\n",
    "packaging/rust_licences.py": (
        "DENY_FAMILY = ('gpl', 'agpl')\n"
        "def reject_copyleft(expr):\n"
        "    return any(tok in expr.lower() for tok in DENY_FAMILY)\n"
    ),
    "gpu/third_party/sirit/include/sirit/sirit.h": SPDX + "Id OpNClamp(Id type, Id x, Id min_val, Id max_val);\n",
    "gpu/third_party/sirit/src/instructions/extension.cpp": SPDX + "Id Module::OpNClamp() { return GLSLstd450NClamp; }\n",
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
    "build.sh": 'if [[ "$1" == "--test" ]]; then\n  ./flip-handback-test\n  ./movie-scaling-test\nfi\n',
}


class Wave73Wave4Tests(unittest.TestCase):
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

    def _errors(self) -> list:
        return [f for f in AUDITOR.audit_repo(self.root) if f.severity == "error"]

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = AUDITOR.main(list(args))
        return code, buf.getvalue()

    def test_01_baseline_clean(self) -> None:
        self.assertEqual(AUDITOR.audit_repo(self.root), [])

    def test_02_report_structure_clean(self) -> None:
        target = REPO_ROOT if (REPO_ROOT / "Cargo.toml").exists() else self.root
        report = AUDITOR.build_report(target, strict=True)
        self.assertEqual(report["wave"], 73)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertTrue(report["clean"])
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["checks"]), 7)

    def test_03_641_missing_face(self) -> None:
        self._write("packaging/rust_faces.sh", "FACES=(uncharted-app uncharted-run)\n")
        self.assertTrue(any(f.issue == "#641" for f in self._errors()))

    def test_04_641_missing_source(self) -> None:
        self._write("packaging/windows/package.sh", "python3 packaging/rust_licences.py\n")
        self.assertTrue(any(f.issue == "#641" and "source" in f.message for f in self._errors()))

    def test_05_641_missing_licences_call(self) -> None:
        self._write("packaging/windows/package.sh", "source packaging/rust_faces.sh\n")
        self.assertTrue(any(f.issue == "#641" and "rust_licences.py" in f.message for f in self._errors()))

    def test_06_641_missing_copyleft_gate(self) -> None:
        self._write("packaging/rust_licences.py", "print('ok')\n")
        self.assertTrue(any(f.issue == "#641" and "copyleft" in f.message for f in self._errors()))

    def test_07_845_missing_header_op_nclamp(self) -> None:
        self._write("gpu/third_party/sirit/include/sirit/sirit.h", SPDX + "void Other();\n")
        self.assertTrue(any(f.issue == "#845" and "OpNClamp" in f.message for f in self._errors()))

    def test_08_845_missing_glsl_std_450_nclamp(self) -> None:
        self._write("gpu/third_party/sirit/src/instructions/extension.cpp", SPDX + "Id Module::OpNClamp() { return 0; }\n")
        self.assertTrue(any(f.issue == "#845" and "GLSLstd450NClamp" in f.message for f in self._errors()))

    def test_09_845_missing_cmake_target(self) -> None:
        self._write("gpu/CMakeLists.txt", BASELINE_FILES["gpu/CMakeLists.txt"].replace("op-nclamp-test", "other-test"))
        self.assertTrue(any(f.issue == "#845" and "op-nclamp-test" in f.message for f in self._errors()))

    def test_10_843_missing_spdx(self) -> None:
        self._write("gpu/shadps4/video_core/amdgpu/pm4_cmds.h", "// bbport: ok\n")
        self.assertTrue(any(f.issue == "#843" and "SPDX" in f.message for f in self._errors()))

    def test_11_843_missing_bbport_emits_info_only(self) -> None:
        self._write("gpu/shadps4/video_core/texture_cache/sampler.h", SPDX + "struct S {};\n")
        findings = AUDITOR.audit_repo(self.root)
        self.assertEqual([f for f in findings if f.severity == "error"], [])
        self.assertTrue(any(f.issue == "#843" and f.severity == "info" for f in findings))

    def test_12_843_missing_video_core_file(self) -> None:
        (self.root / "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp").unlink()
        self.assertTrue(any(f.issue == "#843" and "Missing" in f.message for f in self._errors()))

    def test_13_842_spdlog_forbidden(self) -> None:
        self._write("gpu/shim/common/logging/log.h", SPDX + "#include <spdlog/spdlog.h>\n#include <fmt/format.h>\n")
        self.assertTrue(any(f.issue == "#842" and "spdlog" in f.message for f in self._errors()))

    def test_14_842_missing_fmt(self) -> None:
        self._write("gpu/shim/common/logging/log.h", SPDX + "void Log();\n")
        self.assertTrue(any(f.issue == "#842" and "fmt" in f.message for f in self._errors()))

    def test_15_842_wrong_include_order(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace("shim ${BB_SHADPS4_CORE_DIR}", "${BB_SHADPS4_CORE_DIR} shim")
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(any(f.issue == "#842" and "before" in f.message for f in self._errors()))

    def test_16_842_forbids_shadps4_log_cpp(self) -> None:
        cmake = BASELINE_FILES["gpu/CMakeLists.txt"].replace("shim/common/logging/log.cpp", "shim/common/logging/log.cpp shadps4/common/logging/log.cpp")
        self._write("gpu/CMakeLists.txt", cmake)
        self.assertTrue(any(f.issue == "#842" and "shadps4/common/logging/log.cpp" in f.message for f in self._errors()))

    def test_17_841_missing_try_read(self) -> None:
        self._write("gpu/shadps4/common/serdes.h", SPDX + "void Read();\n")
        self.assertTrue(any(f.issue == "#841" and "TryRead" in f.message for f in self._errors()))

    def test_18_841_missing_reserve_pages(self) -> None:
        self._write("gpu/shadps4/common/slot_vector.h", SPDX + "class SlotVector {};\n")
        self.assertTrue(any(f.issue == "#841" and "SlotVectorReservePages" in f.message for f in self._errors()))

    def test_19_841_empty_metal_inventory(self) -> None:
        self._write("docs/apple/metal-renderer-inventory.md", "   \n")
        self.assertTrue(any(f.issue == "#841" and "empty" in f.message for f in self._errors()))

    def test_20_592_missing_build_sh_wiring(self) -> None:
        self._write("build.sh", 'if [[ "$1" == "--test" ]]; then ./movie-scaling-test; fi\n')
        self.assertTrue(any(f.issue == "#592" and "build.sh" in f.message for f in self._errors()))

    def test_21_675_missing_movie_scaling_cmake(self) -> None:
        self._write("gpu/CMakeLists.txt", BASELINE_FILES["gpu/CMakeLists.txt"].replace("movie-scaling-test", "other-test"))
        self.assertTrue(any(f.issue == "#675" and "movie-scaling-test" in f.message for f in self._errors()))

    def test_22_cli_json_repo_root_and_strict_clean(self) -> None:
        code, out = self._run_cli("--repo-root", str(self.root), "--strict", "--json")
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["wave"], 73)
        self.assertTrue(payload["clean"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual(payload["warning_count"], 0)

    def test_23_cli_root_alias_failure(self) -> None:
        (self.root / "tests/test_movie_scaling.cpp").unlink()
        code, out = self._run_cli("--root", str(self.root), "--json")
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(payload["clean"])
        self.assertFalse(payload["ok"])
        self.assertTrue(any(item["issue"] == "#675" for item in payload["errors"]))

    def test_24_cli_text_output(self) -> None:
        self._write("gpu/shadps4/video_core/texture_cache/sampler.h", SPDX + "struct S {};\n")
        code, out = self._run_cli("--repo-root", str(self.root), "--strict")
        self.assertEqual(code, 0)
        self.assertIn("CLEAN", out)
        self.assertIn("[info] #843", out)


if __name__ == "__main__":
    unittest.main()
