# Teaching guide — What it does: Audits Wave 4 (Wave 61) Apple ARM64, vendored bbcpu, iOS static archive, and CI filter contracts.
# How it fits: Provides stdlib-only static drift checks for issues #929, #928, #880, #878, #874, #873, and #695 in Wave Train 31.
# What to read next: docs/wave61-apple-arm64-ios-static-android-relay-boot-and-governance-plan.md and tests/test_wave61_apple_vendor_arm64_hle_ios_static_and_ci_filters.py.
#
# License: GPL-2.0-only

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Iterable

ISSUES: tuple[int, ...] = (929, 928, 880, 878, 874, 873, 695)


@dataclass(frozen=True)
class Finding:
    """Single static-audit finding for a Wave 61 Wave 4 issue."""

    issue: int
    code: str
    path: str
    message: str


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _extract_braced_body(text: str, open_brace_idx: int) -> str:
    """Extract the balanced ``{ ... }`` block starting at ``open_brace_idx``.

    Skips line comments (``//``), block comments (``/* ... */``), normal
    double-quoted strings (with backslash escapes), Rust raw strings
    (``r#"..."#``), and single-character literals (``'x'`` or ``'\\n'``),
    without treating Rust lifetimes (``'a``, ``'static``, ``&'a mut T``)
    as unclosed single-quoted strings.
    """
    n = len(text)
    if open_brace_idx < 0 or open_brace_idx >= n or text[open_brace_idx] != "{":
        return ""
    i = open_brace_idx + 1
    depth = 1
    while i < n and depth > 0:
        ch = text[i]
        # Line comment
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        # Block comment
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        # Rust raw string r"..." / r#"..."#
        if ch == "r" and i + 1 < n and text[i + 1] in ('"', "#"):
            j = i + 1
            hashes = 0
            while j < n and text[j] == "#":
                hashes += 1
                j += 1
            if j < n and text[j] == '"':
                closer = '"' + ("#" * hashes)
                end = text.find(closer, j + 1)
                i = n if end == -1 else end + len(closer)
                continue
        # Normal double-quoted string
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        # Character literal vs Rust lifetime ('a, 'static, &'a mut T)
        if ch == "'":
            if i + 2 < n and text[i + 1] != "\\" and text[i + 2] == "'":
                i += 3
                continue
            if i + 3 < n and text[i + 1] == "\\":
                end_q = text.find("'", i + 2)
                if end_q != -1 and end_q - i <= 10:
                    i = end_q + 1
                    continue
            # Lifetime token: consume leading apostrophe and continue normally
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : i]
        i += 1
    return text[open_brace_idx + 1 :]


def _find_matching_files(repo_root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    matches: list[Path] = []
    if not repo_root.exists():
        return matches
    for path in sorted(repo_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_root).as_posix()
        if any(rel.endswith(suf) for suf in suffixes):
            matches.append(path)
    return matches


def _rel(repo_root: Path, path: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def check_issue_929(repo_root: Path) -> list[Finding]:
    """Check vendored bbcpu / bloodborne-recomp stub & ELF parser duplication."""
    findings: list[Finding] = []
    stub_files = (
        "bbrecomp.c",
        "fuzz_recomp.c",
        "tests/recomp/host.c",
        "tests/apple_nojit/backend_bbcpu.c",
    )
    stub_hits: list[str] = []
    for suffix in stub_files:
        for path in _find_matching_files(repo_root, (suffix,)):
            text = _read_text(path)
            has_low = bool(re.search(r"\b(?:runtime_low_map)\s*(?:\(|=)", text))
            has_base = bool(re.search(r"\b(?:bb_image_base)\b", text))
            has_shared = bool(re.search(r"#include\s+[\"<].*(?:recomp_stubs|bb_stubs|common_stubs)", text))
            if (has_low or has_base) and not has_shared:
                stub_hits.append(_rel(repo_root, path))
    if len(stub_hits) >= 2:
        findings.append(
            Finding(
                issue=929,
                code="BBCPU_DUP_RUNTIME_STUBS",
                path=",".join(stub_hits),
                message=(
                    f"Duplicated runtime_low_map/bb_image_base stub definitions across "
                    f"{len(stub_hits)} files without shared header/helper."
                ),
            )
        )

    elf_files = ("bbrecomp.c", "scan.c", "tests/recomp/host.c")
    elf_hits: list[str] = []
    for suffix in elf_files:
        for path in _find_matching_files(repo_root, (suffix,)):
            text = _read_text(path)
            has_elf = "Elf64_Ehdr" in text or "Elf64_Phdr" in text
            uses_shared_loader = bool(
                re.search(r"(?:bb_elf_load|load_image|elf_loader\.h|shared_elf)", text)
            )
            if has_elf and not uses_shared_loader:
                elf_hits.append(_rel(repo_root, path))
    if len(elf_hits) >= 2:
        findings.append(
            Finding(
                issue=929,
                code="BBCPU_DUP_ELF_PARSER",
                path=",".join(elf_hits),
                message=(
                    f"Duplicated C Elf64_Ehdr/Elf64_Phdr parsers across {len(elf_hits)} files "
                    "without shared loader or prepare::load_image."
                ),
            )
        )
    return findings


def check_issue_928(repo_root: Path) -> list[Finding]:
    """Check bbcpu x86 helper deduplication and iOS BB_NO_JIT dead-code gating."""
    findings: list[Finding] = []
    helper_files = ("interp.c", "jit_arm64.c", "record.c", "bbrecomp.c")
    cc_hits: list[str] = []
    for suffix in helper_files:
        for path in _find_matching_files(repo_root, (suffix,)):
            text = _read_text(path)
            defines_cc = bool(re.search(r"\bcc_of\s*\([^)]*\)\s*\{", text))
            uses_shared = bool(re.search(r"#include\s+[\"<].*(?:x86_helpers|bbcpu_helpers)", text))
            if defines_cc and not uses_shared:
                cc_hits.append(_rel(repo_root, path))
    if len(cc_hits) >= 2:
        findings.append(
            Finding(
                issue=928,
                code="BBCPU_DUP_X86_HELPERS",
                path=",".join(cc_hits),
                message=(
                    f"Duplicated cc_of/x86 helper definitions across {len(cc_hits)} files "
                    "without shared helper header."
                ),
            )
        )

    for path in _find_matching_files(repo_root, ("jit_arm64.c",)):
        text = _read_text(path)
        if not re.search(r"#(?:ifndef\s+BB_NO_JIT|if\s+!defined\(\s*BB_NO_JIT\s*\))", text):
            findings.append(
                Finding(
                    issue=928,
                    code="BBCPU_UNGATED_JIT_ARM64",
                    path=_rel(repo_root, path),
                    message="jit_arm64.c is not gated under #ifndef BB_NO_JIT / #if !defined(BB_NO_JIT).",
                )
            )

    for path in _find_matching_files(repo_root, ("bbrecomp.c", "bb_recomp_stubs.c")):
        text = _read_text(path)
        has_bb_stubs = "hooked_" in text or "BB_RECOMP_ANNOTATIONS" in text
        has_gate = bool(re.search(r"#(?:ifndef\s+BB_NO_JIT|if\s+!defined\(\s*BB_NO_JIT\s*\))", text))
        if has_bb_stubs and not has_gate:
            findings.append(
                Finding(
                    issue=928,
                    code="BBCPU_UNGATED_BB_HOOKS",
                    path=_rel(repo_root, path),
                    message="Bloodborne hooked_NN / BB_RECOMP_ANNOTATIONS stubs lack BB_NO_JIT gating.",
                )
            )
    return findings


def check_issue_880(repo_root: Path) -> list[Finding]:
    """Check non-x86_64 HLE resolvers, guest! ABI, AppleHost, and trap hooks."""
    findings: list[Finding] = []
    hle_mods = (
        "sync",
        "content",
        "pad",
        "ajm",
        "audio",
        "kernel",
        "services",
        "rtc",
        "time",
        "file",
        "savedata",
    )
    for path in _find_matching_files(repo_root, (".rs",)):
        rel = _rel(repo_root, path)
        if not rel.startswith("crates/runtime/"):
            continue
        text = _read_text(path)
        for m in re.finditer(r'#\[cfg\(target_arch\s*=\s*"x86_64"\)\]\s*(?:pub\s+)?(?:fn|mod)\s+(\w+)', text):
            sym = m.group(1)
            if sym == "runtime_resolve" or sym in hle_mods:
                findings.append(
                    Finding(
                        issue=880,
                        code="HLE_X86_ONLY_GATE",
                        path=rel,
                        message=f"#[cfg(target_arch = \"x86_64\")] excludes {sym} off x86_64.",
                    )
                )

        if "macro_rules! guest" in text:
            idx = text.find("macro_rules! guest")
            brace = text.find("{", idx)
            body = _extract_braced_body(text, brace)
            if 'extern "sysv64"' in body and 'target_arch = "aarch64"' not in body and 'extern "C"' not in body:
                findings.append(
                    Finding(
                        issue=880,
                        code="GUEST_MACRO_HARDCODED_SYSV64",
                        path=rel,
                        message='guest! macro hardcodes extern "sysv64" without aarch64 extern "C" (AAPCS64) branch.',
                    )
                )

        if "struct AppleHost" in text or "impl AppleHost" in text:
            if "memory::abi" not in text and "MemoryAbi" not in text:
                findings.append(
                    Finding(
                        issue=880,
                        code="APPLE_HOST_MISSING_MEMORY_ABI",
                        path=rel,
                        message="AppleHost is missing memory::abi implementation.",
                    )
                )

        if re.search(
            r'#\[cfg\(target_arch\s*=\s*"x86_64"\)\][^;]{0,120}(?:bbcpu_set_trap_handler|android_fex)',
            text,
        ):
            findings.append(
                Finding(
                    issue=880,
                    code="TRAP_OR_FEX_HOOK_X86_ONLY",
                    path=rel,
                    message="bbcpu_set_trap_handler / android_fex gameplay hook is gated to x86_64 only.",
                )
            )
    return findings


def check_issue_878(repo_root: Path) -> list[Finding]:
    """Check Apple arm64 runtime bridge, exports, link libs, and MAP_JIT docs."""
    findings: list[Finding] = []
    entry_path = repo_root / "crates/runtime/src/loader/entry.rs"
    if entry_path.exists():
        text = _read_text(entry_path)
        if re.search(r"return\s+3\s*;|Ok\(\s*3\s*\)|ExitCode::from\(\s*3\s*\)", text) and "BbHostArgs" not in text:
            findings.append(
                Finding(
                    issue=878,
                    code="APPLE_ENTRY_STUB_EXIT_3",
                    path="crates/runtime/src/loader/entry.rs",
                    message="entry.rs returns unconditional stub exit 3 without BbHostArgs HLE bridge on Apple aarch64.",
                )
            )
        if "BbHostArgs" not in text:
            findings.append(
                Finding(
                    issue=878,
                    code="APPLE_MISSING_BB_HOST_ARGS",
                    path="crates/runtime/src/loader/entry.rs",
                    message="entry.rs is missing BbHostArgs HLE bridge wiring.",
                )
            )
        for export in (
            "runtime_low_map",
            "runtime_disabled_optimizations",
            "runtime_disabled_optimizations2",
        ):
            if export not in text:
                findings.append(
                    Finding(
                        issue=878,
                        code="APPLE_MISSING_RUNTIME_EXPORT",
                        path="crates/runtime/src/loader/entry.rs",
                        message=f"Missing required runtime export {export} for macos/ios.",
                    )
                )

    for rel in ("apple/build_ios.sh", "packaging/rust_faces.sh"):
        script = repo_root / rel
        if not script.exists():
            continue
        text = _read_text(script)
        for req in ("libuu_bbcpu.a", "libuu_zydis.a", "libSDL3", "GameController"):
            if req not in text:
                findings.append(
                    Finding(
                        issue=878,
                        code="APPLE_MISSING_LINK_DEP",
                        path=rel,
                        message=f"{rel} is missing required link dependency {req}.",
                    )
                )

    signing_doc = repo_root / "docs/apple/signing.md"
    if signing_doc.exists():
        text = _read_text(signing_doc)
        if "MAP_JIT" in text and "allow-jit" not in text:
            findings.append(
                Finding(
                    issue=878,
                    code="APPLE_MAP_JIT_ENTITLEMENT_MISMATCH",
                    path="docs/apple/signing.md",
                    message="docs/apple/signing.md mentions MAP_JIT without Hardened Runtime allow-jit entitlement.",
                )
            )
    return findings


def check_issue_874(repo_root: Path) -> list[Finding]:
    """Check iOS SideStore static archive (.a) vs macOS .dylib emission."""
    findings: list[Finding] = []
    pipeline_path = repo_root / "crates/recomp/src/pipeline.rs"
    if pipeline_path.exists():
        text = _read_text(pipeline_path)
        has_dylib = ".dylib" in text or "BB_RECOMP_LIB" in text
        has_ios_target = "arm64-apple-ios15.0" in text or "arm64-apple-ios" in text
        has_static_a = ".a\"" in text or ".a'" in text or "libuu_recomp.a" in text or "staticlib" in text
        has_init_sym = "bb_recomp_init" in text
        if has_dylib and not (has_ios_target and has_static_a and has_init_sym):
            findings.append(
                Finding(
                    issue=874,
                    code="RECOMP_IOS_STATIC_ARCHIVE_MISSING",
                    path="crates/recomp/src/pipeline.rs",
                    message=(
                        "pipeline.rs emits .dylib without -target arm64-apple-ios15.0 static .a "
                        "archive and bb_recomp_init registration for SideStore."
                    ),
                )
            )
        if "macos" in text.lower() and "BB_RECOMP_LIB" not in text:
            findings.append(
                Finding(
                    issue=874,
                    code="RECOMP_MACOS_DYLIB_ENV_MISSING",
                    path="crates/recomp/src/pipeline.rs",
                    message="pipeline.rs is missing BB_RECOMP_LIB macOS launch wiring.",
                )
            )

    check_ios = repo_root / "apple/check_ios.sh"
    if check_ios.exists():
        text = _read_text(check_ios)
        if "Frameworks/" not in text and "otool -L" not in text:
            findings.append(
                Finding(
                    issue=874,
                    code="CHECK_IOS_MISSING_DYLIB_GUARD",
                    path="apple/check_ios.sh",
                    message="apple/check_ios.sh lacks Frameworks/ or otool -L guard against unsigned dylibs.",
                )
            )
    return findings


def check_issue_873(repo_root: Path) -> list[Finding]:
    """Check prepare / uu-recomp M11 gate, pre-patch parity, and iOS recipe."""
    findings: list[Finding] = []
    for path in _find_matching_files(repo_root, (".rs",)):
        rel = _rel(repo_root, path)
        if not (rel.startswith("crates/recomp/") or rel.startswith("crates/core/")):
            continue
        text = _read_text(path)
        if "bbcpu_recomp_hash" in text:
            hash_idx = text.find("bbcpu_recomp_hash")
            for step in (
                "dump::check",
                "check_revision",
                "uses_own_eboot",
                "link_modules",
                "render_size::patch_image",
                "patches::compile",
            ):
                step_idx = text.find(step)
                if step_idx == -1 or step_idx > hash_idx:
                    findings.append(
                        Finding(
                            issue=873,
                            code="RECOMP_BYPASSES_PREPATCH_PARITY",
                            path=rel,
                            message=f"{rel} computes bbcpu_recomp_hash without prior {step}.",
                        )
                    )
        if "recipe_for" in text and "build ios app" in text and "install by cable" in text:
            findings.append(
                Finding(
                    issue=873,
                    code="IOS_RECIPE_LEGACY_PLACEHOLDER",
                    path=rel,
                    message='recipe_for(Os::Ios) still returns legacy placeholder ["build ios app", "install by cable"].',
                )
            )
    return findings


def check_issue_695(repo_root: Path) -> list[Finding]:
    """Check Apple CI workflow paths: filters in apple-ios.yml and apple-gpu.yml."""
    findings: list[Finding] = []
    doc_notes = ""
    doc_path = repo_root / "docs/ci-workflows-unblock-patch.md"
    if doc_path.exists():
        doc_notes = _read_text(doc_path)

    expected: dict[str, tuple[str, ...]] = {
        ".github/workflows/apple-ios.yml": (
            "crates/runtime/src/**",
            "crates/runtime/Cargo.toml",
            "crates/core/**",
            "Cargo.toml",
            "Cargo.lock",
            "apple/**",
        ),
        ".github/workflows/apple-gpu.yml": (
            "crates/runtime/src/**",
            "crates/runtime/Cargo.toml",
            "crates/core/**",
            "Cargo.toml",
            "Cargo.lock",
            "apple/**",
            "gpu/**",
        ),
    }
    for rel, required_paths in expected.items():
        wf = repo_root / rel
        if not wf.exists():
            continue
        text = _read_text(wf)
        if "paths:" not in text:
            findings.append(
                Finding(
                    issue=695,
                    code="APPLE_CI_MISSING_PATHS_BLOCK",
                    path=rel,
                    message=f"{rel} is missing a paths: filter block.",
                )
            )
            continue
        for req in required_paths:
            if req not in text and req not in doc_notes:
                findings.append(
                    Finding(
                        issue=695,
                        code="APPLE_CI_MISSING_PATH_TRIGGER",
                        path=rel,
                        message=f"{rel} paths: filter is missing trigger {req}.",
                    )
                )
    return findings


_CHECKS = {
    929: check_issue_929,
    928: check_issue_928,
    880: check_issue_880,
    878: check_issue_878,
    874: check_issue_874,
    873: check_issue_873,
    695: check_issue_695,
}


def audit_repo(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    """Run selected Wave 4 checks against ``repo_root``."""
    selected = tuple(ISSUES) if issues is None else tuple(issues)
    out: list[Finding] = []
    for issue in selected:
        fn = _CHECKS.get(issue)
        if fn is None:
            raise ValueError(f"Unsupported issue number for Wave 4 auditor: {issue}")
        out.extend(fn(repo_root))
    return out


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    return tuple(int(tok.strip().lstrip("#")) for tok in raw.split(",") if tok.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 61 Wave 4 auditor (#929, #928, #880, #878, #874, #873, #695)"
    )
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--issues", type=str, default=None, help="Comma-separated issue numbers")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any finding is reported")
    args = parser.parse_args(argv)

    selected = _parse_issues(args.issues)
    findings = audit_repo(args.repo_root, issues=selected)

    if args.json:
        print(
            json.dumps(
                {
                    "issues": list(selected),
                    "count": len(findings),
                    "findings": [asdict(f) for f in findings],
                },
                indent=2,
            )
        )
    else:
        for f in findings:
            print(f"[#{f.issue}] {f.code} {f.path}: {f.message}")
        if not findings:
            print(f"OK: 0 findings across issues {selected}")

    if args.strict and findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
