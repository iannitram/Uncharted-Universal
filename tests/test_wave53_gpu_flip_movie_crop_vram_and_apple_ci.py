# Teaching guide — What it does: In-process unittest suite for Wave 53 GPU flip/movie/readback/VRAM/Apple-CI helpers and checker.
# How it fits: Wave 53 / Wave Train 23 tests for issues #592, #675, #191, #140, #695 (GPL-2.0-only, pure stdlib).
# What to read next: tools/check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py and docs/wave53-android-3app-boot-and-gpu-movie-vram-plan.md

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave53_gpu_flip_movie_crop_vram_and_apple_ci.py"

FORBIDDEN_LICENSE_TOKEN = "GPL-" + "3.0"


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_wave53_gpu_flip_movie_crop_vram_and_apple_ci", CHECKER_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load checker module from {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel_path: str, content: str) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _all_codes(report: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for check in report["checks"]:
        for finding in check["findings"]:
            codes.add(finding["code"])
    return codes


def _make_clean_tree(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "void SignalFlip() { PrepareEopFlipInline(); }\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "constexpr int kDecodedH = 1088; constexpr int kActiveH = 1080;\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "auto rect = movie_fit_rect(active_width, 1080);\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "void NoteSmallWrittenBuffers() { bool on = std::getenv(\"BB_READBACK_SMALL_BUFFERS\") == nullptr; }\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        'env.insert("BB_READBACK_SMALL_BUFFERS", "0");\n',
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h",
        "#pragma once\nstruct VramBudget {};\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "#include \"vk_vram.h\"\nvoid ReclaimArena() { if (fence_signaled) { probation.pop(); } }\n",
    )
    _write(
        root,
        ".github/workflows/apple-ios.yml",
        (
            "on:\n"
            "  pull_request:\n"
            "    paths:\n"
            "      - crates/runtime/**\n"
            "      - crates/core/**\n"
            "      - Cargo.toml\n"
            "      - Cargo.lock\n"
        ),
    )
    _write(
        root,
        ".github/workflows/apple-gpu.yml",
        (
            "on:\n"
            "  pull_request:\n"
            "    paths:\n"
            "      - apple/**\n"
            "      - gpu/**\n"
        ),
    )


class TestWave53GpuAndAppleCiChecker(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_module_metadata_and_no_forbidden_license_token(self) -> None:
        self.assertEqual(self.checker.SCHEMA_VERSION, 1)
        self.assertEqual(self.checker.WAVE, 53)
        self.assertEqual(self.checker.ISSUES, [592, 675, 191, 140, 695])
        self.assertEqual(self.checker.CHECKER_ISSUES, self.checker.ISSUES)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, CHECKER_PATH.read_text(encoding="utf-8"))
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, Path(__file__).read_text(encoding="utf-8"))

    def test_compute_movie_active_crop_1920x1088_pitched_1840(self) -> None:
        crop = self.checker.compute_movie_active_crop(1920, 1088, 1840, 1835, 1032)
        self.assertEqual(crop["active_w"], 1840)
        self.assertEqual(crop["active_h"], 1080)
        self.assertEqual(crop["macroblock_bottom_pad_px"], 8)
        self.assertEqual(crop["unclamped_right_dark_px"], 5)
        self.assertAlmostEqual(crop["uv_scale_y"], 1080 / 1088, places=6)
        self.assertAlmostEqual(crop["uv_scale_x"], 1835 / 1840, places=6)
        self.assertAlmostEqual(crop["u_max"], 1.0, places=6)

    def test_compute_movie_active_crop_invalid_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.checker.compute_movie_active_crop(0, 1088, 1840, 1835, 1032)
        with self.assertRaises(ValueError):
            self.checker.compute_movie_active_crop(1920, -1, 1840, 1835, 1032)
        with self.assertRaises(ValueError):
            self.checker.compute_movie_active_crop(1920, 1088, 1840, True, 1032)  # type: ignore[arg-type]

    def test_evaluate_u3_readback_cost_recommend_true(self) -> None:
        off_runs = [
            {"avg_fps": 60.0, "low_1pct_fps": 45.0, "p99_ms": 22.0},
            {"avg_fps": 61.0, "low_1pct_fps": 46.0, "p99_ms": 21.5},
            {"avg_fps": 59.0, "low_1pct_fps": 44.0, "p99_ms": 22.5},
        ]
        on_runs = [
            {"avg_fps": 58.0, "low_1pct_fps": 43.0, "p99_ms": 23.0},
            {"avg_fps": 58.5, "low_1pct_fps": 44.0, "p99_ms": 22.5},
            {"avg_fps": 57.5, "low_1pct_fps": 42.5, "p99_ms": 23.5},
        ]
        res = self.checker.evaluate_u3_readback_cost(off_runs, on_runs)
        self.assertAlmostEqual(res["off_avg_fps"], 60.0, places=6)
        self.assertAlmostEqual(res["on_avg_fps"], 58.0, places=6)
        self.assertAlmostEqual(res["fps_drop_pct"], (2.0 / 60.0) * 100.0, places=6)
        self.assertAlmostEqual(res["p99_delta_ms"], 1.0, places=6)
        self.assertTrue(res["recommend_default_on"])

    def test_evaluate_u3_readback_cost_recommend_false(self) -> None:
        off_runs = [
            {"avg_fps": 94.0, "low_1pct_fps": 68.0, "p99_ms": 14.5},
            {"avg_fps": 94.0, "low_1pct_fps": 69.0, "p99_ms": 14.0},
            {"avg_fps": 94.0, "low_1pct_fps": 67.0, "p99_ms": 15.0},
        ]
        on_runs = [
            {"avg_fps": 54.0, "low_1pct_fps": 38.0, "p99_ms": 26.0},
            {"avg_fps": 54.0, "low_1pct_fps": 39.0, "p99_ms": 25.5},
            {"avg_fps": 54.0, "low_1pct_fps": 37.5, "p99_ms": 26.5},
        ]
        res = self.checker.evaluate_u3_readback_cost(off_runs, on_runs)
        self.assertAlmostEqual(res["fps_drop_pct"], (40.0 / 94.0) * 100.0, places=6)
        self.assertFalse(res["recommend_default_on"])

    def test_evaluate_u3_readback_cost_requires_three_runs(self) -> None:
        short = [
            {"avg_fps": 60.0, "low_1pct_fps": 45.0, "p99_ms": 22.0},
            {"avg_fps": 60.0, "low_1pct_fps": 45.0, "p99_ms": 22.0},
        ]
        full = short + [{"avg_fps": 60.0, "low_1pct_fps": 45.0, "p99_ms": 22.0}]
        with self.assertRaises(ValueError):
            self.checker.evaluate_u3_readback_cost(short, full)
        with self.assertRaises(ValueError):
            self.checker.evaluate_u3_readback_cost(full, short)

    def test_clean_synthetic_tree_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            report = self.checker.audit_repo(root)
            self.assertEqual(report["schema_version"], 1)
            self.assertEqual(report["wave"], 53)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(len(report["checks"]), 4)

    def test_flags_deferred_flip_movie_crop_and_readback_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
                "void SignalFlip() { draw_scheduler.Flush(); }\n",
            )
            _write(
                root,
                "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
                "int decoded_h = 1088; int pitched = 1840;\n",
            )
            _write(
                root,
                "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
                "void PresentMovie() {}\n",
            )
            _write(
                root,
                "crates/core/src/run_env.rs",
                "// BB_READBACK_SMALL_BUFFERS intentionally left unset\n",
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("DEFERRED_FLIP_MISSING_INLINE_GPU_HANDOFF", codes)
            self.assertIn("MOVIE_DECODE_UNCLAMPED_1088_OR_PITCH_STRIDE", codes)
            self.assertIn("U3_SMALL_BUFFER_READBACK_IMPLICIT_ON_MISMATCH", codes)

    def test_flags_vram_budget_missing_and_probation_missing_fence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            (root / "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h").unlink()
            _write(
                root,
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "void ReclaimArena() { unmap_now(); }\n",
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("VRAM_BUDGET_HEADER_MISSING", codes)
            self.assertIn("BUFFER_ARENA_PROBATION_MISSING_FENCE_GATE", codes)

    def test_flags_apple_workflow_missing_path_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            _write(
                root,
                ".github/workflows/apple-ios.yml",
                "on:\n  pull_request:\n    paths:\n      - apple/**\n",
            )
            _write(
                root,
                ".github/workflows/apple-gpu.yml",
                "on:\n  pull_request:\n    paths:\n      - docs/**\n",
            )
            report = self.checker.audit_repo(root)
            codes = _all_codes(report)
            self.assertIn("APPLE_IOS_WORKFLOW_MISSING_RUNTIME_OR_CARGO_PATHS", codes)
            self.assertIn("APPLE_GPU_WORKFLOW_MISSING_APPLE_OR_GPU_PATHS", codes)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_tree(root)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            _write(
                root,
                "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
                "void SignalFlip() { draw_scheduler.Flush(); }\n",
            )
            buf_nonstrict = io.StringIO()
            with contextlib.redirect_stdout(buf_nonstrict):
                rc_nonstrict = self.checker.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_nonstrict, 0)
            self.assertFalse(json.loads(buf_nonstrict.getvalue())["ok"])

            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = self.checker.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
