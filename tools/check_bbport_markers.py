#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify `bbport:` marker comments on audited vendored GPU files.

Cross-checks the audited file manifest from issues #841, #842, #843, and #845
(documented in `docs/gpu-vendor-markers-audit.md`) and validates that
`gpu/VENDOR.txt` exists and records tracked upstream provenance.

Read-only; uses the Python 3.10+ standard library only.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Sequence

MARKER_TOKEN = "bbport:"
VENDOR_PATH = "gpu/VENDOR.txt"
REQUIRED_VENDOR_TOKENS: tuple[str, ...] = ("b4e7ae7", "bbport:")


@dataclass(frozen=True)
class AuditedFile:
    path: str
    issues: tuple[str, ...]
    note: str = ""


AUDITED_FILES: tuple[AuditedFile, ...] = (
    AuditedFile(
        path="gpu/shadps4/common/serdes.h",
        issues=("#841",),
        note="Archive::Remaining(), Reader::CanRead()/TryRead()",
    ),
    AuditedFile(
        path="gpu/shadps4/common/slot_vector.h",
        issues=("#841",),
        note="SlotVector*Pages / AddChunk() page-backed growth",
    ),
    AuditedFile(
        path="gpu/shadps4/common/logging/log.h",
        issues=("#841", "#842"),
        note="Shadowed by gpu/shim/common/logging/log.h across CMake targets",
    ),
    AuditedFile(
        path="gpu/shadps4/common/lru_cache.h",
        issues=("#841",),
        note="std::invoke_result_t change at line 59",
    ),
    AuditedFile(
        path="gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
        issues=("#843",),
        note="Updated in Train 5 PR #1153",
    ),
    AuditedFile(
        path="gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
        issues=("#843",),
        note="Updated in Train 5 PR #1153",
    ),
    AuditedFile(
        path="gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
        issues=("#843",),
        note="Deferred push-descriptor recording (lines 42-76)",
    ),
    AuditedFile(
        path="gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
        issues=("#843",),
        note="TestValue(u32) helper for BB_DRAW_PIPE (lines 700-703)",
    ),
    AuditedFile(
        path="gpu/shadps4/video_core/texture_cache/sampler.h",
        issues=("#843",),
        note="extra_lod_bias = 0.0f (line 20)",
    ),
    AuditedFile(
        path="gpu/shadps4/video_core/texture_cache/sampler.cpp",
        issues=("#843",),
        note="Uncharted 2 Radeon 780M guard (lines 28, 69)",
    ),
    AuditedFile(
        path="gpu/third_party/sirit/include/sirit/sirit.h",
        issues=("#845",),
        note="OpNClamp declaration (5bdb6e6c / shadPS4 PR #5257)",
    ),
    AuditedFile(
        path="gpu/third_party/sirit/src/instructions/extension.cpp",
        issues=("#845",),
        note="GLSLstd450NClamp emission (5bdb6e6c / shadPS4 PR #5257)",
    ),
)


@dataclass(frozen=True)
class FileResult:
    path: str
    issues: tuple[str, ...]
    status: str  # "ok", "missing_marker", "missing_file"
    detail: str = ""


def default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def check_vendor_file(repo_root: Path) -> FileResult:
    vendor_file = repo_root / VENDOR_PATH
    if not vendor_file.is_file():
        return FileResult(
            path=VENDOR_PATH,
            issues=("#841", "#842", "#843", "#845"),
            status="missing_file",
            detail="VENDOR.txt not found",
        )
    text = vendor_file.read_text(encoding="utf-8", errors="replace")
    missing_tokens = [tok for tok in REQUIRED_VENDOR_TOKENS if tok not in text]
    if missing_tokens:
        return FileResult(
            path=VENDOR_PATH,
            issues=("#841", "#842", "#843", "#845"),
            status="missing_marker",
            detail=f"missing provenance token(s): {', '.join(missing_tokens)}",
        )
    return FileResult(
        path=VENDOR_PATH,
        issues=("#841", "#842", "#843", "#845"),
        status="ok",
        detail="contains tracked upstream provenance",
    )


def check_markers(
    repo_root: Path,
    manifest: Sequence[AuditedFile] = AUDITED_FILES,
) -> list[FileResult]:
    results: list[FileResult] = []
    for entry in manifest:
        full_path = repo_root / entry.path
        if not full_path.is_file():
            results.append(
                FileResult(
                    path=entry.path,
                    issues=entry.issues,
                    status="missing_file",
                    detail="not present under --repo-root",
                )
            )
            continue
        text = full_path.read_text(encoding="utf-8", errors="replace")
        count = text.count(MARKER_TOKEN)
        if count == 0:
            results.append(
                FileResult(
                    path=entry.path,
                    issues=entry.issues,
                    status="missing_marker",
                    detail=f"0 '{MARKER_TOKEN}' occurrences ({entry.note})" if entry.note else f"0 '{MARKER_TOKEN}' occurrences",
                )
            )
        else:
            results.append(
                FileResult(
                    path=entry.path,
                    issues=entry.issues,
                    status="ok",
                    detail=f"{count} '{MARKER_TOKEN}' occurrence(s)",
                )
            )
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check audited vendored GPU files for bbport: markers and gpu/VENDOR.txt provenance.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=default_repo_root(),
        help="Repository root directory (defaults to parent of tools/).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat missing audited files (not present on disk) as failures.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root: Path = args.repo_root.resolve()

    vendor_result = check_vendor_file(repo_root)
    file_results = check_markers(repo_root)

    failures: list[FileResult] = []
    if vendor_result.status != "ok":
        failures.append(vendor_result)

    for res in file_results:
        if res.status == "missing_marker":
            failures.append(res)
        elif res.status == "missing_file" and args.strict:
            failures.append(res)

    print(f"bbport: marker audit — repo root: {repo_root}")
    for res in (vendor_result, *file_results):
        issue_list = ", ".join(res.issues)
        tag = {
            "ok": "OK",
            "missing_marker": "FAIL",
            "missing_file": "FAIL" if (args.strict or res.path == VENDOR_PATH) else "SKIP",
        }[res.status]
        print(f"  [{tag}] {res.path} ({issue_list}): {res.detail}")

    ok_count = sum(1 for r in file_results if r.status == "ok")
    missing_marker_count = sum(1 for r in file_results if r.status == "missing_marker")
    missing_file_count = sum(1 for r in file_results if r.status == "missing_file")
    print(
        f"Summary: {ok_count} ok, {missing_marker_count} missing marker, "
        f"{missing_file_count} absent (strict={'on' if args.strict else 'off'})"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
