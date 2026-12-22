# Teaching guide — What it does: Audits Wave 60 Wave 2 invariants (#1014, #1000, #963, #959, #953, #938, #932).
# How it fits: Pure-stdlib CLI drift checker invoked in Wave Train 30 CI and by its unittest suite.
# What to read next: tests/test_wave60_probe_shim_settings_bbnet_ffi_errno_and_cli_tests.py and docs/wave60-runtime-probe-gpu-wave64-pgo-and-triage-docs-plan.md
#
# License: GPL-2.0-only
"""Audit Wave 60 Wave 2 convergence invariants."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (1014, 1000, 963, 959, 953, 938, 932)


@dataclass(frozen=True)
class Finding:
    """Single audit finding emitted by a Wave 60 issue check."""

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


def _read_text(root: Path, rel: str, issue: int, findings: list[Finding]) -> str | None:
    path = root / rel
    if not path.is_file():
        findings.append(
            Finding(
                issue=issue,
                severity="DRIFT",
                file=rel,
                message=f"missing required file: {rel}",
            )
        )
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_braced_body(text: str, signature_regex: str) -> str | None:
    """Extract the brace-balanced body following signature_regex.

    Ignores braces inside // line comments, /* ... */ block comments,
    and double-quoted "..." or single-quoted '.' string/char literals.
    """
    match = re.search(signature_regex, text, flags=re.DOTALL)
    if not match:
        return None
    n = len(text)
    i = match.end()
    # Advance to opening '{' outside comments and strings.
    open_idx = -1
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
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
        if ch == "{":
            open_idx = i
            break
        if ch == ";":
            return None
        i += 1
    if open_idx < 0:
        return None

    depth = 1
    i = open_idx + 1
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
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
        if ch == "'" and i + 2 < n:
            if text[i + 1] == "\\" and i + 3 < n and text[i + 3] == "'":
                i += 4
                continue
            if text[i + 2] == "'":
                i += 3
                continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : i]
        i += 1
    return None


def check_issue_1014(root: Path) -> list[Finding]:
    """Check src/probe.c retirement and deleted script/Bloodborne leftovers."""
    findings: list[Finding] = []
    probe_rel = "src/probe.c"
    probe_path = root / probe_rel
    if probe_path.is_file():
        probe = probe_path.read_text(encoding="utf-8", errors="replace")
        for sym in (
            "sfo_value",
            "apply_patches",
            "movbe_decode",
            "runtime_fault_recover",
            "runtime_fault.c",
            "find_masked",
            "find_pattern",
            "find_unique_pattern",
        ):
            if sym in probe:
                findings.append(
                    Finding(
                        issue=1014,
                        severity="DRIFT",
                        file=probe_rel,
                        message=f"duplicate probe.c symbol still present: {sym}",
                    )
                )
        hooks_body = _extract_braced_body(probe, r"\binstall_guest_hooks\s*\([^)]*\)")
        if hooks_body is not None:
            if "#ifdef _WIN32" in hooks_body and "VirtualAlloc" in hooks_body:
                findings.append(
                    Finding(
                        issue=1014,
                        severity="DRIFT",
                        file=probe_rel,
                        message="install_guest_hooks uses inline VirtualAlloc instead of near_image_memory",
                    )
                )

    entry_rel = "crates/runtime/src/loader/entry.rs"
    entry = _read_text(root, entry_rel, 1014, findings)
    if entry is not None:
        for pat, desc in (
            (r"\bRestartPlan::RunSh\b", "RestartPlan::RunSh leftover"),
            (r'"run\.sh"', "run.sh leftover"),
            (r'"run\.py"', "run.py leftover"),
            (r'execlp\s*\(\s*"bash"', 'execlp("bash" leftover'),
            (r'"Bloodborne"', "Bloodborne fallback title string"),
            (r"\\0PSF", "duplicate param.sfo PSF parser instead of uncharted_core::sfo"),
        ):
            if re.search(pat, entry):
                findings.append(
                    Finding(
                        issue=1014,
                        severity="DRIFT",
                        file=entry_rel,
                        message=desc,
                    )
                )

    lib_rel = "crates/runtime/src/lib.rs"
    lib_text = _read_text(root, lib_rel, 1014, findings)
    if lib_text is not None:
        if "#![allow(unused_variables)]" in lib_text:
            findings.append(
                Finding(
                    issue=1014,
                    severity="DRIFT",
                    file=lib_rel,
                    message="stale #![allow(unused_variables)] in lib.rs",
                )
            )
        if "no game loader yet" in lib_text:
            findings.append(
                Finding(
                    issue=1014,
                    severity="DRIFT",
                    file=lib_rel,
                    message='stale "no game loader yet" comment in lib.rs',
                )
            )

    svc_rel = "crates/runtime/src/services.rs"
    svc = _read_text(root, svc_rel, 1014, findings)
    if svc is not None:
        if "run.py sets it" in svc or re.search(r"BB_LOADEXEC_FILE.*run\.py|run\.py.*BB_LOADEXEC_FILE", svc):
            findings.append(
                Finding(
                    issue=1014,
                    severity="DRIFT",
                    file=svc_rel,
                    message="stale run.py reference in BB_LOADEXEC_FILE message",
                )
            )

    hdr_rel = "crates/runtime/include/uncharted_runtime.h"
    hdr = _read_text(root, hdr_rel, 1014, findings)
    if hdr is not None and "Bloodborne sound flag" in hdr:
        findings.append(
            Finding(
                issue=1014,
                severity="DRIFT",
                file=hdr_rel,
                message='stale "Bloodborne sound flag" comment in header',
            )
        )
    return findings


def check_issue_1000(root: Path) -> list[Finding]:
    """Check gpu/shim/bbport_settings.{h,cpp} and settings roundtrip test."""
    findings: list[Finding] = []
    required_res_widths = ("5120", "1600", "2880", "3200")
    banned_tokens = (
        "DetectDeviceProfile",
        "StereoAnaglyph",
        "bbport.ini",
        "Effects[",
        "EffectCount",
        "cheat_no_death",
        "cheat_rally_no_decay",
        "tweak_no_rally",
        "tweak_ragdoll",
        "model_lod",
        "startup_model_lod",
        "startup_effects",
        "patches/Bloodborne.xml",
        "scripts/patches.py",
    )

    combined_settings = ""
    for rel in ("gpu/shim/bbport_settings.h", "gpu/shim/bbport_settings.cpp"):
        text = _read_text(root, rel, 1000, findings)
        if text is None:
            continue
        combined_settings += "\n" + text
        for tok in banned_tokens:
            if tok in text:
                findings.append(
                    Finding(
                        issue=1000,
                        severity="DRIFT",
                        file=rel,
                        message=f"stale or duplicated settings symbol: {tok}",
                    )
                )
        if re.search(r"vblank_hz\s*==\s*45\b", text):
            findings.append(
                Finding(
                    issue=1000,
                    severity="DRIFT",
                    file=rel,
                    message="stale vblank_hz == 45 check",
                )
            )
        ow_body = _extract_braced_body(text, r"\bOutputWidths\s*\[\s*\]\s*=")
        if ow_body is not None:
            entries = [x.strip() for x in ow_body.split(",") if x.strip()]
            if len(entries) == 4 or any(w not in ow_body for w in required_res_widths):
                findings.append(
                    Finding(
                        issue=1000,
                        severity="DRIFT",
                        file=rel,
                        message="OutputWidths[] does not match 8 RESOLUTIONS presets",
                    )
                )

    rt_rel = "tests/test_settings_roundtrip.cpp"
    rt = _read_text(root, rt_rel, 1000, findings)
    if rt is not None:
        for tok in ("model_lod", "EffectCount", "effects"):
            if re.search(rf"\b{re.escape(tok)}\b", rt):
                findings.append(
                    Finding(
                        issue=1000,
                        severity="DRIFT",
                        file=rt_rel,
                        message=f"dead Bloodborne roundtrip assertion: {tok}",
                    )
                )
    return findings


def check_issue_963(root: Path) -> list[Finding]:
    """Check BB_ONLINE=OFF bbnet gating and bb-probe/atrac9 build deduplication."""
    findings: list[Finding] = []
    cmake_rel = "gpu/CMakeLists.txt"
    cmake = _read_text(root, cmake_rel, 963, findings)
    if cmake is not None:
        if not re.search(r"option\s*\(\s*BB_ONLINE\b[^)]*\bOFF\s*\)", cmake):
            findings.append(
                Finding(
                    issue=963,
                    severity="DRIFT",
                    file=cmake_rel,
                    message="missing option(BB_ONLINE ... OFF) in gpu/CMakeLists.txt",
                )
            )
        for m in re.finditer(r"target_link_libraries\s*\(\s*bbgpu\b[^)]*\bbbnet\b[^)]*\)", cmake):
            before = cmake[: m.start()]
            # Require enclosing if(BB_ONLINE) ... endif() block.
            if_pos = before.rfind("if(BB_ONLINE)")
            endif_pos = before.rfind("endif()")
            if if_pos < 0 or (endif_pos > if_pos):
                findings.append(
                    Finding(
                        issue=963,
                        severity="DRIFT",
                        file=cmake_rel,
                        message="unconditional target_link_libraries(bbgpu ... bbnet) outside if(BB_ONLINE)",
                    )
                )
        if re.search(r"add_executable\s*\(\s*bb-probe\b", cmake):
            findings.append(
                Finding(
                    issue=963,
                    severity="DRIFT",
                    file=cmake_rel,
                    message="duplicate add_executable(bb-probe alongside uncharted-run",
                )
            )

    bbgpu_rel = "gpu/shim/bbgpu.cpp"
    bbgpu = _read_text(root, bbgpu_rel, 963, findings)
    if bbgpu is not None:
        for m in re.finditer(r"\bbbnet_register\s*\(", bbgpu):
            before = bbgpu[: m.start()]
            guard_pos = before.rfind("#if defined(BB_ONLINE) && BB_ONLINE")
            end_pos = before.rfind("#endif")
            if guard_pos < 0 or end_pos > guard_pos:
                findings.append(
                    Finding(
                        issue=963,
                        severity="DRIFT",
                        file=bbgpu_rel,
                        message="unconditional bbnet_register() outside #if defined(BB_ONLINE) && BB_ONLINE",
                    )
                )

    build_rs_rel = "crates/runtime/build.rs"
    build_sh_rel = "build.sh"
    build_rs = _read_text(root, build_rs_rel, 963, findings)
    build_sh = _read_text(root, build_sh_rel, 963, findings)
    atrac9_owners: list[str] = []
    if cmake is not None and re.search(r"\b(?:build_atrac9|add_library\s*\(\s*atrac9\b)", cmake):
        atrac9_owners.append(cmake_rel)
    if build_rs is not None and re.search(r"\b(?:build_atrac9|atrac9)\b", build_rs):
        atrac9_owners.append(build_rs_rel)
    if build_sh is not None and re.search(r"\b(?:build_atrac9|libatrac9)\b", build_sh):
        atrac9_owners.append(build_sh_rel)
    if len(atrac9_owners) >= 3:
        findings.append(
            Finding(
                issue=963,
                severity="DRIFT",
                file=cmake_rel,
                message=f"three-way duplicate atrac9 build logic across: {', '.join(atrac9_owners)}",
            )
        )

    stack_owners: list[str] = []
    for rel, txt in ((cmake_rel, cmake), (build_rs_rel, build_rs), (build_sh_rel, build_sh)):
        if txt is not None and ("--disable-high-entropy-va" in txt or "16777216" in txt):
            stack_owners.append(rel)
    if len(stack_owners) >= 3:
        findings.append(
            Finding(
                issue=963,
                severity="DRIFT",
                file=cmake_rel,
                message=f"three-way duplicate Windows stack/ASLR flags across: {', '.join(stack_owners)}",
            )
        )
    return findings


def check_issue_959(root: Path) -> list[Finding]:
    """Check intra-crate extern 'C' FFI roundtrips, AppContent, invitation_term, and resolve_chain."""
    findings: list[Finding] = []
    ffi_files = (
        "crates/runtime/src/services.rs",
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/pad/hooks.rs",
        "crates/runtime/src/pad/host.rs",
    )
    texts: dict[str, str] = {}
    for rel in ffi_files:
        txt = _read_text(root, rel, 959, findings)
        if txt is None:
            continue
        texts[rel] = txt
        for sym in ("runtime_file_open", "runtime_file_read", "runtime_file_close", "runtime_ndgi_set"):
            if re.search(rf'extern\s+"C"\s*\{{[^}}]*\bfn\s+{re.escape(sym)}\b', txt, flags=re.DOTALL):
                findings.append(
                    Finding(
                        issue=959,
                        severity="DRIFT",
                        file=rel,
                        message=f'intra-crate extern "C" declaration for {sym}',
                    )
                )
        for bad_sym in ("runtime_savedata_pick", "uncharted_benchmark_pad", "UserDirFn", "runtime_trophy_bind"):
            if bad_sym in txt:
                findings.append(
                    Finding(
                        issue=959,
                        severity="DRIFT",
                        file=rel,
                        message=f"raw C callback/pointer FFI roundtrip: {bad_sym}",
                    )
                )
        if re.search(r"#\[cfg\(not\(uncharted_loader\)\)\][^\n]*\n[^{]*playgo_chunk_count[^{]*\{\s*None\s*\}", txt):
            findings.append(
                Finding(
                    issue=959,
                    severity="DRIFT",
                    file=rel,
                    message="cfg(not(uncharted_loader)) stubs playgo_chunk_count to None",
                )
            )

    svc = texts.get("crates/runtime/src/services.rs")
    app_content_fns = (
        "sceAppContentAddcontMount",
        "sceAppContentAddcontEnqueueDownload",
        "sceAppContentDownloadDataGetAvailableSpaceKb",
    )
    if svc is not None:
        for fn in app_content_fns:
            if re.search(rf"\bfn\s+{re.escape(fn)}\b", svc):
                findings.append(
                    Finding(
                        issue=959,
                        severity="DRIFT",
                        file="crates/runtime/src/services.rs",
                        message=f"{fn} must live in content.rs, not services.rs",
                    )
                )
        inv_body = _extract_braced_body(svc, r"\bfn\s+invitation_term\s*\([^)]*\)[^{]*")
        if inv_body is not None and not re.search(r"\bdialog_term\s*\(\s*INVITATION\s*\)", inv_body):
            findings.append(
                Finding(
                    issue=959,
                    severity="DRIFT",
                    file="crates/runtime/src/services.rs",
                    message="invitation_term does not delegate to dialog_term(INVITATION)",
                )
            )

    content_rel = "crates/runtime/src/content.rs"
    content = _read_text(root, content_rel, 959, findings)
    if content is not None:
        for fn in app_content_fns:
            if not re.search(rf"\bfn\s+{re.escape(fn)}\b", content):
                findings.append(
                    Finding(
                        issue=959,
                        severity="DRIFT",
                        file=content_rel,
                        message=f"missing {fn} in content.rs",
                    )
                )

    host_rel = "crates/runtime/src/abi/host.rs"
    host = _read_text(root, host_rel, 959, findings)
    if host is not None:
        if len(re.findall(r"\bfn\s+resolve_chain\b", host)) > 1:
            findings.append(
                Finding(
                    issue=959,
                    severity="DRIFT",
                    file=host_rel,
                    message="duplicated fn resolve_chain across cfg arms",
                )
            )
        if len(re.findall(r"\bfn\s+report_modules\b", host)) > 1:
            findings.append(
                Finding(
                    issue=959,
                    severity="DRIFT",
                    file=host_rel,
                    message="duplicated fn report_modules across cfg arms",
                )
            )
    return findings


def check_issue_953(root: Path) -> list[Finding]:
    """Check consolidated FreeBSD errno module and single ERRNO TLS slot."""
    findings: list[Finding] = []
    errno_rel = "crates/runtime/src/errno.rs"
    errno_txt = _read_text(root, errno_rel, 953, findings)
    if errno_txt is not None:
        for required in ("errno_slot", "0x8002_0000", "os::errno_from_win32"):
            if required not in errno_txt:
                findings.append(
                    Finding(
                        issue=953,
                        severity="DRIFT",
                        file=errno_rel,
                        message=f"missing canonical errno element in errno.rs: {required}",
                    )
                )

    for rel in (
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/sync.rs",
    ):
        txt = _read_text(root, rel, 953, findings)
        if txt is None:
            continue
        if re.search(r"thread_local!\s*\{[^}]*\b(?:static\s+)?(?:ERRNO|GUEST_ERRNO)\b", txt, flags=re.DOTALL):
            findings.append(
                Finding(
                    issue=953,
                    severity="DRIFT",
                    file=rel,
                    message="duplicate thread_local! ERRNO/GUEST_ERRNO outside errno.rs",
                )
            )
        if rel == "crates/runtime/src/file/guest.rs" and re.search(
            r'extern\s+"C"\s*\{[^}]*\bfn\s+runtime_errno\b', txt, flags=re.DOTALL
        ):
            findings.append(
                Finding(
                    issue=953,
                    severity="DRIFT",
                    file=rel,
                    message='private extern "C" { fn runtime_errno } in file/guest.rs',
                )
            )
        if rel == "crates/runtime/src/sync.rs" and re.search(r"\bmod\s+errno\b", txt):
            findings.append(
                Finding(
                    issue=953,
                    severity="DRIFT",
                    file=rel,
                    message="duplicate mod errno in sync.rs",
                )
            )
        if "0x8002_0000" in txt or "fn from_host_code" in txt:
            findings.append(
                Finding(
                    issue=953,
                    severity="DRIFT",
                    file=rel,
                    message="duplicate 0x8002_0000 / from_host_code table outside crate::errno",
                )
            )
    return findings


def check_issue_938(root: Path) -> list[Finding]:
    """Check unified BB_GAME_DIR lookup, shared Game identity, and ELF/SELF dedup."""
    findings: list[Finding] = []
    prep_rel = "crates/core/src/prepare.rs"
    setup_rel = "crates/core/src/setup.rs"
    load_rel = "app/src/load.rs"
    apk_rel = "android/apk/src/game.rs"
    link_rel = "crates/core/src/link.rs"
    patches_rel = "crates/core/src/patches.rs"
    dump_rel = "crates/core/src/dump.rs"

    prep = _read_text(root, prep_rel, 938, findings)
    setup = _read_text(root, setup_rel, 938, findings)
    load = _read_text(root, load_rel, 938, findings)
    apk = _read_text(root, apk_rel, 938, findings)
    link = _read_text(root, link_rel, 938, findings)
    patches = _read_text(root, patches_rel, 938, findings)
    dump = _read_text(root, dump_rel, 938, findings)

    if prep is not None and setup is not None:
        if "BB_GAME_DIR_" in prep and "BB_GAME_DIR_" in setup:
            findings.append(
                Finding(
                    issue=938,
                    severity="DRIFT",
                    file=setup_rel,
                    message="independent BB_GAME_DIR_ loop duplicated in both prepare.rs and setup.rs",
                )
            )
    if load is not None and re.search(r"\bdump_dir\b", load):
        findings.append(
            Finding(
                issue=938,
                severity="DRIFT",
                file=load_rel,
                message="redundant dump_dir pass-through in app/src/load.rs",
            )
        )
    if apk is not None:
        if ("big2-ps4_Shipping.elf" in apk or "big3-ps4_Shipping.elf" in apk) and "uncharted_core" not in apk:
            findings.append(
                Finding(
                    issue=938,
                    severity="DRIFT",
                    file=apk_rel,
                    message="android/apk/src/game.rs hardcodes Shipping.elf table without uncharted_core",
                )
            )
    if prep is not None and link is not None:
        if (
            ("PT_SCE_DYNLIBDATA" in prep or "DT_SCE_JMPREL" in prep)
            and ("PT_SCE_DYNLIBDATA" in link or "DT_SCE_JMPREL" in link)
        ):
            findings.append(
                Finding(
                    issue=938,
                    severity="DRIFT",
                    file=link_rel,
                    message="duplicate PT_SCE_DYNLIBDATA / DT_SCE_JMPREL parser in prepare.rs and link.rs",
                )
            )
    if patches is not None:
        eb_body = _extract_braced_body(patches, r"\bfn\s+eboot_segments\s*\([^)]*\)[^{]*")
        if eb_body is not None and "EBOOT_BASE" in eb_body:
            findings.append(
                Finding(
                    issue=938,
                    severity="DRIFT",
                    file=patches_rel,
                    message="divergent fn eboot_segments subtracting EBOOT_BASE in patches.rs",
                )
            )
    if dump is not None and prep is not None:
        if re.search(r"\b0x800\b", dump) and re.search(r"\b0x800\b", prep):
            findings.append(
                Finding(
                    issue=938,
                    severity="DRIFT",
                    file=dump_rel,
                    message="duplicate SELF entry-flag 0x800 loop in dump.rs and prepare.rs",
                )
            )
    return findings


def check_issue_932(root: Path) -> list[Finding]:
    """Check shared crates/cli test fixtures and removal of stub-era NOT_BUILT=3."""
    findings: list[Finding] = []
    _read_text(root, "crates/cli/tests/common/mod.rs", 932, findings)

    for rel in (
        "crates/cli/tests/cli.rs",
        "crates/cli/tests/hub_loopback.rs",
    ):
        txt = _read_text(root, rel, 932, findings)
        if txt is None:
            continue
        if "mod common;" not in txt:
            findings.append(
                Finding(
                    issue=932,
                    severity="DRIFT",
                    file=rel,
                    message="missing mod common; import of shared test fixtures",
                )
            )
        if re.search(r"\bstruct\s+(?:TempDir|Temp)\b", txt):
            findings.append(
                Finding(
                    issue=932,
                    severity="DRIFT",
                    file=rel,
                    message="duplicate local struct TempDir/Temp definition",
                )
            )

    setup_rel = "crates/cli/src/setup.rs"
    setup = _read_text(root, setup_rel, 932, findings)
    if setup is not None and re.search(r"\bstruct\s+(?:TempDir|Temp)\b", setup):
        findings.append(
            Finding(
                issue=932,
                severity="DRIFT",
                file=setup_rel,
                message="duplicate local struct TempDir/Temp definition",
            )
        )

    for rel in ("crates/cli/tests/cli.rs", "crates/cli/src/commands/tests.rs"):
        txt = _read_text(root, rel, 932, findings)
        if txt is None:
            continue
        if re.search(r"\b1\s*\|\s*3\b|==\s*NOT_BUILT\s*\|\||code\(\)\s*==\s*Some\(3\)", txt):
            findings.append(
                Finding(
                    issue=932,
                    severity="DRIFT",
                    file=rel,
                    message="stub-era NOT_BUILT exit code 3 assertion still present",
                )
            )
    return findings


def audit_root(root: Path) -> list[Finding]:
    """Run all Wave 2 checks in ISSUES order."""
    findings: list[Finding] = []
    findings.extend(check_issue_1014(root))
    findings.extend(check_issue_1000(root))
    findings.extend(check_issue_963(root))
    findings.extend(check_issue_959(root))
    findings.extend(check_issue_953(root))
    findings.extend(check_issue_938(root))
    findings.extend(check_issue_932(root))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on any DRIFT or ERROR finding.",
    )
    args = parser.parse_args(argv)
    findings = audit_root(args.root)
    if args.json:
        payload = {
            "issues": list(ISSUES),
            "finding_count": len(findings),
            "findings": [f.to_dict() for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"[{f.severity}] #{f.issue} {f.file}: {f.message}")
    has_error = any(f.severity == "ERROR" for f in findings)
    if args.strict:
        return 1 if findings else 0
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
