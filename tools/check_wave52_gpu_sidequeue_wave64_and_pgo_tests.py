# Teaching guide — What it does: Audits Wave 5 GPU BufferCache SideQueue dedup, LowerWave64BallotPass 16-lane generalization, and build.sh PGO/GPU test coverage.
# How it fits: Wave Train 22 / Wave 52 / issues #967, #895, #909 / GPL-2.0-only pure-stdlib checker.
# What to read next: docs/wave52-apple-recomp-ios-staging-and-wave64-plan.md and tests/test_wave52_gpu_sidequeue_wave64_and_pgo_tests.py.
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 52
ISSUES = [967, 895, 909]
CHECKER_ISSUES = ISSUES


def _line_number(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(code: str, file_rel: str, line: int, message: str) -> dict[str, Any]:
    return {
        "code": code,
        "file": file_rel,
        "line": line,
        "message": message,
    }


def _make_check(check_id: str, issue: int, findings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _extract_cpp_function_body(text: str, func_name: str) -> tuple[int, str] | None:
    match = re.search(rf"\b{re.escape(func_name)}\s*\([^;{{]*\)\s*(?:const\s*)?\{{", text)
    if match is None:
        return None
    start = match.start()
    brace_open = match.end() - 1
    depth = 1
    idx = brace_open + 1
    n = len(text)
    while idx < n and depth > 0:
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        idx += 1
    return start, text[start:idx]


def compute_wave64_subgroup_params(subgroup_size: int) -> dict[str, int]:
    """Return shift, mask, and 64-lane word count for a supported subgroup size (16, 32, 64)."""
    if isinstance(subgroup_size, bool) or not isinstance(subgroup_size, int) or subgroup_size not in (16, 32, 64):
        raise ValueError(f"Unsupported subgroup_size: {subgroup_size!r}; expected one of (16, 32, 64)")
    return {
        "subgroup_size": subgroup_size,
        "lane_shift": int(math.log2(subgroup_size)),
        "lane_mask": subgroup_size - 1,
        "words_per_wave64": 64 // subgroup_size,
    }


def find_skipped_build_sh_gpu_tests(build_sh_text: str, cmake_text: str = "") -> dict[str, list[str]]:
    """Detect partial tests[@]:0:N slices in build.sh and CMake *-test targets missing from build.sh."""
    declared_tests: list[str] = []
    m_arr = re.search(r"\btests\s*=\s*\(([^)]*)\)", build_sh_text, re.DOTALL)
    if m_arr is not None:
        for raw_line in m_arr.group(1).splitlines():
            clean_line = raw_line.split("#", 1)[0]
            for token in re.findall(r"[A-Za-z0-9_.-]+", clean_line):
                if token not in declared_tests:
                    declared_tests.append(token)

    skipped_by_slice: list[str] = []
    m_slice = re.search(r"\$\{tests\[@\]\s*:\s*0\s*:\s*(\d+)\}", build_sh_text)
    if m_slice is not None:
        limit = int(m_slice.group(1))
        if limit < len(declared_tests):
            skipped_by_slice = declared_tests[limit:]

    cmake_test_targets: list[str] = []
    if cmake_text:
        for raw_line in cmake_text.splitlines():
            clean_line = raw_line.split("#", 1)[0]
            for target in re.findall(r"\badd_executable\s*\(\s*([A-Za-z0-9_.-]+-test)\b", clean_line):
                if target not in cmake_test_targets:
                    cmake_test_targets.append(target)

    declared_set = set(declared_tests)
    missing_from_build_sh = [t for t in cmake_test_targets if t not in declared_set]
    return {
        "declared_tests": declared_tests,
        "skipped_by_slice": skipped_by_slice,
        "cmake_test_targets": cmake_test_targets,
        "missing_from_build_sh": missing_from_build_sh,
    }


def check_buffer_cache_sidequeue_and_upload_dedup(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    text = _read_text(repo_root / rel)
    if text is not None:
        dl_func = _extract_cpp_function_body(text, "DownloadOnSideQueue")
        if dl_func is not None:
            fn_start, fn_body = dl_func
            if not re.search(r"eErrorDeviceLost|DeviceLost|SubmitAndWaitSideQueue", fn_body):
                findings.append(
                    _finding(
                        "SIDEQUEUE_DOWNLOAD_MISSING_DEVICE_LOST",
                        rel,
                        _line_number(text, fn_start),
                        "DownloadOnSideQueue submits/waits on side_queue without eErrorDeviceLost / DeviceLost handling.",
                    )
                )

        m_defer = re.search(r"\bDeferGuestCopy\s*\([^)]*\bbool\s+(?:guest_part|gated)\b", text)
        if m_defer and "DeferGuestCopyBatch" in text:
            findings.append(
                _finding(
                    "DEFER_GUEST_COPY_DEAD_FLAGS_DUPLICATION",
                    rel,
                    _line_number(text, m_defer.start()),
                    "DeferGuestCopy retains dead guest_part/gated bool flags alongside DeferGuestCopyBatch.",
                )
            )

        up_func = _extract_cpp_function_body(text, "UploadCopies")
        if up_func is not None:
            up_start, up_body = up_func
            matches = list(re.finditer(r"BbToggle::DeferredUploads", up_body))
            if len(matches) >= 2:
                findings.append(
                    _finding(
                        "UPLOAD_COPIES_DUPLICATE_DEFERRED_TOGGLE",
                        rel,
                        _line_number(text, up_start + matches[1].start()),
                        "UploadCopies checks BbToggle::DeferredUploads more than once in the same function scope.",
                    )
                )

    return _make_check("check_buffer_cache_sidequeue_and_upload_dedup", 967, findings)


def check_wave64_ballot_16lane_generalization(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    rel = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"
    text = _read_text(repo_root / rel)
    if text is not None:
        extracted = _extract_cpp_function_body(text, "LowerWave64BallotPass")
        if extracted is not None:
            fn_start, body = extracted
        else:
            fn_start, body = 0, text

        m_early = re.search(r"\bnum_threads\s*<=\s*32\b", body)
        if m_early:
            findings.append(
                _finding(
                    "WAVE64_HARDCODED_32LANE_EARLY_RETURN",
                    rel,
                    _line_number(text, fn_start + m_early.start()),
                    "LowerWave64BallotPass returns early on num_threads <= 32 instead of num_threads <= subgroup_size.",
                )
            )

        m_shift = re.search(r"Imm32\s*\(\s*5\s*\)", body)
        if m_shift and re.search(r"\b(?:31|0x1[fF])\b", body) and not re.search(r"lane_shift|subgroup_size", body):
            findings.append(
                _finding(
                    "WAVE64_HARDCODED_SHIFT5_MASK31",
                    rel,
                    _line_number(text, fn_start + m_shift.start()),
                    "LowerWave64BallotPass hardcodes Imm32(5) and mask 31/0x1f instead of parameterizing on subgroup_size.",
                )
            )

    return _make_check("check_wave64_ballot_16lane_generalization", 895, findings)


def check_build_sh_pgo_and_all_gpu_tests(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    build_rel = "build.sh"
    build_text = _read_text(repo_root / build_rel)
    if build_text is not None:
        cmake_text = _read_text(repo_root / "gpu" / "CMakeLists.txt") or ""
        info = find_skipped_build_sh_gpu_tests(build_text, cmake_text)

        m_slice = re.search(r"\$\{tests\[@\]\s*:\s*0\s*:\s*(\d+)\}", build_text)
        if m_slice is not None:
            skipped_preview = ", ".join(info["skipped_by_slice"][:5])
            suffix = f" (skips: {skipped_preview})" if skipped_preview else ""
            findings.append(
                _finding(
                    "BUILD_SH_PARTIAL_GPU_TEST_SLICE",
                    build_rel,
                    _line_number(build_text, m_slice.start()),
                    f"build.sh slices tests[@] partially ({m_slice.group(0)}) instead of running all declared tests{suffix}.",
                )
            )

        if info["missing_from_build_sh"]:
            m_arr = re.search(r"\btests\s*=\s*\(", build_text)
            line = _line_number(build_text, m_arr.start()) if m_arr else 1
            missing_str = ", ".join(info["missing_from_build_sh"])
            findings.append(
                _finding(
                    "BUILD_SH_MISSING_CMAKE_GPU_TESTS",
                    build_rel,
                    line,
                    f"build.sh omits gpu/CMakeLists.txt test target(s): {missing_str}.",
                )
            )

        if "BB_PGO_MAX_UNMATCHED" not in build_text:
            findings.append(
                _finding(
                    "BUILD_SH_MISSING_PGO_UNMATCHED_GUARD",
                    build_rel,
                    1,
                    "build.sh does not enforce BB_PGO_MAX_UNMATCHED for PGO profile verification.",
                )
            )

    return _make_check("check_build_sh_pgo_and_all_gpu_tests", 909, findings)


def audit_repo(repo_root: Path) -> dict[str, Any]:
    root = Path(repo_root)
    checks = [
        check_buffer_cache_sidequeue_and_upload_dedup(root),
        check_wave64_ballot_16lane_generalization(root),
        check_build_sh_pgo_and_all_gpu_tests(root),
    ]
    finding_count = sum(len(c["findings"]) for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 5 GPU SideQueue DeviceLost/dedup, Wave64 16-lane generalization, and build.sh PGO/GPU tests."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to the repository root to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[Wave {WAVE}] {status} — {report['finding_count']} finding(s) across {len(report['checks'])} checks")
        for check in report["checks"]:
            for item in check["findings"]:
                print(f"  - [{item['code']}] {item['file']}:{item['line']} {item['message']}")

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
