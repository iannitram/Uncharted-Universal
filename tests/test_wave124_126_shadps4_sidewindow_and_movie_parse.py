# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Unit tests for tools/check_wave124_126_shadps4_sidewindow_and_movie_parse.py (24 tests, 0 skips).
# How it fits: Verifies Wave 124-126 auditor checks on the live repo, synthetic repos, negative mutations, and non-UTF-8 files.
# What to read next: tools/check_wave124_126_shadps4_sidewindow_and_movie_parse.py.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "check_wave124_126_shadps4_sidewindow_and_movie_parse.py"

spec = importlib.util.spec_from_file_location("check_wave124_126", TOOL_PATH)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def _clean_files() -> dict[str, str]:
    return {
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.h": (
            "struct SideReadbackPage { VAddr at; u64 tick; };\n"
            "u64 CollectPageSideCopies(std::span<const SideReadbackPage> pages) const;\n"
            "u64 FlushIfCurrentLandingTick(u64 max_tick);\n"
        ),
        "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": (
            "static bool IsRangeWithinArena(const Buffer* arena, VAddr addr, u64 length) {\n"
            "  return length <= arena->size_bytes - (addr - arena->cpu_addr);\n"
            "}\n"
            "static std::pair<VAddr, VAddr> ComputeSideReadbackWindow(const Buffer* arena, VAddr p, u64 l) {\n"
            "  constexpr u64 Window = 64_KB;\n"
            "  return {p, p + l};\n"
            "}\n"
            "u64 BufferCache::CollectPageSideCopies(std::span<const SideReadbackPage> pages) const { return 0; }\n"
            "u64 BufferCache::FlushIfCurrentLandingTick(u64 max_tick) {\n"
            "  if (clamped >= current_tick && current_tick != 0) { scheduler.Flush(); }\n"
            "  return clamped;\n"
            "}\n"
            "void f1() { if (!side_queue || length == 0) return; CollectPageSideCopies(p); FlushIfCurrentLandingTick(t); }\n"
            "void f2() { if (length == 0) return; CollectPageSideCopies(p); FlushIfCurrentLandingTick(t); }\n"
        ),
        "gpu/shim/bbport_render_size.h": (
            "enum class ParseMode { Extent, MovieBounds, RenderBounds, AlignedRender };\n"
            "constexpr std::uint32_t kMinMovieExtent = 64;\n"
            "case ParseMode::MovieBounds: break;\n"
        ),
        "gpu/shim/bbport_movie.cpp": (
            '#include "bbport_render_size.h"\n'
            "BbRenderSizeParse::ParseResolution(env, BbRenderSizeParse::ParseMode::MovieBounds, s.width, s.height);\n"
            "BbRenderSizeParse::ParseResolution(res, BbRenderSizeParse::ParseMode::RenderBounds, w, h);\n"
        ),
        "tests/test_movie_scaling.cpp": (
            '#include "bbport_render_size.h"\n'
            "void TestRenderSizeParsing() { ParseMode::MovieBounds; ParseMode::RenderBounds; }\n"
        ),
        mod.BLUEPRINT_REL: (
            "# Waves 122-126\n\n"
            "| Wave | Scope | Files | Change | Status |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n"
            "| 124 | BufferCache | `buffer_cache.cpp` | helpers | Complete |\n"
        ),
    }


def _make_repo(td: str, overrides: dict[str, str | bytes]) -> Path:
    root = Path(td)
    files = _clean_files()
    files.update({k: v for k, v in overrides.items() if isinstance(v, str)})
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    for rel, content in overrides.items():
        if isinstance(content, bytes):
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
    return root


class TestWave124126Auditor(unittest.TestCase):
    def _run_one(self, root: Path, name: str) -> dict[str, object]:
        return next(r for r in mod.run_audit(root) if r["name"] == name)

    def test_01_live_repo_strict_passes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--root", str(REPO_ROOT), "--strict"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("PASS (8/8 checks)", buf.getvalue())

    def test_02_synthetic_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = mod.run_audit(_make_repo(td, {}))
            self.assertEqual(len(res), 8)
            self.assertTrue(all(r["ok"] for r in res), res)

    def test_03_header_missing_side_readback_page_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.h"].replace("SideReadbackPage", "OldPage")
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.h": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_header")["ok"])

    def test_04_header_missing_collect_page_copies_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.h"].replace("CollectPageSideCopies", "OldCollect")
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.h": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_header")["ok"])

    def test_05_header_missing_flush_helper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.h"].replace("FlushIfCurrentLandingTick", "OldFlush")
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.h": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_header")["ok"])

    def test_06_cpp_missing_is_range_within_arena_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"].replace("IsRangeWithinArena", "BadCheck")
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_arena_and_window")["ok"])

    def test_07_cpp_missing_length_zero_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"].replace(
                "if (!side_queue || length == 0)", "if (!side_queue)"
            )
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_arena_and_window")["ok"])

    def test_08_cpp_duplicate_64kb_window_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"] + "\nconstexpr u64 Window = 64_KB;\n"
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_arena_and_window")["ok"])

    def test_09_cpp_missing_current_tick_nonzero_guard_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"].replace(" && current_tick != 0", "")
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_collect_and_flush")["ok"])

    def test_10_cpp_missing_collect_call_site_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"].replace(
                "void f2() { if (length == 0) return; CollectPageSideCopies(p); FlushIfCurrentLandingTick(t); }",
                "void f2() { if (length == 0) return; FlushIfCurrentLandingTick(t); }",
            )
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_collect_and_flush")["ok"])

    def test_11_cpp_missing_flush_call_site_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"].replace(
                "void f2() { if (length == 0) return; CollectPageSideCopies(p); FlushIfCurrentLandingTick(t); }",
                "void f2() { if (length == 0) return; CollectPageSideCopies(p); }",
            )
            root = _make_repo(td, {"gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp": txt})
            self.assertFalse(self._run_one(root, "buffer_cache_collect_and_flush")["ok"])

    def test_12_render_size_missing_movie_bounds_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_render_size.h": "enum class ParseMode { Extent };\n"})
            self.assertFalse(self._run_one(root, "render_size_movie_bounds")["ok"])

    def test_13_render_size_missing_min_movie_extent_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shim/bbport_render_size.h"].replace("kMinMovieExtent = 64", "kMinMovieExtent = 32")
            root = _make_repo(td, {"gpu/shim/bbport_render_size.h": txt})
            self.assertFalse(self._run_one(root, "render_size_movie_bounds")["ok"])

    def test_14_bbport_movie_sscanf_reintroduced_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shim/bbport_movie.cpp"] + '\nstd::sscanf(env, "%ux%u", &w, &h);\n'
            root = _make_repo(td, {"gpu/shim/bbport_movie.cpp": txt})
            self.assertFalse(self._run_one(root, "bbport_movie_no_sscanf")["ok"])

    def test_15_bbport_movie_missing_render_bounds_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            txt = _clean_files()["gpu/shim/bbport_movie.cpp"].replace("ParseMode::RenderBounds", "ParseMode::Extent")
            root = _make_repo(td, {"gpu/shim/bbport_movie.cpp": txt})
            self.assertFalse(self._run_one(root, "bbport_movie_no_sscanf")["ok"])

    def test_16_test_movie_scaling_missing_parse_test_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"tests/test_movie_scaling.cpp": "int main() { return 0; }\n"})
            self.assertFalse(self._run_one(root, "test_movie_scaling_parse")["ok"])

    def test_17_blueprint_oversized_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "a" * (mod.MAX_BLUEPRINT_BYTES + 1)})
            self.assertFalse(self._run_one(root, "blueprint_size")["ok"])

    def test_18_blueprint_horizontal_rule_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "# Title\n\n---\n\nText\n"})
            self.assertFalse(self._run_one(root, "blueprint_hygiene")["ok"])

    def test_19_blueprint_br_tag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "# Title\nLine1<br>Line2\n"})
            self.assertFalse(self._run_one(root, "blueprint_hygiene")["ok"])

    def test_20_blueprint_six_column_table_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "| 1 | 2 | 3 | 4 | 5 | 6 |\n"})
            self.assertFalse(self._run_one(root, "blueprint_hygiene")["ok"])

    def test_21_blueprint_sandbox_path_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "# Title\nSee /tmp/foo\n"})
            self.assertFalse(self._run_one(root, "blueprint_hygiene")["ok"])

    def test_22_blueprint_exact_limit_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "a" * mod.MAX_BLUEPRINT_BYTES})
            self.assertTrue(self._run_one(root, "blueprint_size")["ok"])

    def test_23_non_utf8_file_handled_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {"gpu/shim/bbport_movie.cpp": b"\xff\xfe\x00\x01"})
            r = self._run_one(root, "bbport_movie_no_sscanf")
            self.assertFalse(r["ok"])
            self.assertIn("read error", str(r["detail"]))

    def test_24_cli_json_and_strict_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _make_repo(td, {mod.BLUEPRINT_REL: "# Title\n---\n"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--repo-root", str(root), "--json", "--strict"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave"], "124-126")
            self.assertEqual(payload["passed"], 7)
            self.assertEqual(payload["total"], 8)


if __name__ == "__main__":
    unittest.main()
