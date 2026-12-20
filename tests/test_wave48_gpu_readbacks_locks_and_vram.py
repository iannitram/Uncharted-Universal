# Teaching guide — What it does: Unit tests for docs/gpu-readbacks-lock-order-and-vram-plan.md and tools/check_gpu_readbacks_locks_and_vram.py.
# How it fits: Verifies plan tokens, evaluate_readback_ab_cost math/validation, report-mode JSON exit 0, and --strict pass/fail fixtures.
# What to read next: tools/check_gpu_readbacks_locks_and_vram.py and docs/gpu-readbacks-lock-order-and-vram-plan.md.
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "check_gpu_readbacks_locks_and_vram.py"
PLAN_DOC = REPO_ROOT / "docs" / "gpu-readbacks-lock-order-and-vram-plan.md"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_gpu_readbacks", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "crates/core/src/run_env.rs",
        'env.push(("BB_TINY_READBACK", "0"));\n'
        'env.push(("BB_READBACK_SMALL_BUFFERS", "0"));\n'
        'env.push(("BB_READBACK_SMALL_GATE", "1"));\n'
        'env.push(("BB_COPY64_EOP_READBACK", "1"));\n'
        "// U1 chapter 3 vine-swing readback coverage tracked (#111)\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "void Rasterizer::NoteSmallWrittenBuffers() {\n"
        "  const char* v = std::getenv(\"BB_READBACK_SMALL_BUFFERS\");\n"
        "  if (v && v[0] == '1') { /* opt-in */ }\n"
        "}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// lock_order guard for #112\n"
        "bool IsRegionGpuModified() { return gpu_modified_ranges.empty(); }\n"
        "void BufferArenaProbation::RetireAfterFence() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
        "struct VramBudget { size_t limit_bytes; };\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
        '#include "vk_vram.h"\n',
    )


def _populate_defective_fixture(root: Path) -> None:
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// U3 leaves readback knobs unset here\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "void Rasterizer::NoteSmallWrittenBuffers() {\n"
        "  const char* v = std::getenv(\"BB_READBACK_SMALL_BUFFERS\");\n"
        "  if (v && v[0] == '0') return;\n"
        "}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "void FlushBuffers() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
        "void FlushTextures() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
        "void InitInstance() {}\n",
    )


class TestGpuReadbacksLocksAndVram(unittest.TestCase):
    def test_plan_doc_contains_required_tokens(self) -> None:
        text = PLAN_DOC.read_text(encoding="utf-8")
        for token in (
            "#191",
            "#157",
            "#112",
            "#111",
            "#140",
            "BB_TINY_READBACK",
            "BB_READBACK_SMALL_BUFFERS",
            "BB_READBACK_SMALL_GATE",
            "BB_COPY64_EOP_READBACK",
            "NoteSmallWrittenBuffers",
            "gpu_modified_ranges",
        ):
            self.assertIn(token, text, msg=f"Missing required token in plan: {token}")

    def test_evaluate_readback_ab_cost_low_cost_candidate(self) -> None:
        mod = _load_checker()
        off_runs = [
            {"avg_fps": 60.0, "low_1pct_fps": 48.0, "p99_ms": 20.0},
            {"avg_fps": 61.0, "low_1pct_fps": 49.0, "p99_ms": 19.5},
            {"avg_fps": 59.0, "low_1pct_fps": 47.0, "p99_ms": 20.5},
        ]
        on_runs = [
            {"avg_fps": 58.0, "low_1pct_fps": 46.0, "p99_ms": 21.0},
            {"avg_fps": 59.0, "low_1pct_fps": 47.0, "p99_ms": 20.5},
            {"avg_fps": 57.5, "low_1pct_fps": 45.5, "p99_ms": 21.5},
        ]
        res = mod.evaluate_readback_ab_cost(off_runs, on_runs, max_fps_drop_pct=5.0)
        self.assertEqual(res["recommendation"], "default_on_candidate")
        self.assertAlmostEqual(res["off_mean_avg_fps"], 60.0, places=2)
        self.assertLessEqual(res["fps_cost_pct"], 5.0)

    def test_evaluate_readback_ab_cost_high_cost_gate(self) -> None:
        mod = _load_checker()
        off_runs = [
            {"avg_fps": 120.0, "low_1pct_fps": 92.0, "p99_ms": 10.0},
            {"avg_fps": 118.0, "low_1pct_fps": 90.0, "p99_ms": 10.5},
            {"avg_fps": 122.0, "low_1pct_fps": 94.0, "p99_ms": 9.8},
        ]
        on_runs = [
            {"avg_fps": 55.0, "low_1pct_fps": 40.0, "p99_ms": 24.0},
            {"avg_fps": 54.0, "low_1pct_fps": 38.0, "p99_ms": 25.0},
            {"avg_fps": 56.0, "low_1pct_fps": 41.0, "p99_ms": 23.5},
        ]
        res = mod.evaluate_readback_ab_cost(off_runs, on_runs, max_fps_drop_pct=5.0)
        self.assertEqual(res["recommendation"], "keep_off_or_location_gate")
        self.assertGreater(res["fps_cost_pct"], 50.0)
        self.assertGreater(res["p99_ms_delta"], 10.0)

    def test_evaluate_readback_ab_cost_requires_three_runs(self) -> None:
        mod = _load_checker()
        two_runs = [
            {"avg_fps": 60.0, "low_1pct_fps": 48.0, "p99_ms": 20.0},
            {"avg_fps": 59.0, "low_1pct_fps": 47.0, "p99_ms": 20.5},
        ]
        three_runs = two_runs + [{"avg_fps": 61.0, "low_1pct_fps": 49.0, "p99_ms": 19.5}]
        with self.assertRaises(ValueError):
            mod.evaluate_readback_ab_cost(two_runs, three_runs)
        with self.assertRaises(ValueError):
            mod.evaluate_readback_ab_cost(three_runs, two_runs)

    def test_report_mode_exits_zero_and_valid_schema(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(REPO_ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema_version"], 1)
        ids = {chk["id"] for chk in data["checks"]}
        self.assertEqual(
            ids,
            {
                "u3_readback_default_parity_191",
                "gpu_lock_order_and_eop_readback_112_111",
                "vram_budget_and_arena_probation_140",
            },
        )
        self.assertEqual(data["summary"]["total"], 3)

    def test_clean_synthetic_fixture_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_clean_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 0)
            self.assertEqual(data["summary"]["passed"], 3)

    def test_defective_synthetic_fixture_fails_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _populate_defective_fixture(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--json", "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["summary"]["open_gaps"], 3)
            self.assertEqual(data["summary"]["passed"], 0)


if __name__ == "__main__":
    unittest.main()
