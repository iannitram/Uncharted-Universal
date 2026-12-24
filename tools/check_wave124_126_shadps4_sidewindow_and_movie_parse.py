# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 124-126 BufferCache side-readback helpers, canonical movie size parsing, and blueprint hygiene.
# How it fits: Verifies GPU/shim deduplication, overflow guards, zero std::sscanf in bbport_movie.cpp, and doc limits without external tools.
# What to read next: tests/test_wave124_126_shadps4_sidewindow_and_movie_parse.py and docs/wave122-126-imported-rc-sem-ehframe-buffercache-and-movie-parse.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

BLUEPRINT_REL = "docs/wave122-126-imported-rc-sem-ehframe-buffercache-and-movie-parse.md"
MAX_BLUEPRINT_BYTES = 4400


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_buffer_cache_header(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.h")
    needed = (
        "struct SideReadbackPage",
        "CollectPageSideCopies(",
        "FlushIfCurrentLandingTick(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"buffer_cache.h missing Wave 124 declarations: {missing}"
    return True, "buffer_cache.h declares SideReadbackPage, CollectPageSideCopies, and FlushIfCurrentLandingTick"


def _check_buffer_cache_arena_and_window(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp")
    needed = (
        "static bool IsRangeWithinArena(",
        "length <= arena->size_bytes - (addr - arena->cpu_addr)",
        "static std::pair<VAddr, VAddr> ComputeSideReadbackWindow(",
        "if (!side_queue || length == 0)",
        "if (length == 0)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"buffer_cache.cpp missing arena/window/length-0 guards: {missing}"
    if text.count("constexpr u64 Window = 64_KB;") != 1:
        return False, "buffer_cache.cpp should define constexpr u64 Window = 64_KB exactly once (in ComputeSideReadbackWindow)"
    return True, "buffer_cache.cpp centralizes overflow-safe arena containment and 64 KiB readback window"


def _check_buffer_cache_collect_and_flush(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp")
    needed = (
        "u64 BufferCache::CollectPageSideCopies(",
        "u64 BufferCache::FlushIfCurrentLandingTick(u64 max_tick)",
        "if (clamped >= current_tick && current_tick != 0)",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"buffer_cache.cpp missing CollectPageSideCopies or FlushIfCurrentLandingTick: {missing}"
    if text.count("CollectPageSideCopies(") < 3 or text.count("FlushIfCurrentLandingTick(") < 3:
        return False, "buffer_cache.cpp does not route both readback/landing call sites through shared helpers"
    return True, "buffer_cache.cpp routes side copies and landing flushes through shared helpers"


def _check_render_size_movie_bounds(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_render_size.h")
    needed = (
        "MovieBounds,",
        "constexpr std::uint32_t kMinMovieExtent = 64;",
        "case ParseMode::MovieBounds:",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbport_render_size.h missing MovieBounds support: {missing}"
    return True, "bbport_render_size.h defines ParseMode::MovieBounds and kMinMovieExtent = 64"


def _check_bbport_movie_no_sscanf(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_movie.cpp")
    if "std::sscanf" in text or "sscanf(" in text:
        return False, "bbport_movie.cpp still calls sscanf instead of BbRenderSizeParse::ParseResolution"
    needed = (
        '#include "bbport_render_size.h"',
        "BbRenderSizeParse::ParseResolution(",
        "BbRenderSizeParse::ParseMode::MovieBounds",
        "BbRenderSizeParse::ParseMode::RenderBounds",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbport_movie.cpp missing canonical resolution parser usage: {missing}"
    return True, "bbport_movie.cpp parses BB_MOVIE_SIZE and BB_GAME_RES with BbRenderSizeParse::ParseResolution"


def _check_test_movie_scaling_parse(root: Path) -> tuple[bool, str]:
    text = _read(root, "tests/test_movie_scaling.cpp")
    needed = (
        '#include "bbport_render_size.h"',
        "void TestRenderSizeParsing()",
        "ParseMode::MovieBounds",
        "ParseMode::RenderBounds",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"test_movie_scaling.cpp missing Wave 125 parse tests: {missing}"
    return True, "test_movie_scaling.cpp exercises MovieBounds and RenderBounds parsing"


def _check_blueprint_size(root: Path) -> tuple[bool, str]:
    raw = (root / BLUEPRINT_REL).read_bytes()
    if len(raw) > MAX_BLUEPRINT_BYTES:
        return False, f"{BLUEPRINT_REL} exceeds {MAX_BLUEPRINT_BYTES} bytes ({len(raw)})"
    return True, f"{BLUEPRINT_REL} is {len(raw)} bytes (<= {MAX_BLUEPRINT_BYTES})"


def _check_blueprint_hygiene(root: Path) -> tuple[bool, str]:
    text = _read(root, BLUEPRINT_REL)
    if "<br>" in text.lower() or "<br/>" in text.lower() or "<br />" in text.lower():
        return False, f"{BLUEPRINT_REL} contains forbidden <br> tag"
    if "/working_dir/" in text or "/tmp/" in text:
        return False, f"{BLUEPRINT_REL} contains forbidden local sandbox path"
    for idx, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped == "---" or (set(stripped) == {"-"} and len(stripped) >= 3):
            return False, f"{BLUEPRINT_REL}:{idx} contains forbidden horizontal rule"
        if stripped.startswith("|") and stripped.endswith("|"):
            cols = [c for c in stripped.split("|")[1:-1]]
            if len(cols) > 5:
                return False, f"{BLUEPRINT_REL}:{idx} has Markdown table with {len(cols)} columns (> 5)"
    return True, f"{BLUEPRINT_REL} passes Markdown hygiene checks"


CHECKS: tuple[tuple[str, Callable[[Path], tuple[bool, str]]], ...] = (
    ("buffer_cache_header", _check_buffer_cache_header),
    ("buffer_cache_arena_and_window", _check_buffer_cache_arena_and_window),
    ("buffer_cache_collect_and_flush", _check_buffer_cache_collect_and_flush),
    ("render_size_movie_bounds", _check_render_size_movie_bounds),
    ("bbport_movie_no_sscanf", _check_bbport_movie_no_sscanf),
    ("test_movie_scaling_parse", _check_test_movie_scaling_parse),
    ("blueprint_size", _check_blueprint_size),
    ("blueprint_hygiene", _check_blueprint_hygiene),
)


def run_audit(root: Path) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except (OSError, UnicodeDecodeError) as exc:
            ok, detail = False, f"read error: {exc}"
        results.append({"name": name, "ok": ok, "detail": detail})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 124-126 BufferCache helpers, movie parsing, and blueprint hygiene.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any check fails.")
    args = parser.parse_args(argv)

    results = run_audit(args.root)
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    if args.json:
        print(json.dumps({"wave": "124-126", "passed": passed, "total": total, "checks": results}, indent=2))
    else:
        status = "PASS" if passed == total else "FAIL"
        print(f"[wave124-126] {status} ({passed}/{total} checks)")
        for r in results:
            if not r["ok"]:
                print(f"  FAIL {r['name']}: {r['detail']}")
    return 1 if (args.strict and passed != total) else 0


if __name__ == "__main__":
    sys.exit(main())
