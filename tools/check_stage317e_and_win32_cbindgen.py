# Teaching guide — What it does: Audits Stage 3.17e src/*.c/h retirement, Windows uncharted_run_main.c M20 boundary, and cbindgen.toml _WIN32 guards (Refs #619, #877, #911).
# How it fits: Read-only Wave Train 16 Wave 2 checker complementing docs/stage-317e-win32-cbindgen-plan.md.
# What to read next: tests/test_wave46_stage317e_and_win32_cbindgen.py, docs/stage-317e-win32-cbindgen-plan.md, and crates/runtime/cbindgen.toml.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ORPHAN_C_FILES: tuple[str, ...] = (
    "src/runtime_memory.c",
    "src/runtime_fiber.c",
    "src/runtime_thread.c",
    "src/cpu_patch.c",
    "src/red_zone.c",
)
LEGACY_C_FILES: tuple[str, ...] = (
    "src/probe.c",
    "src/runtime_benchmark.c",
    "src/compat_win.c",
    "src/runtime.h",
)
KEY_FIBER_THREAD_EXPORTS: tuple[str, ...] = (
    "runtime_thread_tcb_offset",
    "runtime_thread_attach_host",
    "runtime_errno",
    "runtime_set_guest_fpu",
    "runtime_thread_spawn",
    "runtime_ndgi_set",
    "runtime_ndgi_is_open",
)

GPU_CMAKE = "gpu/CMakeLists.txt"
WIN_C_MAIN = "crates/runtime/c/uncharted_run_main.c"
RUST_BIN = "crates/runtime/src/bin/uncharted-run.rs"
CBINDGEN_TOML = "crates/runtime/cbindgen.toml"
RUNTIME_HEADER = "crates/runtime/include/uncharted_runtime.h"
HEADER_TEST_RS = "crates/runtime/tests/header.rs"

_WIN_DEFINE_RE = re.compile(r'"target_os\s*=\s*windows"\s*=\s*"_WIN32"')
_UNCHARTED_RUN_ADD_EXE_RE = re.compile(
    r"add_executable\s*\(\s*uncharted-run\b([^)]*)\)", re.DOTALL
)
_SRC_C_REF_RE = re.compile(r"(?:\.\./)?src/[A-Za-z0-9_./-]+\.c\b")
_GUARD_LINE_RE = re.compile(r"^\s*#\s*if\b.*$", re.MULTILINE)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _check_src_retirement(root: Path) -> dict[str, Any]:
    src_dir = root / "src"
    present_c: list[str] = []
    present_h: list[str] = []
    if src_dir.is_dir():
        for p in sorted(src_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if p.suffix == ".c":
                present_c.append(rel)
            elif p.suffix == ".h":
                present_h.append(rel)

    orphan_present = [rel for rel in ORPHAN_C_FILES if (root / rel).is_file()]
    legacy_present = [rel for rel in LEGACY_C_FILES if (root / rel).is_file()]

    cmake_path = root / GPU_CMAKE
    cmake_src_c_in_uncharted_run: list[str] = []
    if cmake_path.is_file():
        cmake_text = _read_text(cmake_path)
        for match in _UNCHARTED_RUN_ADD_EXE_RE.finditer(cmake_text):
            body = match.group(1)
            for src_match in _SRC_C_REF_RE.findall(body):
                cmake_src_c_in_uncharted_run.append(src_match)

    findings: list[dict[str, Any]] = []
    if orphan_present:
        findings.append(
            {
                "issue": 619,
                "check": "orphan_src_c_present",
                "path": "src/",
                "symbol": ", ".join(orphan_present),
                "message": f"Unlinked orphan C file(s) still present in src/: {', '.join(orphan_present)}.",
            }
        )
    if cmake_src_c_in_uncharted_run:
        findings.append(
            {
                "issue": 619,
                "check": "uncharted_run_links_src_c",
                "path": GPU_CMAKE,
                "symbol": ", ".join(cmake_src_c_in_uncharted_run),
                "message": (
                    f"{GPU_CMAKE} still links src/*.c into uncharted-run: "
                    f"{', '.join(cmake_src_c_in_uncharted_run)}."
                ),
            }
        )
    if "src/probe.c" in present_c:
        findings.append(
            {
                "issue": 911,
                "check": "probe_c_still_present",
                "path": "src/probe.c",
                "symbol": "src/probe.c",
                "message": "src/probe.c remains in tree pending #911 parity cutover before Stage 3.17e deletion.",
            }
        )

    return {
        "id": "src_retirement",
        "issues": [619, 911],
        "present_c_files": present_c,
        "present_h_files": present_h,
        "orphan_c_present": orphan_present,
        "legacy_present": legacy_present,
        "cmake_src_c_in_uncharted_run": cmake_src_c_in_uncharted_run,
        "findings": findings,
    }


def _check_win_c_entrypoint(root: Path) -> dict[str, Any]:
    win_c_main = root / WIN_C_MAIN
    rust_bin = root / RUST_BIN
    cmake_path = root / GPU_CMAKE

    win_c_main_exists = win_c_main.is_file()
    rust_bin_exists = rust_bin.is_file()
    cmake_links_c_main = False

    if cmake_path.is_file():
        cmake_text = _read_text(cmake_path)
        for match in _UNCHARTED_RUN_ADD_EXE_RE.finditer(cmake_text):
            if "uncharted_run_main.c" in match.group(1):
                cmake_links_c_main = True
                break

    findings: list[dict[str, Any]] = []
    if win_c_main_exists and cmake_links_c_main:
        findings.append(
            {
                "issue": 877,
                "check": "windows_uncharted_run_uses_c_main",
                "path": GPU_CMAKE,
                "symbol": "uncharted_run_main.c",
                "message": (
                    f"{GPU_CMAKE} still builds Windows uncharted-run from {WIN_C_MAIN} "
                    f"instead of pure-Rust {RUST_BIN} (M20 boundary, #877 Finding 1 / #911)."
                ),
            }
        )
    elif win_c_main_exists:
        findings.append(
            {
                "issue": 877,
                "check": "windows_c_main_file_exists",
                "path": WIN_C_MAIN,
                "symbol": "uncharted_run_main.c",
                "message": f"{WIN_C_MAIN} still exists in tree (M20 boundary, #877 Finding 1).",
            }
        )

    return {
        "id": "win_c_entrypoint",
        "issues": [877, 911],
        "win_c_main_exists": win_c_main_exists,
        "rust_bin_exists": rust_bin_exists,
        "cmake_links_c_main": cmake_links_c_main,
        "findings": findings,
    }


def _check_cbindgen_win32(root: Path) -> dict[str, Any]:
    cbindgen_path = root / CBINDGEN_TOML
    header_path = root / RUNTIME_HEADER
    header_test_path = root / HEADER_TEST_RS

    has_windows_define = False
    if cbindgen_path.is_file():
        has_windows_define = bool(_WIN_DEFINE_RE.search(_read_text(cbindgen_path)))

    exports_checked: dict[str, str] = {}
    missing_win32_guard: list[str] = []
    if header_path.is_file():
        header_text = _read_text(header_path)
        lines = header_text.splitlines()
        for sym in KEY_FIBER_THREAD_EXPORTS:
            sym_re = re.compile(rf"\b{re.escape(sym)}\s*\(")
            status = "absent"
            for idx, line in enumerate(lines):
                if sym_re.search(line):
                    # Walk backwards to nearest #if directive within 10 lines.
                    guard_line = ""
                    for back in range(idx - 1, max(-1, idx - 12), -1):
                        stripped = lines[back].strip()
                        if stripped.startswith("#if"):
                            guard_line = stripped
                            break
                        if stripped.startswith("#endif"):
                            break
                    if "__linux__" in guard_line and "_WIN32" in guard_line:
                        status = "guarded_linux_and_win32"
                    elif "__linux__" in guard_line and "_WIN32" not in guard_line:
                        status = "guarded_linux_only"
                        missing_win32_guard.append(sym)
                    else:
                        status = "unguarded_or_other"
                    break
            exports_checked[sym] = status

    header_test_checks_win32 = False
    if header_test_path.is_file():
        header_test_checks_win32 = "_WIN32" in _read_text(header_test_path)

    findings: list[dict[str, Any]] = []
    if cbindgen_path.is_file() and not has_windows_define:
        findings.append(
            {
                "issue": 877,
                "check": "cbindgen_missing_win32_define",
                "path": CBINDGEN_TOML,
                "symbol": '"target_os = windows" = "_WIN32"',
                "message": f'{CBINDGEN_TOML} omits "target_os = windows" = "_WIN32".',
            }
        )
    if missing_win32_guard:
        findings.append(
            {
                "issue": 877,
                "check": "header_missing_win32_guard",
                "path": RUNTIME_HEADER,
                "symbol": ", ".join(missing_win32_guard),
                "message": (
                    f"{RUNTIME_HEADER} guards export(s) behind __linux__ without _WIN32: "
                    f"{', '.join(missing_win32_guard)}."
                ),
            }
        )
    if header_test_path.is_file() and not header_test_checks_win32:
        findings.append(
            {
                "issue": 877,
                "check": "header_test_missing_win32_check",
                "path": HEADER_TEST_RS,
                "symbol": "_WIN32",
                "message": f"{HEADER_TEST_RS} does not verify _WIN32 header guards.",
            }
        )

    return {
        "id": "cbindgen_win32",
        "issues": [877],
        "has_windows_define": has_windows_define,
        "exports_checked": exports_checked,
        "missing_win32_guard": missing_win32_guard,
        "header_test_checks_win32": header_test_checks_win32,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved = root.resolve()
    checks = [
        _check_src_retirement(resolved),
        _check_win_c_entrypoint(resolved),
        _check_cbindgen_win32(resolved),
    ]
    all_findings: list[dict[str, Any]] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved),
        "issues": [619, 877, 911],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {c["id"]: c for c in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        "Stage 3.17e & Windows cbindgen Audit (#619, #877, #911)",
        f"Root: {report['root']}",
        f"Status: {report['status']} ({report['finding_count']} finding(s))",
        "",
    ]
    for check_id, check in report["checks"].items():
        state = "OK" if not check["findings"] else f"FINDINGS ({len(check['findings'])})"
        lines.append(f"[{state}] {check_id}")
        for item in check["findings"]:
            lines.append(f"  - [#{item['issue']}] {item['check']} @ {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Stage 3.17e src/ C retirement, uncharted_run_main.c, and cbindgen.toml _WIN32 guards."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to inspect.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when open findings remain.",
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
