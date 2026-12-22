#!/usr/bin/env python3
"""Read-only auditor for PGO unmatched guard and skipped GPU C++ test targets.

Refs: #909.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _read_text(path: Path) -> str:
    """Read UTF-8 text normalized to LF line endings."""
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _strip_hash_comments(text: str) -> str:
    """Strip `#` comments line-by-line while respecting single- and double-quoted strings."""
    out_lines: list[str] = []
    for line in text.split("\n"):
        buf: list[str] = []
        in_single = False
        in_double = False
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "\\" and in_double and i + 1 < n:
                buf.append(ch)
                buf.append(line[i + 1])
                i += 2
                continue
            if ch == "'" and not in_double:
                in_single = not in_single
                buf.append(ch)
                i += 1
                continue
            if ch == '"' and not in_single:
                in_double = not in_double
                buf.append(ch)
                i += 1
                continue
            if ch == "#" and not in_single and not in_double:
                break
            buf.append(ch)
            i += 1
        out_lines.append("".join(buf))
    return "\n".join(out_lines)


def _tokenize_bash_array(body: str) -> list[str]:
    """Split a bash array body (comments already stripped) into clean tokens."""
    tokens: list[str] = []
    for raw in body.split():
        cleaned = raw.strip().strip('"').strip("'")
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _parse_bash_arrays(cleaned_text: str, name_pattern: str = "tests") -> list[list[str]]:
    """Find bash array definitions like `tests=( ... )` in comment-stripped text."""
    regex = re.compile(rf"(?m)(?<![A-Za-z0-9_])(?:{name_pattern})=\(([^)]*)\)")
    arrays: list[list[str]] = []
    for match in regex.finditer(cleaned_text):
        items = _tokenize_bash_array(match.group(1))
        if items:
            arrays.append(items)
    return arrays


def _parse_slice_caps(cleaned_text: str) -> list[int]:
    """Return all slice upper bounds N from `${tests[@]:0:N}` or `${tests[*]:0:N}`."""
    caps: list[int] = []
    for match in re.finditer(r"\$\{tests\[[@*]\]\s*:\s*0\s*:\s*(\d+)\}", cleaned_text):
        caps.append(int(match.group(1)))
    return caps


def _extract_windows_job_block(workflow_clean: str) -> tuple[str, str]:
    """Split comment-stripped workflow YAML into (non_windows_text, windows_job_text)."""
    lines = workflow_clean.split("\n")
    in_windows = False
    win_indent = -1
    win_lines: list[str] = []
    other_lines: list[str] = []

    job_header_re = re.compile(r"^( +)([A-Za-z0-9_-]+)\s*:\s*$")
    win_name_re = re.compile(r"^(?:windows|build-windows|test-windows|win)(?:[-_]|$)", re.IGNORECASE)

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if in_windows:
                win_lines.append(line)
            else:
                other_lines.append(line)
            continue

        indent = len(line) - len(line.lstrip(" "))
        match = job_header_re.match(line)
        if in_windows:
            if indent <= win_indent:
                in_windows = False
                win_indent = -1
            else:
                win_lines.append(line)
                continue

        if match and indent in (2, 4) and win_name_re.match(match.group(2)):
            in_windows = True
            win_indent = indent
            win_lines.append(line)
        else:
            other_lines.append(line)

    return "\n".join(other_lines), "\n".join(win_lines)


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _check_pgo_guard(
    root: Path,
    workflow_clean: str | None,
    findings: list[dict[str, Any]],
    missing_files: list[str],
) -> tuple[bool, int | None]:
    profdata_path = root / "pgo" / "merged.profdata"
    if profdata_path.is_file():
        profdata_present = True
        profdata_bytes: int | None = profdata_path.stat().st_size
    else:
        profdata_present = False
        profdata_bytes = None
        missing_files.append("pgo/merged.profdata")

    pgo_script_candidates = (
        "tools/check_pgo.sh",
        "scripts/check_pgo.sh",
        "pgo/check_pgo.sh",
    )
    if not any((root / rel).is_file() for rel in pgo_script_candidates):
        missing_files.append("tools/check_pgo.sh")

    if workflow_clean is not None:
        uses_pgo = ("check_pgo" in workflow_clean) or ("merged.profdata" in workflow_clean)
        has_guard = "BB_PGO_MAX_UNMATCHED" in workflow_clean
        if uses_pgo and not has_guard:
            findings.append(
                {
                    "id": "ci_missing_pgo_max_unmatched",
                    "category": "pgo_guard",
                    "severity": "warning",
                    "file": ".github/workflows/build.yml",
                    "message": (
                        ".github/workflows/build.yml invokes check_pgo or uses merged.profdata "
                        "without setting BB_PGO_MAX_UNMATCHED."
                    ),
                }
            )

    return profdata_present, profdata_bytes


def _check_gpu_tests(
    root: Path,
    workflow_clean: str | None,
    findings: list[dict[str, Any]],
    missing_files: list[str],
) -> tuple[list[str], list[str], list[str]]:
    skipped_slice_targets: list[str] = []
    unexecuted_exclude_from_all: list[str] = []
    windows_omitted_targets: list[str] = []

    # 2a. Linux truncated bash array slice in build.yml / run_gpu_tests.sh / gpu/run_tests.sh
    script_sources: list[tuple[str, str]] = []
    if workflow_clean is not None:
        script_sources.append((".github/workflows/build.yml", workflow_clean))
    for rel in ("run_gpu_tests.sh", "gpu/run_tests.sh"):
        path = root / rel
        if path.is_file():
            script_sources.append((rel, _strip_hash_comments(_read_text(path))))

    for rel, cleaned in script_sources:
        arrays = _parse_bash_arrays(cleaned, name_pattern="tests")
        caps = _parse_slice_caps(cleaned)
        if not caps:
            continue
        primary_array = arrays[0] if arrays else []
        for cap in caps:
            if primary_array and len(primary_array) > cap:
                skipped = primary_array[cap:]
                skipped_slice_targets.extend(skipped)
                findings.append(
                    {
                        "id": "linux_truncated_gpu_test_slice",
                        "category": "gpu_tests",
                        "severity": "error",
                        "file": rel,
                        "slice_limit": cap,
                        "array_length": len(primary_array),
                        "skipped_targets": skipped,
                        "message": (
                            f"{rel} slices tests[@]:0:{cap} out of {len(primary_array)} entries, "
                            "skipping: " + ", ".join(skipped)
                        ),
                    }
                )
            else:
                findings.append(
                    {
                        "id": "brittle_gpu_test_slice_cap",
                        "category": "gpu_tests",
                        "severity": "warning",
                        "file": rel,
                        "slice_limit": cap,
                        "message": (
                            f"{rel} uses a hardcoded slice cap tests[@]:0:{cap}; "
                            'prefer executing all "${tests[@]}".'
                        ),
                    }
                )

    # 2b. EXCLUDE_FROM_ALL test targets in gpu/CMakeLists.txt
    cmake_rel = "gpu/CMakeLists.txt"
    cmake_path = root / cmake_rel
    if cmake_path.is_file():
        cmake_clean = _strip_hash_comments(_read_text(cmake_path))
        exclude_targets: list[str] = []
        for match in re.finditer(r"(?is)\badd_executable\s*\(([^)]*)\)", cmake_clean):
            tokens = match.group(1).split()
            if len(tokens) < 2:
                continue
            target_name = tokens[0].strip().strip('"').strip("'")
            upper_tokens = {t.upper() for t in tokens[1:]}
            if "EXCLUDE_FROM_ALL" in upper_tokens and (
                target_name.endswith("-test") or target_name.endswith("test")
            ):
                exclude_targets.append(target_name)
        exclude_targets = _dedupe_preserve(exclude_targets)

        if exclude_targets and workflow_clean is not None:
            for target in exclude_targets:
                token_re = re.compile(
                    rf"(?<![A-Za-z0-9_-]){re.escape(target)}(?![A-Za-z0-9_-])"
                )
                if not token_re.search(workflow_clean):
                    unexecuted_exclude_from_all.append(target)
            if unexecuted_exclude_from_all:
                findings.append(
                    {
                        "id": "exclude_from_all_unexecuted_tests",
                        "category": "gpu_tests",
                        "severity": "warning",
                        "file": cmake_rel,
                        "targets": unexecuted_exclude_from_all,
                        "message": (
                            "EXCLUDE_FROM_ALL GPU test target(s) not referenced in "
                            ".github/workflows/build.yml: "
                            + ", ".join(unexecuted_exclude_from_all)
                        ),
                    }
                )
    else:
        missing_files.append(cmake_rel)

    # 2c. Windows omitted GPU test targets in .github/workflows/build.yml
    if workflow_clean is not None:
        non_win_clean, win_clean = _extract_windows_job_block(workflow_clean)
        linux_tests: set[str] = set()
        for arr in _parse_bash_arrays(non_win_clean, name_pattern="tests"):
            for item in arr:
                linux_tests.add(item[:-4] if item.lower().endswith(".exe") else item)
        for match in re.finditer(r"(?<![A-Za-z0-9_-])([A-Za-z0-9_][A-Za-z0-9_-]*-test)(?:\.exe)?\b", non_win_clean):
            linux_tests.add(match.group(1))

        win_tests: set[str] = set()
        for arr in _parse_bash_arrays(workflow_clean, name_pattern="win_tests|windows_tests"):
            for item in arr:
                win_tests.add(item[:-4] if item.lower().endswith(".exe") else item)
        if win_clean:
            for match in re.finditer(r"(?<![A-Za-z0-9_-])([A-Za-z0-9_][A-Za-z0-9_-]*-test)(?:\.exe)?\b", win_clean):
                win_tests.add(match.group(1))

        if linux_tests and win_tests:
            omitted = sorted(linux_tests - win_tests)
            if omitted:
                windows_omitted_targets = omitted
                findings.append(
                    {
                        "id": "windows_omitted_gpu_tests",
                        "category": "gpu_tests",
                        "severity": "warning",
                        "file": ".github/workflows/build.yml",
                        "targets": omitted,
                        "message": (
                            "Linux GPU test target(s) omitted from the Windows job: "
                            + ", ".join(omitted)
                        ),
                    }
                )

    return (
        _dedupe_preserve(skipped_slice_targets),
        _dedupe_preserve(unexecuted_exclude_from_all),
        _dedupe_preserve(windows_omitted_targets),
    )


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 5 checks against repo_root."""
    findings: list[dict[str, Any]] = []
    missing_files: list[str] = []

    workflow_rel = ".github/workflows/build.yml"
    workflow_path = repo_root / workflow_rel
    workflow_clean: str | None = None
    if workflow_path.is_file():
        workflow_clean = _strip_hash_comments(_read_text(workflow_path))
    else:
        missing_files.append(workflow_rel)

    profdata_present, profdata_bytes = _check_pgo_guard(
        repo_root, workflow_clean, findings, missing_files
    )
    skipped_slice_targets, unexecuted_exclude_from_all, windows_omitted_targets = (
        _check_gpu_tests(repo_root, workflow_clean, findings, missing_files)
    )

    counts = {
        "pgo_guard": sum(1 for f in findings if f["category"] == "pgo_guard"),
        "gpu_tests": sum(1 for f in findings if f["category"] == "gpu_tests"),
    }
    return {
        "profdata_present": profdata_present,
        "profdata_bytes": profdata_bytes,
        "skipped_slice_targets": skipped_slice_targets,
        "unexecuted_exclude_from_all_targets": unexecuted_exclude_from_all,
        "windows_omitted_targets": windows_omitted_targets,
        "findings": findings,
        "missing_files": sorted(set(missing_files)),
        "counts": counts,
        "total_findings": len(findings),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit PGO unmatched guard and skipped GPU C++ test targets."
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        default=".",
        help="Path to repository root (default: current directory).",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when total_findings > 0.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root)
    if not repo_root.exists() or not repo_root.is_dir():
        print(f"error: invalid --repo-root: {repo_root}", file=sys.stderr)
        return 2

    report = audit_repo(repo_root)
    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(
            f"pgo/gpu-tests audit: {report['total_findings']} finding(s) "
            f"(pgo_guard={report['counts']['pgo_guard']}, "
            f"gpu_tests={report['counts']['gpu_tests']})"
        )
        for finding in report["findings"]:
            print(f"- [{finding['severity']}] {finding['id']} ({finding['file']}): {finding['message']}")

    if args.strict and report["total_findings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
