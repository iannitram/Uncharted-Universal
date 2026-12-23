# Teaching guide — What it does: Unit tests for tools/check_gpu_flip_race_and_docstrings.py covering #592, #675 math, and #823.
# How it fits: Verifies report-mode JSON schema on REPO_ROOT and strict exit codes (1 vs 0) on defective and clean synthetic fixtures.
# What to read next: tools/check_gpu_flip_race_and_docstrings.py.
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "check_gpu_flip_race_and_docstrings.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_gpu_flip_race_and_docstrings", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _populate_clean_fixture(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "void SignalFlip() { /* command_thread_handoff */ }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
        "void SubmitExecution() { std::scoped_lock lk(record_mutex, submit_mutex); current_cmdbuf.end(); }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "void PrepareFrame() { /* delegated to GPU thread */ }\n",
    )
    _write(root, "gpu/shadps4/video_core/landing_gate.h", "struct LandingGate {};\n")
    _write(root, "crates/runtime/src/display.rs", "pub fn patch(w: u32, h: u32) -> (u32, u32) { (w & !1, h & !1) }\n")
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "void Decode(int display_width) { (void)display_width; }\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/avplayer/avplayer_source.cpp",
        "int crop_right = 0;\n",
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        "//! Relay and Runner traits; replaces legacy launcher.\n",
    )
    _write(
        root,
        "crates/cli/src/main.rs",
        '//! Usage: bb-cli play | prepare | playtest | hub\nconst COMMANDS: &[&str] = &["play", "playtest"];\n',
    )
    _write(
        root,
        "docs/code-map.md",
        "- Hub tests: hub_bundle.rs, hub_discover.rs, hub_service.rs\n",
    )


def _populate_defective_fixture(root: Path) -> None:
    _write(
        root,
        "gpu/shadps4/video_core/amdgpu/liverpool.cpp",
        "void SignalFlip() { if (LandingGate::Active()) { post(); } }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp",
        "void SubmitExecution() { std::scoped_lock lk(submit_mutex); current_cmdbuf.end(); }\n",
    )
    _write(
        root,
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
        "void PrepareFrame() { draw_scheduler.Flush(); }\n",
    )
    _write(root, "gpu/shadps4/video_core/landing_gate.h", "struct LandingGate {};\n")
    _write(root, "crates/runtime/src/display.rs", "pub fn patch(w: u32, h: u32) -> (u32, u32) { (w & !1, h & !1) }\n")
    _write(
        root,
        "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp",
        "void Decode(int pitch_w) { (void)pitch_w; }\n",
    )
    _write(
        root,
        "gpu/shadps4/core/libraries/avplayer/avplayer_source.cpp",
        "// raw decode pitch without active width crop\n",
    )
    _write(
        root,
        "crates/core/src/launch.rs",
        "//! docs/code-map.md calls the second trait Game\n//! Replaces run.py and runtime_services.c\n",
    )
    _write(
        root,
        "crates/cli/src/main.rs",
        '//! Usage: bb-cli play | prepare | hub\nconst COMMANDS: &[&str] = &["play", "playtest"];\n',
    )
    _write(
        root,
        "docs/code-map.md",
        "- Hub tests: hub_bundle.rs, hub_service.rs\n",
    )


class TestGpuFlipRaceAndDocstrings(unittest.TestCase):
    def test_movie_pitch_drift_math_1835x1032(self) -> None:
        mod = _load_module()
        drift = mod.compute_movie_pitch_drift(1835, 1032)
        self.assertEqual(drift["even_display_w"], 1834)
        self.assertEqual(drift["even_display_h"], 1032)
        self.assertEqual(drift["aligned_pitch_w"], 1840)
        self.assertEqual(drift["aligned_pitch_h"], 1040)
        self.assertEqual(drift["width_drift_px"], 6)
        self.assertEqual(drift["raw_width_pad_px"], 5)

        aligned = mod.compute_movie_pitch_drift(1920, 1080)
        self.assertEqual(aligned["even_display_w"], 1920)
        self.assertEqual(aligned["aligned_pitch_w"], 1920)
        self.assertEqual(aligned["width_drift_px"], 0)
        self.assertEqual(aligned["aligned_pitch_h"], 1088)

    def test_live_repo_report_mode_exits_zero_and_valid_schema(self) -> None:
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
                "gpu_deferred_flip_race",
                "movie_stride_and_fit_rect",
                "stale_docstrings_and_codemap",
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
