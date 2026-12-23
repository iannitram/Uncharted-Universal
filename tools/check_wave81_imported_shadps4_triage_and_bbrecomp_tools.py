# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: audits Wave 81 imported shadPS4 triage notes, path/buffer/videoout guards, and bbcpu/bbrecomp tool wiring.
# How it fits: pure stdlib verifier invoked by tests/test_wave81_imported_shadps4_triage_and_bbrecomp_tools.py and CI checks.
# What to read next: docs/shadps4-triage.md, gpu/shadps4/common/serdes.h, and apple/vendor/bbcpu/src/cpu/record.c.
"""Wave 81 verifier for imported shadPS4 common/sampler files, triage notes, and bbcpu/bbrecomp consumers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple

WAVE = 81
ISSUES = (838, 840, 839, 844, 967, 592, 675)

TRIAGE_REQUIRED_TOKENS = (
    "serdes.h",
    "taa_sharpen.comp",
    "scene_resolution.h",
    "lower_wave64_pass.cpp",
    "OpNClamp",
    "BbOverlay::Render",
    "logging/log.h",
    "vk_pipeline_common.cpp",
    "pm4_cmds.h",
    "sampler.cpp",
)


def _read_text(path: Path) -> Tuple[str | None, str | None]:
    try:
        return path.read_text(encoding="utf-8"), None
    except (OSError, UnicodeDecodeError) as exc:
        return None, str(exc)


def _check_tokens(label: str, text: str, required: Tuple[str, ...], forbidden: Tuple[str, ...] = ()) -> List[str]:
    findings: List[str] = []
    for token in required:
        if token not in text:
            findings.append(f"{label}: missing required token {token!r}")
    for token in forbidden:
        if token in text:
            findings.append(f"{label}: unexpected forbidden token {token!r}")
    return findings


def audit_repo(root: Path) -> Dict[str, List[str]]:
    """Run all Wave 81 checks against repository root and return issue-keyed findings."""
    findings: Dict[str, List[str]] = {str(issue): [] for issue in ISSUES}
    findings["wave81_edits"] = []

    # #838: docs/shadps4-triage.md coverage
    triage_path = root / "docs" / "shadps4-triage.md"
    triage_text, err = _read_text(triage_path)
    if err is not None or triage_text is None:
        findings["838"].append(f"docs/shadps4-triage.md: unreadable ({err})")
    else:
        findings["838"].extend(_check_tokens("docs/shadps4-triage.md", triage_text, TRIAGE_REQUIRED_TOKENS))

    # #840: gpu/shadps4/common/path_util.cpp
    path_util_path = root / "gpu" / "shadps4" / "common" / "path_util.cpp"
    path_util_text, err = _read_text(path_util_path)
    if err is not None or path_util_text is None:
        findings["840"].append(f"gpu/shadps4/common/path_util.cpp: unreadable ({err})")
    else:
        findings["840"].extend(
            _check_tokens(
                "gpu/shadps4/common/path_util.cpp",
                path_util_text,
                ("BuildUserPaths", "BB_GPU_USER_DIR"),
                ("run.py",),
            )
        )

    # #839: gpu/CMakeLists.txt and docs/code-map.md
    cmake_path = root / "gpu" / "CMakeLists.txt"
    cmake_text, err = _read_text(cmake_path)
    if err is not None or not cmake_text:
        findings["839"].append(f"gpu/CMakeLists.txt: missing or empty ({err})")
    codemap_path = root / "docs" / "code-map.md"
    codemap_text, err = _read_text(codemap_path)
    if err is not None or not codemap_text:
        findings["839"].append(f"docs/code-map.md: missing or empty ({err})")

    # #844: vk_shader_hle.cpp, vk_rasterizer.cpp, texture_cache.cpp
    for rel, req in (
        ("gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp", ("MultiCopy", "ScalarCopy")),
        ("gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp", ("BB_STALE_CHECK",)),
        ("gpu/shadps4/video_core/texture_cache/texture_cache.cpp", ("FindDepthTarget", "ResolveOverlap")),
    ):
        text, err = _read_text(root / rel)
        if err is not None or not text:
            findings["844"].append(f"{rel}: missing or empty ({err})")
        else:
            findings["844"].extend(_check_tokens(rel, text, req))

    # #967: buffer_cache.cpp
    bc_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    bc_text, err = _read_text(root / bc_rel)
    if err is not None or not bc_text:
        findings["967"].append(f"{bc_rel}: missing or empty ({err})")
    else:
        findings["967"].extend(_check_tokens(bc_rel, bc_text, ("DownloadOnSideQueue", "DeferGuestCopy")))

    # #592: videoout/driver.cpp
    vo_rel = "gpu/shadps4/core/libraries/videoout/driver.cpp"
    vo_text, err = _read_text(root / vo_rel)
    if err is not None or not vo_text:
        findings["592"].append(f"{vo_rel}: missing or empty ({err})")
    else:
        findings["592"].extend(_check_tokens(vo_rel, vo_text, ("NoteMovieFrame",)))

    # #675: gpu/shim/bbport_movie.h
    mv_rel = "gpu/shim/bbport_movie.h"
    mv_text, err = _read_text(root / mv_rel)
    if err is not None or not mv_text:
        findings["675"].append(f"{mv_rel}: missing or empty ({err})")
    else:
        findings["675"].extend(_check_tokens(mv_rel, mv_text, ("BB_MOVIE_SIZE",)))

    # Wave 81 consumer/comment edits
    edit_checks = (
        (
            "gpu/shadps4/common/serdes.h",
            ("Refs #841", "Archive::Remaining()", "Reader::CanRead()", "Reader::TryRead()"),
            (),
        ),
        (
            "gpu/shadps4/common/slot_vector.h",
            ("Refs #841", "SlotVectorReservePages", "AddChunk()"),
            (),
        ),
        (
            "gpu/shadps4/video_core/texture_cache/sampler.cpp",
            ("Refs #843", "TryReadHostRangeNoFault", "maxLod >= minLod"),
            (),
        ),
        (
            "apple/vendor/bbcpu/src/cpu/record.c",
            ('#include "x86_sem.h"', "bb_x86_is_string_mnemonic(", "bb_x86_string_width("),
            (),
        ),
        (
            "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
            ('#include "../../include/bbrecomp_elf64.h"',),
            ("typedef struct { unsigned char e_ident[16];",),
        ),
        (
            "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
            ("extern uint64_t bb_image_base;",),
            ("void *runtime_low_map(size_t size, int prot)",),
        ),
    )
    for rel, req, forb in edit_checks:
        text, err = _read_text(root / rel)
        if err is not None or not text:
            findings["wave81_edits"].append(f"{rel}: missing or empty ({err})")
        else:
            findings["wave81_edits"].extend(_check_tokens(rel, text, req, forb))

    return findings


def run_audit(root: Path) -> Tuple[int, List[str]]:
    """Run audit_repo and return (exit_code, formatted_error_lines)."""
    grouped = audit_repo(root)
    errors: List[str] = []
    for key, items in grouped.items():
        for item in items:
            errors.append(f"[{key}] {item}")
    return (1 if errors else 0), errors


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 81 imported shadPS4 triage and bbrecomp tools.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parent.parent, help="Repository root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any finding.")
    args = parser.parse_args(argv)
    code, errors = run_audit(args.root)
    if args.json:
        print(json.dumps({"wave": WAVE, "issues": list(ISSUES), "ok": code == 0, "error_count": len(errors), "errors": errors}, indent=2))
        return code
    if errors:
        for line in errors:
            print(line)
        return code
    print(f"wave {WAVE} audit passed ({len(ISSUES)} issues)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
