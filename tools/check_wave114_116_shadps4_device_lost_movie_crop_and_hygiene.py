# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Strictly audits Waves 114-116 shadPS4 device-lost helpers, movie crop overflow guards, comment cleanup, and blueprint hygiene.
# How it fits: Verifies GPU/shim hardening and documentation discipline in Train 58 without spawning external tools.
# What to read next: tests/test_wave114_116_shadps4_device_lost_movie_crop_and_hygiene.py and docs/wave112-116-imported-bbcpu-x87-bbrecomp-elf64-and-shadps4-hardening.md.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

BLUEPRINT_REL = "docs/wave112-116-imported-bbcpu-x87-bbrecomp-elf64-and-shadps4-hardening.md"


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _check_buffer_cache_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp")
    needed = (
        "static inline void CheckVkDeviceLost(vk::Device device, vk::Result result)",
        "static inline vk::Result WaitFenceOrDeviceLost(vk::Device device, vk::Fence fence, u64 timeout_ns)",
        "CheckVkDeviceLost(device, submit_result);",
        "WaitFenceOrDeviceLost(device, *fence, 20'000'000ull);",
        "WaitFenceOrDeviceLost(device, *fence, UINT64_MAX);",
        "CheckVkDeviceLost(instance.GetDevice(), submit_result);",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"buffer_cache.cpp missing device-lost helper definitions or call sites: {missing}"
    return True, "buffer_cache.cpp consolidates device-lost checks and fence waits"


def _check_bbport_movie_helpers(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_movie.h")
    needed = (
        "constexpr std::uint32_t MacroblockAlignedExtent(std::uint32_t active_extent)",
        "constexpr float ActiveUvSpan(std::uint32_t active_extent, std::uint32_t coded_extent)",
        "constexpr std::uint32_t FrameCropOffset(",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"bbport_movie.h missing constexpr movie crop helpers: {missing}"
    return True, "bbport_movie.h defines MacroblockAlignedExtent, ActiveUvSpan, and FrameCropOffset"


def _check_movie_overflow_guard(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_movie.h")
    if "active_extent > 0xFFFFFFF0u ? 0xFFFFFFF0u" not in text:
        return False, "bbport_movie.h missing Carbon uint32_t overflow guard in MacroblockAlignedExtent"
    return True, "MacroblockAlignedExtent clamps values above 0xFFFFFFF0u instead of wrapping to 0"


def _check_bbport_movie_cpp_usage(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_movie.cpp")
    if "MacroblockAlignedExtent(1080u)" not in text:
        return False, "bbport_movie.cpp does not compute coded 1080p height via MacroblockAlignedExtent(1080u)"
    if "* 1088.0f / 1080.0f" in text:
        return False, "bbport_movie.cpp still embeds magic 1088.0f literal"
    return True, "bbport_movie.cpp uses MacroblockAlignedExtent(1080u)"


def _check_movie_scaling_tests(root: Path) -> tuple[bool, str]:
    text = _read(root, "tests/test_movie_scaling.cpp")
    needed = (
        "BbMovie::MacroblockAlignedExtent(1080) == 1088",
        "BbMovie::MacroblockAlignedExtent(0xFFFFFFF0u) == 0xFFFFFFF0u",
        "BbMovie::MacroblockAlignedExtent(0xFFFFFFF8u) == 0xFFFFFFF0u",
        "BbMovie::MacroblockAlignedExtent(0xFFFFFFFFu) == 0xFFFFFFF0u",
        "BbMovie::ActiveUvSpan(1080, BbMovie::MacroblockAlignedExtent(1080))",
    )
    missing = [s for s in needed if s not in text]
    if missing:
        return False, f"test_movie_scaling.cpp missing assertions: {missing}"
    return True, "test_movie_scaling.cpp covers macroblock alignment, overflow bounds, and active UV span"


def _check_upscaler_comment_cleanup(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.h")
    if "guest HDR scene color" not in text:
        return False, "vk_temporal_upscaler.h missing title-neutral guest HDR scene color comment"
    if "of Bloodborne's HDR" in text:
        return False, "vk_temporal_upscaler.h still contains stale Bloodborne HDR phrasing"
    return True, "vk_temporal_upscaler.h uses title-neutral guest HDR scene color phrasing"


def _check_overlay_comment_cleanup(root: Path) -> tuple[bool, str]:
    text = _read(root, "gpu/shim/bbport_overlay.cpp")
    if "crates/core/src/patches.rs" not in text or "crates/core/src/cheats.rs" not in text:
        return False, "bbport_overlay.cpp missing crates/core/src/{patches,cheats}.rs comment"
    if "scripts/patches.py" in text:
        return False, "bbport_overlay.cpp still references removed scripts/patches.py"
    return True, "bbport_overlay.cpp references crates/core/src/patches.rs and cheats.rs"


def _check_gpu_vendor_and_triage(root: Path) -> tuple[bool, str]:
    vendor = _read(root, "gpu/VENDOR.txt")
    triage = _read(root, "docs/shadps4-triage.md")
    for token in ("CheckVkDeviceLost", "MacroblockAlignedExtent", "vk_temporal_upscaler.h"):
        if token not in vendor:
            return False, f"gpu/VENDOR.txt missing provenance token: {token}"
        if token not in triage:
            return False, f"docs/shadps4-triage.md missing triage token: {token}"
    return True, "gpu/VENDOR.txt and docs/shadps4-triage.md are synced"


def _check_blueprint_doc_hygiene(root: Path) -> tuple[bool, str]:
    p = root / BLUEPRINT_REL
    raw = p.read_bytes()
    if len(raw) > 4400:
        return False, f"{BLUEPRINT_REL} exceeds 4,400 bytes ({len(raw)})"
    text = raw.decode("utf-8")
    if "<br>" in text.lower():
        return False, f"{BLUEPRINT_REL} contains forbidden <br> tag"
    for line in text.splitlines():
        if line.strip() == "---":
            return False, f"{BLUEPRINT_REL} contains forbidden horizontal rule ---"
        if line.startswith("|") and line.endswith("|"):
            cols = len(line.strip("|").split("|"))
            if cols > 5:
                return False, f"{BLUEPRINT_REL} has Markdown table with {cols} > 5 columns"
    for token in ("Wave 112", "Wave 113", "Catch 1", "Catch 2", "Catch 3"):
        if token not in text:
            return False, f"{BLUEPRINT_REL} missing required section token: {token}"
    return True, f"{BLUEPRINT_REL} passes size ({len(raw)}B), table, and hygiene checks"


CHECKS: list[tuple[str, Callable[[Path], tuple[bool, str]]]] = [
    ("buffer_cache_device_lost_helpers", _check_buffer_cache_helpers),
    ("bbport_movie_constexpr_helpers", _check_bbport_movie_helpers),
    ("bbport_movie_overflow_guard", _check_movie_overflow_guard),
    ("bbport_movie_cpp_usage", _check_bbport_movie_cpp_usage),
    ("movie_scaling_tests", _check_movie_scaling_tests),
    ("upscaler_comment_cleanup", _check_upscaler_comment_cleanup),
    ("overlay_comment_cleanup", _check_overlay_comment_cleanup),
    ("gpu_vendor_and_triage_sync", _check_gpu_vendor_and_triage),
    ("blueprint_doc_hygiene", _check_blueprint_doc_hygiene),
]


def run_audit(root: Path) -> dict[str, object]:
    results = []
    passed = 0
    for name, fn in CHECKS:
        try:
            ok, detail = fn(root)
        except OSError as exc:
            ok, detail = False, f"missing/unreadable file: {exc}"
        if ok:
            passed += 1
        results.append({"name": name, "passed": ok, "detail": detail})
    return {
        "suite": "wave114-116",
        "passed": passed,
        "total": len(CHECKS),
        "clean": passed == len(CHECKS),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 114-116 shadPS4 device-lost, movie crop, and hygiene.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["clean"] else "FAIL"
        print(f"[wave114-116] {status} ({report['passed']}/{report['total']} checks)")
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  - FAIL {item['name']}: {item['detail']}")

    if args.strict and not report["clean"]:
        return 1
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
