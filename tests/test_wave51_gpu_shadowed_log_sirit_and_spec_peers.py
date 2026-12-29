# Teaching guide — What it does: In-process unittest suite for check_gpu_shadowed_log_sirit_and_spec_peers.py covering plan docs, live staging report mode, defective synthetic trees, missing targets, and clean strict mode.
# How it fits: Loads the checker via importlib.util with zero subprocesses and pure Python 3 stdlib under Wave Train 21 (Wave 51), GPL-2.0-only.
# What to read next: tools/check_gpu_shadowed_log_sirit_and_spec_peers.py and docs/gpu-shadowed-log-sirit-and-spec-peers-plan.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

STAGING_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = STAGING_ROOT / "tools" / "check_gpu_shadowed_log_sirit_and_spec_peers.py"
PLAN_DOC_PATH = STAGING_ROOT / "docs" / "gpu-shadowed-log-sirit-and-spec-peers-plan.md"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location("check_gpu_shadowed_log_sirit_and_spec_peers", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_finding_codes(report: dict[str, Any]) -> set[str]:
    return {f["code"] for c in report["checks"] for f in c["findings"]}


def _populate_clean_tree(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/common/logging/log.h",
        "// bbport: aligned with shim logger\n#define LOG_GENERIC(c, l, f) (void)0\n",
    )
    _write(root, "gpu/shim/common/logging/log.h", "// shim header\n")
    _write(
        root,
        "gpu/CMakeLists.txt",
        "find_package(spdlog REQUIRED)\nadd_library(bbgpu shim/common/logging/log.cpp)\n",
    )
    _write(
        root,
        "gpu/third_party/sirit/include/sirit/sirit.h",
        "// bbport: shadPS4 PR #5257 (5bdb6e6c)\nId OpNClamp(Id type);\n",
    )
    _write(
        root,
        "gpu/third_party/sirit/src/instructions/extension.cpp",
        "// bbport: shadPS4 PR #5257 (5bdb6e6c)\nGLSLstd450NClamp;\n",
    )
    _write(
        root,
        "gpu/VENDOR.txt",
        "sirit: OpNClamp from shadPS4 PR #5257 (commit 5bdb6e6c)\n",
    )
    for rel in (
        "gpu/shadps4/common/serdes.h",
        "gpu/shadps4/common/slot_vector.h",
        "gpu/shadps4/common/lru_cache.h",
        "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
        "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
        "gpu/shadps4/video_core/texture_cache/sampler.h",
    ):
        _write(root, rel, "// bbport: local port modification\n")
    _write(
        root,
        "docs/shadps4-triage.md",
        "- serdes.h\n- taa_sharpen.comp\n",
    )
    _write(
        root,
        "PEERS.md",
        "(#427)\n- Wozzardman/shadp2p\n- IFreemz/shadPS4-Bloodborne-DLSS-FSR\n",
    )
    _write(
        root,
        "SPEC.md",
        "host runtime (`crates/runtime`)\nlauncher/uncharted_art.py\nbbnet from Wozzardman/shadp2p\n",
    )
    _write(
        root,
        "crates/core/src/trophies.rs",
        "// Historical note: src/runtime_trophy.c was deleted after Rust migration.\n",
    )


class TestWave51GpuShadowedLogSiritAndSpecPeers(unittest.TestCase):
    def setUp(self) -> None:
        self.checker = _load_checker()

    def test_plan_doc_contains_key_tokens(self) -> None:
        text = PLAN_DOC_PATH.read_text(encoding="utf-8")
        for token in (
            "#842",
            "#845",
            "#841",
            "#843",
            "#847",
            "#850",
            "OpNClamp",
            "GLSLstd450NClamp",
            "5bdb6e6c",
            "Wozzardman/shadp2p",
            "IFreemz/shadPS4-Bloodborne-DLSS-FSR",
            "shadowed_shadps4_log_and_spdlog_842",
            "sirit_opnclamp_and_vendor_provenance_845",
            "common_and_video_core_bbport_coverage_841_843",
            "peers_spec_and_trophies_docstring_drift_847_850",
        ):
            self.assertIn(token, text)

    def test_live_staging_root_report_mode(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.checker.main(["--root", str(STAGING_ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["wave"], 51)
        self.assertEqual(payload["issues"], [842, 845, 841, 843, 847, 850])
        self.assertGreaterEqual(payload["finding_count"], 0)

    def test_missing_targets_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_root = Path(tmp)
            report = self.checker.run_checks(empty_root)
            codes = _all_finding_codes(report)
            self.assertEqual(
                codes,
                {
                    "missing_gpu_log_targets_842",
                    "missing_sirit_targets_845",
                    "missing_gpu_bbport_targets_841_843",
                    "missing_peers_spec_targets_847_850",
                },
            )

    def test_defective_tree_triggers_every_finding_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "gpu/shadps4/common/logging/log.h",
                "#include <spdlog/spdlog.h>\n// Common::Log::basename class_arg\n",
            )
            _write(root, "gpu/shim/common/logging/log.h", "// shim\n")
            _write(root, "gpu/CMakeLists.txt", "project(bbgpu)\n")

            _write(root, "gpu/third_party/sirit/include/sirit/sirit.h", "Id OpNClamp(Id t);\n")
            _write(root, "gpu/third_party/sirit/src/instructions/extension.cpp", "GLSLstd450NClamp;\n")
            _write(root, "gpu/VENDOR.txt", "upstream vendored deps\n")

            for rel in (
                "gpu/shadps4/common/serdes.h",
                "gpu/shadps4/common/slot_vector.h",
                "gpu/shadps4/common/lru_cache.h",
                "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
                "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
                "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
                "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
                "gpu/shadps4/video_core/texture_cache/sampler.h",
            ):
                _write(root, rel, "// unmarked change\n")
            _write(root, "docs/shadps4-triage.md", "# triage\n")

            _write(root, "PEERS.md", "upstream (#427, partial)\n")
            _write(
                root,
                "SPEC.md",
                "host runtime (`src/`)\nmake_uncharted_art.py\nbbnet stays as upstream has it\ntrophies to the launcher (#12)\n",
            )
            _write(root, "crates/core/src/trophies.rs", "// see src/runtime_trophy.c\n")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            report = json.loads(buf.getvalue())
            codes = _all_finding_codes(report)
            self.assertEqual(
                codes,
                {
                    "shadowed_log_h_unmarked_local_drift_842",
                    "unconfigured_spdlog_without_shim_precedence_842",
                    "sirit_opnclamp_missing_bbport_marker_845",
                    "vendor_txt_omits_sirit_opnclamp_patch_845",
                    "common_headers_missing_bbport_or_triage_841",
                    "video_core_files_missing_bbport_or_triage_843",
                    "peers_partial_427_or_missing_forks_847",
                    "spec_stale_runtime_art_build_or_wonts_850",
                    "trophies_rs_stale_runtime_trophy_c_850",
                },
            )

    def test_clean_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
