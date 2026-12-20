# Teaching guide — What it does: Audits Apple vendored bbcpu/bloodborne-recomp dedup, ARM64 HLE/guest! bridge, iOS static .a emission, and pre-patch gates.
# How it fits: Wave Train 23 (Wave 53, Wave 2) read-only stdlib checker for #929, #928, #880, #878, #874, #873 (GPL-2.0-only).
# What to read next: docs/wave53-apple-arm64-hle-and-win32-clang64-plan.md and tests/test_wave53_apple_vendor_arm64_hle_and_ios_static.py.

"""Wave 53 checker for Apple vendored dedup, ARM64 HLE/ABI, and iOS static archives."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 53
ISSUES = [929, 928, 880, 878, 874, 873]
CHECKER_ISSUES = ISSUES

VENDOR_STUB_FILES = (
    "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
    "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
    "tests/recomp/host.c",
    "tests/apple_nojit/backend_bbcpu.c",
    "apple/vendor/bbcpu/src/cpu/recomp.c",
)

_ELF64_EHDR_DEF_RE = re.compile(
    r"typedef\s+struct(?:\s+\w+)?\s*\{[^}]*\}\s*Elf64_Ehdr\s*;",
    re.DOTALL,
)
_RUNTIME_LOW_MAP_DEF_RE = re.compile(
    r"\bvoid\s*\*\s*runtime_low_map\s*\([^)]*\)\s*\{",
    re.DOTALL,
)
_HOOKED_STUB_RE = re.compile(r"\b(?:hooked_00|BB_RECOMP_ANNOTATIONS)\b")
_BB_NO_JIT_RE = re.compile(r"\bBB_NO_JIT\b")
_NON_X86_NONE_RE = re.compile(
    r"#\[cfg\(\s*not\(\s*target_arch\s*=\s*\"x86_64\"\s*\)\s*\)\].{0,400}?\bNone\b",
    re.DOTALL,
)
_EXIT_CODE_3_RE = re.compile(r"\b(?:std::process::)?exit\s*\(\s*3\s*\)")
_IOS_TARGET_RE = re.compile(r"arm64-apple-ios|-isysroot")
_STATIC_ARCHIVE_RE = re.compile(r"(?:\.a\b|\bar\s+rcs\b|\bar\s+cr\b)")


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


def count_duplicate_c_symbol_defs(file_texts: dict[str, str], symbol: str) -> list[str]:
    """Return sorted relative paths containing a C definition of ``symbol``."""
    if symbol == "Elf64_Ehdr":
        pattern = _ELF64_EHDR_DEF_RE
    elif symbol == "runtime_low_map":
        pattern = _RUNTIME_LOW_MAP_DEF_RE
    else:
        pattern = re.compile(r"\b" + re.escape(symbol) + r"\s*\(")
    return sorted(rel for rel, text in file_texts.items() if pattern.search(text))


def _check_apple_vendor_stub_and_semantic_dedup(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    file_texts: dict[str, str] = {}
    for rel in VENDOR_STUB_FILES:
        text = _read_text(repo_root / rel)
        if text is not None:
            file_texts[rel] = text

    low_map_defs = count_duplicate_c_symbol_defs(file_texts, "runtime_low_map")
    if len(low_map_defs) >= 2:
        findings.append(
            _finding(
                "DUPLICATE_RUNTIME_LOW_MAP_STUBS",
                low_map_defs[0],
                1,
                f"runtime_low_map is duplicated across {len(low_map_defs)} files: {', '.join(low_map_defs)}",
            )
        )

    elf_defs = count_duplicate_c_symbol_defs(file_texts, "Elf64_Ehdr")
    if len(elf_defs) >= 2:
        findings.append(
            _finding(
                "DUPLICATE_C_ELF64_HEADERS",
                elf_defs[0],
                1,
                f"Elf64_Ehdr is duplicated across {len(elf_defs)} C files: {', '.join(elf_defs)}",
            )
        )

    for rel in (
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        "apple/vendor/bbcpu/src/cpu/recomp.c",
    ):
        text = file_texts.get(rel)
        if text is not None:
            match = _HOOKED_STUB_RE.search(text)
            if match and not _BB_NO_JIT_RE.search(text):
                findings.append(
                    _finding(
                        "UNCONDITIONAL_BLOODBORNE_HOOKED_STUBS",
                        rel,
                        _line_number(text, match.start()),
                        "Bloodborne hooked_00/BB_RECOMP_ANNOTATIONS stub is not gated by BB_NO_JIT.",
                    )
                )

    jit_rel = "apple/vendor/bbcpu/src/cpu/jit_arm64.c"
    jit_text = _read_text(repo_root / jit_rel)
    if jit_text is not None and not _BB_NO_JIT_RE.search(jit_text):
        findings.append(
            _finding(
                "UNCONDITIONAL_BLOODBORNE_HOOKED_STUBS",
                jit_rel,
                1,
                "jit_arm64.c is missing BB_NO_JIT gating for iOS builds.",
            )
        )

    return {
        "id": "check_apple_vendor_stub_and_semantic_dedup",
        "issue": 929,
        "ok": not findings,
        "findings": findings,
    }


def _check_arm64_hle_resolvers_and_apple_bridge(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    abi_rel = "crates/runtime/src/abi.rs"
    abi_text = _read_text(repo_root / abi_rel)
    if abi_text is not None and "runtime_resolve" in abi_text:
        match = _NON_X86_NONE_RE.search(abi_text)
        if match:
            findings.append(
                _finding(
                    "ABI_RUNTIME_RESOLVE_X86_ONLY",
                    abi_rel,
                    _line_number(abi_text, match.start()),
                    "abi::runtime_resolve returns None on non-x86_64 targets.",
                )
            )

    mem_rel = "crates/runtime/src/memory.rs"
    mem_text = _read_text(repo_root / mem_rel)
    if mem_text is not None:
        has_abi = "pub mod abi" in mem_text
        has_apple = "macos" in mem_text or "ios" in mem_text
        has_low_map = "runtime_low_map" in mem_text
        if not (has_abi and has_apple and has_low_map):
            findings.append(
                _finding(
                    "APPLE_MEMORY_ABI_MISSING_LOW_MAP_EXPORT",
                    mem_rel,
                    1,
                    "memory.rs must expose pub mod abi with runtime_low_map for macos/ios AppleHost.",
                )
            )

    entry_rel = "crates/runtime/src/loader/entry.rs"
    entry_text = _read_text(repo_root / entry_rel)
    if entry_text is not None:
        match = _EXIT_CODE_3_RE.search(entry_text)
        if match:
            findings.append(
                _finding(
                    "LOADER_ENTRY_NON_X86_EXIT_CODE_3",
                    entry_rel,
                    _line_number(entry_text, match.start()),
                    "loader/entry.rs still hardcodes exit(3) instead of dispatching via AppleHost/bbcpu.",
                )
            )

    return {
        "id": "check_arm64_hle_resolvers_and_apple_bridge",
        "issue": 880,
        "ok": not findings,
        "findings": findings,
    }


def _check_recomp_ios_static_archive_and_dlopen(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    pipe_rel = "crates/recomp/src/pipeline.rs"
    pipe_text = _read_text(repo_root / pipe_rel)
    if pipe_text is not None and "-dynamiclib" in pipe_text:
        has_static = bool(_STATIC_ARCHIVE_RE.search(pipe_text))
        has_ios_flags = bool(_IOS_TARGET_RE.search(pipe_text))
        if not (has_static and has_ios_flags):
            findings.append(
                _finding(
                    "RECOMP_PIPELINE_DYLIB_ONLY_NO_STATIC_ARCHIVE",
                    pipe_rel,
                    _line_number(pipe_text, pipe_text.find("-dynamiclib")),
                    "crates/recomp/src/pipeline.rs invokes -dynamiclib without iOS static archive (.a) and -target/-isysroot support.",
                )
            )

    ios_rel = "apple/build_ios.sh"
    ios_text = _read_text(repo_root / ios_rel)
    if ios_text is not None and "libuncharted_runtime.a" in ios_text:
        if "libuu_bbcpu.a" not in ios_text or "GameController" not in ios_text:
            findings.append(
                _finding(
                    "BUILD_IOS_MISSING_BBCPU_LINK",
                    ios_rel,
                    _line_number(ios_text, ios_text.find("libuncharted_runtime.a")),
                    "apple/build_ios.sh links libuncharted_runtime.a without libuu_bbcpu.a or -framework GameController.",
                )
            )

    return {
        "id": "check_recomp_ios_static_archive_and_dlopen",
        "issue": 874,
        "ok": not findings,
        "findings": findings,
    }


def _check_recipe_ios_cable_and_recomp_prepatch_gates(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    recipe_rel = "crates/core/src/recipe.rs"
    recipe_text = _read_text(repo_root / recipe_rel)
    if recipe_text is not None:
        match = re.search(r"INSTALL_BY_CABLE|install by cable", recipe_text, re.IGNORECASE)
        if match:
            findings.append(
                _finding(
                    "IOS_RECIPE_STALE_CABLE_INSTALL",
                    recipe_rel,
                    _line_number(recipe_text, match.start()),
                    "recipe_for(Os::Ios) still includes stale INSTALL_BY_CABLE instead of SideStore .ipa + Dropbox staging.",
                )
            )

    main_rel = "crates/recomp/src/main.rs"
    main_text = _read_text(repo_root / main_rel)
    if main_text is not None and "pipeline::run" in main_text:
        has_rev = "check_revision" in main_text
        has_prepatch = "render_size" in main_text or "patches" in main_text
        if not (has_rev and has_prepatch):
            findings.append(
                _finding(
                    "RECOMP_BYPASSES_REVISION_AND_PREPATCH_GATES",
                    main_rel,
                    _line_number(main_text, main_text.find("pipeline::run")),
                    "crates/recomp/src/main.rs calls pipeline::run without check_revision and render_size/patches pre-patching.",
                )
            )

    return {
        "id": "check_recipe_ios_cable_and_recomp_prepatch_gates",
        "issue": 873,
        "ok": not findings,
        "findings": findings,
    }


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 53 Wave 2 checks against ``repo_root``."""
    root = Path(repo_root)
    checks = [
        _check_apple_vendor_stub_and_semantic_dedup(root),
        _check_arm64_hle_resolvers_and_apple_bridge(root),
        _check_recomp_ios_static_archive_and_dlopen(root),
        _check_recipe_ios_cable_and_recomp_prepatch_gates(root),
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
    lines = [f"Wave {report['wave']} Apple/ARM64/iOS-static audit: {report['finding_count']} finding(s)"]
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
