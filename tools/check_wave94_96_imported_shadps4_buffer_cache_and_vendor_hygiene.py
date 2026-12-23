# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 94-96 imported shadps4 BufferCache readback/landing deduplication (#967) and shadowed log.h/triage/core-delta parity (#842, #843, #837).
# How it fits: Pure Python 3 stdlib auditor invoked by CI and tests/test_wave94_96_imported_shadps4_buffer_cache_and_vendor_hygiene.py with --root/--strict/--json.
# What to read next: gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp and gpu/shadps4/common/logging/log.h.
"""Waves 94-96 strict auditor for imported shadps4 BufferCache deduplication and vendor hygiene (#967, #842, #843, #837)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

BC_H_REL = "gpu/shadps4/video_core/buffer_cache/buffer_cache.h"
BC_CPP_REL = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
SHAD_LOG_REL = "gpu/shadps4/common/logging/log.h"
SHIM_LOG_REL = "gpu/shim/common/logging/log.h"
TRIAGE_REL = "docs/shadps4-triage.md"
DELTA_REL = "docs/shadps4-core-delta.md"
DOC_REL = "docs/wave92-96-imported-bbcpu-bbrecomp-and-shadps4-dedup.md"

_TRIAGE_REQUIRED_PATHS = (
    "gpu/shadps4/common/logging/log.h",
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
    "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
    "gpu/shadps4/video_core/texture_cache/sampler.h",
    "gpu/shadps4/video_core/texture_cache/sampler.cpp",
)

_DELTA_REQUIRED_HEADERS = (
    "bbport_page_align.h",
    "bbport_shader_env.h",
    "bbport_wait.h",
)


def _read_utf8(root: Path, rel: str, failures: list[dict[str, Any]]) -> str | None:
    path = root / rel
    if not path.is_file():
        failures.append({"check": "file_exists", "path": rel, "message": f"Missing required file: {rel}"})
        return None
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        failures.append({"check": "valid_utf8", "path": rel, "message": str(exc)})
        return None


def audit_repo(root: Path) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    checks: dict[str, bool] = {}

    def record(name: str, ok: bool, path: str, message: str) -> None:
        checks[name] = ok
        if not ok:
            failures.append({"check": name, "path": path, "message": message})

    bc_h = _read_utf8(root, BC_H_REL, failures)
    bc_cpp = _read_utf8(root, BC_CPP_REL, failures)
    shad_log = _read_utf8(root, SHAD_LOG_REL, failures)
    shim_log = _read_utf8(root, SHIM_LOG_REL, failures)
    triage = _read_utf8(root, TRIAGE_REL, failures)
    delta = _read_utf8(root, DELTA_REL, failures)
    doc = _read_utf8(root, DOC_REL, failures)

    if bc_h is not None:
        record(
            "buffer_cache_h_landing_helpers",
            all(
                tok in bc_h
                for tok in (
                    "NormalizeLandingTick(",
                    "RecordLandingFlushStat(",
                    "SnapshotLandingGuard(",
                    "EnqueueLandings(",
                )
            ),
            BC_H_REL,
            "buffer_cache.h must declare shared landing tick, flush-stat, guard-snapshot, and enqueue helpers",
        )

    if bc_cpp is not None:
        record(
            "buffer_cache_coalesced_side_copy_helper",
            "AppendCoalescedSideCopy(" in bc_cpp and bc_cpp.count("AppendCoalescedSideCopy(") >= 3,
            BC_CPP_REL,
            "DownloadOnSideQueue and ReadBackOnFaultThread must share AppendCoalescedSideCopy",
        )
        record(
            "buffer_cache_sidequeue_submit_copy",
            "bool SubmitCopy(" in bc_cpp and bc_cpp.count(".SubmitCopy(") >= 3,
            BC_CPP_REL,
            "DownloadOnSideQueue, ReadBackOnFaultThread, and ExecuteLanding must share SideQueue::SubmitCopy",
        )
        record(
            "buffer_cache_defer_delegation_and_shared_enqueue",
            "DeferGuestCopyBatch({&single, 1}, gated, unhandled);" in bc_cpp
            and bc_cpp.count("NormalizeLandingTick(") >= 3
            and bc_cpp.count("RecordLandingFlushStat();") >= 2
            and bc_cpp.count("EnqueueLandings(") >= 3,
            BC_CPP_REL,
            "DeferGuestCopy and DeferGuestCopyBatch must share NormalizeLandingTick, RecordLandingFlushStat, SnapshotLandingGuard, and EnqueueLandings",
        )

    if shad_log is not None and shim_log is not None:
        record(
            "shadowed_log_h_no_external_spdlog_include",
            "<spdlog/" not in shad_log
            and "<fmt/format.h>" in shad_log
            and "gpu/shim/common/logging/log.h" in shad_log
            and "basename(" in shad_log
            and "LOG_GENERIC(" in shad_log
            and "../../" not in shad_log
            and "<spdlog/" not in shim_log,
            SHAD_LOG_REL,
            "gpu/shadps4/common/logging/log.h must stay spdlog-include-free, preserve basename/LOG_GENERIC/bbport markers, and avoid escaping relative includes",
        )

    if triage is not None:
        missing_triage = [p for p in _TRIAGE_REQUIRED_PATHS if p not in triage]
        record(
            "shadps4_triage_catalogs_modified_paths",
            len(missing_triage) == 0,
            TRIAGE_REL,
            f"docs/shadps4-triage.md missing vendored paths: {missing_triage}",
        )

    if delta is not None:
        missing_delta = [h for h in _DELTA_REQUIRED_HEADERS if h not in delta]
        record(
            "shadps4_core_delta_lists_all_shim_headers",
            len(missing_delta) == 0,
            DELTA_REL,
            f"docs/shadps4-core-delta.md missing shim headers: {missing_delta}",
        )

    if doc is not None:
        record(
            "wave92_96_blueprint_present",
            all(tok in doc for tok in ("Wave", "92", "93", "94", "95", "96", "#928", "#929", "#967", "#842")),
            DOC_REL,
            "Waves 92-96 architecture blueprint must document all five waves and linked issues",
        )

    return {
        "ok": len(failures) == 0,
        "waves": [94, 95, 96],
        "issues": [967, 842, 843, 837],
        "checks": checks,
        "failure_count": len(failures),
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any check failure")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report")
    args = parser.parse_args(argv)

    report = audit_repo(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[wave94-96] {status} ({len(report['checks']) - report['failure_count']}/{len(report['checks'])} checks)")
        for item in report["failures"]:
            print(f"  - {item['check']} ({item['path']}): {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
