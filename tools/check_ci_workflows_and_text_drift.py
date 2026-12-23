# Teaching guide — What it does: Audits CI workflow path filters, Python placement vs check.yml exclusions, Windows gnullvm CI guards, and user-facing text drift (Refs #695, #671, #626, #628).
# How it fits: Runs standalone or via unittest/pytest as a read-only Wave 5 gate against --root; works with post-Wave-Train-15 check.yml exclusions and flags regressions.
# What to read next: tests/test_wave45_ci_workflows_and_text_drift.py, .github/workflows/check.yml, .github/workflows/apple-ios.yml, and .github/workflows/apple-gpu.yml.
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path
from typing import Any

APPLE_IOS_REQUIRED_PATHS = (
    "crates/runtime/**",
    "crates/core/**",
    "Cargo.toml",
    "Cargo.lock",
)
APPLE_GPU_REQUIRED_PATHS = (
    "apple/**",
    "gpu/**",
)
STANDARD_PY_PREFIXES = (
    "tools/",
    "tests/",
    "packaging/",
    "gpu/third_party/",
)
NOT_PATH_RE = re.compile(r'-not\s+-path\s+"([^"]+)"')
PREPARE_COUNT_RE = re.compile(r"\b(\d+)\s+files?\b", re.IGNORECASE)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _extract_workflow_paths_block(text: str) -> list[str]:
    """Extract entries from top-level `paths:` list(s) inside a GitHub Actions YAML file."""
    entries: list[str] = []
    lines = text.splitlines()
    in_paths = False
    paths_indent = -1
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if re.match(r"^paths\s*:\s*$", stripped):
            in_paths = True
            paths_indent = indent
            continue
        if in_paths:
            if indent <= paths_indent:
                in_paths = False
                continue
            if stripped.startswith("- "):
                item = stripped[2:].strip().strip('"').strip("'")
                if item:
                    entries.append(item)
    return entries


def _check_workflow_paths(root: Path) -> dict[str, Any]:
    ios_path = root / ".github/workflows/apple-ios.yml"
    gpu_path = root / ".github/workflows/apple-gpu.yml"
    findings: list[str] = []

    ios_entries: list[str] = []
    ios_missing: list[str] = []
    if ios_path.is_file():
        ios_entries = _extract_workflow_paths_block(_read_text(ios_path))
        ios_missing = [p for p in APPLE_IOS_REQUIRED_PATHS if p not in ios_entries]
        if ios_missing:
            findings.append(
                ".github/workflows/apple-ios.yml paths filter omits: " + ", ".join(ios_missing) + "."
            )

    gpu_entries: list[str] = []
    gpu_missing: list[str] = []
    if gpu_path.is_file():
        gpu_entries = _extract_workflow_paths_block(_read_text(gpu_path))
        gpu_missing = [p for p in APPLE_GPU_REQUIRED_PATHS if p not in gpu_entries]
        if gpu_missing:
            findings.append(
                ".github/workflows/apple-gpu.yml paths filter omits: " + ", ".join(gpu_missing) + "."
            )

    return {
        "id": "workflow_paths",
        "issue": "#695",
        "apple_ios_exists": ios_path.is_file(),
        "apple_ios_paths": ios_entries,
        "apple_ios_missing": ios_missing,
        "apple_gpu_exists": gpu_path.is_file(),
        "apple_gpu_paths": gpu_entries,
        "apple_gpu_missing": gpu_missing,
        "findings": findings,
    }


def _extract_python_exclusions(check_yml_text: str) -> list[str]:
    for line in check_yml_text.splitlines():
        if "find ." in line and '*.py' in line:
            return NOT_PATH_RE.findall(line)
    # Fallback: scan full text if the find invocation spans multiple lines.
    if "Enforce no Python runtime files" in check_yml_text:
        section = check_yml_text.split("Enforce no Python runtime files", 1)[1]
        block = section.split("if [", 1)[0]
        return NOT_PATH_RE.findall(block)
    return []


def _matches_any_find_exclusion(rel_posix: str, patterns: list[str]) -> bool:
    candidate = f"./{rel_posix}"
    for pattern in patterns:
        if fnmatch.fnmatchcase(candidate, pattern):
            return True
    return False


def _check_python_placement(root: Path) -> dict[str, Any]:
    check_yml = root / ".github/workflows/check.yml"
    exclusions: list[str] = []
    if check_yml.is_file():
        exclusions = _extract_python_exclusions(_read_text(check_yml))

    all_py: list[str] = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        # Skip hidden directories such as .git/ or .venv/ just like `find -not -path "*/.*"`.
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        all_py.append(rel)

    unexcluded_py: list[str] = []
    nonstandard_py: list[str] = []
    for rel in all_py:
        if not rel.startswith(STANDARD_PY_PREFIXES):
            nonstandard_py.append(rel)
        if check_yml.is_file() and not _matches_any_find_exclusion(rel, exclusions):
            unexcluded_py.append(rel)

    findings: list[str] = []
    if check_yml.is_file() and not exclusions:
        findings.append(
            ".github/workflows/check.yml is missing 'Enforce no Python runtime files' find exclusions."
        )
    elif unexcluded_py:
        findings.append(
            "Python file(s) not excluded by check.yml 'Enforce no Python runtime files': "
            + ", ".join(unexcluded_py)
            + "."
        )

    return {
        "id": "python_placement",
        "issue": "#626",
        "check_yml_exists": check_yml.is_file(),
        "exclusions": exclusions,
        "total_py_files": len(all_py),
        "unexcluded_py_files": unexcluded_py,
        "nonstandard_py_locations": nonstandard_py,
        "findings": findings,
    }


def _extract_job_block(yaml_text: str, job_name: str) -> str:
    lines = yaml_text.splitlines()
    start_idx: int | None = None
    job_indent = -1
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == f"{job_name}:":
            start_idx = i + 1
            job_indent = len(line) - len(line.lstrip(" "))
            break
    if start_idx is None:
        return ""
    collected: list[str] = []
    for line in lines[start_idx:]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            indent = len(line) - len(line.lstrip(" "))
            if indent <= job_indent:
                break
        collected.append(line)
    return "\n".join(collected)


def _check_windows_ci_guards(root: Path) -> dict[str, Any]:
    check_yml = root / ".github/workflows/check.yml"
    build_yml = root / ".github/workflows/build.yml"
    pkg_win = root / "packaging/windows/package.sh"
    rust_faces = root / "packaging/rust_faces.sh"

    findings: list[str] = []
    check_has_jobs_cap = False
    check_has_pacman_sy = False
    build_win_pacman_missing_sy = False
    scripts_missing_target_dir: list[str] = []

    if check_yml.is_file():
        check_text = _read_text(check_yml)
        if "cargo test --workspace --target x86_64-pc-windows-gnullvm" in check_text:
            check_has_jobs_cap = bool(
                re.search(
                    r"CARGO_BUILD_JOBS\s*=\s*\d+\s+cargo\s+test\s+--workspace\s+--target\s+x86_64-pc-windows-gnullvm",
                    check_text,
                )
            )
            if not check_has_jobs_cap:
                findings.append(
                    ".github/workflows/check.yml runs cargo test --workspace --target "
                    "x86_64-pc-windows-gnullvm without CARGO_BUILD_JOBS=<N>."
                )
        if "pacman " in check_text:
            check_has_pacman_sy = "pacman -Sy" in check_text
            if not check_has_pacman_sy:
                findings.append(
                    ".github/workflows/check.yml invokes pacman without refreshing the MSYS2 sync DB (-Sy)."
                )

    if build_yml.is_file():
        win_block = _extract_job_block(_read_text(build_yml), "windows")
        if win_block and "pacman -S " in win_block and "pacman -Sy" not in win_block:
            build_win_pacman_missing_sy = True
            findings.append(
                ".github/workflows/build.yml windows job uses `pacman -S` without `-Sy` DB refresh."
            )

    for script_path in (pkg_win, rust_faces):
        if not script_path.is_file():
            continue
        text = _read_text(script_path)
        if "CARGO_TARGET_DIR" not in text:
            rel = script_path.relative_to(root).as_posix()
            scripts_missing_target_dir.append(rel)

    if scripts_missing_target_dir:
        findings.append(
            "Packaging script(s) do not document/isolate CARGO_TARGET_DIR against dylib std races: "
            + ", ".join(scripts_missing_target_dir)
            + "."
        )

    return {
        "id": "windows_ci_guards",
        "issue": "#628",
        "check_yml_has_cargo_build_jobs": check_has_jobs_cap,
        "check_yml_has_pacman_sy": check_has_pacman_sy,
        "build_yml_windows_pacman_missing_sy": build_win_pacman_missing_sy,
        "scripts_missing_cargo_target_dir": scripts_missing_target_dir,
        "findings": findings,
    }


def _check_text_drift(root: Path) -> dict[str, Any]:
    prepare_rs = root / "crates/core/src/prepare.rs"
    probe_c = root / "src/probe.c"
    win_readme = root / "packaging/windows/README-Uncharted.txt"

    findings: list[str] = []
    prepare_has_install_json = False
    prepare_hardcoded_counts: list[str] = []
    probe_mentions_prepare_py = False
    readme_raw_mouse_102 = False

    if prepare_rs.is_file():
        text = _read_text(prepare_rs)
        prepare_has_install_json = "install.json" in text
        for line in text.splitlines():
            if any(tok in line.lower() for tok in ("wrote", "written", "created")):
                for match in PREPARE_COUNT_RE.findall(line):
                    prepare_hardcoded_counts.append(f"{match} files")
        if prepare_has_install_json and prepare_hardcoded_counts:
            findings.append(
                "crates/core/src/prepare.rs contains hardcoded written-file count message(s) "
                f"({', '.join(sorted(set(prepare_hardcoded_counts)))}) alongside install.json output."
            )

    if probe_c.is_file():
        text = _read_text(probe_c)
        if "prepare.py" in text:
            probe_mentions_prepare_py = True
            findings.append("src/probe.c still references stale prepare.py in user-facing text.")

    if win_readme.is_file():
        text = _read_text(win_readme)
        if re.search(r"raw[- ]mouse.{0,80}\b1\.02\b|\b1\.02\b.{0,80}raw[- ]mouse", text, re.IGNORECASE | re.DOTALL):
            readme_raw_mouse_102 = True
            findings.append(
                "packaging/windows/README-Uncharted.txt references raw-mouse revision 1.02 instead of 01.00."
            )

    return {
        "id": "text_drift",
        "issue": "#671",
        "prepare_rs_exists": prepare_rs.is_file(),
        "prepare_rs_has_install_json": prepare_has_install_json,
        "prepare_rs_hardcoded_counts": sorted(set(prepare_hardcoded_counts)),
        "probe_c_exists": probe_c.is_file(),
        "probe_c_mentions_prepare_py": probe_mentions_prepare_py,
        "windows_readme_exists": win_readme.is_file(),
        "windows_readme_raw_mouse_102": readme_raw_mouse_102,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved_root = root.resolve()
    checks = [
        _check_workflow_paths(resolved_root),
        _check_python_placement(resolved_root),
        _check_windows_ci_guards(resolved_root),
        _check_text_drift(resolved_root),
    ]
    all_findings: list[str] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved_root),
        "issues": ["#695", "#671", "#626", "#628"],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {check["id"]: check for check in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"CI Workflows & Text Drift Audit ({', '.join(report['issues'])})",
        f"Root: {report['root']}",
        f"Status: {report['status']} ({report['finding_count']} finding(s))",
        "",
    ]
    for check_id, check in report["checks"].items():
        state = "OK" if not check["findings"] else f"FINDINGS ({len(check['findings'])})"
        lines.append(f"[{state}] {check_id} ({check['issue']})")
        for item in check["findings"]:
            lines.append(f"  - {item}")
        if check_id == "python_placement" and check["nonstandard_py_locations"]:
            lines.append(
                "  [info] Non-standard .py inventory (relocation candidates): "
                + ", ".join(check["nonstandard_py_locations"])
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit CI workflow path filters, Python placement exclusions, Windows gnullvm guards, and text drift."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory to audit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any workflow or text-drift findings are reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text(report))

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
