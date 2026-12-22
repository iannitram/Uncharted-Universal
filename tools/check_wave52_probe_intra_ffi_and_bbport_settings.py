# Teaching guide — What it does: Audits src/probe.c leftovers, intra-crate runtime extern "C" FFI, bbport_settings convergence, and bbnet CMake/shim guards.
# How it fits: Wave Train 22 (Wave 52, Refs #1014, #959, #1000, #963, GPL-2.0-only).
# What to read next: docs/wave52-probe-intra-ffi-and-bbport-settings-plan.md and tests/test_wave52_probe_intra_ffi_and_bbport_settings.py
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 52
ISSUES = [1014, 959, 1000, 963]
CHECKER_ISSUES = ISSUES

INTRA_CRATE_EXTERNS = (
    "runtime_file_open",
    "runtime_file_read",
    "runtime_file_close",
    "runtime_file_user_dir",
    "runtime_ndgi_set",
)
SPLIT_APPCONTENT_EXPORTS = (
    "sceAppContentAddcontMount",
    "sceAppContentAddcontEnqueueDownload",
    "sceAppContentDownloadDataGetAvailableSpaceKb",
)
EXPECTED_OUTPUT_WIDTHS = (1280, 1600, 1920, 2560, 2880, 3200, 3840, 5120)
DEAD_BLOODBORNE_EFFECTS = (
    "cheat_no_death",
    "cheat_rally_no_decay",
    "tweak_no_rally",
    "tweak_ragdoll",
    "effect_chromatic_aberration",
    "model_lod",
)

_EXTERN_C_BLOCK_START_RE = re.compile(r'\bextern\s+"C"\s*\{')
_EXTERN_C_FN_RE = re.compile(r'\bextern\s+"C"\s+fn\s+([A-Za-z_][A-Za-z0-9_]*)\b')
_FN_DECL_RE = re.compile(r"\bfn\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_OUTPUT_WIDTHS_RE = re.compile(
    r"\bOutputWidths\s*(?:\[\s*\d*\s*\])?\s*=\s*\{([^}]*)\}", re.DOTALL
)
_PROBE_DUP_RE = re.compile(
    r"\b(sfo_value|apply_patches|movbe_decode|runtime_fault_recover|"
    r"find_masked|find_pattern|find_unique_pattern)\s*\("
)
_APPCONTENT_DEF_RE = re.compile(
    r"\bfn\s+(" + "|".join(SPLIT_APPCONTENT_EXPORTS) + r")\b"
)
_DEAD_EFFECT_RE = re.compile(r"\b(" + "|".join(DEAD_BLOODBORNE_EFFECTS) + r")\b")
_IF_BB_ONLINE_RE = re.compile(r"^\s*if\s*\(\s*BB_ONLINE\s*\)", re.IGNORECASE)
_CMAKE_IF_RE = re.compile(r"^\s*if\s*\(", re.IGNORECASE)
_CMAKE_ENDIF_RE = re.compile(r"^\s*endif\s*\(", re.IGNORECASE)
_CPP_BB_ONLINE_GUARD_RE = re.compile(
    r"^\s*#\s*(?:ifdef\s+BB_ONLINE|if\s+defined\s*\(\s*BB_ONLINE\s*\))\b"
)
_CPP_IF_RE = re.compile(r"^\s*#\s*(?:if|ifdef|ifndef)\b")
_CPP_ENDIF_RE = re.compile(r"^\s*#\s*endif\b")


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(code: str, rel_file: str, line: int, message: str) -> dict[str, Any]:
    return {"code": code, "file": rel_file, "line": line, "message": message}


def find_intra_crate_runtime_externs(text: str) -> list[tuple[int, str]]:
    """Return (line_number, symbol_name) for intra-crate runtime extern \"C\" decls."""
    matches: list[tuple[int, str]] = []
    in_extern_block = False
    brace_depth = 0
    for lineno, line in enumerate(text.splitlines(), start=1):
        code = line.split("//", 1)[0]
        direct = _EXTERN_C_FN_RE.search(code)
        if direct and direct.group(1) in INTRA_CRATE_EXTERNS:
            matches.append((lineno, direct.group(1)))
            continue
        if not in_extern_block and _EXTERN_C_BLOCK_START_RE.search(code):
            in_extern_block = True
            brace_depth = code.count("{") - code.count("}")
            fn_match = _FN_DECL_RE.search(code)
            if fn_match and fn_match.group(1) in INTRA_CRATE_EXTERNS:
                matches.append((lineno, fn_match.group(1)))
            if brace_depth <= 0:
                in_extern_block = False
                brace_depth = 0
            continue
        if in_extern_block:
            fn_match = _FN_DECL_RE.search(code)
            if fn_match and fn_match.group(1) in INTRA_CRATE_EXTERNS:
                matches.append((lineno, fn_match.group(1)))
            brace_depth += code.count("{") - code.count("}")
            if brace_depth <= 0:
                in_extern_block = False
                brace_depth = 0
    return matches


def extract_output_widths(header_text: str) -> list[int]:
    """Extract integer width entries from OutputWidths[] in a C/C++ header."""
    match = _OUTPUT_WIDTHS_RE.search(header_text)
    if not match:
        return []
    return [int(val) for val in re.findall(r"\b\d+\b", match.group(1))]


def _check_probe_and_bloodborne_leftovers(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    probe_rel = "src/probe.c"
    probe_text = _read_text(repo_root / probe_rel)
    if probe_text is not None:
        in_guest_hooks = False
        brace_depth = 0
        for lineno, line in enumerate(probe_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            dup = _PROBE_DUP_RE.search(code)
            if dup and not code.lstrip().startswith("*"):
                findings.append(
                    _finding(
                        "PROBE_DUPLICATE_RUNTIME_LOGIC",
                        probe_rel,
                        lineno,
                        f"src/probe.c references duplicated runtime helper '{dup.group(1)}'",
                    )
                )
            if not in_guest_hooks and re.search(r"\binstall_guest_hooks\s*\(", code):
                if "{" in code:
                    in_guest_hooks = True
                    brace_depth = code.count("{") - code.count("}")
                elif not code.rstrip().endswith(";"):
                    in_guest_hooks = True
                    brace_depth = 0
            elif in_guest_hooks:
                if "VirtualAlloc" in code:
                    findings.append(
                        _finding(
                            "PROBE_DUPLICATE_RUNTIME_LOGIC",
                            probe_rel,
                            lineno,
                            "Win32-only VirtualAlloc inside install_guest_hooks breaks Linux BB_GUEST_HOOKS",
                        )
                    )
                brace_depth += code.count("{") - code.count("}")
                if brace_depth <= 0 and "}" in code:
                    in_guest_hooks = False
                    brace_depth = 0

    entry_rel = "crates/runtime/src/loader/entry.rs"
    entry_text = _read_text(repo_root / entry_rel)
    if entry_text is not None:
        for lineno, line in enumerate(entry_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if "RestartPlan::RunSh" in code or '"run.sh"' in code or '"Bloodborne"' in code:
                findings.append(
                    _finding(
                        "RUNTIME_RUNSH_OR_BLOODBORNE_FALLBACK",
                        entry_rel,
                        lineno,
                        "loader/entry.rs retains RestartPlan::RunSh, run.sh, or Bloodborne fallback title",
                    )
                )

    lib_rel = "crates/runtime/src/lib.rs"
    lib_text = _read_text(repo_root / lib_rel)
    if lib_text is not None:
        for lineno, line in enumerate(lib_text.splitlines(), start=1):
            if "#![allow(unused_variables)]" in line or "no game loader yet" in line.lower():
                findings.append(
                    _finding(
                        "RUNTIME_LIB_UNUSED_VARS_ALLOW",
                        lib_rel,
                        lineno,
                        "crates/runtime/src/lib.rs retains crate-wide allow(unused_variables) or stale loader comment",
                    )
                )

    return {
        "id": "check_probe_and_bloodborne_leftovers",
        "issue": 1014,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_runtime_intra_ffi_and_appcontent(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    for rel in (
        "crates/runtime/src/services.rs",
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/pad/hooks.rs",
    ):
        text = _read_text(repo_root / rel)
        if text is None:
            continue
        for lineno, sym in find_intra_crate_runtime_externs(text):
            findings.append(
                _finding(
                    "RUNTIME_INTRA_CRATE_EXTERN_C",
                    rel,
                    lineno,
                    f"Intra-crate extern \"C\" declaration for '{sym}' should be a direct crate:: call",
                )
            )

    services_rel = "crates/runtime/src/services.rs"
    services_text = _read_text(repo_root / services_rel)
    if services_text is not None:
        in_invitation_term = False
        brace_depth = 0
        for lineno, line in enumerate(services_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            app_match = _APPCONTENT_DEF_RE.search(code)
            if app_match:
                findings.append(
                    _finding(
                        "SPLIT_APPCONTENT_IN_SERVICES",
                        services_rel,
                        lineno,
                        f"AppContent export '{app_match.group(1)}' belongs in crates/runtime/src/content.rs",
                    )
                )
            if not in_invitation_term and re.search(r"\bfn\s+invitation_term\b", code):
                in_invitation_term = True
                brace_depth = code.count("{") - code.count("}")
                if "DIALOGS[" in code and "dialog_term(" not in code:
                    findings.append(
                        _finding(
                            "DIRECT_INVITATION_DIALOG_MUTATION",
                            services_rel,
                            lineno,
                            "invitation_term mutates DIALOGS[] directly instead of calling dialog_term(INVITATION)",
                        )
                    )
                if brace_depth <= 0 and "}" in code:
                    in_invitation_term = False
            elif in_invitation_term:
                if "DIALOGS[" in code and "dialog_term(" not in code:
                    findings.append(
                        _finding(
                            "DIRECT_INVITATION_DIALOG_MUTATION",
                            services_rel,
                            lineno,
                            "invitation_term mutates DIALOGS[] directly instead of calling dialog_term(INVITATION)",
                        )
                    )
                brace_depth += code.count("{") - code.count("}")
                if brace_depth <= 0 and "}" in code:
                    in_invitation_term = False
                    brace_depth = 0

    host_rel = "crates/runtime/src/abi/host.rs"
    host_text = _read_text(repo_root / host_rel)
    if host_text is not None:
        resolve_lines: list[int] = []
        report_lines: list[int] = []
        for lineno, line in enumerate(host_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if re.search(r"\bfn\s+resolve_chain\b", code):
                resolve_lines.append(lineno)
            if re.search(r"\bfn\s+report_modules\b", code):
                report_lines.append(lineno)
        if len(resolve_lines) > 1:
            findings.append(
                _finding(
                    "DUPLICATE_ABI_HOST_RESOLVE_CHAIN",
                    host_rel,
                    resolve_lines[1],
                    f"Duplicate fn resolve_chain definitions at lines {resolve_lines}",
                )
            )
        if len(report_lines) > 1:
            findings.append(
                _finding(
                    "DUPLICATE_ABI_HOST_RESOLVE_CHAIN",
                    host_rel,
                    report_lines[1],
                    f"Duplicate fn report_modules definitions at lines {report_lines}",
                )
            )

    return {
        "id": "check_runtime_intra_ffi_and_appcontent",
        "issue": 959,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_bbport_settings_convergence(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    hdr_rel = "gpu/shim/bbport_settings.h"
    hdr_text = _read_text(repo_root / hdr_rel)
    if hdr_text is not None:
        widths = extract_output_widths(hdr_text)
        if widths:
            missing = [w for w in EXPECTED_OUTPUT_WIDTHS if w not in widths]
            if missing:
                line_no = 1
                for idx, line in enumerate(hdr_text.splitlines(), start=1):
                    if "OutputWidths" in line:
                        line_no = idx
                        break
                findings.append(
                    _finding(
                        "BBPORT_OUTPUT_WIDTHS_MISMATCH",
                        hdr_rel,
                        line_no,
                        f"OutputWidths missing launcher widths: {missing}",
                    )
                )
        for lineno, line in enumerate(hdr_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            eff = _DEAD_EFFECT_RE.search(code)
            if eff:
                findings.append(
                    _finding(
                        "BBPORT_DEAD_BLOODBORNE_EFFECTS",
                        hdr_rel,
                        lineno,
                        f"Dead Bloodborne effect/setting '{eff.group(1)}' remains in bbport_settings.h",
                    )
                )

    cpp_rel = "gpu/shim/bbport_settings.cpp"
    cpp_text = _read_text(repo_root / cpp_rel)
    if cpp_text is not None:
        for lineno, line in enumerate(cpp_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            eff = _DEAD_EFFECT_RE.search(code)
            if eff:
                findings.append(
                    _finding(
                        "BBPORT_DEAD_BLOODBORNE_EFFECTS",
                        cpp_rel,
                        lineno,
                        f"Dead Bloodborne effect/setting '{eff.group(1)}' remains in bbport_settings.cpp",
                    )
                )
            if "DetectDeviceProfile" in code or "bbport.ini" in code:
                findings.append(
                    _finding(
                        "BBPORT_DUPLICATE_DEVICE_PROFILE",
                        cpp_rel,
                        lineno,
                        "bbport_settings.cpp retains DetectDeviceProfile or legacy bbport.ini persistence",
                    )
                )

    return {
        "id": "check_bbport_settings_convergence",
        "issue": 1000,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_bbnet_cmake_option_and_link_dedup(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    cmake_rel = "gpu/CMakeLists.txt"
    cmake_text = _read_text(repo_root / cmake_rel)
    if cmake_text is not None:
        has_option = re.search(r"\boption\s*\(\s*BB_ONLINE\b", cmake_text) is not None
        if_stack: list[bool] = []
        in_bbgpu_link = False
        for lineno, line in enumerate(cmake_text.splitlines(), start=1):
            code = line.split("#", 1)[0]
            if _IF_BB_ONLINE_RE.search(code):
                if_stack.append(True)
            elif _CMAKE_IF_RE.search(code):
                if_stack.append(False)
            elif _CMAKE_ENDIF_RE.search(code):
                if if_stack:
                    if_stack.pop()
            if re.search(r"\btarget_link_libraries\s*\(\s*bbgpu\b", code):
                in_bbgpu_link = True
            if in_bbgpu_link:
                if re.search(r"\bbbnet\b", code) and not (has_option and any(if_stack)):
                    findings.append(
                        _finding(
                            "BBNET_UNCONDITIONAL_CMAKE_LINK",
                            cmake_rel,
                            lineno,
                            "target_link_libraries(bbgpu ...) links bbnet without option(BB_ONLINE)/if(BB_ONLINE) guard",
                        )
                    )
                if ")" in code:
                    in_bbgpu_link = False

    shim_rel = "gpu/shim/bbgpu.cpp"
    shim_text = _read_text(repo_root / shim_rel)
    if shim_text is not None:
        guard_stack: list[bool] = []
        for lineno, line in enumerate(shim_text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if _CPP_BB_ONLINE_GUARD_RE.search(code):
                guard_stack.append(True)
                continue
            if _CPP_IF_RE.search(code):
                guard_stack.append(False)
                continue
            if _CPP_ENDIF_RE.search(code):
                if guard_stack:
                    guard_stack.pop()
                continue
            if re.search(r"\bbbnet_register\s*\(", code) and not any(guard_stack):
                findings.append(
                    _finding(
                        "BBNET_UNGUARDED_SHIM_REGISTER",
                        shim_rel,
                        lineno,
                        "bbnet_register() is called without #ifdef BB_ONLINE / #if defined(BB_ONLINE) guard",
                    )
                )

    return {
        "id": "check_bbnet_cmake_option_and_link_dedup",
        "issue": 963,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 52 checks for #1014, #959, #1000, and #963."""
    root = Path(repo_root)
    checks = [
        _check_probe_and_bloodborne_leftovers(root),
        _check_runtime_intra_ffi_and_appcontent(root),
        _check_bbport_settings_convergence(root),
        _check_bbnet_cmake_option_and_link_dedup(root),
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 52 probe retirement, intra-crate FFI, bbport_settings, and bbnet guards."
    )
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
        help="Return exit code 1 if any finding is reported.",
    )
    args = parser.parse_args(argv)
    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report["ok"] else "FINDINGS"
        print(f"wave52 probe/ffi/bbport_settings [{status}]: {report['finding_count']} finding(s)")
        for check in report["checks"]:
            for item in check["findings"]:
                print(f"  [{item['code']}] {item['file']}:{item['line']} {item['message']}")
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
