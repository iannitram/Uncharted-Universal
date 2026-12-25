# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 144-146 GPU env int parsing, 64-bit flip pacing, BufferCache deferred range predicate, and blueprint hygiene.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave142-146-imported-bbcpu-tsc-flags-bbrecomp-tsv-and-gpu-pacing.md.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BLUEPRINT_REL = "docs/wave142-146-imported-bbcpu-tsc-flags-bbrecomp-tsv-and-gpu-pacing.md"
MAX_BLUEPRINT_BYTES = 4400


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

    threads_h = _read_text(root / "gpu/shim/bbport_threads.h")
    _check(checks, "threads_h_exists", threads_h is not None, "gpu/shim/bbport_threads.h")
    if threads_h is not None:
        _check(
            checks,
            "threads_h_parse_env_int",
            "inline int ParseEnvIntBounded(" in threads_h
            and "std::strtol(p, &end, 10)" in threads_h
            and "if (min_val > max_val)" in threads_h
            and "std::atoi" not in threads_h.split("inline int EnvSpinMicros", 1)[1],
            "ParseEnvIntBounded with strtol, inverted-bounds guard, and no std::atoi in EnvSpinMicros",
        )

    copy_cpp = _read_text(root / "gpu/shim/bbport_copy.cpp")
    _check(checks, "copy_cpp_exists", copy_cpp is not None, "gpu/shim/bbport_copy.cpp")
    if copy_cpp is not None:
        _check(
            checks,
            "copy_cpp_uses_parse_env_int",
            "BbThreads::ParseEnvIntBounded(env, 0, 16, static_cast<int>(count))" in copy_cpp
            and "std::atoi" not in copy_cpp,
            "bbport_copy.cpp uses BbThreads::ParseEnvIntBounded without std::atoi",
        )

    pacing_h = _read_text(root / "gpu/shim/bbport_video_pacing.h")
    _check(checks, "pacing_h_exists", pacing_h is not None, "gpu/shim/bbport_video_pacing.h")
    if pacing_h is not None:
        _check(
            checks,
            "pacing_h_u64_divisor",
            "static_cast<std::uint64_t>(flip_rate) + 1ULL" in pacing_h
            and "(static_cast<std::uint64_t>(vblank_hz) * ps4_divisor + 30ULL) / 60ULL" in pacing_h
            and "0xffff'ffffULL" in pacing_h,
            "FlipVblankDivisor uses 64-bit arithmetic clamped to uint32_t",
        )

    bc_h = _read_text(root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.h")
    _check(
        checks,
        "buffer_cache_h_declares_defer_pred",
        bc_h is not None and "bool IsValidDeferredCopyRange(VAddr addr, u64 size) const;" in bc_h,
        "buffer_cache.h declares IsValidDeferredCopyRange",
    )

    bc_cpp = _read_text(root / "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp")
    _check(checks, "buffer_cache_cpp_exists", bc_cpp is not None, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp")
    if bc_cpp is not None:
        _check(
            checks,
            "buffer_cache_cpp_defer_pred_routed",
            "bool BufferCache::IsValidDeferredCopyRange(VAddr addr, u64 size) const" in bc_cpp
            and bc_cpp.count("IsValidDeferredCopyRange(") >= 6,
            "buffer_cache.cpp defines and routes CanDeferGuestCopy, DeferGuestCopy, and DeferGuestCopyBatch",
        )
        _check(
            checks,
            "buffer_cache_cpp_reclaim_age_parsed",
            'BbThreads::ParseEnvIntBounded(std::getenv("BB_ARENA_RECLAIM_AGE_S")' in bc_cpp
            and "std::atoi(env)" not in bc_cpp,
            "buffer_cache.cpp uses BbThreads::ParseEnvIntBounded for BB_ARENA_RECLAIM_AGE_S",
        )

    wait_test = _read_text(root / "tests/test_wait_backoff.cpp")
    _check(
        checks,
        "test_wait_backoff_wave144",
        wait_test is not None and "BbThreads::ParseEnvIntBounded(" in wait_test,
        "tests/test_wait_backoff.cpp exercises ParseEnvIntBounded",
    )

    pacing_test = _read_text(root / "tests/test_video_pacing.cpp")
    _check(
        checks,
        "test_video_pacing_wave144",
        pacing_test is not None and "FlipVblankDivisor(60, INT_MAX)" in pacing_test,
        "tests/test_video_pacing.cpp exercises INT_MAX and 64-bit FlipVblankDivisor",
    )

    gpu_vendor = _read_text(root / "gpu/VENDOR.txt")
    _check(
        checks,
        "gpu_vendor_wave144",
        gpu_vendor is not None and "Wave 144" in gpu_vendor and "IsValidDeferredCopyRange" in gpu_vendor,
        "gpu/VENDOR.txt Wave 144",
    )

    triage = _read_text(root / "docs/shadps4-triage.md")
    _check(
        checks,
        "triage_wave144",
        triage is not None and "Wave 144" in triage and "IsValidDeferredCopyRange" in triage,
        "docs/shadps4-triage.md Wave 144",
    )

    peers = _read_text(root / "PEERS.md")
    _check(
        checks,
        "peers_wave144",
        peers is not None and "Wave 144" in peers and "ParseEnvIntBounded" in peers,
        "PEERS.md Wave 144",
    )

    bp_path = root / BLUEPRINT_REL
    bp_bytes = bp_path.read_bytes() if bp_path.is_file() else None
    _check(checks, "blueprint_exists", bp_bytes is not None, BLUEPRINT_REL)
    if bp_bytes is not None:
        try:
            bp_text = bp_bytes.decode("utf-8")
            valid_utf8 = True
        except UnicodeDecodeError:
            bp_text = ""
            valid_utf8 = False
        _check(checks, "blueprint_size", valid_utf8 and 0 < len(bp_bytes) <= MAX_BLUEPRINT_BYTES, f"{len(bp_bytes)} <= {MAX_BLUEPRINT_BYTES}")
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
    parser = argparse.ArgumentParser(description="Audit Waves 144-146 GPU pacing/env/BufferCache and blueprint.")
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
