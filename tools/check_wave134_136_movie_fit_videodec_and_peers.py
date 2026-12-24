# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 134-136 movie fit rect, videodec2, PEERS.md, and blueprint hygiene.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave132-136-imported-bbcpu-f16c-bbrecomp-rip-movie-fit-and-peers.md.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    movie_h = _read_text(root / "gpu/shim/bbport_movie.h")
    _check(checks, "movie_h_exists", movie_h is not None, "gpu/shim/bbport_movie.h")
    if movie_h is not None:
        _check(checks, "movie_h_struct", "struct MovieFitRect" in movie_h, "MovieFitRect struct")
        _check(checks, "movie_h_align_even", "constexpr std::uint32_t AlignEvenExtent(" in movie_h, "AlignEvenExtent constexpr")
        _check(checks, "movie_h_compute_fit", "constexpr MovieFitRect ComputeMovieFitRect(" in movie_h, "ComputeMovieFitRect constexpr")
        _check(checks, "movie_h_zero_guard", "return {0u, 0u, 0u, 0u};" in movie_h, "zero-dimension guard")

    movie_cpp = _read_text(root / "gpu/shim/bbport_movie.cpp")
    _check(checks, "movie_cpp_exists", movie_cpp is not None, "gpu/shim/bbport_movie.cpp")
    if movie_cpp is not None:
        _check(checks, "movie_cpp_align_even", "AlignEvenExtent(w), AlignEvenExtent(h)" in movie_cpp, "GameResolution uses AlignEvenExtent")
        _check(checks, "movie_cpp_compute_fit", "ComputeMovieFitRect(display_w, display_h, frame_w, frame_h)" in movie_cpp, "NeedsCpuScale uses ComputeMovieFitRect")
        _check(checks, "movie_cpp_tolerance", "diff * 100 <= std::min(lhs, rhs)" in movie_cpp, "1% native-aspect tolerance preserved")

    videodec = _read_text(root / "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp")
    _check(checks, "videodec_exists", videodec is not None, "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp")
    if videodec is not None:
        _check(checks, "videodec_uses_compute_fit", "BbMovie::ComputeMovieFitRect(" in videodec, "reuses ComputeMovieFitRect")
        _check(
            checks,
            "videodec_zero_guard",
            "if (frame.width <= 0 || frame.height <= 0)" in videodec
            and "if (fit.width == 0u || fit.height == 0u)" in videodec,
            "signed AVFrame + zero-extent guard before sws_scale",
        )

    gpu_vendor = _read_text(root / "gpu/VENDOR.txt")
    _check(checks, "gpu_vendor_wave134", gpu_vendor is not None and "ComputeMovieFitRect" in gpu_vendor and "Wave 134" in gpu_vendor, "gpu/VENDOR.txt Wave 134")

    triage = _read_text(root / "docs/shadps4-triage.md")
    _check(checks, "triage_wave134", triage is not None and "ComputeMovieFitRect" in triage and "Wave 134" in triage, "docs/shadps4-triage.md Wave 134")

    movie_test = _read_text(root / "tests/test_movie_scaling.cpp")
    _check(
        checks,
        "movie_test_wave134",
        movie_test is not None and "BbMovie::ComputeMovieFitRect(" in movie_test and "BbMovie::AlignEvenExtent(" in movie_test,
        "tests/test_movie_scaling.cpp covers ComputeMovieFitRect and AlignEvenExtent",
    )

    peers = _read_text(root / "PEERS.md")
    _check(checks, "peers_exists", peers is not None, "PEERS.md")
    if peers is not None:
        _check(checks, "peers_lumen_emu", "peer: gs-soft-it/lumen-emu" in peers and "6127cba8" in peers, "lumen-emu peer entry")
        _check(checks, "peers_issue_140", "**#140," in peers and "0cdde58e4" in peers, "#140 VRAM & buffer-arena note")
        _check(checks, "peers_issue_430", "**#430," in peers and "e8d4a6b" in peers, "#430 U2 Chapter 22 probation")
        _check(
            checks,
            "peers_legacy_wave80",
            "Wozzardman/shadp2p" in peers
            and "IFreemz/shadPS4-Bloodborne-DLSS-FSR" in peers
            and "(#427, #450 — imported and closed)" in peers
            and "(#427, partial)" not in peers,
            "legacy Wave 80 PEERS.md invariants intact",
        )

    bp_path = root / "docs/wave132-136-imported-bbcpu-f16c-bbrecomp-rip-movie-fit-and-peers.md"
    bp_bytes = bp_path.read_bytes() if bp_path.is_file() else None
    _check(checks, "blueprint_exists", bp_bytes is not None, "docs/wave132-136-imported-bbcpu-f16c-bbrecomp-rip-movie-fit-and-peers.md")
    if bp_bytes is not None:
        try:
            bp_text = bp_bytes.decode("utf-8")
            valid_utf8 = True
        except UnicodeDecodeError:
            bp_text = ""
            valid_utf8 = False
        _check(checks, "blueprint_size", valid_utf8 and 0 < len(bp_bytes) <= 4400, f"{len(bp_bytes)} bytes <= 4400")
        _check(checks, "blueprint_no_hr", valid_utf8 and all(line.strip() != "---" for line in bp_text.splitlines()), "no horizontal rules")
        _check(checks, "blueprint_no_br", valid_utf8 and "<br" not in bp_text.lower(), "no <br> tags")
        _check(checks, "blueprint_no_sandbox_paths", valid_utf8 and "/working_dir/" not in bp_text and "/tmp/" not in bp_text, "no sandbox paths")
        max_cols = 0
        for line in bp_text.splitlines():
            s = line.strip()
            if s.startswith("|") and s.endswith("|"):
                cols = len([c for c in s.strip("|").split("|")])
                if cols > max_cols:
                    max_cols = cols
        _check(checks, "blueprint_table_cols", valid_utf8 and max_cols <= 5, f"max table columns {max_cols} <= 5")

    failed = [c for c in checks if not c["ok"]]
    return {
        "ok": len(failed) == 0,
        "strict": strict,
        "total": len(checks),
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 134-136 movie fit, videodec2, PEERS.md, and blueprint.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    result = audit(args.root, strict=args.strict)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in result["checks"]:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"[{status}] {item['id']}: {item['detail']}")
        print(f"Summary: {result['passed']}/{result['total']} checks passed")
    return 0 if (result["ok"] or not args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
