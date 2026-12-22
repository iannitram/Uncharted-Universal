# Teaching guide — What it does: Audits Windows CLANG64/gnullvm packaging, OOM/rayon guards, Stage 3.17e C deletion, Win32 cbindgen, and 7 probe.c patches.
# How it fits: Wave Train 23 (Wave 53, Wave 3) read-only stdlib checker for #639, #641, #626, #628, #619, #877, #911 (GPL-2.0-only).
# What to read next: docs/wave53-apple-arm64-hle-and-win32-clang64-plan.md and tests/test_wave53_windows_clang64_and_probe_patches.py.

"""Wave 53 checker for Windows CLANG64 packaging, gnullvm guards, and probe.c patches."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 53
ISSUES = [639, 641, 626, 628, 619, 877, 911]
CHECKER_ISSUES = ISSUES

PROBE_CRITICAL_GUEST_PATCHES = (
    "patch_collection_skip",
    "patch_eop_tick_wait",
    "patch_job_sleep",
    "patch_null_binding_handler",
    "patch_job_lock_wait",
    "patch_u1_sticky",
    "patch_job_descriptor_guard",
)

UNLINKED_STAGE317E_C_FILES = (
    "src/runtime_memory.c",
    "src/runtime_fiber.c",
    "src/runtime_thread.c",
    "src/cpu_patch.c",
    "src/red_zone.c",
)

_MSVC_RUSTFLAGS_RE = re.compile(r"CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS")
_RUST_HOST_TARGET_RE = re.compile(r"--target\s+\"?\$rust_host\"?")
_JOBS_CAP_RE = re.compile(r"\bCARGO_BUILD_JOBS\s*=\s*[1-4]\b")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _line_number(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _finding(code: str, file_path: str, line: int, message: str) -> dict[str, Any]:
    return {
        "code": code,
        "file": file_path,
        "line": line,
        "message": message,
    }


def find_missing_probe_patches_in_rust_loader(
    probe_c_text: str, rust_loader_text: str
) -> list[str]:
    """Return critical ``src/probe.c`` patches present in C but missing in Rust loader."""
    missing: list[str] = []
    for patch_name in PROBE_CRITICAL_GUEST_PATCHES:
        if patch_name in probe_c_text and patch_name not in rust_loader_text:
            missing.append(patch_name)
    return missing


def _check_windows_clang64_runtime_and_target_triple(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    pkg_rel = "packaging/windows/package.sh"
    pkg_text = _read_text(repo_root / pkg_rel)
    if pkg_text is not None:
        if "target/release/uncharted-run.exe" in pkg_text:
            findings.append(
                _finding(
                    "WINDOWS_PACKAGE_SHIPS_CARGO_FACE_RUNTIME",
                    pkg_rel,
                    _line_number(pkg_text, pkg_text.find("target/release/uncharted-run.exe")),
                    "packaging/windows/package.sh ships target/release/uncharted-run.exe instead of CLANG64 out/uncharted-run.exe with ldd check.",
                )
            )

        msvc_match = _MSVC_RUSTFLAGS_RE.search(pkg_text)
        host_match = _RUST_HOST_TARGET_RE.search(pkg_text)
        if (msvc_match or host_match) and "x86_64-pc-windows-gnullvm" not in pkg_text:
            match = msvc_match or host_match
            assert match is not None
            findings.append(
                _finding(
                    "WINDOWS_FACES_DEFAULT_TO_MSVC_HOST",
                    pkg_rel,
                    _line_number(pkg_text, match.start()),
                    "Windows packaging defaults to MSVC rustflags or $rust_host without explicit x86_64-pc-windows-gnullvm target.",
                )
            )

    return {
        "id": "check_windows_clang64_runtime_and_target_triple",
        "issue": 639,
        "ok": not findings,
        "findings": findings,
    }


def _check_windows_gnullvm_oom_and_rayon_target_isolation(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    pkg_rel = "packaging/windows/package.sh"
    pkg_text = _read_text(repo_root / pkg_rel)
    if pkg_text is not None and "cargo build" in pkg_text:
        if "CARGO_TARGET_DIR" not in pkg_text:
            findings.append(
                _finding(
                    "WINDOWS_PACKAGE_SHARED_CARGO_TARGET_DIR",
                    pkg_rel,
                    _line_number(pkg_text, pkg_text.find("cargo build")),
                    "packaging/windows/package.sh runs cargo build without isolating CARGO_TARGET_DIR (rayon dylib std race).",
                )
            )

    readme_rel = "packaging/windows/README.md"
    readme_text = _read_text(repo_root / readme_rel)
    if readme_text is not None and "x86_64-pc-windows-gnullvm" in readme_text:
        if not _JOBS_CAP_RE.search(readme_text):
            findings.append(
                _finding(
                    "WINDOWS_DOCS_MISSING_GNULLVM_JOBS_CAP",
                    readme_rel,
                    _line_number(readme_text, readme_text.find("x86_64-pc-windows-gnullvm")),
                    "packaging/windows/README.md mentions x86_64-pc-windows-gnullvm without documenting CARGO_BUILD_JOBS<=4.",
                )
            )

    return {
        "id": "check_windows_gnullvm_oom_and_rayon_target_isolation",
        "issue": 626,
        "ok": not findings,
        "findings": findings,
    }


def _check_stage317e_unlinked_c_and_win32_cbindgen_tests(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    for rel in UNLINKED_STAGE317E_C_FILES:
        if (repo_root / rel).is_file():
            findings.append(
                _finding(
                    "UNLINKED_STAGE317E_C_FILE_PRESENT",
                    rel,
                    1,
                    f"Unlinked Stage 3.17e C file still exists: {rel}",
                )
            )

    header_rel = "crates/runtime/tests/header.rs"
    header_text = _read_text(repo_root / header_rel)
    if header_text is not None and "_WIN32" not in header_text:
        findings.append(
            _finding(
                "HEADER_TEST_MISSING_WIN32_ASSERTION",
                header_rel,
                1,
                "crates/runtime/tests/header.rs lacks an explicit _WIN32 guard assertion.",
            )
        )

    c_main_rel = "crates/runtime/c/uncharted_run_main.c"
    c_main_text = _read_text(repo_root / c_main_rel)
    if c_main_text is not None and "M20" not in c_main_text:
        findings.append(
            _finding(
                "WIN32_C_MAIN_MISSING_M20_RULING",
                c_main_rel,
                1,
                "crates/runtime/c/uncharted_run_main.c lacks an explicit M20 exception marker or retirement note.",
            )
        )

    return {
        "id": "check_stage317e_unlinked_c_and_win32_cbindgen_tests",
        "issue": 619,
        "ok": not findings,
        "findings": findings,
    }


def _check_probe_seven_patches_and_linux_gpu_packaging(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    probe_rel = "src/probe.c"
    loader_rel = "crates/runtime/src/loader/entry.rs"
    probe_text = _read_text(repo_root / probe_rel)
    loader_text = _read_text(repo_root / loader_rel)
    if probe_text is not None and loader_text is not None:
        missing = find_missing_probe_patches_in_rust_loader(probe_text, loader_text)
        if missing:
            findings.append(
                _finding(
                    "UNPORTED_PROBE_GAMEPLAY_PATCHES",
                    loader_rel,
                    1,
                    f"Missing ported src/probe.c gameplay patches: {', '.join(missing)}",
                )
            )

    build_rs_rel = "crates/runtime/build.rs"
    build_rs_text = _read_text(repo_root / build_rs_rel)
    if build_rs_text is not None or loader_text is not None:
        combined = (build_rs_text or "") + "\n" + (loader_text or "")
        if "-no-pie" not in combined or "mallopt" not in combined:
            findings.append(
                _finding(
                    "LINUX_RUNTIME_MISSING_NO_PIE_OR_MALLOPT",
                    build_rs_rel,
                    1,
                    "Linux runtime is missing -no-pie linkage or mallopt(M_ARENA_MAX, 1) guard.",
                )
            )

    linux_pkg_rel = "packaging/linux/package.sh"
    linux_pkg_text = _read_text(repo_root / linux_pkg_rel)
    if linux_pkg_text is not None:
        missing_gpu_build = (
            "rust_faces.sh" in linux_pkg_text and "UNCHARTED_GPU_BUILD" not in linux_pkg_text
        )
        ships_probe = "bb-probe" in linux_pkg_text
        if missing_gpu_build or ships_probe:
            findings.append(
                _finding(
                    "LINUX_PACKAGE_MISSING_GPU_LINKED_RUNNER",
                    linux_pkg_rel,
                    1,
                    "packaging/linux/package.sh invokes rust_faces.sh without UNCHARTED_GPU_BUILD or ships bb-probe.",
                )
            )

    return {
        "id": "check_probe_seven_patches_and_linux_gpu_packaging",
        "issue": 911,
        "ok": not findings,
        "findings": findings,
    }


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 53 Wave 3 checks against ``repo_root``."""
    root = Path(repo_root)
    checks = [
        _check_windows_clang64_runtime_and_target_triple(root),
        _check_windows_gnullvm_oom_and_rayon_target_isolation(root),
        _check_stage317e_unlinked_c_and_win32_cbindgen_tests(root),
        _check_probe_seven_patches_and_linux_gpu_packaging(root),
    ]
    finding_count = sum(len(check["findings"]) for check in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [f"Wave {report['wave']} Windows/CLANG64/probe audit: {report['finding_count']} finding(s)"]
    for check in report["checks"]:
        status = "OK" if check["ok"] else "FAIL"
        lines.append(f"[{status}] {check['id']} (#{check['issue']})")
        for item in check["findings"]:
            lines.append(f"  - {item['code']} {item['file']}:{item['line']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to repository root (defaults to parent of tools/).",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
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
        print(_format_text(report))
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
