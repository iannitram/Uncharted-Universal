# Teaching guide — What it does: Audits non-x86_64 HLE resolver/FFI gating, cross-arch guest! ABI adoption, and Apple arm64 bbcpu/runtime bridge gaps (Refs #880, #878).
# How it fits: Read-only Wave Train 15 Wave 2 checker invoked manually or in strict CI once ARM64 HLE and Apple runtime integration lands.
# What to read next: tests/test_wave45_non_x86_hle_and_apple_abi.py, crates/runtime/src/trophy.rs, crates/runtime/src/abi.rs, and apple/build_ios.sh.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HLE_GATED_MODULES: tuple[str, ...] = (
    "abi",
    "content",
    "sync",
    "fiber",
    "thread",
    "pad",
    "ajm",
    "audio",
    "kernel",
    "services",
    "rtc",
    "time",
    "file",
    "savedata",
    "display",
)

HLE_SOURCE_FILES: dict[str, str] = {
    "abi": "crates/runtime/src/abi.rs",
    "content": "crates/runtime/src/lib.rs",
    "sync": "crates/runtime/src/lib.rs",
    "fiber": "crates/runtime/src/lib.rs",
    "thread": "crates/runtime/src/lib.rs",
    "pad": "crates/runtime/src/pad.rs",
    "ajm": "crates/runtime/src/ajm.rs",
    "audio": "crates/runtime/src/audio.rs",
    "kernel": "crates/runtime/src/kernel.rs",
    "services": "crates/runtime/src/services.rs",
    "rtc": "crates/runtime/src/rtc.rs",
    "time": "crates/runtime/src/time.rs",
    "file": "crates/runtime/src/file.rs",
    "savedata": "crates/runtime/src/savedata/guest.rs",
    "display": "crates/runtime/src/display.rs",
}

RUNTIME_HEADER = "crates/runtime/include/uncharted_runtime.h"
TROPHY_RS = "crates/runtime/src/trophy.rs"
MEMORY_RS = "crates/runtime/src/memory.rs"
MEMORY_ABI_RS = "crates/runtime/src/memory/abi.rs"
LOADER_ENTRY_RS = "crates/runtime/src/loader/entry.rs"
JIT_ARM64_C = "apple/vendor/bbcpu/src/cpu/jit_arm64.c"
BUILD_IOS_SH = "apple/build_ios.sh"
MACOS_BUNDLE_SH = "packaging/macos/bundle.sh"

_CFG_X86_RE = re.compile(r'#\[cfg\([^]]*target_arch\s*=\s*"x86_64"[^]]*\)\]')
_C_X86_GUARD_RE = re.compile(r"#\s*if\s+defined\s*\(\s*__x86_64__\s*\)|#\s*ifdef\s+__x86_64__")
_GUEST_MACRO_RE = re.compile(r"\bguest!\s*\{")
_SYSV64_RE = re.compile(r'extern\s+"sysv64"')
_EXTERN_C_RE = re.compile(r'extern\s+"C"')
_RUNTIME_RESOLVE_RE = re.compile(r"\bruntime_resolve\b")
_RUNTIME_LOW_MAP_RE = re.compile(r"\bruntime_low_map\b")
_BBCPU_HOSTCALL_RE = re.compile(r"\bbbcpu_hostcall(?:_\w+)?\b")
_APPLE_CFG_RE = re.compile(r'target_os\s*=\s*"(?:macos|ios)"')
_ENTRY_EXIT_3_RE = re.compile(r"\bexit\s*\(\s*3\s*\)|\b3\b")
_BB_NO_JIT_ZERO_RE = re.compile(r"#\s*define\s+BB_NO_JIT\s+0\b")
_MAP_JIT_RE = re.compile(r"\bMAP_JIT\b")
_ALLOW_JIT_RE = re.compile(r"com\.apple\.security\.cs\.allow-jit")
_LINK_BBCPU_RE = re.compile(r"\b(?:libuu_bbcpu|uu_bbcpu)\b")
_LINK_ZYDIS_RE = re.compile(r"\b(?:libuu_zydis|uu_zydis)\b")
_LINK_GAMECONTROLLER_RE = re.compile(r"\bGameController\b")


def _read_text(path: Path) -> str:
    return (
        path.read_text(encoding="utf-8", errors="replace")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _strip_comments(source: str) -> str:
    out: list[str] = []
    i = 0
    n = len(source)
    block = 0
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if block:
            if ch == "/" and nxt == "*":
                block += 1
                out.append("  ")
                i += 2
            elif ch == "*" and nxt == "/":
                block -= 1
                out.append("  ")
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            block = 1
            out.append("  ")
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _check_hle_gating(root: Path) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    seen_files: dict[str, str] = {}

    for module in HLE_GATED_MODULES:
        rel = HLE_SOURCE_FILES[module]
        full = root / rel
        if not full.is_file():
            continue
        if rel not in seen_files:
            seen_files[rel] = _strip_comments(_read_text(full))
        code = seen_files[rel]
        if rel == "crates/runtime/src/lib.rs":
            pattern = re.compile(
                rf'#\[cfg\([^]]*target_arch\s*=\s*"x86_64"[^]]*\)\]\s*(?:pub\s+)?mod\s+{re.escape(module)}\b'
            )
            if pattern.search(code):
                findings.append(
                    {
                        "issue": 880,
                        "check": "hle_module_x86_gated",
                        "path": rel,
                        "symbol": module,
                        "message": f"Module `{module}` is gated to x86_64 in {rel}.",
                    }
                )
        elif module == "abi":
            if _CFG_X86_RE.search(code) and _RUNTIME_RESOLVE_RE.search(code):
                findings.append(
                    {
                        "issue": 880,
                        "check": "runtime_resolve_x86_gated",
                        "path": rel,
                        "symbol": "runtime_resolve",
                        "message": "abi::runtime_resolve still contains an x86_64 target_arch gate.",
                    }
                )
        elif _CFG_X86_RE.search(code):
            findings.append(
                {
                    "issue": 880,
                    "check": "hle_file_x86_gated",
                    "path": rel,
                    "symbol": module,
                    "message": f"HLE module `{module}` ({rel}) contains target_arch = \"x86_64\" gating.",
                }
            )

    header = root / RUNTIME_HEADER
    if header.is_file():
        h_text = _strip_comments(_read_text(header))
        if _C_X86_GUARD_RE.search(h_text):
            findings.append(
                {
                    "issue": 880,
                    "check": "header_x86_guarded",
                    "path": RUNTIME_HEADER,
                    "symbol": "__x86_64__",
                    "message": f"{RUNTIME_HEADER} guards runtime FFI declarations behind __x86_64__.",
                }
            )
    return findings


def _check_guest_macro_adoption(root: Path) -> tuple[list[str], list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    adopters: list[str] = []
    rt_src = root / "crates/runtime/src"
    if not rt_src.is_dir():
        return adopters, findings

    for rs in sorted(rt_src.rglob("*.rs")):
        rel = rs.relative_to(root).as_posix()
        text = _strip_comments(_read_text(rs))
        if _GUEST_MACRO_RE.search(text):
            adopters.append(rel)

    allowed_only = {TROPHY_RS, MEMORY_ABI_RS}
    if adopters and set(adopters).issubset(allowed_only):
        findings.append(
            {
                "issue": 880,
                "check": "guest_macro_limited_adoption",
                "path": TROPHY_RS,
                "symbol": "guest!",
                "message": (
                    "Cross-arch `guest!` macro is only adopted in "
                    f"{', '.join(adopters)}."
                ),
            }
        )
    elif not adopters:
        trophy = root / TROPHY_RS
        if trophy.is_file():
            t_text = _strip_comments(_read_text(trophy))
            if not (_SYSV64_RE.search(t_text) and _EXTERN_C_RE.search(t_text)):
                findings.append(
                    {
                        "issue": 880,
                        "check": "guest_macro_missing",
                        "path": TROPHY_RS,
                        "symbol": "guest!",
                        "message": "Cross-arch `guest!` macro (sysv64 + C) not found in runtime.",
                    }
                )
    return adopters, findings


def _check_apple_runtime_bridge(root: Path) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    mem = root / MEMORY_RS
    if mem.is_file():
        m_text = _strip_comments(_read_text(mem))
        if not _APPLE_CFG_RE.search(m_text):
            findings.append(
                {
                    "issue": 878,
                    "check": "memory_abi_missing_apple",
                    "path": MEMORY_RS,
                    "symbol": "memory::abi",
                    "message": f"{MEMORY_RS} omits macos/ios from memory::abi / Apple exports.",
                }
            )
        if not _RUNTIME_LOW_MAP_RE.search(m_text):
            findings.append(
                {
                    "issue": 878,
                    "check": "runtime_low_map_missing",
                    "path": MEMORY_RS,
                    "symbol": "runtime_low_map",
                    "message": f"{MEMORY_RS} does not export or reference runtime_low_map.",
                }
            )

    rt_src = root / "crates/runtime/src"
    if rt_src.is_dir():
        has_hostcall_bridge = False
        for rs in rt_src.rglob("*.rs"):
            text = _strip_comments(_read_text(rs))
            if _BBCPU_HOSTCALL_RE.search(text) and _RUNTIME_RESOLVE_RE.search(text):
                has_hostcall_bridge = True
                break
        if not has_hostcall_bridge:
            findings.append(
                {
                    "issue": 878,
                    "check": "bbcpu_hostcall_bridge_missing",
                    "path": "crates/runtime/src",
                    "symbol": "bbcpu_hostcall",
                    "message": "No bbcpu_hostcall -> runtime_resolve bridge found in crates/runtime/src.",
                }
            )

    entry = root / LOADER_ENTRY_RS
    if entry.is_file():
        e_text = _strip_comments(_read_text(entry))
        if re.search(r"not\s*\(\s*target_arch\s*=\s*\"x86_64\"\s*\)", e_text) and _ENTRY_EXIT_3_RE.search(e_text):
            findings.append(
                {
                    "issue": 878,
                    "check": "loader_non_x86_exit3_stub",
                    "path": LOADER_ENTRY_RS,
                    "symbol": "exit(3)",
                    "message": f"{LOADER_ENTRY_RS} still stubs non-x86_64 entry with exit code 3.",
                }
            )

    jit = root / JIT_ARM64_C
    bundle = root / MACOS_BUNDLE_SH
    if jit.is_file():
        j_text = _read_text(jit)
        uses_jit_on_macos = bool(_BB_NO_JIT_ZERO_RE.search(j_text) or _MAP_JIT_RE.search(j_text))
        bundle_allows_jit = False
        if bundle.is_file():
            bundle_allows_jit = bool(_ALLOW_JIT_RE.search(_read_text(bundle)))
        if uses_jit_on_macos and not bundle_allows_jit:
            findings.append(
                {
                    "issue": 878,
                    "check": "macos_jit_entitlement_mismatch",
                    "path": JIT_ARM64_C,
                    "symbol": "MAP_JIT",
                    "message": (
                        f"{JIT_ARM64_C} uses BB_NO_JIT 0 / MAP_JIT while "
                        f"{MACOS_BUNDLE_SH} lacks com.apple.security.cs.allow-jit."
                    ),
                }
            )

    for rel in (BUILD_IOS_SH, MACOS_BUNDLE_SH):
        script = root / rel
        if not script.is_file():
            continue
        s_text = _read_text(script)
        missing_libs: list[str] = []
        if not _LINK_BBCPU_RE.search(s_text):
            missing_libs.append("libuu_bbcpu")
        if not _LINK_ZYDIS_RE.search(s_text):
            missing_libs.append("libuu_zydis")
        if not _LINK_GAMECONTROLLER_RE.search(s_text):
            missing_libs.append("GameController")
        if missing_libs:
            findings.append(
                {
                    "issue": 878,
                    "check": "apple_missing_links",
                    "path": rel,
                    "symbol": ", ".join(missing_libs),
                    "message": f"{rel} does not link: {', '.join(missing_libs)}.",
                }
            )

    return findings


def audit(root: Path) -> dict[str, Any]:
    hle_findings = _check_hle_gating(root)
    adopters, macro_findings = _check_guest_macro_adoption(root)
    apple_findings = _check_apple_runtime_bridge(root)
    findings = hle_findings + macro_findings + apple_findings
    return {
        "root": str(root),
        "issues": [880, 878],
        "guest_macro_adopters": adopters,
        "finding_count": len(findings),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit non-x86_64 HLE gating, guest! ABI adoption, and Apple bbcpu bridge gaps."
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
        help="Exit 1 when open roadmap gaps remain.",
    )
    args = parser.parse_args(argv)

    result = audit(args.root.resolve())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"non_x86_hle_and_apple_abi: {result['finding_count']} finding(s) "
            f"(guest! adopters: {', '.join(result['guest_macro_adopters']) or 'none'})"
        )
        for item in result["findings"]:
            print(f"  [#{item['issue']}] {item['check']} @ {item['path']}: {item['message']}")

    if args.strict and result["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
