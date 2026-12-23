# SPDX-License-Identifier: GPL-2.0-only
"""Wave 68 Helium (Wave 4) auditor: #932, #967, #909, #895, #838, #837, #833."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _result(issue: str, errors: list[str], checked: list[str]) -> dict:
    return {
        "issue": issue,
        "status": "ok" if not errors else "failed",
        "errors": errors,
        "checked": checked,
    }


def check_issue_932(root: Path) -> dict:
    """#932: Shared CLI integration test harness & fixture deduplication."""
    errors: list[str] = []
    common_rel = "crates/cli/tests/common/mod.rs"
    cli_rel = "crates/cli/tests/cli.rs"

    common = _read_text(root / common_rel)
    if common is None:
        errors.append(f"missing {common_rel}")
    else:
        for token in ("pub struct TempDir", "CARGO_BIN_EXE_uncharted-universal", "pub fn "):
            if token not in common:
                errors.append(f"{common_rel} missing token: {token}")

    cli = _read_text(root / cli_rel)
    if cli is None:
        errors.append(f"missing {cli_rel}")
    else:
        if "mod common;" not in cli:
            errors.append(f"{cli_rel} missing `mod common;` import")
        if "use common::" not in cli:
            errors.append(f"{cli_rel} missing `use common::` import")

    return _result("#932", errors, [common_rel, cli_rel])


def check_issue_967(root: Path) -> dict:
    """#967: BufferCache SideQueue & deferred guest copy thread-safety contracts."""
    errors: list[str] = []
    hdr_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.h"
    cpp_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"

    hdr = _read_text(root / hdr_rel)
    if hdr is None:
        errors.append(f"missing {hdr_rel}")
    else:
        for token in (
            "struct SideQueue;",
            "DownloadOnSideQueue",
            "std::mutex landing_mutex;",
            "std::mutex shadow_mutex;",
            "LockedRangeSet",
        ):
            if token not in hdr:
                errors.append(f"{hdr_rel} missing token: {token}")

    cpp = _read_text(root / cpp_rel)
    if cpp is None:
        errors.append(f"missing {cpp_rel}")
    else:
        for token in (
            "struct BufferCache::SideQueue",
            "BufferCache::DownloadOnSideQueue",
            "BufferCache::DeferGuestCopy",
        ):
            if token not in cpp:
                errors.append(f"{cpp_rel} missing token: {token}")

    return _result("#967", errors, [hdr_rel, cpp_rel])


def check_issue_909(root: Path) -> dict:
    """#909: PGO build flags and host GPU C++ unit-test targets in gpu/CMakeLists.txt."""
    errors: list[str] = []
    cmake_rel = "gpu/CMakeLists.txt"

    cmake = _read_text(root / cmake_rel)
    if cmake is None:
        errors.append(f"missing {cmake_rel}")
    else:
        for token in (
            'set(BB_PGO "off"',
            "-fprofile-generate",
            "-fprofile-use=",
            "-fprofile-update=atomic",
            "add_executable(shim-boundary-test EXCLUDE_FROM_ALL",
            "add_executable(vram-probation-test EXCLUDE_FROM_ALL",
            "add_executable(m21-simulated-windows-test EXCLUDE_FROM_ALL",
        ):
            if token not in cmake:
                errors.append(f"{cmake_rel} missing token: {token}")

    return _result("#909", errors, [cmake_rel])


def check_issue_895(root: Path) -> dict:
    """#895: LowerWave64BallotPass declaration, implementation, and recompiler call."""
    errors: list[str] = []
    recomp_rel = "gpu/shadps4/shader_recompiler/recompiler.cpp"
    hdr_rel = "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h"
    pass_rel = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"

    recomp = _read_text(root / recomp_rel)
    if recomp is None:
        errors.append(f"missing {recomp_rel}")
    elif "LowerWave64BallotPass(" not in recomp:
        errors.append(f"{recomp_rel} missing LowerWave64BallotPass call")

    hdr = _read_text(root / hdr_rel)
    if hdr is None:
        errors.append(f"missing {hdr_rel}")
    elif "void LowerWave64BallotPass(" not in hdr:
        errors.append(f"{hdr_rel} missing LowerWave64BallotPass declaration")

    pass_cpp = _read_text(root / pass_rel)
    if pass_cpp is None:
        errors.append(f"missing {pass_rel}")
    elif "void LowerWave64BallotPass(" not in pass_cpp:
        errors.append(f"{pass_rel} missing LowerWave64BallotPass definition")

    return _result("#895", errors, [recomp_rel, hdr_rel, pass_rel])


def check_issue_838(root: Path) -> dict:
    """#838: docs/shadps4-triage.md & docs/MODS.md accuracy vs live tree."""
    errors: list[str] = []
    triage_rel = "docs/shadps4-triage.md"
    mods_rel = "docs/MODS.md"
    file_rs_rel = "crates/runtime/src/file.rs"

    triage = _read_text(root / triage_rel)
    if triage is None:
        errors.append(f"missing {triage_rel}")
    else:
        for token in ("gpu/shadps4/", "shadps4_gpucore_hooks.h", "#838"):
            if token not in triage:
                errors.append(f"{triage_rel} missing token: {token}")

    mods = _read_text(root / mods_rel)
    if mods is None:
        errors.append(f"missing {mods_rel}")
    else:
        for token in ("# File mods", "crates/core"):
            if token not in mods:
                errors.append(f"{mods_rel} missing token: {token}")

    if not (root / file_rs_rel).is_file():
        errors.append(f"missing {file_rs_rel}")

    return _result("#838", errors, [triage_rel, mods_rel, file_rs_rel])


def check_issue_837(root: Path) -> dict:
    """#837: docs/shadps4-core-delta.md & gpu/shim/bbport_core_boundary.h allowlist."""
    errors: list[str] = []
    delta_rel = "docs/shadps4-core-delta.md"
    boundary_rel = "gpu/shim/bbport_core_boundary.h"

    delta = _read_text(root / delta_rel)
    if delta is None:
        errors.append(f"missing {delta_rel}")
    elif "bbport_core_boundary" not in delta and "shadPS4" not in delta:
        errors.append(f"{delta_rel} missing core boundary / shadPS4 reference")

    boundary = _read_text(root / boundary_rel)
    if boundary is None:
        errors.append(f"missing {boundary_rel}")
    else:
        for token in (
            "BBPORT_SHIM_BOUNDARY_VERSION",
            "AllowedShimHeaders",
            '"bbgpu.h"',
            '"bbport_overlay.h"',
        ):
            if token not in boundary:
                errors.append(f"{boundary_rel} missing token: {token}")

        allowlist_match = boundary.split("AllowedShimHeaders", 1)[1] if "AllowedShimHeaders" in boundary else ""
        for hdr in ("bbport_page_align.h", "bbport_shader_env.h", "bbport_wait.h"):
            included = f'#include "{hdr}"' in boundary
            listed = f'"{hdr}"' in allowlist_match
            if included and not listed:
                errors.append(f"{boundary_rel} includes {hdr} but omits it from AllowedShimHeaders")
            elif listed and not included:
                errors.append(f"{boundary_rel} lists {hdr} in AllowedShimHeaders without #include")

    return _result("#837", errors, [delta_rel, boundary_rel])


def check_issue_833(root: Path) -> dict:
    """#833: SPEC.md & docs/README.md architecture truth and docs/ROADMAP.md redirect."""
    errors: list[str] = []
    spec_rel = "SPEC.md"
    readme_rel = "docs/README.md"
    roadmap_rel = "docs/ROADMAP.md"

    spec = _read_text(root / spec_rel)
    if spec is None or len(spec.strip()) < 200:
        errors.append(f"missing or truncated {spec_rel}")

    readme = _read_text(root / readme_rel)
    if readme is None:
        errors.append(f"missing {readme_rel}")
    else:
        for token in ("../SPEC.md", "../ROADMAP.md"):
            if token not in readme:
                errors.append(f"{readme_rel} missing link: {token}")

    roadmap = _read_text(root / roadmap_rel)
    if roadmap is None:
        errors.append(f"missing {roadmap_rel}")
    elif "../ROADMAP.md" not in roadmap:
        errors.append(f"{roadmap_rel} missing redirect to ../ROADMAP.md")

    return _result("#833", errors, [spec_rel, readme_rel, roadmap_rel])


CHECKS: dict[str, Callable[[Path], dict]] = {
    "#932": check_issue_932,
    "#967": check_issue_967,
    "#909": check_issue_909,
    "#895": check_issue_895,
    "#838": check_issue_838,
    "#837": check_issue_837,
    "#833": check_issue_833,
}


def run_all_checks(root: Path) -> dict:
    issues = {key: fn(root) for key, fn in CHECKS.items()}
    error_count = sum(len(item["errors"]) for item in issues.values())
    return {
        "wave": "68-helium-wave4",
        "status": "ok" if error_count == 0 else "failed",
        "issues": issues,
        "error_count": error_count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 68 (Wave 4) roadmap auditor")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    args = parser.parse_args(argv)

    report = run_all_checks(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"wave={report['wave']} status={report['status']} errors={report['error_count']}")
        for key, item in report["issues"].items():
            print(f"  {key}: {item['status']} ({len(item['errors'])} errors)")
            for err in item["errors"]:
                print(f"    - {err}")
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
