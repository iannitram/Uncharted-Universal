# Teaching guide — What it does: Audits stale GPU comments (#844, #840), CMake trophy comments (#839), shadps4 boundary docs (#837), and Wave teaching/license rules (#23).
# How it fits: Runs standalone in Wave 5 CI/local checks to protect repo hygiene and documentation parity across GPU and tooling files.
# What to read next: tests/test_wave50_gpu_comments_boundary_and_rules23.py and docs/shadps4-core-delta.md.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
CHECKER_NAME = "check_gpu_comments_boundary_and_rules23"
CHECKER_ISSUES = [844, 840, 839, 837, 23]

SELF_REL_PATHS = {
    "tools/check_gpu_comments_boundary_and_rules23.py",
    "tests/test_wave50_gpu_comments_boundary_and_rules23.py",
}

GPU_COMMENT_TARGETS = (
    "gpu/shadps4/video_core/renderer_vulkan/vk_shader_hle.cpp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp",
    "gpu/shadps4/video_core/texture_cache/texture_cache.cpp",
    "gpu/shadps4/common/path_util.cpp",
)
PATH_UTIL_REL = "gpu/shadps4/common/path_util.cpp"

HISTORICAL_QUALIFIER_RE = re.compile(
    r"\b(?:deleted|removed|former|historical|retired|legacy)\b",
    re.IGNORECASE,
)

TEACHING_PREFIXES = (
    "# Teaching guide — What it does:",
    "# How it fits:",
    "# What to read next:",
)

FORBIDDEN_GPLV3_RE = re.compile(
    r"SPDX-License-Identifier:\s*GPL-3\.0|GNU General Public License v3",
    re.IGNORECASE,
)

SHIM_HEADER_RE = re.compile(r'["<](bbport_[A-Za-z0-9_]+\.h)[">]|\b(bbport_[A-Za-z0-9_]+\.h)\b')
CORE_SHIM_CANDIDATES = (
    "bbport_core_boundary.h",
    "bbport_dlss_policy.h",
    "bbport_stereo.h",
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _make_finding(code: str, issue: int, path: str, message: str, line: int | None = None) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "code": code,
        "issue": issue,
        "path": path,
        "message": message,
    }
    if line is not None:
        finding["line"] = line
    return finding


def _is_comment_line(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*")


def extract_allowed_shim_headers(boundary_text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    for match in SHIM_HEADER_RE.finditer(boundary_text):
        header = match.group(1) or match.group(2)
        if header and header not in seen:
            seen.add(header)
            found.append(header)

    for candidate in CORE_SHIM_CANDIDATES:
        if candidate in boundary_text and candidate not in seen:
            seen.add(candidate)
            found.append(candidate)

    return found


def _check_gpu_stale_comments(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    missing = [rel for rel in GPU_COMMENT_TARGETS if not (root / rel).is_file()]
    if missing:
        findings.append(
            _make_finding(
                "gpu_targets_missing_844_840",
                844,
                ", ".join(missing),
                f"Missing GPU comment target file(s): {', '.join(missing)}.",
            )
        )

    for rel in GPU_COMMENT_TARGETS:
        path = root / rel
        if not path.is_file():
            continue
        lines = _read_text(path).splitlines()
        for idx, line in enumerate(lines, start=1):
            if _is_comment_line(line) and "run.py" in line and not HISTORICAL_QUALIFIER_RE.search(line):
                findings.append(
                    _make_finding(
                        "gpu_comment_stale_run_py_844",
                        844,
                        rel,
                        "Comment references run.py without a historical qualifier.",
                        line=idx,
                    )
                )
                break

        if rel == PATH_UTIL_REL:
            for idx, line in enumerate(lines, start=1):
                if "runs before main" in line and not HISTORICAL_QUALIFIER_RE.search(line):
                    findings.append(
                        _make_finding(
                            "path_util_stale_before_main_comment_840",
                            840,
                            rel,
                            "Contains stale 'runs before main' claim without a historical qualifier.",
                            line=idx,
                        )
                    )
                    break

    return {
        "name": "gpu_stale_run_py_and_pre_main_comments_844_840",
        "issues": [844, 840],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _check_cmake_trophies_comment(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    cmake_rel = "gpu/CMakeLists.txt"
    cmake_path = root / cmake_rel

    if not cmake_path.is_file():
        findings.append(
            _make_finding(
                "gpu_cmakelists_missing_839",
                839,
                cmake_rel,
                f"Missing {cmake_rel}.",
            )
        )
    else:
        text = _read_text(cmake_path)
        if "stay in the C runtime" in text:
            findings.append(
                _make_finding(
                    "cmake_stale_c_runtime_trophies_comment_839",
                    839,
                    cmake_rel,
                    "Contains stale comment 'stay in the C runtime'.",
                )
            )
        if not ("np_trophy" in text and "trophy_ui" in text):
            findings.append(
                _make_finding(
                    "cmake_missing_np_trophy_exclusion_839",
                    839,
                    cmake_rel,
                    "Does not explicitly filter out both np_trophy and trophy_ui.",
                )
            )

    return {
        "name": "cmake_trophies_c_runtime_comment_839",
        "issues": [839],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _check_boundary_and_delta_doc(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    boundary_rel = "gpu/shim/bbport_core_boundary.h"
    delta_rel = "docs/shadps4-core-delta.md"
    boundary_path = root / boundary_rel
    delta_path = root / delta_rel

    if not boundary_path.is_file() or not delta_path.is_file():
        missing: list[str] = []
        if not boundary_path.is_file():
            missing.append(boundary_rel)
        if not delta_path.is_file():
            missing.append(delta_rel)
        findings.append(
            _make_finding(
                "boundary_or_delta_doc_missing_837",
                837,
                ", ".join(missing),
                f"Missing required boundary file(s): {', '.join(missing)}.",
            )
        )
    else:
        boundary_text = _read_text(boundary_path)
        delta_text = _read_text(delta_path)
        headers = extract_allowed_shim_headers(boundary_text)
        missing_headers = [h for h in headers if h not in delta_text]
        if missing_headers:
            findings.append(
                _make_finding(
                    "core_delta_missing_boundary_headers_837",
                    837,
                    delta_rel,
                    f"Missing shim header(s) from {delta_rel}: {', '.join(missing_headers)}.",
                )
            )

    return {
        "name": "shadps4_core_delta_boundary_headers_837",
        "issues": [837],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _check_teaching_and_license_hygiene(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    candidates: list[Path] = []
    for subdir in ("tools", "tests"):
        base = root / subdir
        if base.is_dir():
            candidates.extend(sorted(base.glob("*.py")))

    for path in candidates:
        rel = path.relative_to(root).as_posix()
        text = _read_text(path)
        lines = text.splitlines()
        has_header = (
            len(lines) >= 3
            and lines[0].startswith(TEACHING_PREFIXES[0])
            and lines[1].startswith(TEACHING_PREFIXES[1])
            and lines[2].startswith(TEACHING_PREFIXES[2])
        )
        if not has_header:
            findings.append(
                _make_finding(
                    "missing_teaching_guide_header_23",
                    23,
                    rel,
                    "Missing exact 3-line '# Teaching guide —' header on lines 1–3.",
                )
            )

        if rel not in SELF_REL_PATHS and FORBIDDEN_GPLV3_RE.search(text):
            findings.append(
                _make_finding(
                    "forbidden_gplv3_token_23",
                    23,
                    rel,
                    "Contains forbidden GPL-3.0 license token in GPL-2.0-only repo.",
                )
            )

    return {
        "name": "goals_and_rules_23_teaching_and_license_hygiene",
        "issues": [23],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def run_checks(root: Path) -> dict[str, Any]:
    checks = [
        _check_gpu_stale_comments(root),
        _check_cmake_trophies_comment(root),
        _check_boundary_and_delta_doc(root),
        _check_teaching_and_license_hygiene(root),
    ]
    findings: list[dict[str, Any]] = []
    for check in checks:
        findings.extend(check["findings"])

    return {
        "schema_version": SCHEMA_VERSION,
        "checker": CHECKER_NAME,
        "issues": list(CHECKER_ISSUES),
        "root": str(root),
        "checks": checks,
        "findings": findings,
        "finding_count": len(findings),
        "ok": len(findings) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit GPU stale comments (#844, #840), CMake trophy comments (#839), boundary docs (#837), and Wave rules (#23)."
    )
    parser.add_argument("--root", default=".", help="Repository root directory to audit.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any findings are reported.")
    args = parser.parse_args(argv)

    report = run_checks(Path(args.root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{CHECKER_NAME}: {report['finding_count']} finding(s)")
        for finding in report["findings"]:
            loc = f":{finding['line']}" if "line" in finding else ""
            print(f"  [#{finding['issue']}] {finding['code']} ({finding['path']}{loc}): {finding['message']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
