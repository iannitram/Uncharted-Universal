# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (847, 929, 928, 880, 878, 874, 873)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    file: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "issue": self.issue,
            "severity": self.severity,
            "file": self.file,
            "message": self.message,
        }


def _read_text(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _missing(issue: int, rel: str) -> Finding:
    return Finding(
        issue=issue,
        severity="error",
        file=rel,
        message=f"Required file is missing: {rel}",
    )


def check_issue_847(root: Path) -> list[Finding]:
    """Check PEERS.md #427/#450 closure and vendored provenance matching gpu/VENDOR.txt."""
    findings: list[Finding] = []
    issue = 847

    peers_rel = "PEERS.md"
    peers_text = _read_text(root, peers_rel)
    if peers_text is None:
        findings.append(_missing(issue, peers_rel))
        return findings

    if "## Shader scalar and conversion imports (#427, partial)" in peers_text:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=peers_rel,
                message="Must remove stale '(#427, partial)' heading.",
            )
        )

    for tag in ("#427", "#450"):
        if tag not in peers_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=peers_rel,
                    message=f"Must record {tag} as imported/closed.",
                )
            )
    if not re.search(r"(imported|closed)", peers_text, flags=re.IGNORECASE):
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=peers_rel,
                message="Must mark #427 and #450 status as imported or closed.",
            )
        )

    imported_idx = peers_text.find("## Imported code")
    if imported_idx == -1:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=peers_rel,
                message="Missing '## Imported code' section.",
            )
        )
        imported_section = ""
    else:
        next_heading = peers_text.find("\n## ", imported_idx + 1)
        imported_section = (
            peers_text[imported_idx:] if next_heading == -1 else peers_text[imported_idx:next_heading]
        )

    for repo_name in ("Wozzardman/shadp2p", "IFreemz/shadPS4-Bloodborne-DLSS-FSR"):
        if repo_name not in imported_section:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=peers_rel,
                    message=f"Must list {repo_name} under '## Imported code'.",
                )
            )

    vendor_rel = "gpu/VENDOR.txt"
    vendor_text = _read_text(root, vendor_rel)
    if vendor_text is None:
        findings.append(_missing(issue, vendor_rel))
    else:
        for repo_name in ("Wozzardman/shadp2p", "IFreemz/shadPS4-Bloodborne-DLSS-FSR"):
            if repo_name not in vendor_text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="warning",
                        file=vendor_rel,
                        message=f"Expected provenance entry for {repo_name} in gpu/VENDOR.txt.",
                    )
                )

    return findings


def check_issue_929(root: Path) -> list[Finding]:
    """Check bloodborne-recomp stub and ELF64 loader deduplication."""
    findings: list[Finding] = []
    issue = 929

    stub_files = (
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c",
        "tests/recomp/host.c",
        "tests/apple_nojit/backend_bbcpu.c",
    )
    stub_def_re = re.compile(
        r"\b(?:void|int|uint64_t|uintptr_t)\s*\*?\s*(?:runtime_low_map|bb_image_base)\b"
    )
    files_with_low_map_def: list[str] = []
    for rel in stub_files:
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if re.search(r"^(?!\s*extern\b).*runtime_low_map\s*\(", text, flags=re.MULTILINE) or (
            stub_def_re.search(text)
            and re.search(r"^(?!\s*extern\b)[^\n;]*\bbb_image_base\s*=", text, flags=re.MULTILINE)
        ):
            files_with_low_map_def.append(rel)

    if len(files_with_low_map_def) > 1:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=files_with_low_map_def[0],
                message=(
                    "runtime_low_map / bb_image_base duplicated across "
                    f"{len(files_with_low_map_def)} files: {', '.join(files_with_low_map_def)}."
                ),
            )
        )

    elf_files = (
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
        "apple/vendor/bloodborne-recomp/tools/recomp/scan.c",
        "tests/recomp/host.c",
    )
    elf_struct_re = re.compile(
        r"\btypedef\s+struct(?:\s+\w+)?\s*\{[^}]*\}\s*Elf64_(?:Ehdr|Phdr)\b"
        r"|\btypedef\s+struct\b[^;{]*\bElf64_(?:Ehdr|Phdr)\b"
        r"|\bstruct\s+Elf64_(?:Ehdr|Phdr)\s*\{"
    )
    files_with_elf_defs: list[str] = []
    for rel in elf_files:
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if elf_struct_re.search(text):
            files_with_elf_defs.append(rel)

    if len(files_with_elf_defs) > 1:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=files_with_elf_defs[0],
                message=(
                    "Elf64_Ehdr/Elf64_Phdr definitions duplicated across "
                    f"{len(files_with_elf_defs)} files: {', '.join(files_with_elf_defs)}."
                ),
            )
        )

    return findings


def check_issue_928(root: Path) -> list[Finding]:
    """Check bbcpu shared helpers, iOS BB_NO_JIT gating, and Bloodborne leftovers."""
    findings: list[Finding] = []
    issue = 928

    shared_header_candidates = (
        "apple/vendor/bbcpu/src/cpu/cpu_internal.h",
        "apple/vendor/bbcpu/src/cpu/x86_semantics.h",
    )
    shared_text = None
    shared_rel = shared_header_candidates[0]
    for candidate in shared_header_candidates:
        text = _read_text(root, candidate)
        if text is not None:
            shared_text = text
            shared_rel = candidate
            break
    if shared_text is None:
        findings.append(_missing(issue, shared_header_candidates[0]))
    elif "cc_of" not in shared_text:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=shared_rel,
                message="Shared bbcpu helper header must define cc_of condition-code helper.",
            )
        )

    cc_def_re = re.compile(r"\bstatic\b[^\n;]*\bcc_of\s*\([^)]*\)\s*\{")
    for rel in (
        "apple/vendor/bbcpu/src/cpu/interp.c",
        "apple/vendor/bbcpu/src/cpu/jit_arm64.c",
        "apple/vendor/bbcpu/src/cpu/record.c",
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    ):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if cc_def_re.search(text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Duplicate local cc_of definition; use shared cpu_internal.h / x86_semantics.h helper.",
                )
            )

    jit_rel = "apple/vendor/bbcpu/src/cpu/jit_arm64.c"
    jit_text = _read_text(root, jit_rel)
    build_rel = "crates/recomp/build.rs"
    build_text = _read_text(root, build_rel)
    ios_gated = False
    if jit_text is not None and "#if !BB_NO_JIT" in jit_text:
        ios_gated = True
    if build_text is not None and "aarch64-apple-ios" in build_text and "jit_arm64.c" in build_text:
        ios_gated = True
    if not ios_gated:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=jit_rel,
                message="ARM64 JIT emission must be gated out on iOS via #if !BB_NO_JIT or crates/recomp/build.rs.",
            )
        )

    for rel in (
        "apple/vendor/bbcpu/src/cpu/recomp.c",
        "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c",
    ):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        for leftover in ("hooked_NN", "BB_RECOMP_ANNOTATIONS", '"Sickroom"'):
            if leftover in text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=rel,
                        message=f"Unused Bloodborne-specific leftover must be removed: {leftover}",
                    )
                )

    return findings


def check_issue_880(root: Path) -> list[Finding]:
    """Check non-x86_64 HLE resolvers, guest! macro, Apple memory::abi, and gameplay hooks."""
    findings: list[Finding] = []
    issue = 880

    abi_rel = "crates/runtime/src/abi.rs"
    abi_text = _read_text(root, abi_rel)
    if abi_text is None:
        findings.append(_missing(issue, abi_rel))
    else:
        if re.search(
            r'not\s*\(\s*target_arch\s*=\s*"x86_64"\s*\)[\s\S]{0,160}fn\s+runtime_resolve[\s\S]{0,120}\bNone\b',
            abi_text,
        ):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=abi_rel,
                    message="runtime_resolve must not unconditionally return None on non-x86_64 targets.",
                )
            )
        if "macro_rules! guest" not in abi_text and "guest!" not in abi_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="warning",
                    file=abi_rel,
                    message="Expected shared cross-arch guest! macro in abi.rs.",
                )
            )

    lib_rel = "crates/runtime/src/lib.rs"
    lib_text = _read_text(root, lib_rel)
    if lib_text is None:
        findings.append(_missing(issue, lib_rel))
    else:
        for mod_name in ("content", "sync"):
            if re.search(
                rf'target_arch\s*=\s*"x86_64"\s*\)\s*\]\s*pub\s+mod\s+{mod_name}\b',
                lib_text,
            ):
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=lib_rel,
                        message=f"Module '{mod_name}' must be un-gated for aarch64.",
                    )
                )

    hle_files = (
        "crates/runtime/src/pad.rs",
        "crates/runtime/src/ajm.rs",
        "crates/runtime/src/audio.rs",
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/rtc.rs",
        "crates/runtime/src/time.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/savedata/guest.rs",
    )
    for rel in hle_files:
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if "guest!" not in text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="HLE module must use shared cross-arch guest! macro.",
                )
            )
        if not re.search(r"runtime_[a-z_]+_resolve", text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="HLE module must expose runtime_*_resolve.",
                )
            )

    mem_rel = "crates/runtime/src/memory.rs"
    mem_text = _read_text(root, mem_rel)
    if mem_text is None:
        findings.append(_missing(issue, mem_rel))
    else:
        if "AppleHost" not in mem_text or "macos" not in mem_text or "ios" not in mem_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=mem_rel,
                    message="memory::abi must support macos and ios over AppleHost.",
                )
            )

    for rel in ("crates/runtime/src/pad/hooks.rs", "crates/runtime/src/pad/u2sniper.rs"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if "bbcpu_set_trap_handler" not in text and "BbGuestRegs" not in text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Gameplay trap hook must dispatch cross-arch via bbcpu_set_trap_handler / BbGuestRegs.",
                )
            )
        if 'extern "win64"' in text and "android_fex" not in text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Must not hardcode extern \"win64\" without cross-arch android_fex / Apple dispatch.",
                )
            )

    return findings


def check_issue_878(root: Path) -> list[Finding]:
    """Check Apple arm64 bbcpu HLE bridge, runtime_low_map exports, links, and MAP_JIT guard."""
    findings: list[Finding] = []
    issue = 878

    entry_rel = "crates/runtime/src/loader/entry.rs"
    entry_text = _read_text(root, entry_rel)
    if entry_text is None:
        findings.append(_missing(issue, entry_rel))
    else:
        if "BbHostArgs" not in entry_text or "bbcpu_hostcall" not in entry_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=entry_rel,
                    message="Must implement Apple aarch64 BbHostArgs / bbcpu_hostcall bridge to runtime_resolve.",
                )
            )
        if re.search(r"exit\s*\(\s*3\s*\)", entry_text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=entry_rel,
                    message="Must not unconditionally exit(3) on Apple targets.",
                )
            )

    mem_apple_rel = "crates/runtime/src/memory/apple.rs"
    mem_apple_text = _read_text(root, mem_apple_rel)
    if mem_apple_text is None:
        findings.append(_missing(issue, mem_apple_rel))
    else:
        for sym in (
            "runtime_low_map",
            "runtime_disabled_optimizations",
            "runtime_disabled_optimizations2",
        ):
            if sym not in mem_apple_text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=mem_apple_rel,
                        message=f"Must export {sym} for macos and ios.",
                    )
                )

    for rel in ("apple/build_ios.sh", "packaging/rust_faces.sh"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        for req in ("libuu_bbcpu.a", "libuu_zydis.a", "GameController", "SDL3"):
            if req not in text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=rel,
                        message=f"Must link {req}.",
                    )
                )

    sign_rel = "docs/apple/signing.md"
    sign_text = _read_text(root, sign_rel)
    if sign_text is None:
        findings.append(_missing(issue, sign_rel))
    elif "com.apple.security.cs.allow-jit" not in sign_text and "BB_NO_JIT" not in sign_text:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=sign_rel,
                message="Must document Hardened Runtime no-JIT (BB_NO_JIT) or com.apple.security.cs.allow-jit entitlement.",
            )
        )

    return findings


def check_issue_874(root: Path) -> list[Finding]:
    """Check crates/recomp iOS static archive (.a), bb_recomp_init, and macOS BB_RECOMP_LIB."""
    findings: list[Finding] = []
    issue = 874

    pipe_rel = "crates/recomp/src/pipeline.rs"
    pipe_text = _read_text(root, pipe_rel)
    if pipe_text is None:
        findings.append(_missing(issue, pipe_rel))
    else:
        if "arm64-apple-ios15.0" not in pipe_text and "iphonesimulator" not in pipe_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pipe_rel,
                    message="Must support arm64-apple-ios15.0 / iphonesimulator static archive target.",
                )
            )
        if "libtool" not in pipe_text and "ar " not in pipe_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pipe_rel,
                    message="Must emit static archive (.a) using libtool -static or ar.",
                )
            )
        if "xcrun" not in pipe_text or "--show-sdk-path" not in pipe_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pipe_rel,
                    message="Must resolve iOS SDK path via xcrun --sdk ... --show-sdk-path.",
                )
            )

    recomp_rel = "apple/vendor/bbcpu/src/cpu/recomp.c"
    recomp_text = _read_text(root, recomp_rel)
    if recomp_text is None:
        findings.append(_missing(issue, recomp_rel))
    else:
        if "bb_recomp_init" not in recomp_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=recomp_rel,
                    message="Must support static bb_recomp_init table registration on iOS.",
                )
            )

    for rel in ("apple/build_ios.sh", "apple/check_ios.sh"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if ".a" not in text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Must support linking static AOT (.a) archive for iOS.",
                )
            )
        if re.search(r"Frameworks/.*\.dylib", text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="iOS .ipa bundle must remain thin and Frameworks/-free without embedded .dylibs.",
                )
            )

    for rel in ("crates/core/src/launch.rs", "packaging/macos/bundle.sh"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if "BB_RECOMP_LIB" not in text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Must resolve and pass BB_RECOMP_LIB on macOS.",
                )
            )

    return findings


def check_issue_873(root: Path) -> list[Finding]:
    """Check prepare/recipe Apple AOT staging and uu-recomp M11 pre-hash gates."""
    findings: list[Finding] = []
    issue = 873

    recipe_rel = "crates/core/src/recipe.rs"
    recipe_text = _read_text(root, recipe_rel)
    if recipe_text is None:
        findings.append(_missing(issue, recipe_rel))
    else:
        if "INSTALL_BY_CABLE" in recipe_text or "install by cable" in recipe_text.lower():
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=recipe_rel,
                    message="recipe_for(Os::Ios) must not retain obsolete INSTALL_BY_CABLE / 'install by cable'.",
                )
            )
        if "SideStore" not in recipe_text or "GameAssetManifest" not in recipe_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=recipe_rel,
                    message="recipe_for(Os::Ios) must reflect SideStore .ipa + Dropbox GameAssetManifest staging.",
                )
            )

    for rel in ("crates/core/src/prepare.rs", "crates/recomp/src/main.rs"):
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        for req in (
            "dump::check",
            "games::check_revision",
            "uses_own_eboot",
            "link_modules",
            "render_size::patch_image",
            "patches::compile",
            "bbcpu_recomp_hash",
        ):
            if req not in text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=rel,
                        message=f"Missing required pre-AOT gate/step: {req}",
                    )
                )
        patch_pos = text.find("render_size::patch_image")
        hash_pos = text.find("bbcpu_recomp_hash")
        if patch_pos != -1 and hash_pos != -1 and patch_pos > hash_pos:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="render_size::patch_image must run BEFORE bbcpu_recomp_hash.",
                )
            )

    bundle_rel = "packaging/macos/bundle.sh"
    bundle_text = _read_text(root, bundle_rel)
    if bundle_text is None:
        findings.append(_missing(issue, bundle_rel))
    elif "uu-recomp" not in bundle_text:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=bundle_rel,
                message="macOS bundle must include uu-recomp helper binary/tools.",
            )
        )

    tools_rel = "crates/recomp/src/tools.rs"
    tools_text = _read_text(root, tools_rel)
    if tools_text is None:
        findings.append(_missing(issue, tools_rel))
    elif "current_exe" not in tools_text and "bundle" not in tools_text.lower():
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=tools_rel,
                message="Must support bundle-relative lookup for uu-recomp helper tools/headers.",
            )
        )

    return findings


def audit_repo(root: Path) -> list[Finding]:
    checks = {
        847: check_issue_847,
        929: check_issue_929,
        928: check_issue_928,
        880: check_issue_880,
        878: check_issue_878,
        874: check_issue_874,
        873: check_issue_873,
    }
    findings: list[Finding] = []
    for issue in ISSUES:
        findings.extend(checks[issue](root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    findings = audit_repo(root)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    by_issue: dict[str, int] = {str(i): 0 for i in ISSUES}
    for finding in findings:
        by_issue[str(finding.issue)] += 1
    return {
        "wave": 65,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": [f.to_dict() for f in findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 65 Wave 5 issues (#847, #929, #928, #880, #878, #874, #873)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on any finding (including warnings).",
    )
    args = parser.parse_args(argv)

    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave 65 Wave 5 audit: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            assert isinstance(item, dict)
            print(
                f"  [#{item['issue']}] {item['severity']}: {item['file']} - {item['message']}"
            )

    if args.strict:
        return 1 if report["total_findings"] else 0
    return 1 if report["error_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
