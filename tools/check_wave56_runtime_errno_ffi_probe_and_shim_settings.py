# Teaching guide — What it does: Audits Wave 56 runtime convergence across ERRNO TLS, intra-crate FFI, src/probe.c retirement leftovers, bbport_settings, BB_ONLINE gating, pad SAFETY comments, and std::os portability.
# How it fits: Pure stdlib Wave 56 (Train 26, Neon Wave 2) static repository auditor covering issues #953, #959, #1014, #1000, #963, #829, and #827 under GPL-2.0-only.
# What to read next: tests/test_wave56_runtime_errno_ffi_probe_and_shim_settings.py and docs/wave56-runtime-convergence-and-gpu-wave64-pgo-plan.md.
"""Wave 56 Wave 2 static auditor for #953, #959, #1014, #1000, #963, #829, and #827."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 56
ISSUES = [953, 959, 1014, 1000, 963, 829, 827]
CHECKER_ISSUES = ISSUES

CANONICAL_RESOLUTIONS = (
    "1280x720",
    "1600x900",
    "1920x1080",
    "2560x1440",
    "2880x1620",
    "3200x1800",
    "3840x2160",
    "5120x2160",
)

_DEAD_BLOODBORNE_EFFECTS = (
    "cheat_no_death",
    "cheat_rally_no_decay",
    "tweak_no_rally",
    "tweak_ragdoll",
    "effect_chromatic_aberration",
)

_APPCONTENT_SYMBOLS = (
    "sceAppContentAddcontMount",
    "sceAppContentAddcontEnqueueDownload",
    "sceAppContentDownloadDataGetAvailableSpaceKb",
)

_BBNET_DEP_TOKENS = (
    "OpenSSL",
    "protobuf",
    "miniupnpc",
    "wepoll",
    "cpp-httplib",
    "np_tus.cpp",
)

_PROBE_DUP_SYMBOLS = (
    "sfo_value",
    "apply_patches",
    "movbe_decode",
    "bbgpu_fault_recover",
)

_PROBE_SCANNERS = (
    "find_masked",
    "find_pattern",
    "find_unique_pattern",
)

_ERRNO_TL_RE = re.compile(r"thread_local!\s*\{[^}]*\bERRNO\b", re.DOTALL)
_RUNTIME_ERRNO_FN_RE = re.compile(r"\bfn\s+runtime_errno\s*\(")
_ERRNO_MAP_SCE_RE = re.compile(r"0x8002_0000\s*\|\s*")
_ERRNO_WIN32_RE = re.compile(r"\bos::errno_from_win32\b|\berrno_from_win32\b")
_EXTERN_C_BLOCK_RE = re.compile(r'extern\s+"C"\s*\{')
_CFG_NOT_LOADER_RE = re.compile(r"#\[cfg\(not\(uncharted_loader\)\)\]")
_UNSAFE_BLOCK_RE = re.compile(r"\bunsafe\s*\{")
_STD_OS_RE = re.compile(r"\bstd::os::(?:unix|fd|windows)\b")
_OUTPUT_WIDTHS_4_RE = re.compile(r"\bOutputWidths\s*\[\s*4\s*\]")
_VBLANK_45_RE = re.compile(r"\bvblank_hz\s*==\s*45\b")
_STEREO_ANAGLYPH_4_RE = re.compile(r"\bStereoAnaglyph\s*=\s*4\b")
_BB_ONLINE_OPTION_RE = re.compile(r'option\s*\(\s*BB_ONLINE\b[^)]*\bOFF\s*\)')
_IF_BB_ONLINE_RE = re.compile(r"\bif\s*\(\s*BB_ONLINE\s*\)")
_LIBATRAC9_RE = re.compile(r"LibAtrac9[^\n;]*\.c\b")
_BLOODBORNE_STR_RE = re.compile(r'"Bloodborne"')


def _finding(code: str, issue: int, path: str, message: str, severity: str = "error") -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "path": path,
        "severity": severity,
        "message": message,
    }


def _result(issue: int, findings: list[dict[str, Any]], details: dict[str, Any]) -> dict[str, Any]:
    return {
        "issue": issue,
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details,
    }


def _read_text(root: Path, rel: str) -> str | None:
    target = root / rel
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _strip_line_comment(line: str) -> str:
    idx = line.find("//")
    return line if idx == -1 else line[:idx]


def audit_errno_tls_and_tables(repo_root: Path) -> dict[str, Any]:
    """Audit #953: single ERRNO TLS slot and shared FreeBSD/SCE errno mapping table."""
    findings: list[dict[str, Any]] = []
    files = (
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/sync.rs",
    )
    texts = {rel: _read_text(repo_root, rel) for rel in files}
    missing = [rel for rel, txt in texts.items() if txt is None]
    for rel in missing:
        findings.append(_finding("ERRNO_MISSING_FILE", 953, rel, f"Expected runtime file missing: {rel}."))

    guest_txt = texts["crates/runtime/src/file/guest.rs"] or ""
    kernel_txt = texts["crates/runtime/src/kernel.rs"] or ""
    if guest_txt and (_ERRNO_TL_RE.search(guest_txt) or _RUNTIME_ERRNO_FN_RE.search(guest_txt)):
        delegates = "kernel::errno_slot" in guest_txt or "crate::errno::" in guest_txt
        if not delegates:
            findings.append(
                _finding(
                    "ERRNO_DUPLICATE_TLS_SLOT",
                    953,
                    "crates/runtime/src/file/guest.rs",
                    "Duplicate thread_local! ERRNO / runtime_errno() slot found; delegate to kernel::errno_slot() or crate::errno.",
                )
            )
    if kernel_txt and "errno_slot" not in kernel_txt and "GUEST_ERRNO" not in kernel_txt:
        errno_mod = _read_text(repo_root, "crates/runtime/src/errno.rs")
        if errno_mod is None:
            findings.append(
                _finding(
                    "ERRNO_MISSING_CANONICAL_SLOT",
                    953,
                    "crates/runtime/src/kernel.rs",
                    "Canonical errno_slot() / GUEST_ERRNO (or crates/runtime/src/errno.rs) not found.",
                )
            )

    mapping_hits: list[str] = []
    for rel in (
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/sync.rs",
    ):
        txt = texts[rel] or ""
        if _ERRNO_MAP_SCE_RE.search(txt) or _ERRNO_WIN32_RE.search(txt):
            mapping_hits.append(rel)

    file_group_hit = (
        "crates/runtime/src/file.rs" in mapping_hits
        or "crates/runtime/src/file/guest.rs" in mapping_hits
    )
    distinct_groups = sum(
        (
            "crates/runtime/src/kernel.rs" in mapping_hits,
            file_group_hit,
            "crates/runtime/src/sync.rs" in mapping_hits,
        )
    )
    if distinct_groups >= 2:
        findings.append(
            _finding(
                "ERRNO_DUPLICATED_MAPPING_TABLE",
                953,
                "crates/runtime/src/",
                f"Duplicated SCE/Win32 errno mapping table across {distinct_groups} module groups: {', '.join(mapping_hits)}.",
            )
        )

    return _result(
        953,
        findings,
        {
            "missing_files": missing,
            "mapping_hits": mapping_hits,
            "distinct_groups": distinct_groups,
        },
    )


def audit_intra_crate_ffi_and_modules(repo_root: Path) -> dict[str, Any]:
    """Audit #959: intra-crate extern C elimination, AppContent move, invitation_term guard, and single module table."""
    findings: list[dict[str, Any]] = []
    services_rel = "crates/runtime/src/services.rs"
    content_rel = "crates/runtime/src/content.rs"
    trophy_rel = "crates/runtime/src/trophy.rs"
    hooks_rel = "crates/runtime/src/pad/hooks.rs"
    host_pad_rel = "crates/runtime/src/pad/host.rs"
    abi_host_rel = "crates/runtime/src/abi/host.rs"

    services_txt = _read_text(repo_root, services_rel)
    content_txt = _read_text(repo_root, content_rel)
    trophy_txt = _read_text(repo_root, trophy_rel)
    hooks_txt = _read_text(repo_root, hooks_rel)
    host_pad_txt = _read_text(repo_root, host_pad_rel)
    abi_host_txt = _read_text(repo_root, abi_host_rel)

    for rel, txt in (
        (services_rel, services_txt),
        (content_rel, content_txt),
        (trophy_rel, trophy_txt),
        (hooks_rel, hooks_txt),
        (host_pad_rel, host_pad_txt),
        (abi_host_rel, abi_host_txt),
    ):
        if txt is None:
            findings.append(_finding("FFI_MISSING_FILE", 959, rel, f"Expected runtime file missing: {rel}."))

    if services_txt is not None:
        if _CFG_NOT_LOADER_RE.search(services_txt) and "playgo_chunk_count" in services_txt:
            findings.append(
                _finding(
                    "FFI_PLAYGO_CFG_STUB",
                    959,
                    services_rel,
                    "playgo_chunk_count is stubbed under #[cfg(not(uncharted_loader))] in services.rs.",
                )
            )
        if _EXTERN_C_BLOCK_RE.search(services_txt) and "runtime_savedata_pick" in services_txt:
            findings.append(
                _finding(
                    "FFI_SAVEDATA_PICK_EXTERN",
                    959,
                    services_rel,
                    "Intra-crate extern \"C\" runtime_savedata_pick found in services.rs.",
                )
            )
        for sym in _APPCONTENT_SYMBOLS:
            if sym in services_txt:
                findings.append(
                    _finding(
                        "FFI_APPCONTENT_IN_SERVICES",
                        959,
                        services_rel,
                        f"libSceAppContent symbol {sym} still resides in services.rs instead of content.rs.",
                    )
                )
        if "fn invitation_term" in services_txt:
            match = re.search(r"fn\s+invitation_term\b[^{]*\{([^}]*)\}", services_txt, re.DOTALL)
            body = match.group(1) if match else ""
            if "dialog_term(" not in body and "DIALOG_NOT_INITIALIZED" not in body:
                findings.append(
                    _finding(
                        "FFI_INVITATION_TERM_UNGUARDED",
                        959,
                        services_rel,
                        "invitation_term resets state directly without routing through dialog_term(INVITATION) / DIALOG_NOT_INITIALIZED.",
                    )
                )

    if hooks_txt is not None:
        if _CFG_NOT_LOADER_RE.search(hooks_txt) and "runtime_ndgi_set" in hooks_txt:
            findings.append(
                _finding(
                    "FFI_NDGI_SET_CFG_STUB",
                    959,
                    hooks_rel,
                    "runtime_ndgi_set is stubbed under #[cfg(not(uncharted_loader))] in pad/hooks.rs.",
                )
            )

    if trophy_txt is not None and "UserDirFn" in trophy_txt:
        findings.append(
            _finding(
                "FFI_TROPHY_USERDIRFN",
                959,
                trophy_rel,
                "UserDirFn callback indirection found in trophy.rs; call directly in Rust.",
            )
        )

    if host_pad_txt is not None and _EXTERN_C_BLOCK_RE.search(host_pad_txt) and "uncharted_benchmark_pad" in host_pad_txt:
        findings.append(
            _finding(
                "FFI_BENCHMARK_PAD_EXTERN",
                959,
                host_pad_rel,
                "Intra-crate extern \"C\" uncharted_benchmark_pad found in pad/host.rs.",
            )
        )

    if abi_host_txt is not None:
        has_resolve = "resolve_chain" in abi_host_txt
        has_report = "report_modules" in abi_host_txt
        has_single_table = bool(re.search(r"\bMODULE_DESCRIPTORS\b|\bMODULES\s*:\s*&\[", abi_host_txt))
        if has_resolve and has_report and not has_single_table:
            findings.append(
                _finding(
                    "FFI_DUPLICATED_MODULE_TABLES",
                    959,
                    abi_host_rel,
                    "resolve_chain and report_modules appear duplicated; drive both from one canonical module descriptor array.",
                )
            )

    return _result(959, findings, {"appcontent_symbols_checked": list(_APPCONTENT_SYMBOLS)})


def audit_probe_and_leftovers(repo_root: Path) -> dict[str, Any]:
    """Audit #1014: src/probe.c duplication, near_image_memory, and Bloodborne/run.sh/run.py leftovers."""
    findings: list[dict[str, Any]] = []
    probe_rel = "src/probe.c"
    entry_rel = "crates/runtime/src/loader/entry.rs"
    lib_rel = "crates/runtime/src/lib.rs"
    services_rel = "crates/runtime/src/services.rs"

    probe_txt = _read_text(repo_root, probe_rel)
    if probe_txt is not None:
        for sym in _PROBE_DUP_SYMBOLS:
            if sym in probe_txt:
                findings.append(
                    _finding(
                        "PROBE_DUPLICATED_HELPER",
                        1014,
                        probe_rel,
                        f"src/probe.c still duplicates helper symbol: {sym}.",
                    )
                )
        present_scanners = [name for name in _PROBE_SCANNERS if name in probe_txt]
        if len(present_scanners) >= 2:
            findings.append(
                _finding(
                    "PROBE_OVERLAPPING_SCANNERS",
                    1014,
                    probe_rel,
                    f"src/probe.c carries overlapping pattern scanners: {', '.join(present_scanners)}.",
                )
            )
        if "install_guest_hooks" in probe_txt and "VirtualAlloc" in probe_txt and "near_image_memory" not in probe_txt:
            findings.append(
                _finding(
                    "PROBE_INLINE_VIRTUALALLOC",
                    1014,
                    probe_rel,
                    "install_guest_hooks uses inline VirtualAlloc instead of shared near_image_memory.",
                )
            )

    entry_txt = _read_text(repo_root, entry_rel)
    if entry_txt is None:
        findings.append(_finding("PROBE_MISSING_ENTRY_RS", 1014, entry_rel, f"Expected file missing: {entry_rel}."))
    else:
        if "RestartPlan::RunSh" in entry_txt or 'execlp("bash", "bash", "run.sh"' in entry_txt:
            findings.append(
                _finding(
                    "PROBE_RESTART_RUN_SH",
                    1014,
                    entry_rel,
                    "Legacy RestartPlan::RunSh / execlp bash run.sh leftover found in loader/entry.rs.",
                )
            )
        if _BLOODBORNE_STR_RE.search(entry_txt):
            findings.append(
                _finding(
                    "PROBE_BLOODBORNE_FALLBACK",
                    1014,
                    entry_rel,
                    "Legacy \"Bloodborne\" fallback title found in loader/entry.rs.",
                )
            )

    lib_txt = _read_text(repo_root, lib_rel)
    if lib_txt is None:
        findings.append(_finding("PROBE_MISSING_LIB_RS", 1014, lib_rel, f"Expected file missing: {lib_rel}."))
    elif "#![allow(unused_variables)]" in lib_txt:
        findings.append(
            _finding(
                "PROBE_CRATE_ALLOW_UNUSED",
                1014,
                lib_rel,
                "Crate-wide #![allow(unused_variables)] still present in crates/runtime/src/lib.rs.",
            )
        )

    services_txt = _read_text(repo_root, services_rel)
    if services_txt is None:
        findings.append(_finding("PROBE_MISSING_SERVICES_RS", 1014, services_rel, f"Expected file missing: {services_rel}."))
    elif "run.py sets it" in services_txt:
        findings.append(
            _finding(
                "PROBE_STALE_RUN_PY_COMMENT",
                1014,
                services_rel,
                "Stale \"run.py sets it\" comment found in crates/runtime/src/services.rs.",
            )
        )

    return _result(1014, findings, {"probe_c_present": probe_txt is not None})


def audit_shim_settings(repo_root: Path) -> dict[str, Any]:
    """Audit #1000: bbport_settings.{h,cpp} alignment with Rust RESOLUTIONS/settings.json and dead Bloodborne effects."""
    findings: list[dict[str, Any]] = []
    h_rel = "gpu/shim/bbport_settings.h"
    cpp_rel = "gpu/shim/bbport_settings.cpp"
    test_rel = "tests/test_settings_roundtrip.cpp"

    h_txt = _read_text(repo_root, h_rel)
    cpp_txt = _read_text(repo_root, cpp_rel)
    test_txt = _read_text(repo_root, test_rel)

    for rel, txt in ((h_rel, h_txt), (cpp_rel, cpp_txt), (test_rel, test_txt)):
        if txt is None:
            findings.append(_finding("SHIM_SETTINGS_MISSING_FILE", 1000, rel, f"Expected file missing: {rel}."))

    combined = "\n".join(x for x in (h_txt, cpp_txt) if x is not None)
    if combined:
        if _OUTPUT_WIDTHS_4_RE.search(combined):
            findings.append(
                _finding(
                    "SHIM_OUTPUT_WIDTHS_TRUNCATED",
                    1000,
                    h_rel,
                    "OutputWidths[4] found; expand to all 8 canonical RESOLUTIONS.",
                )
            )
        if _VBLANK_45_RE.search(combined):
            findings.append(
                _finding(
                    "SHIM_VBLANK_45_DRIFT",
                    1000,
                    cpp_rel,
                    "vblank_hz == 45 special-case drift found in bbport_settings.",
                )
            )
        if _STEREO_ANAGLYPH_4_RE.search(combined):
            findings.append(
                _finding(
                    "SHIM_STEREO_ANAGLYPH_MISMATCH",
                    1000,
                    h_rel,
                    "StereoAnaglyph = 4 enum mismatch found in bbport_settings.",
                )
            )
        if "bbport.ini" in combined:
            findings.append(
                _finding(
                    "SHIM_BBPORT_INI_PERSISTENCE",
                    1000,
                    cpp_rel,
                    "Legacy bbport.ini persistence found; converge on settings.json.",
                )
            )
        dead_hits = [tok for tok in _DEAD_BLOODBORNE_EFFECTS if tok in combined]
        if dead_hits:
            findings.append(
                _finding(
                    "SHIM_DEAD_BLOODBORNE_EFFECTS",
                    1000,
                    cpp_rel,
                    f"Dead Bloodborne Effects[] tokens found: {', '.join(dead_hits)}.",
                )
            )
        if re.search(r"\bmodel_lod\b", combined):
            findings.append(
                _finding(
                    "SHIM_DEAD_MODEL_LOD",
                    1000,
                    h_rel,
                    "Dead model_lod field found in bbport_settings.",
                )
            )

    return _result(1000, findings, {"canonical_resolutions": list(CANONICAL_RESOLUTIONS)})


def audit_cmake_bbonline_and_atrac9(repo_root: Path) -> dict[str, Any]:
    """Audit #963: BB_ONLINE=OFF bbnet gating, duplicate Windows targets, and 3-way LibAtrac9 lists."""
    findings: list[dict[str, Any]] = []
    cmake_rel = "gpu/CMakeLists.txt"
    build_sh_rel = "build.sh"
    build_rs_rel = "crates/runtime/build.rs"

    cmake_txt = _read_text(repo_root, cmake_rel)
    build_sh_txt = _read_text(repo_root, build_sh_rel)
    build_rs_txt = _read_text(repo_root, build_rs_rel)

    for rel, txt in ((cmake_rel, cmake_txt), (build_sh_rel, build_sh_txt), (build_rs_rel, build_rs_txt)):
        if txt is None:
            findings.append(_finding("CMAKE_MISSING_FILE", 963, rel, f"Expected build file missing: {rel}."))

    if cmake_txt is not None:
        has_option = bool(_BB_ONLINE_OPTION_RE.search(cmake_txt))
        has_if_guard = bool(_IF_BB_ONLINE_RE.search(cmake_txt))
        if not has_option or not has_if_guard:
            found_deps = [dep for dep in _BBNET_DEP_TOKENS if dep in cmake_txt]
            if found_deps or "bbnet_register" in cmake_txt:
                findings.append(
                    _finding(
                        "CMAKE_BBNET_UNGATED",
                        963,
                        cmake_rel,
                        "bbnet dependencies or bbnet_register() are not gated behind option(BB_ONLINE ... OFF) and if(BB_ONLINE).",
                    )
                )
        if "bb-probe" in cmake_txt and "uncharted-run" in cmake_txt:
            if "--disable-high-entropy-va" in cmake_txt and "16777216" in cmake_txt:
                findings.append(
                    _finding(
                        "CMAKE_DUPLICATE_WINDOWS_TARGETS",
                        963,
                        cmake_rel,
                        "Duplicate Windows bb-probe and uncharted-run target definitions found with --disable-high-entropy-va / 16777216 stack.",
                    )
                )

    atrac9_files: list[str] = []
    for rel, txt in ((cmake_rel, cmake_txt), (build_sh_rel, build_sh_txt), (build_rs_rel, build_rs_txt)):
        if txt and _LIBATRAC9_RE.search(txt):
            atrac9_files.append(rel)
    if len(atrac9_files) >= 3:
        findings.append(
            _finding(
                "CMAKE_ATRAC9_3WAY_DUP",
                963,
                "gpu/CMakeLists.txt",
                f"LibAtrac9 C source list duplicated across 3 build files: {', '.join(atrac9_files)}.",
            )
        )

    return _result(963, findings, {"atrac9_files": atrac9_files})


def audit_pad_safety_comments(repo_root: Path) -> dict[str, Any]:
    """Audit #829: require // SAFETY: within 3 preceding non-empty comment lines before every unsafe { block."""
    findings: list[dict[str, Any]] = []
    targets = ("crates/runtime/src/pad/hooks.rs", "crates/runtime/src/pad/u2sniper.rs")
    total_unsafe_blocks = 0
    missing_safety_count = 0

    for rel in targets:
        txt = _read_text(repo_root, rel)
        if txt is None:
            findings.append(_finding("PAD_MISSING_FILE", 829, rel, f"Expected pad file missing: {rel}."))
            continue
        lines = txt.splitlines()
        for idx, raw_line in enumerate(lines):
            code = _strip_line_comment(raw_line)
            if not _UNSAFE_BLOCK_RE.search(code):
                continue
            total_unsafe_blocks += 1
            seen_comments = 0
            has_safety = False
            cursor = idx - 1
            while cursor >= 0 and seen_comments < 3:
                stripped = lines[cursor].strip()
                if not stripped:
                    cursor -= 1
                    continue
                if stripped.startswith("//"):
                    seen_comments += 1
                    if "SAFETY:" in stripped:
                        has_safety = True
                        break
                    cursor -= 1
                    continue
                break
            if not has_safety:
                missing_safety_count += 1
                findings.append(
                    _finding(
                        "PAD_UNSAFE_MISSING_SAFETY",
                        829,
                        f"{rel}:{idx + 1}",
                        f"unsafe block at line {idx + 1} lacks a // SAFETY: comment within the 3 preceding comment lines.",
                    )
                )

    return _result(
        829,
        findings,
        {
            "total_unsafe_blocks": total_unsafe_blocks,
            "missing_safety_count": missing_safety_count,
        },
    )


def audit_std_os_boundary(repo_root: Path) -> dict[str, Any]:
    """Audit #827: forbid direct std::os::* usage outside os.rs, platform, and steam boundary modules."""
    findings: list[dict[str, Any]] = []
    targets = (
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/tests.rs",
        "crates/runtime/src/trophy.rs",
        "crates/recomp/src/guard.rs",
    )
    checked = 0
    for rel in targets:
        txt = _read_text(repo_root, rel)
        if txt is None:
            findings.append(_finding("STD_OS_MISSING_FILE", 827, rel, f"Expected file missing: {rel}."))
            continue
        checked += 1
        for idx, line in enumerate(txt.splitlines(), start=1):
            code = _strip_line_comment(line)
            match = _STD_OS_RE.search(code)
            if match:
                findings.append(
                    _finding(
                        "STD_OS_OUTSIDE_BOUNDARY",
                        827,
                        f"{rel}:{idx}",
                        f"Direct {match.group(0)} usage outside os.rs/platform/steam boundary at line {idx}.",
                    )
                )

    return _result(827, findings, {"files_checked": checked})


def run_audit(repo_root: Path) -> dict[str, Any]:
    """Execute all Wave 56 Wave 2 checks and return a schema_version=1 report."""
    checks = {
        "953_errno_tls_and_tables": audit_errno_tls_and_tables(repo_root),
        "959_intra_crate_ffi_and_modules": audit_intra_crate_ffi_and_modules(repo_root),
        "1014_probe_and_leftovers": audit_probe_and_leftovers(repo_root),
        "1000_shim_settings": audit_shim_settings(repo_root),
        "963_cmake_bbonline_and_atrac9": audit_cmake_bbonline_and_atrac9(repo_root),
        "829_pad_safety_comments": audit_pad_safety_comments(repo_root),
        "827_std_os_boundary": audit_std_os_boundary(repo_root),
    }
    total_findings = sum(item["finding_count"] for item in checks.values())
    passed = all(item["ok"] for item in checks.values())
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "passed": passed,
        "total_findings": total_findings,
        "checks": checks,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Wave 56 Wave 2 runtime convergence static auditor.")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Path to repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any check fails (default non-strict report mode always exits 0).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = run_audit(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(f"wave={report['wave']} status={status} total_findings={report['total_findings']}")
        for key, item in report["checks"].items():
            print(f"  - {key}: ok={item['ok']} findings={item['finding_count']}")
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
