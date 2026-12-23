#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Deterministic source auditor for Waves 85-86 imported shadps4 SideQueue/UploadCopies, bbnet trophy pruning, and bbport_movie.h sync (#967, #839, #675, #844).
# How it fits: Verifies SideQueue::SubmitCopy deduplication, single DeferredUploads toggle check, BBNET_SOURCES exclusions, and crates/core provenance comments.
# What to read next: docs/wave82-86-imported-vendor-and-shadps4-implementation.md and tools/check_gpu_sidequeue_and_wave64.py.

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

BUFFER_CACHE_CPP = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
GPU_CMAKELISTS = "gpu/CMakeLists.txt"
BBPORT_MOVIE_H = "gpu/shim/bbport_movie.h"
WAVE_DOC = "docs/wave82-86-imported-vendor-and-shadps4-implementation.md"

REQUIRED_FILES: tuple[str, ...] = (
    BUFFER_CACHE_CPP,
    GPU_CMAKELISTS,
    BBPORT_MOVIE_H,
    WAVE_DOC,
)

_DEFERRED_UPLOADS_RE = re.compile(r"BbToggle::Disabled\s*\(\s*BbToggle::DeferredUploads\s*\)")
_SIDEQUEUE_SUBMIT_RE = re.compile(r"(?:side\.)?\bqueue\.submit\s*\(")


def _strip_cpp_comments(source: str) -> str:
    out: list[str] = []
    i = 0
    n = len(source)
    in_str = False
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_str:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == '"':
                in_str = False
            out.append(" " if ch != "\n" else "\n")
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n and not (source[i] == "*" and (i + 1 < n and source[i + 1] == "/")):
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i + 1 < n:
                out.append("  ")
                i += 2
            continue
        if ch == '"':
            in_str = True
            out.append(" ")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_method_body(clean: str, signature_prefix: str) -> str | None:
    idx = clean.find(signature_prefix)
    if idx == -1:
        return None
    brace = clean.find("{", idx)
    if brace == -1:
        return None
    depth = 0
    for pos in range(brace, len(clean)):
        if clean[pos] == "{":
            depth += 1
        elif clean[pos] == "}":
            depth -= 1
            if depth == 0:
                return clean[brace : pos + 1]
    return None


def _finding(rule: str, file: str, message: str, issue: str) -> dict[str, Any]:
    return {"rule": rule, "file": file, "issue": issue, "message": message}


def audit_repo(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    for rel in REQUIRED_FILES:
        if not (repo_root / rel).is_file():
            missing_files.append(rel)

    if not (repo_root / BUFFER_CACHE_CPP).is_file():
        pass
    else:
        bc_raw = (repo_root / BUFFER_CACHE_CPP).read_text(encoding="utf-8", errors="replace")
        bc_clean = _strip_cpp_comments(bc_raw)
        if "bool SubmitCopy(" not in bc_clean and "SubmitCopy(" not in bc_clean:
            findings.append(
                _finding(
                    "buffer_cache_missing_submit_copy_helper",
                    BUFFER_CACHE_CPP,
                    "SideQueue::SubmitCopy helper is missing from buffer_cache.cpp.",
                    "#967",
                )
            )
        submit_calls = list(_SIDEQUEUE_SUBMIT_RE.finditer(bc_clean))
        if len(submit_calls) != 1:
            findings.append(
                _finding(
                    "buffer_cache_sidequeue_submit_duplication",
                    BUFFER_CACHE_CPP,
                    f"Expected exactly 1 SideQueue queue.submit call site, found {len(submit_calls)}.",
                    "#967",
                )
            )
        if "eErrorDeviceLost" not in bc_clean or "Vulkan::DeviceLost" not in bc_clean:
            findings.append(
                _finding(
                    "buffer_cache_missing_device_lost_handling",
                    BUFFER_CACHE_CPP,
                    "SideQueue::SubmitCopy must handle vk::Result::eErrorDeviceLost via Vulkan::DeviceLost.",
                    "#967",
                )
            )
        if bc_clean.count("side.SubmitCopy(") < 3:
            findings.append(
                _finding(
                    "buffer_cache_unrouted_sidequeue_callers",
                    BUFFER_CACHE_CPP,
                    "DownloadOnSideQueue, ReadBackOnFaultThread, and ExecuteLanding must route through side.SubmitCopy.",
                    "#967",
                )
            )
        upload_body = _extract_method_body(bc_clean, "const Buffer* BufferCache::UploadCopies(")
        if upload_body is None:
            findings.append(
                _finding(
                    "buffer_cache_missing_upload_copies",
                    BUFFER_CACHE_CPP,
                    "BufferCache::UploadCopies definition not found.",
                    "#967",
                )
            )
        else:
            toggle_count = len(_DEFERRED_UPLOADS_RE.findall(upload_body))
            if toggle_count > 1:
                findings.append(
                    _finding(
                        "buffer_cache_redundant_deferred_uploads_check",
                        BUFFER_CACHE_CPP,
                        f"BufferCache::UploadCopies still checks DeferredUploads {toggle_count} times (expected <= 1).",
                        "#967",
                    )
                )
        if "bbport:" not in bc_raw:
            findings.append(
                _finding(
                    "buffer_cache_missing_bbport_markers",
                    BUFFER_CACHE_CPP,
                    "buffer_cache.cpp must preserve bbport: patch markers.",
                    "#967",
                )
            )

    if (repo_root / GPU_CMAKELISTS).is_file():
        cmake_raw = (repo_root / GPU_CMAKELISTS).read_text(encoding="utf-8", errors="replace")
        if "np_sns_facebook_dialog|np_profile_dialog/|np_commerce/" not in cmake_raw:
            findings.append(
                _finding(
                    "cmake_bbnet_missing_dialog_exclusion",
                    GPU_CMAKELISTS,
                    "gpu/CMakeLists.txt BBNET_SOURCES filter must exclude np_sns_facebook_dialog, np_profile_dialog/, and np_commerce/.",
                    "#839",
                )
            )
        if "np_trophy" in cmake_raw or "trophy_ui" in cmake_raw:
            findings.append(
                _finding(
                    "cmake_bbnet_dead_trophy_token",
                    GPU_CMAKELISTS,
                    "gpu/CMakeLists.txt must not reference deleted np_trophy or trophy_ui files (#983).",
                    "#839",
                )
            )
        if "System dialogs stay in the C runtime" in cmake_raw or "crates/runtime" not in cmake_raw:
            findings.append(
                _finding(
                    "cmake_bbnet_stale_c_runtime_comment",
                    GPU_CMAKELISTS,
                    "gpu/CMakeLists.txt still carries stale 'C runtime' dialog comment instead of crates/runtime.",
                    "#839",
                )
            )

    if (repo_root / BBPORT_MOVIE_H).is_file():
        movie_raw = (repo_root / BBPORT_MOVIE_H).read_text(encoding="utf-8", errors="replace")
        if "scripts/render_res.py" in movie_raw or "(run.py," in movie_raw:
            findings.append(
                _finding(
                    "bbport_movie_stale_python_script_refs",
                    BBPORT_MOVIE_H,
                    "gpu/shim/bbport_movie.h still references retired run.py or scripts/render_res.py.",
                    "#844",
                )
            )
        if "crates/core/src/render_size.rs" not in movie_raw or "crates/core/src/run_env.rs" not in movie_raw:
            findings.append(
                _finding(
                    "bbport_movie_missing_rust_core_refs",
                    BBPORT_MOVIE_H,
                    "gpu/shim/bbport_movie.h must reference crates/core/src/render_size.rs and crates/core/src/run_env.rs.",
                    "#844",
                )
            )

    status = "ok" if not findings and not missing_files else "findings"
    return {
        "tool": "check_wave85_86_imported_shadps4_sidequeue_and_bbnet",
        "waves": [85, 86],
        "issues": ["#967", "#839", "#675", "#844"],
        "status": status,
        "missing_files": missing_files,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 85-86 imported shadps4 SideQueue and bbnet hygiene.")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"{report['tool']}: status={report['status']} findings={report['finding_count']}")
        for item in report["findings"]:
            print(f"  - [{item['rule']}] {item['file']}: {item['message']}")
    if args.strict and report["status"] != "ok":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
