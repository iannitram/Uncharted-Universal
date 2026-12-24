# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Runs 24 unit tests against check_wave114_116_shadps4_device_lost_movie_crop_and_hygiene.py.
# How it fits: Verifies live Train 58 repo state, synthetic negative mutations for every check, and CLI flags (--strict, --json).
# What to read next: tools/check_wave114_116_shadps4_device_lost_movie_crop_and_hygiene.py and docs/wave112-116-imported-bbcpu-x87-bbrecomp-elf64-and-shadps4-hardening.md.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_wave114_116_shadps4_device_lost_movie_crop_and_hygiene.py"


def _load_auditor():
    spec = importlib.util.spec_from_file_location("check_wave114_116", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDITOR = _load_auditor()

BLUEPRINT = AUDITOR.BLUEPRINT_REL

VALID_FILES = {
    "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
        "static inline void CheckVkDeviceLost(vk::Device device, vk::Result result) {}\n"
        "static inline vk::Result WaitFenceOrDeviceLost(vk::Device device, vk::Fence fence, u64 timeout_ns) {}\n"
        "CheckVkDeviceLost(device, submit_result);\n"
        "WaitFenceOrDeviceLost(device, *fence, 20'000'000ull);\n"
        "WaitFenceOrDeviceLost(device, *fence, UINT64_MAX);\n"
        "CheckVkDeviceLost(instance.GetDevice(), submit_result);\n"
    ),
    "gpu/shim/bbport_movie.h": (
        "constexpr std::uint32_t MacroblockAlignedExtent(std::uint32_t active_extent) {\n"
        "    return active_extent == 0u ? 0u : (active_extent > 0xFFFFFFF0u ? 0xFFFFFFF0u : ((active_extent + 15u) & ~15u));\n"
        "}\n"
        "constexpr float ActiveUvSpan(std::uint32_t active_extent, std::uint32_t coded_extent) { return 1.0f; }\n"
        "constexpr std::uint32_t FrameCropOffset(std::uint32_t coded, std::uint32_t active) { return 0u; }\n"
    ),
    "gpu/shim/bbport_movie.cpp": "constexpr float kCoded = static_cast<float>(MacroblockAlignedExtent(1080u));\n",
    "tests/test_movie_scaling.cpp": (
        "assert(BbMovie::MacroblockAlignedExtent(1080) == 1088);\n"
        "assert(BbMovie::MacroblockAlignedExtent(0xFFFFFFF0u) == 0xFFFFFFF0u);\n"
        "assert(BbMovie::MacroblockAlignedExtent(0xFFFFFFF8u) == 0xFFFFFFF0u);\n"
        "assert(BbMovie::MacroblockAlignedExtent(0xFFFFFFFFu) == 0xFFFFFFF0u);\n"
        "assert(BbMovie::ActiveUvSpan(1080, BbMovie::MacroblockAlignedExtent(1080)) > 0.0f);\n"
    ),
    "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.h": "// temporal upscaling of the guest HDR scene color\n",
    "gpu/shim/bbport_overlay.cpp": "// crates/core/src/patches.rs and crates/core/src/cheats.rs\n",
    "gpu/VENDOR.txt": "CheckVkDeviceLost MacroblockAlignedExtent vk_temporal_upscaler.h\n",
    "docs/shadps4-triage.md": "CheckVkDeviceLost MacroblockAlignedExtent vk_temporal_upscaler.h\n",
    BLUEPRINT: (
        "# Waves 112-116\n"
        "| Wave | Scope | Main |\n"
        "| :--- | :--- | :--- |\n"
        "| 112 | bbcpu | x87 |\n"
        "Wave 112 and Wave 113 and Catch 1 and Catch 2 and Catch 3.\n"
    ),
}


def _make_repo(tmpdir: str, overrides: dict[str, str] | None = None, drop: set[str] | None = None) -> Path:
    root = Path(tmpdir)
    data = dict(VALID_FILES)
    if overrides:
        data.update(overrides)
    for rel, content in data.items():
        if drop and rel in drop:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


class Wave114To116AuditorTests(unittest.TestCase):
    def test_01_live_repo_passes_strict(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--strict"])
        self.assertEqual(rc, 0)
        self.assertIn("PASS (9/9 checks)", buf.getvalue())

    def test_02_live_repo_json_clean(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = AUDITOR.main(["--root", str(ROOT), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["clean"])
        self.assertEqual(payload["passed"], 9)
        self.assertEqual(payload["total"], 9)

    def test_03_synthetic_valid_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            self.assertTrue(AUDITOR.run_audit(_make_repo(td))["clean"])

    def test_04_buffer_cache_missing_check_helper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": "void f() {}\n"})
            self.assertFalse(AUDITOR._check_buffer_cache_helpers(root)[0])

    def test_05_buffer_cache_missing_wait_slice_call_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": VALID_FILES["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"].replace("20'000'000ull", "0")})
            self.assertFalse(AUDITOR._check_buffer_cache_helpers(root)[0])

    def test_06_bbport_movie_h_missing_active_uv_span_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_movie.h": VALID_FILES["gpu/shim/bbport_movie.h"].replace("ActiveUvSpan", "Removed")})
            self.assertFalse(AUDITOR._check_bbport_movie_helpers(root)[0])

    def test_07_bbport_movie_h_missing_overflow_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_movie.h": VALID_FILES["gpu/shim/bbport_movie.h"].replace("active_extent > 0xFFFFFFF0u ? 0xFFFFFFF0u", "0u")})
            self.assertFalse(AUDITOR._check_movie_overflow_guard(root)[0])

    def test_08_bbport_movie_cpp_missing_macroblock_call_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_movie.cpp": "float h = 1088.0f;\n"})
            self.assertFalse(AUDITOR._check_bbport_movie_cpp_usage(root)[0])

    def test_09_bbport_movie_cpp_magic_1088_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_movie.cpp": VALID_FILES["gpu/shim/bbport_movie.cpp"] + "float h = x * 1088.0f / 1080.0f;\n"})
            self.assertFalse(AUDITOR._check_bbport_movie_cpp_usage(root)[0])

    def test_10_movie_scaling_missing_overflow_assertion_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"tests/test_movie_scaling.cpp": VALID_FILES["tests/test_movie_scaling.cpp"].replace("0xFFFFFFF8u", "1")})
            self.assertFalse(AUDITOR._check_movie_scaling_tests(root)[0])

    def test_11_movie_scaling_missing_uv_span_assertion_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"tests/test_movie_scaling.cpp": VALID_FILES["tests/test_movie_scaling.cpp"].replace("ActiveUvSpan", "Other")})
            self.assertFalse(AUDITOR._check_movie_scaling_tests(root)[0])

    def test_12_upscaler_missing_guest_hdr_comment_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.h": "// empty\n"})
            self.assertFalse(AUDITOR._check_upscaler_comment_cleanup(root)[0])

    def test_13_upscaler_stale_bloodborne_comment_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.h": "// guest HDR scene color of Bloodborne's HDR\n"})
            self.assertFalse(AUDITOR._check_upscaler_comment_cleanup(root)[0])

    def test_14_overlay_missing_rust_paths_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_overlay.cpp": "// clean\n"})
            self.assertFalse(AUDITOR._check_overlay_comment_cleanup(root)[0])

    def test_15_overlay_stale_patches_py_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_overlay.cpp": VALID_FILES["gpu/shim/bbport_overlay.cpp"] + "// scripts/patches.py\n"})
            self.assertFalse(AUDITOR._check_overlay_comment_cleanup(root)[0])

    def test_16_gpu_vendor_missing_token_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/VENDOR.txt": "CheckVkDeviceLost MacroblockAlignedExtent\n"})
            self.assertFalse(AUDITOR._check_gpu_vendor_and_triage(root)[0])

    def test_17_shadps4_triage_missing_token_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"docs/shadps4-triage.md": "CheckVkDeviceLost vk_temporal_upscaler.h\n"})
            self.assertFalse(AUDITOR._check_gpu_vendor_and_triage(root)[0])

    def test_18_blueprint_oversize_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {BLUEPRINT: VALID_FILES[BLUEPRINT] + ("x" * 4500)})
            self.assertFalse(AUDITOR._check_blueprint_doc_hygiene(root)[0])

    def test_19_blueprint_br_tag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {BLUEPRINT: VALID_FILES[BLUEPRINT] + "\nline<br>break\n"})
            self.assertFalse(AUDITOR._check_blueprint_doc_hygiene(root)[0])

    def test_20_blueprint_horizontal_rule_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {BLUEPRINT: VALID_FILES[BLUEPRINT] + "\n---\n"})
            self.assertFalse(AUDITOR._check_blueprint_doc_hygiene(root)[0])

    def test_21_blueprint_six_column_table_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {BLUEPRINT: VALID_FILES[BLUEPRINT] + "\n| a | b | c | d | e | f |\n"})
            self.assertFalse(AUDITOR._check_blueprint_doc_hygiene(root)[0])

    def test_22_blueprint_missing_catch_section_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {BLUEPRINT: VALID_FILES[BLUEPRINT].replace("Catch 3", "Other")})
            self.assertFalse(AUDITOR._check_blueprint_doc_hygiene(root)[0])

    def test_23_missing_file_strict_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={"gpu/shim/bbport_movie.h"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("FAIL", buf.getvalue())

    def test_24_missing_file_json_cli_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, drop={BLUEPRINT})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = AUDITOR.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["clean"])


if __name__ == "__main__":
    unittest.main()
