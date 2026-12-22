# Teaching guide — What it does: Unit tests for Wave Train 19 Wave 2 plan docs, A/B gain math, and check_u2_train_physics_and_streaming.py.
# How it fits: Pure stdlib unittest suite runnable offline against synthetic trees and the live staging root.
# What to read next: tools/check_u2_train_physics_and_streaming.py and docs/u2-jungle-train-physics-and-streaming-plan.md.
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_u2_train_physics_and_streaming as checker  # noqa: E402


def _run_cli(args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = checker.main(args)
    return rc, buf.getvalue()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_tree(root: Path) -> None:
    _write(root, "tools/soak.sh", "#!/usr/bin/env bash\necho soak\n")
    _write(root, "tools/ab.sh", "#!/usr/bin/env bash\necho ab\n")
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        '// #115 jungle train profiling hook\nconst char* env = "BB_FRAME_STATS";\n',
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// #109 iSubMesh bounded resource lifetime and EOP sync diagnostic\n",
    )
    _write(
        root,
        "crates/runtime/src/time.rs",
        "// #117 30 Hz jump velocity timestep guard\npub fn now_ns() -> u64 { 0 }\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// #117 raycaster timestep diagnostic toggle\npub fn configure() {}\n",
    )


def _build_defective_tree(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// plain rasterizer stub\nvoid draw() {}\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// unsafe toggle enabled\nbool suppress_isubmesh_assert = true;\n",
    )
    _write(
        root,
        "crates/runtime/src/time.rs",
        "// basic clock stub\npub fn now_ns() -> u64 { 0 }\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// basic env stub\npub fn configure() {}\n",
    )


class TestWave49U2TrainPhysicsAndStreaming(unittest.TestCase):
    def test_plan_doc_contains_required_tokens(self) -> None:
        plan_path = REPO_ROOT / "docs/u2-jungle-train-physics-and-streaming-plan.md"
        self.assertTrue(plan_path.is_file(), f"Missing plan doc: {plan_path}")
        text = plan_path.read_text(encoding="utf-8")
        for token in (
            "#115",
            "#117",
            "#109",
            "BB_FRAME_STATS",
            "soak.sh",
            "ab.sh",
            "iSubMesh",
            "m_numSubMeshInstances",
        ):
            self.assertIn(token, text)
        self.assertTrue("20%" in text or "20 percent" in text)

    def test_evaluate_jungle_train_ab_gain_meets_target(self) -> None:
        baseline = [
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
        ]
        candidate = [
            {"avg_fps": 29.0, "low_1pct_fps": 20.0, "p99_ms": 46.0},
            {"avg_fps": 29.0, "low_1pct_fps": 20.0, "p99_ms": 46.0},
            {"avg_fps": 29.0, "low_1pct_fps": 20.0, "p99_ms": 46.0},
        ]
        result = checker.evaluate_jungle_train_ab_gain(baseline, candidate)
        self.assertEqual(result["verdict"], "meets_target")
        self.assertGreaterEqual(result["avg_fps_gain_pct"], 20.0)
        self.assertGreaterEqual(result["low_1pct_delta"], 0.0)
        self.assertLess(result["p99_ms_delta"], 0.0)

    def test_evaluate_jungle_train_ab_gain_below_target(self) -> None:
        baseline = [
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
        ]
        too_small = [
            {"avg_fps": 25.0, "low_1pct_fps": 17.0, "p99_ms": 52.0},
            {"avg_fps": 25.0, "low_1pct_fps": 17.0, "p99_ms": 52.0},
            {"avg_fps": 25.0, "low_1pct_fps": 17.0, "p99_ms": 52.0},
        ]
        self.assertEqual(
            checker.evaluate_jungle_train_ab_gain(baseline, too_small)["verdict"],
            "below_target",
        )

        low_regressed = [
            {"avg_fps": 30.0, "low_1pct_fps": 15.5, "p99_ms": 62.0},
            {"avg_fps": 30.0, "low_1pct_fps": 15.5, "p99_ms": 62.0},
            {"avg_fps": 30.0, "low_1pct_fps": 15.5, "p99_ms": 62.0},
        ]
        self.assertEqual(
            checker.evaluate_jungle_train_ab_gain(baseline, low_regressed)["verdict"],
            "below_target",
        )

    def test_evaluate_jungle_train_ab_gain_rejects_invalid_inputs(self) -> None:
        valid = [
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
            {"avg_fps": 23.0, "low_1pct_fps": 16.0, "p99_ms": 58.0},
        ]
        with self.assertRaises(ValueError):
            checker.evaluate_jungle_train_ab_gain(valid[:2], valid)
        with self.assertRaises(ValueError):
            checker.evaluate_jungle_train_ab_gain(valid, valid[:2])
        zero_base = [
            {"avg_fps": 0.0, "low_1pct_fps": 0.0, "p99_ms": 0.0},
            {"avg_fps": 0.0, "low_1pct_fps": 0.0, "p99_ms": 0.0},
            {"avg_fps": 0.0, "low_1pct_fps": 0.0, "p99_ms": 0.0},
        ]
        with self.assertRaises(ValueError):
            checker.evaluate_jungle_train_ab_gain(zero_base, valid)

    def test_live_repo_report_mode_exits_zero(self) -> None:
        rc, out = _run_cli(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["issues"], [115, 117, 109])
        self.assertEqual(len(payload["checks"]), 3)
        self.assertIsInstance(payload["finding_count"], int)

    def test_defective_tree_flags_all_issues_and_assert_suppression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_defective_tree(root)

            rc_report, out_report = _run_cli(["--root", str(root), "--json"])
            self.assertEqual(rc_report, 0)
            payload = json.loads(out_report)
            self.assertGreater(payload["finding_count"], 0)
            by_id = {c["id"]: c for c in payload["checks"]}
            self.assertIn("missing_tools_soak_sh", by_id["u2_jungle_train_soak_and_frame_stats_115"]["findings"])
            self.assertIn("missing_tools_ab_sh", by_id["u2_jungle_train_soak_and_frame_stats_115"]["findings"])
            self.assertIn("missing_bb_frame_stats_wiring", by_id["u2_jungle_train_soak_and_frame_stats_115"]["findings"])
            self.assertIn("missing_jungle_train_profile_marker_115", by_id["u2_jungle_train_soak_and_frame_stats_115"]["findings"])
            self.assertIn("missing_timestep_guard_marker_in_time_117", by_id["steam_deck_jump_velocity_timestep_117"]["findings"])
            self.assertIn("missing_timestep_guard_marker_in_run_env_117", by_id["steam_deck_jump_velocity_timestep_117"]["findings"])
            self.assertIn("isubmesh_assert_suppressed", by_id["u2_isubmesh_streaming_soak_109"]["findings"])
            self.assertIn("missing_isubmesh_eop_diagnostic_109", by_id["u2_isubmesh_streaming_soak_109"]["findings"])

            rc_strict, _ = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_clean_tree_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_tree(root)

            rc, out = _run_cli(["--root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            payload = json.loads(out)
            self.assertEqual(payload["finding_count"], 0)
            self.assertTrue(payload["ok"])
            for check in payload["checks"]:
                self.assertEqual(check["status"], "pass")


if __name__ == "__main__":
    unittest.main()
