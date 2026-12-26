# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 174-176 GPU unsigned MiB/KiB and thread-count env hardening and provenance.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; pure Python stdlib only.
# What to read next: docs/wave172-176-imported-bbcpu-watch-bbrecomp-hex-and-gpu-env-mib.md.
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

    threads_h = _read_text(root / "gpu/shim/bbport_threads.h")
    _check(checks, "threads_h_exists", threads_h is not None, "gpu/shim/bbport_threads.h")
    if threads_h is not None:
        _check(
            checks,
            "threads_h_limits_include",
            "#include <limits>" in threads_h,
            "bbport_threads.h includes <limits>",
        )
        _check(
            checks,
            "threads_h_parse_env_u64_bounded",
            "inline std::uint64_t ParseEnvU64Bounded(" in threads_h
            and "min_val > max_val" in threads_h
            and "*p == '-' || *p == '+'" in threads_h,
            "BbThreads::ParseEnvU64Bounded rejects signs and inverted bounds",
        )
        _check(
            checks,
            "threads_h_parse_env_mib_bytes",
            "inline std::uint64_t ParseEnvMiBBytes(" in threads_h
            and "kHardMaxMiB = (std::numeric_limits<std::uint64_t>::max() >> 20)" in threads_h
            and "ParseEnvU64Bounded(raw, 0, effective_max, safe_fallback) << 20" in threads_h,
            "BbThreads::ParseEnvMiBBytes prevents << 20 shift wrap",
        )

    boundary_h = _read_text(root / "gpu/shim/bbport_core_boundary.h")
    _check(
        checks,
        "core_boundary_allows_threads",
        boundary_h is not None and '"bbport_threads.h"' in boundary_h,
        "gpu/shim/bbport_core_boundary.h allowlists bbport_threads.h",
    )

    pipe_ser = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_serialization.cpp")
    _check(
        checks,
        "vk_pipeline_serialization_bb_warm_threads",
        pipe_ser is not None
        and '#include "bbport_threads.h"' in pipe_ser
        and "BbThreads::ParseEnvIntBounded(env, 1, 64, static_cast<int>(threads))" in pipe_ser
        and "std::atoi(" not in pipe_ser,
        "vk_pipeline_serialization.cpp routes BB_WARM_THREADS through ParseEnvIntBounded",
    )

    draw_prep = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_draw_prep.cpp")
    _check(
        checks,
        "vk_draw_prep_bb_prep_workers",
        draw_prep is not None
        and '#include "bbport_threads.h"' in draw_prep
        and "BbThreads::ParseEnvIntBounded(env, 0, 16, static_cast<int>(fallback))" in draw_prep
        and "std::atoi(" not in draw_prep,
        "vk_draw_prep.cpp routes BB_PREP_WORKERS through ParseEnvIntBounded",
    )

    presenter = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp")
    _check(
        checks,
        "vk_presenter_bb_frames_ahead",
        presenter is not None
        and '#include "bbport_threads.h"' in presenter
        and 'BbThreads::ParseEnvIntBounded(std::getenv("BB_FRAMES_AHEAD"), 0, 16, 1)' in presenter
        and "std::atoi(" not in presenter,
        "vk_presenter.cpp routes BB_FRAMES_AHEAD through ParseEnvIntBounded",
    )

    upscaler = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_temporal_upscaler.cpp")
    _check(
        checks,
        "vk_temporal_upscaler_bb_dump_frames",
        upscaler is not None
        and '#include "bbport_threads.h"' in upscaler
        and 'BbThreads::ParseEnvIntBounded(std::getenv("BB_DUMP_FRAMES"), 1, 10000, 8)' in upscaler
        and 'remaining = frames ? std::max(1, std::atoi(frames)) : 8;' not in upscaler,
        "vk_temporal_upscaler.cpp routes BB_DUMP_FRAMES through ParseEnvIntBounded",
    )

    vk_vram = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h")
    _check(
        checks,
        "vk_vram_env_mib_and_test_limit",
        vk_vram is not None
        and '#include "bbport_threads.h"' in vk_vram
        and "BbThreads::ParseEnvU64Bounded(std::getenv(name), 0, (1ull << 24), 0)" in vk_vram
        and 'BbThreads::ParseEnvMiBBytes(std::getenv("BB_TEST_VRAM_MB"), 0)' in vk_vram
        and "std::strtoull(" not in vk_vram,
        "vk_vram.h routes EnvMiB and TestLimit through BbThreads",
    )

    staging = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_staging_buffer_pool.cpp")
    _check(
        checks,
        "vk_staging_buffer_pool_keep_mb",
        staging is not None
        and '#include "bbport_threads.h"' in staging
        and 'BbThreads::ParseEnvMiBBytes(std::getenv("BB_STAGING_KEEP_MB"), 512) / BLOCK_SIZE' in staging
        and "std::strtoull(" not in staging,
        "vk_staging_buffer_pool.cpp routes BB_STAGING_KEEP_MB through ParseEnvMiBBytes",
    )

    tex_cache = _read_text(root / "gpu/shadps4/video_core/texture_cache/texture_cache.cpp")
    _check(
        checks,
        "texture_cache_gc_budget_caps",
        tex_cache is not None
        and '#include "bbport_threads.h"' in tex_cache
        and 'BbThreads::ParseEnvMiBBytes(std::getenv("BB_GC_BUDGET_MB"), 0)' in tex_cache
        and 'BbThreads::ParseEnvMiBBytes(std::getenv("BB_GC_BUDGET_CAP_MB"), 0)' in tex_cache
        and 'return env ? std::strtoull(env, nullptr, 10) << 20 : 0;' not in tex_cache,
        "texture_cache.cpp routes BB_GC_BUDGET_MB and BB_GC_BUDGET_CAP_MB through ParseEnvMiBBytes",
    )

    shader_hle = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp")
    _check(
        checks,
        "vk_shader_hle_copy_merge_kb",
        shader_hle is not None
        and '#include "bbport_threads.h"' in shader_hle
        and 'BbThreads::ParseEnvU64Bounded(std::getenv("BB_COPY_MERGE_KB"), 0, (1ull << 30), 64)' in shader_hle
        and "std::strtoull(" not in shader_hle,
        "vk_shader_hle.cpp routes BB_COPY_MERGE_KB through ParseEnvU64Bounded",
    )

    test_backoff = _read_text(root / "tests/test_wait_backoff.cpp")
    _check(
        checks,
        "test_wait_backoff_covers_u64_and_mib",
        test_backoff is not None
        and "BbThreads::ParseEnvU64Bounded(" in test_backoff
        and "BbThreads::ParseEnvMiBBytes(" in test_backoff,
        "tests/test_wait_backoff.cpp covers ParseEnvU64Bounded and ParseEnvMiBBytes",
    )

    gpu_vendor = _read_text(root / "gpu/VENDOR.txt")
    _check(
        checks,
        "gpu_vendor_wave174",
        gpu_vendor is not None and "Wave 174 (#967, #17):" in gpu_vendor,
        "gpu/VENDOR.txt records Wave 174 (#967, #17)",
    )

    triage_md = _read_text(root / "docs/shadps4-triage.md")
    _check(
        checks,
        "shadps4_triage_wave174",
        triage_md is not None and "Wave 174 (`#967`, `#17`):" in triage_md,
        "docs/shadps4-triage.md records Wave 174 (#967, #17)",
    )

    peers_md = _read_text(root / "PEERS.md")
    _check(
        checks,
        "peers_md_wave174",
        peers_md is not None and "Wave 174 (`#967`, `#17`, `#847`):" in peers_md,
        "PEERS.md records Wave 174 mitigation",
    )

    wave_doc = _read_text(root / "docs/wave172-176-imported-bbcpu-watch-bbrecomp-hex-and-gpu-env-mib.md")
    _check(
        checks,
        "wave172_176_doc_exists",
        wave_doc is not None
        and "Waves 172–176 (Train 70)" in wave_doc
        and "\n---\n" not in wave_doc
        and len(wave_doc.encode("utf-8")) <= 4000,
        "docs/wave172-176 doc exists, <= 4000 bytes, no horizontal rules",
    )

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
    parser = argparse.ArgumentParser(
        description="Audit Waves 174-176 GPU unsigned MiB/KiB and thread-count env hardening and provenance."
    )
    parser.add_argument(
        "--root",
        "--repo-root",
        dest="root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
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
