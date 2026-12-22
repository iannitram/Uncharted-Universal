#!/usr/bin/env python3
"""Regression tests for Wave 25 Hydrogen cleanup (#1015, #987, #998)."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestWave25HydrogenCleanup(unittest.TestCase):
    # ------------------------------------------------------------------
    # Issue #1015: src/*.h and gpu/shim/bbport_toggles.h cleanup
    # ------------------------------------------------------------------

    def test_runtime_h_removed_dead_and_duplicate_declarations(self) -> None:
        text = (ROOT / "src/runtime.h").read_text(encoding="utf-8")
        removed = [
            "GuestCallback",
            "RUNTIME_LOOKUP",
            "runtime_memory_resolve",
            "runtime_memory_report",
            "runtime_memory_is_mapped",
            "runtime_guest_mxcsr",
            "runtime_map_guest_memory",
            "runtime_pad_resolve",
            "runtime_pad_report",
            "runtime_trophy_resolve",
            "runtime_benchmark_active",
            "runtime_benchmark_frame",
            # Already declared in crates/runtime/include/uncharted_runtime.h:
            "runtime_thread_resolve",
            "runtime_thread_report",
            "runtime_set_main_tls",
            "runtime_thread_attach_main",
            "runtime_errno",
            "runtime_set_guest_fpu",
            "runtime_thread_attach_host",
            "runtime_fiber_resolve",
            "runtime_fiber_report",
            "runtime_thread_name_here",
            "runtime_fiber_name_here",
        ]
        for sym in removed:
            self.assertNotRegex(
                text,
                rf"\b{re.escape(sym)}\b",
                f"src/runtime.h should not declare dead/duplicate symbol {sym}",
            )

        preserved = [
            "uncharted_runtime.h",
            "runtime_fault_recover",
            "runtime_restart",
            "runtime_memory_set_dmem",
            "runtime_quit",
            "runtime_low_map",
            "runtime_image_map",
            "runtime_memory_reserve",
            "runtime_pad_tool",
            "runtime_pad_watch",
            "runtime_trophy_bind",
            "runtime_trophy_configure",
            "runtime_benchmark_start",
            "runtime_benchmark_crash",
            "RuntimeGuestRegs",
            "RuntimeGuestCallback",
            "runtime_guest_callbacks",
            "runtime_raw_mouse_hooks",
            "runtime_patch_u2_convoy_sink",
        ]
        for sym in preserved:
            self.assertRegex(
                text,
                rf"\b{re.escape(sym)}\b",
                f"src/runtime.h must preserve live symbol {sym}",
            )

    def test_compat_win_h_removed_unused_posix_shims(self) -> None:
        text = (ROOT / "src/compat_win.h").read_text(encoding="utf-8")
        removed = [
            "O_NONBLOCK",
            "O_SYNC",
            "O_CLOEXEC",
            "CLOCK_REALTIME_COARSE",
            "localtime_r",
            "PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP",
            "compat_mkdir",
            "compat_fsync",
            "compat_realpath",
        ]
        for sym in removed:
            self.assertNotRegex(text, rf"\b{re.escape(sym)}\b")

        preserved = [
            "PATH_MAX",
            "PROT_NONE",
            "PROT_READ",
            "PROT_WRITE",
            "PROT_EXEC",
            "compat_setenv",
            "bb_jmp_buf",
            "bb_setjmp",
            "bb_longjmp",
        ]
        for sym in preserved:
            self.assertRegex(text, rf"\b{re.escape(sym)}\b")

    def test_cpu_patch_h_and_red_zone_h_and_toggles_h(self) -> None:
        cpu_patch = (ROOT / "src/cpu_patch.h").read_text(encoding="utf-8")
        self.assertNotIn("CpuPatchMem", cpu_patch)
        self.assertNotIn("CpuPatchOp", cpu_patch)
        for sym in ("cpu_patch_image", "cpu_patch_breakpoint", "cpu_patch_illegal"):
            self.assertRegex(cpu_patch, rf"\b{sym}\b")

        red_zone = (ROOT / "src/red_zone.h").read_text(encoding="utf-8")
        probe = (ROOT / "src/probe.c").read_text(encoding="utf-8")
        for sym in (
            "RedZoneSegment",
            "red_zone_reserve",
            "red_zone_patch",
            "red_zone_site",
            "red_zone_fault_handled",
        ):
            self.assertRegex(red_zone, rf"\b{sym}\b")
            self.assertRegex(probe, rf"\b{sym}\b")

        toggles = (ROOT / "gpu/shim/bbport_toggles.h").read_text(encoding="utf-8")
        self.assertNotIn("(runtime.c)", toggles)
        self.assertIn("(gpu/shim/common/assert.cpp)", toggles)
        self.assertIn("bb_longjmp", toggles)
        self.assertIn("runtime_fault_recover", toggles)

    def test_probe_c_compiles_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            obj = os.path.join(tmp, "probe.o")
            res = subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-c",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I.",
                    "src/probe.c",
                    "-o",
                    obj,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)

    # ------------------------------------------------------------------
    # Issue #987: canonical preset scale table & runtime parity
    # ------------------------------------------------------------------

    def test_preset_scale_single_source_of_truth(self) -> None:
        scene_h = (
            ROOT / "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h"
        ).read_text(encoding="utf-8")
        self.assertIn("kPresetScales", scene_h)
        self.assertIn("PresetScale(int preset)", scene_h)
        self.assertIn("PresetForScale(float scale)", scene_h)
        self.assertIn("!(scale == scale)", scene_h)

        settings_h = (ROOT / "gpu/shim/bbport_settings.h").read_text(encoding="utf-8")
        self.assertIn("int PresetForScale(float scale);", settings_h)

        settings_cpp = (ROOT / "gpu/shim/bbport_settings.cpp").read_text(encoding="utf-8")
        self.assertIn('__has_include("video_core/renderer_vulkan/scene_resolution.h")', settings_cpp)
        self.assertIn("../shadps4/video_core/renderer_vulkan/scene_resolution.h", settings_cpp)
        self.assertIn("static_assert(PresetCount", settings_cpp)
        self.assertIn("Vulkan::SceneResolution::PresetScale", settings_cpp)
        self.assertIn("Vulkan::SceneResolution::PresetForScale", settings_cpp)
        self.assertNotIn("{1.0f, 1.5f, 1.7f, 2.0f, 3.0f}", settings_cpp)

        upscaler_cpp = (
            ROOT / "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp"
        ).read_text(encoding="utf-8")
        self.assertIn("SceneResolution::PresetForScale(scale)", upscaler_cpp)
        self.assertNotIn("scale <= 1.01f ? 0 : scale <= 1.51f", upscaler_cpp)

        render_size_rs = (ROOT / "crates/core/src/render_size.rs").read_text(encoding="utf-8")
        self.assertNotIn("UpscaleQuality", render_size_rs)

    def test_preset_scale_runtime_parity_and_edge_cases(self) -> None:
        harness = r"""
#include <cassert>
#include <cmath>
#include <limits>
#include "bbport_settings.h"
#if __has_include("video_core/renderer_vulkan/scene_resolution.h")
#include "video_core/renderer_vulkan/scene_resolution.h"
#else
#include "../shadps4/video_core/renderer_vulkan/scene_resolution.h"
#endif

using namespace Vulkan::SceneResolution;

// Compile-time constexpr checks including NaN guard.
static_assert(PresetScale(-1) == 1.0);
static_assert(PresetScale(0) == 1.0);
static_assert(PresetScale(1) == 1.5);
static_assert(PresetScale(2) == 1.7);
static_assert(PresetScale(3) == 2.0);
static_assert(PresetScale(4) == 3.0);
static_assert(PresetScale(99) == 3.0);
static_assert(PresetForScale(std::numeric_limits<float>::quiet_NaN()) == 0);
static_assert(PresetForScale(-std::numeric_limits<float>::infinity()) == 0);
static_assert(PresetForScale(std::numeric_limits<float>::infinity()) == 4);
static_assert(PresetForScale(0.0f) == 0);
static_assert(PresetForScale(-1.0f) == 0);
static_assert(PresetForScale(1.0f) == 0);
static_assert(PresetForScale(1.01f) == 0);
static_assert(PresetForScale(1.25f) == 1);
static_assert(PresetForScale(1.5f) == 1);
static_assert(PresetForScale(1.51f) == 1);
static_assert(PresetForScale(1.6f) == 2);
static_assert(PresetForScale(1.7f) == 2);
static_assert(PresetForScale(1.71f) == 2);
static_assert(PresetForScale(1.85f) == 3);
static_assert(PresetForScale(2.0f) == 3);
static_assert(PresetForScale(2.01f) == 3);
static_assert(PresetForScale(2.5f) == 4);
static_assert(PresetForScale(3.0f) == 4);

int main() {
    // Parity for PresetScale across valid and clamped indices.
    for (int p : {-5, -1, 0, 1, 2, 3, 4, 5, 99}) {
        assert(BbSettings::PresetScale(p) == static_cast<float>(PresetScale(p)));
    }

    // Runtime parity for NaN, +-Inf, 0, negative, boundaries, and mid-buckets.
    const float nan_q = std::numeric_limits<float>::quiet_NaN();
    const float nan_neg = -std::numeric_limits<float>::quiet_NaN();
    const float pos_inf = std::numeric_limits<float>::infinity();
    const float neg_inf = -std::numeric_limits<float>::infinity();

    struct Case { float scale; int expected; };
    const Case cases[] = {
        {nan_q, 0},
        {nan_neg, 0},
        {neg_inf, 0},
        {-1.0f, 0},
        {0.0f, 0},
        {0.5f, 0},
        {1.0f, 0},
        {1.01f, 0},
        {1.02f, 1},
        {1.25f, 1},
        {1.5f, 1},
        {1.51f, 1},
        {1.52f, 2},
        {1.6f, 2},
        {1.7f, 2},
        {1.71f, 2},
        {1.72f, 3},
        {1.85f, 3},
        {2.0f, 3},
        {2.01f, 3},
        {2.02f, 4},
        {2.5f, 4},
        {3.0f, 4},
        {4.5f, 4},
        {pos_inf, 4},
    };
    for (const auto& c : cases) {
        const int sr = PresetForScale(c.scale);
        const int bb = BbSettings::PresetForScale(c.scale);
        assert(sr == c.expected);
        assert(bb == c.expected);
        assert(sr == bb);
    }

    // ForPreset sanity via PresetScale.
    assert((ForPreset(0, {1920, 1080}) == Size{1920, 1080}));
    assert((ForPreset(1, {1920, 1080}) == Size{1280, 720}));
    assert((ForPreset(3, {1920, 1080}) == Size{960, 540}));
    assert((ForPreset(4, {1920, 1080}) == Size{640, 360}));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "preset_parity.cpp")
            Path(src).write_text(harness, encoding="utf-8")
            shim_inc = ["-Igpu/shim"]
            if not (ROOT / "gpu/shim/core/emulator_settings.h").is_file():
                core_dir = Path(tmp) / "core"
                core_dir.mkdir(parents=True, exist_ok=True)
                header = subprocess.check_output(
                    ["git", "show", "HEAD:gpu/shim/core/emulator_settings.h"],
                    cwd=ROOT,
                )
                (core_dir / "emulator_settings.h").write_bytes(header)
                shim_inc.append(f"-I{tmp}")
            # Test both shim-only include path (fallback) and shadps4 core include path.
            for mode, extra_inc in (
                ("shim_only", []),
                ("shadps4_core", ["-Igpu/shadps4"]),
            ):
                exe = os.path.join(tmp, f"preset_parity_{mode}")
                cmd = [
                    "g++",
                    "-std=c++23",
                    "-UNDEBUG",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    *shim_inc,
                    *extra_inc,
                    src,
                    "gpu/shim/bbport_settings.cpp",
                    "-o",
                    exe,
                ]
                comp = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
                self.assertEqual(comp.returncode, 0, msg=f"{mode}: {comp.stderr}")
                run = subprocess.run([exe], cwd=ROOT, capture_output=True, text=True, check=False)
                self.assertEqual(run.returncode, 0, msg=f"{mode}: {run.stderr}")

    # ------------------------------------------------------------------
    # Issue #998: unified FitRect/SafeArea, dead UiComposition::Scale, BbMovie::Display
    # ------------------------------------------------------------------

    def test_ui_composition_and_movie_dedup(self) -> None:
        ui_h = (
            ROOT / "gpu/shadps4/video_core/renderer_vulkan/ui_composition.h"
        ).read_text(encoding="utf-8")
        self.assertNotRegex(ui_h, r"\bScale\s*\(")
        self.assertIn("constexpr SafeRect FitRect(", ui_h)
        self.assertIn("constexpr SafeRect SafeArea(", ui_h)

        bbgpu_cpp = (ROOT / "gpu/shim/bbgpu.cpp").read_text(encoding="utf-8")
        self.assertIn("Vulkan::UiComposition::FitRect", bbgpu_cpp)
        self.assertIn("Vulkan::UiComposition::SafeArea", bbgpu_cpp)

        movie_cpp = (ROOT / "gpu/shim/bbport_movie.cpp").read_text(encoding="utf-8")
        self.assertEqual(
            movie_cpp.count("bbgpu_auto_render_size()"),
            1,
            "BbMovie::Display() should not redundantly call bbgpu_auto_render_size()",
        )

        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "test_ui_composition")
            comp = subprocess.run(
                [
                    "g++",
                    "-std=c++23",
                    "-UNDEBUG",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I.",
                    "tests/test_ui_composition.cpp",
                    "-o",
                    exe,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(comp.returncode, 0, msg=comp.stderr)
            run = subprocess.run([exe], cwd=ROOT, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, msg=run.stderr)


if __name__ == "__main__":
    unittest.main()
