# Teaching guide — What it does: Verifies Wave 54 Wave 5 campaign sniper gate, GPU lock order, 4-mode pacing matrix, and 1.0 playthrough.jsonl acceptance checker.
# How it fits: Pure stdlib unittest suite exercising metadata, pure helpers, clean/fault synthetic repos, and CLI --json/--strict flags.
# What to read next: tools/check_wave54_campaign_sniper_locks_gpu_and_acceptance.py and docs/wave54-apple-metal-release-and-campaign-soak-plan.md.
"""Unit tests for Wave 54 Wave 5 campaign stability, GPU guards, and 1.0 acceptance checker."""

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
CHECKER_PATH = REPO_ROOT / "tools" / "check_wave54_campaign_sniper_locks_gpu_and_acceptance.py"
FORBIDDEN_LICENSE_TOKEN = "GPL-" + "3.0"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_wave54_campaign_sniper_locks_gpu_and_acceptance",
        CHECKER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _build_clean_repo(root: Path) -> None:
    _write(
        root,
        "crates/runtime/src/pad/u2sniper.rs",
        "// Mevlock e8d4a6b tunnel_gate live_npc count and bridge_side spawn\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
        "// IsRegionGpuModified gpu_modified_ranges lock_order scoped_lock guard\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/landing_gate.h",
        "// flip_wait atomic deadlock guard\n",
    )
    _write(
        root,
        "crates/core/src/run_env.rs",
        "// BB_FRAME_STATS location-scoped readback glitch gate for U1 chapter_3 and U2 chapter_2\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
        "// flashlight spot_light sampling, vertex_buffer isnan guard, particle blend clamp\n",
    )
    _write(
        root,
        "crates/core/src/logs.rs",
        '// emits playthrough.jsonl with preset, avg_fps, and chapter/location\n',
    )


def _build_playthrough_lines(
    required_chapters: int,
    *,
    preset_hz: int = 60,
    avg_fps: float = 59.5,
    skip_chapter: int | None = None,
    assertion_chapter: int | None = None,
    include_save_reload: bool = True,
    include_credits: bool = True,
) -> list[str]:
    lines: list[str] = []
    for ch in range(1, required_chapters + 1):
        if skip_chapter == ch:
            continue
        entry = {
            "build": "abc1234",
            "chapter": ch,
            "preset_hz": preset_hz,
            "avg_fps": avg_fps,
            "assertions": 1 if assertion_chapter == ch else 0,
            "save_reload_ok": include_save_reload and ch == max(1, required_chapters // 2),
            "credits_rolled": include_credits and ch == required_chapters,
        }
        lines.append(json.dumps(entry))
    return lines


class Wave54CampaignSniperLocksGpuAndAcceptanceTests(unittest.TestCase):
    def test_metadata_and_policy(self) -> None:
        self.assertEqual(CHECKER.SCHEMA_VERSION, 1)
        self.assertEqual(CHECKER.WAVE, 54)
        self.assertEqual(CHECKER.ISSUES, [430, 112, 111, 157, 154, 160, 130, 77, 78])
        self.assertEqual(CHECKER.CHECKER_ISSUES, CHECKER.ISSUES)

        checker_src = CHECKER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", checker_src)
        self.assertNotIn(FORBIDDEN_LICENSE_TOKEN, checker_src)

    def test_evaluate_four_mode_pacing_matrix(self) -> None:
        passing_runs = [
            {"hz": 30, "present_mode": "mailbox", "avg_fps": 30.0, "bounce_or_sink": False},
            {"hz": 30, "present_mode": "fifo", "avg_fps": 29.8, "bounce_or_sink": False},
            {"hz": 60, "present_mode": "mailbox", "avg_fps": 58.0, "bounce_or_sink": False},
            {"hz": 60, "present_mode": "fifo", "avg_fps": 56.0, "bounce_or_sink": False},
        ]
        res = CHECKER.evaluate_four_mode_pacing_matrix(passing_runs, baseline_fps=60.0, max_fps_loss=5.0)
        self.assertTrue(res["all_modes_covered"])
        self.assertEqual(res["missing_modes"], [])
        self.assertAlmostEqual(res["max_observed_60hz_fps_loss"], 4.0)
        self.assertTrue(res["zero_bounce_or_sink"])
        self.assertTrue(res["passes_acceptance"])

        missing_res = CHECKER.evaluate_four_mode_pacing_matrix(passing_runs[:3], baseline_fps=60.0)
        self.assertFalse(missing_res["all_modes_covered"])
        self.assertEqual(missing_res["missing_modes"], [[60, "fifo"]])
        self.assertFalse(missing_res["passes_acceptance"])

        bounce_runs = [dict(r) for r in passing_runs]
        bounce_runs[1]["bounce_or_sink"] = True
        bounce_res = CHECKER.evaluate_four_mode_pacing_matrix(bounce_runs, baseline_fps=60.0)
        self.assertFalse(bounce_res["zero_bounce_or_sink"])
        self.assertFalse(bounce_res["passes_acceptance"])

        drop_runs = [dict(r) for r in passing_runs]
        drop_runs[3]["avg_fps"] = 54.0
        drop_res = CHECKER.evaluate_four_mode_pacing_matrix(drop_runs, baseline_fps=60.0, max_fps_loss=5.0)
        self.assertAlmostEqual(drop_res["max_observed_60hz_fps_loss"], 6.0)
        self.assertFalse(drop_res["passes_acceptance"])

        with self.assertRaises(ValueError):
            CHECKER.evaluate_four_mode_pacing_matrix(passing_runs, baseline_fps=0.0)

    def test_validate_playthrough_acceptance_jsonl(self) -> None:
        u2_lines = _build_playthrough_lines(26, preset_hz=60, avg_fps=58.0)
        u2_res = CHECKER.validate_playthrough_acceptance_jsonl(u2_lines, "u2", 26)
        self.assertEqual(u2_res["game"], "u2")
        self.assertEqual(len(u2_res["covered_chapters"]), 26)
        self.assertEqual(u2_res["missing_chapters"], [])
        self.assertEqual(u2_res["total_assertions"], 0)
        self.assertTrue(u2_res["save_reload_verified"])
        self.assertTrue(u2_res["credits_verified"])
        self.assertTrue(u2_res["passes_1_0_acceptance"])

        u3_lines = _build_playthrough_lines(22, preset_hz=30, avg_fps=29.9)
        u3_res = CHECKER.validate_playthrough_acceptance_jsonl(u3_lines, "u3", 22)
        self.assertTrue(u3_res["passes_1_0_acceptance"])

        missing_ch = CHECKER.validate_playthrough_acceptance_jsonl(
            _build_playthrough_lines(26, skip_chapter=14), "u2", 26
        )
        self.assertEqual(missing_ch["missing_chapters"], [14])
        self.assertFalse(missing_ch["passes_1_0_acceptance"])

        assert_fail = CHECKER.validate_playthrough_acceptance_jsonl(
            _build_playthrough_lines(22, assertion_chapter=5), "u3", 22
        )
        self.assertEqual(assert_fail["total_assertions"], 1)
        self.assertFalse(assert_fail["passes_1_0_acceptance"])

        no_reload = CHECKER.validate_playthrough_acceptance_jsonl(
            _build_playthrough_lines(26, include_save_reload=False), "u2", 26
        )
        self.assertFalse(no_reload["save_reload_verified"])
        self.assertFalse(no_reload["passes_1_0_acceptance"])

        no_credits = CHECKER.validate_playthrough_acceptance_jsonl(
            _build_playthrough_lines(22, include_credits=False), "u3", 22
        )
        self.assertFalse(no_credits["credits_verified"])
        self.assertFalse(no_credits["passes_1_0_acceptance"])

    def test_clean_synthetic_repo_has_zero_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)
            report = CHECKER.audit_repo(root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["finding_count"], 0)

    def test_each_finding_code_individually(self) -> None:
        cases = [
            (
                "U2_MONASTERY_SNIPER_GATE_HOLD_UNVERIFIED",
                "crates/runtime/src/pad/u2sniper.rs",
                "// placeholder without gate tracking\n",
            ),
            (
                "GPU_MODIFIED_RANGES_FLIP_LOCK_ORDER_UNGUARDED",
                "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
                "// empty buffer cache\n",
            ),
            (
                "U2_GLITCH_FIX_GLOBAL_FPS_PENALTY_UNGATED",
                "crates/core/src/run_env.rs",
                "pub fn init_env() {}\n",
            ),
            (
                "CAMPAIGN_GPU_LIGHT_VERTEX_OR_PARTICLE_GUARD_MISSING",
                "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
                "// only flashlight comment here\n",
            ),
            (
                "PLAYTHROUGH_JSONL_ACCEPTANCE_LOGGER_MISSING",
                "crates/core/src/logs.rs",
                "pub fn log_line() {}\n",
            ),
        ]
        for expected_code, rel_path, bad_content in cases:
            with self.subTest(code=expected_code):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    _build_clean_repo(root)
                    if expected_code == "GPU_MODIFIED_RANGES_FLIP_LOCK_ORDER_UNGUARDED":
                        (root / "gpu/shadps4/video_core/amdgpu/landing_gate.h").unlink()
                    _write(root, rel_path, bad_content)
                    report = CHECKER.audit_repo(root)
                    codes = {item["code"] for item in report["findings"]}
                    self.assertIn(expected_code, codes)
                    self.assertFalse(report["ok"])

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_clean_repo(root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            _write(root, "crates/core/src/logs.rs", "pub fn empty() {}\n")
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_non_strict = CHECKER.main(["--repo-root", str(root), "--json"])
            self.assertEqual(rc_non_strict, 0)
            self.assertFalse(json.loads(buf2.getvalue())["ok"])

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_strict = CHECKER.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc_strict, 1)


if __name__ == "__main__":
    unittest.main()
