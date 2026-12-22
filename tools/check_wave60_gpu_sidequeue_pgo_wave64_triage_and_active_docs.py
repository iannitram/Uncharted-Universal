# Teaching guide — What it does: Audits Wave 60 Wave 3 invariants (#967, #909, #895, #838, #837, #833, #832).
# How it fits: Pure-stdlib CLI drift checker invoked in Wave Train 30 CI and by its unittest suite.
# What to read next: tests/test_wave60_gpu_sidequeue_pgo_wave64_triage_and_active_docs.py and docs/wave60-runtime-probe-gpu-wave64-pgo-and-triage-docs-plan.md
#
# License: GPL-2.0-only
"""Audit Wave 60 Wave 3 convergence invariants."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (967, 909, 895, 838, 837, 833, 832)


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


def check_issue_967(root: Path) -> list[Finding]:
    """Check BufferCache SideQueue eErrorDeviceLost helper, DeferGuestCopy, and UploadCopies."""
    findings: list[Finding] = []
    rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    text = _read_text(root, rel, 967, findings)
    if text is None:
        return findings

    dl_body = _extract_braced_body(text, r"\bDownloadOnSideQueue\s*\([^)]*\)[^{]*")
    if dl_body is not None and "side.queue.submit" in dl_body and "eErrorDeviceLost" not in dl_body:
        findings.append(
            Finding(
                issue=967,
                severity="DRIFT",
                file=rel,
                message="DownloadOnSideQueue calls raw side.queue.submit without eErrorDeviceLost handling",
            )
        )

    timeline_submits = 0
    for fn_name in ("DownloadOnSideQueue", "ReadBackOnFaultThread", "ExecuteLanding"):
        body = _extract_braced_body(text, rf"\b{fn_name}\s*\([^)]*\)[^{{]*")
        if body is not None and "TimelineSemaphoreSubmitInfo" in body and "side.queue.submit" in body:
            timeline_submits += 1
    if timeline_submits >= 3:
        findings.append(
            Finding(
                issue=967,
                severity="DRIFT",
                file=rel,
                message="3x copy-pasted TimelineSemaphoreSubmitInfo + side.queue.submit across SideQueue methods",
            )
        )

    if re.search(r"\bBufferCache::DeferGuestCopy\s*\([^)]*bool\s+(?:guest_part|gated)\s*=\s*false", text):
        findings.append(
            Finding(
                issue=967,
                severity="DRIFT",
                file=rel,
                message="BufferCache::DeferGuestCopy has dead default-false guest_part/gated parameter",
            )
        )

    upload_body = _extract_braced_body(text, r"\bBufferCache::UploadCopies\s*\([^)]*\)[^{]*")
    if upload_body is not None:
        dup_count = upload_body.count("BbToggle::Disabled(BbToggle::DeferredUploads)")
        if dup_count > 1:
            findings.append(
                Finding(
                    issue=967,
                    severity="DRIFT",
                    file=rel,
                    message=f"duplicate DeferredUploads check in BufferCache::UploadCopies (count={dup_count})",
                )
            )
    return findings


def check_issue_909(root: Path) -> list[Finding]:
    """Check BB_PGO_MAX_UNMATCHED, pgo/merged.profdata tracking, and GPU unit test execution."""
    findings: list[Finding] = []
    wf_rel = ".github/workflows/build.yml"
    sh_rel = "build.sh"
    cmake_rel = "gpu/CMakeLists.txt"

    wf = _read_text(root, wf_rel, 909, findings)
    sh = _read_text(root, sh_rel, 909, findings)
    cmake = _read_text(root, cmake_rel, 909, findings)

    has_pgo_threshold = (
        (wf is not None and "BB_PGO_MAX_UNMATCHED=" in wf)
        or (sh is not None and "BB_PGO_MAX_UNMATCHED" in sh)
    )
    if wf is not None and not has_pgo_threshold:
        findings.append(
            Finding(
                issue=909,
                severity="DRIFT",
                file=wf_rel,
                message="missing BB_PGO_MAX_UNMATCHED= threshold in Windows release build",
            )
        )
    if wf is not None and sh is not None:
        if "pgo/merged.profdata" not in wf and "pgo/merged.profdata" not in sh:
            findings.append(
                Finding(
                    issue=909,
                    severity="DRIFT",
                    file=wf_rel,
                    message="missing pgo/merged.profdata refresh tracking",
                )
            )

    if sh is not None and "${tests[@]:0:13}" in sh:
        findings.append(
            Finding(
                issue=909,
                severity="DRIFT",
                file=sh_rel,
                message="build.sh truncates Linux GPU test execution with ${tests[@]:0:13}",
            )
        )

    for target in ("shader-preload-test", "shim-boundary-test"):
        if cmake is not None and re.search(rf"add_executable\s*\(\s*{re.escape(target)}\b[^)]*EXCLUDE_FROM_ALL", cmake):
            findings.append(
                Finding(
                    issue=909,
                    severity="DRIFT",
                    file=cmake_rel,
                    message=f"{target} is left EXCLUDE_FROM_ALL instead of built by default",
                )
            )
        if sh is not None and target not in sh:
            findings.append(
                Finding(
                    issue=909,
                    severity="DRIFT",
                    file=sh_rel,
                    message=f"{target} is not executed in build.sh",
                )
            )
        if wf is not None and target not in wf:
            findings.append(
                Finding(
                    issue=909,
                    severity="DRIFT",
                    file=wf_rel,
                    message=f"{target} is not executed in .github/workflows/build.yml",
                )
            )
    return findings


def check_issue_895(root: Path) -> list[Finding]:
    """Check LowerWave64BallotPass 16-lane subgroup support and unit test."""
    findings: list[Finding] = []
    pass_rel = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"
    cmake_rel = "gpu/CMakeLists.txt"
    sh_rel = "build.sh"

    text = _read_text(root, pass_rel, 895, findings)
    if text is not None:
        if re.search(r"num_threads\s*<=\s*32\b", text):
            findings.append(
                Finding(
                    issue=895,
                    severity="DRIFT",
                    file=pass_rel,
                    message="hardcoded num_threads <= 32 instead of profile.subgroup_size",
                )
            )
        if "Imm32(5)" in text:
            findings.append(
                Finding(
                    issue=895,
                    severity="DRIFT",
                    file=pass_rel,
                    message="hardcoded Imm32(5) bitshift instead of std::countr_zero(profile.subgroup_size)",
                )
            )
        if "Imm32(31)" in text:
            findings.append(
                Finding(
                    issue=895,
                    severity="DRIFT",
                    file=pass_rel,
                    message="hardcoded Imm32(31) lane mask instead of profile.subgroup_size - 1",
                )
            )
        if "subgroup_size" not in text:
            findings.append(
                Finding(
                    issue=895,
                    severity="DRIFT",
                    file=pass_rel,
                    message="missing profile.subgroup_size handling for 16-lane subgroups",
                )
            )

    cmake = _read_text(root, cmake_rel, 895, findings)
    if cmake is not None and not re.search(r"wave64.*test|lower_wave64", cmake, flags=re.IGNORECASE):
        findings.append(
            Finding(
                issue=895,
                severity="DRIFT",
                file=cmake_rel,
                message="missing wave64 16-lane unit test target in gpu/CMakeLists.txt",
            )
        )

    sh = _read_text(root, sh_rel, 895, findings)
    if sh is not None and not re.search(r"wave64.*test|lower_wave64", sh, flags=re.IGNORECASE):
        findings.append(
            Finding(
                issue=895,
                severity="DRIFT",
                file=sh_rel,
                message="missing wave64 16-lane unit test execution in build.sh",
            )
        )
    return findings


def check_issue_838(root: Path) -> list[Finding]:
    """Check docs/shadps4-triage.md and vk_presenter.cpp comment accuracy."""
    findings: list[Finding] = []
    triage_rel = "docs/shadps4-triage.md"
    pres_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"

    triage = _read_text(root, triage_rel, 838, findings)
    pres = _read_text(root, pres_rel, 838, findings)

    for rel, txt in ((triage_rel, triage), (pres_rel, pres)):
        if txt is None:
            continue
        for bad in (
            "screenshot and ImGui overlay removed as a port trim",
            "#4818 pending upstream",
            "runtime_file.c",
        ):
            if bad in txt:
                findings.append(
                    Finding(
                        issue=838,
                        severity="DRIFT",
                        file=rel,
                        message=f"stale or inaccurate triage claim: {bad}",
                    )
                )

    if triage is not None:
        for req in (
            "BbOverlay",
            "BB_FRAME_DUMP_TRIGGER",
            "bbgpu_movie_fit_rect",
            "bbgpu_notify_resize",
            "BbStereo",
            "#4818",
            "#5118",
            "#5737",
            "#5761",
            "#5524",
            "BB_GC_BUDGET_CAP_MB",
            "VertexInputDynamicDenied",
            "LowLatency::PrepareDevice",
            "BB_GPU_CHECKPOINTS",
            "ScaleMotionBlur",
            "bbgpu_safe_area",
            "BbShaderPreload::CacheIdentity",
        ):
            if req not in triage:
                findings.append(
                    Finding(
                        issue=838,
                        severity="DRIFT",
                        file=triage_rel,
                        message=f"missing triage documentation entry: {req}",
                    )
                )
    return findings


def check_issue_837(root: Path) -> list[Finding]:
    """Check docs/shadps4-core-delta.md header parity with AllowedShimHeaders."""
    findings: list[Finding] = []
    hdr_rel = "gpu/shim/bbport_core_boundary.h"
    doc_rel = "docs/shadps4-core-delta.md"

    hdr = _read_text(root, hdr_rel, 837, findings)
    doc = _read_text(root, doc_rel, 837, findings)
    if hdr is None or doc is None:
        return findings

    allowed_body = _extract_braced_body(hdr, r"\bAllowedShimHeaders\b[^=]*=")
    if allowed_body is None:
        findings.append(
            Finding(
                issue=837,
                severity="DRIFT",
                file=hdr_rel,
                message="missing AllowedShimHeaders initializer in bbport_core_boundary.h",
            )
        )
        return findings

    allowed_headers = sorted(set(re.findall(r'"((?:bbport|bbgpu)[^"]*\.h)"', allowed_body)))
    for h in allowed_headers:
        if h not in doc:
            findings.append(
                Finding(
                    issue=837,
                    severity="DRIFT",
                    file=doc_rel,
                    message=f"AllowedShimHeaders entry missing from docs/shadps4-core-delta.md: {h}",
                )
            )

    doc_headers = sorted(set(re.findall(r"\b((?:bbport_[A-Za-z0-9_]+|bbgpu[A-Za-z0-9_]*)\.h)\b", doc)))
    for h in doc_headers:
        if h not in allowed_headers:
            findings.append(
                Finding(
                    issue=837,
                    severity="DRIFT",
                    file=doc_rel,
                    message=f"stale shim header in docs/shadps4-core-delta.md absent from AllowedShimHeaders: {h}",
                )
            )
    return findings


def _is_historical_line(line: str) -> bool:
    return bool(re.search(r"historical|legacy|retired|formerly|pre-universal", line, flags=re.IGNORECASE))


def check_issue_833(root: Path) -> list[Finding]:
    """Check 7 active docs/ pages for pre-Universal/Bloodborne/deleted-file drift."""
    findings: list[Finding] = []

    readme_rel = "docs/README.md"
    readme = _read_text(root, readme_rel, 833, findings)
    if readme is not None and "approved spec" in readme:
        findings.append(
            Finding(
                issue=833,
                severity="DRIFT",
                file=readme_rel,
                message='docs/README.md calls SPEC.md "approved spec"',
            )
        )

    bl_rel = "docs/BUILDING_LINUX.md"
    bl = _read_text(root, bl_rel, 833, findings)
    if bl is not None:
        for line in bl.splitlines():
            if _is_historical_line(line):
                continue
            for bad in ("iannitram/uncharted_pc.git", "git checkout linux", "out/bb-probe", "BB_EXE"):
                if bad in line:
                    findings.append(
                        Finding(
                            issue=833,
                            severity="DRIFT",
                            file=bl_rel,
                            message=f"unflagged legacy reference in BUILDING_LINUX.md: {bad}",
                        )
                    )

    lb_rel = "docs/LINUX_BUILD.md"
    lb = _read_text(root, lb_rel, 833, findings)
    if lb is not None:
        for line in lb.splitlines():
            if _is_historical_line(line):
                continue
            for bad in ("cd ~/uncharted_pc", "run.sh"):
                if bad in line:
                    findings.append(
                        Finding(
                            issue=833,
                            severity="DRIFT",
                            file=lb_rel,
                            message=f"unflagged legacy reference in LINUX_BUILD.md: {bad}",
                        )
                    )

    pkg_rel = "docs/PKG.md"
    pkg = _read_text(root, pkg_rel, 833, findings)
    if pkg is not None:
        if "tests/test_pkg.py" in pkg:
            findings.append(
                Finding(
                    issue=833,
                    severity="DRIFT",
                    file=pkg_rel,
                    message="deleted tests/test_pkg.py reference in docs/PKG.md",
                )
            )
        if "crates/core" not in pkg:
            findings.append(
                Finding(
                    issue=833,
                    severity="DRIFT",
                    file=pkg_rel,
                    message="docs/PKG.md missing Rust crates/core pkg test reference",
                )
            )

    ov_rel = "docs/maps/overview.md"
    ov = _read_text(root, ov_rel, 833, findings)
    if ov is not None:
        for line in ov.splitlines():
            if _is_historical_line(line):
                continue
            for bad in ("src/runtime", "run.sh", "sync-upstream.yml", "docs/maps/loader.md"):
                if bad in line:
                    findings.append(
                        Finding(
                            issue=833,
                            severity="DRIFT",
                            file=ov_rel,
                            message=f"unflagged legacy reference in docs/maps/overview.md: {bad}",
                        )
                    )

    mods_rel = "docs/MODS.md"
    mods = _read_text(root, mods_rel, 833, findings)
    if mods is not None:
        for bad in (
            "The launcher now has a Mods group",
            "bbport/mods",
            "~/.local/share/bbport",
            "patches/Bloodborne.xml",
        ):
            if bad in mods:
                findings.append(
                    Finding(
                        issue=833,
                        severity="DRIFT",
                        file=mods_rel,
                        message=f"legacy launcher/Bloodborne reference in docs/MODS.md: {bad}",
                    )
                )

    res_rel = "docs/resolution.md"
    res = _read_text(root, res_rel, 833, findings)
    if res is not None:
        if "M21a" not in res:
            findings.append(
                Finding(
                    issue=833,
                    severity="DRIFT",
                    file=res_rel,
                    message="docs/resolution.md omits Linux M21a startup render-size behavior",
                )
            )
        if "01.02" not in res or "01.00" not in res:
            findings.append(
                Finding(
                    issue=833,
                    severity="DRIFT",
                    file=res_rel,
                    message="docs/resolution.md omits 01.02 vs 01.00 (games::SUPPORTED) note",
                )
            )
    return findings


def check_issue_832(root: Path) -> list[Finding]:
    """Check docs/MODS.md, docs/ru/MODS.md, docs/continue-screen.md, and docs/keyboard-prompts.md."""
    findings: list[Finding] = []
    banned_mods = (
        "dvdroot_" + "ps4",
        "CUSA" + "03173",
        'AppVer="01.09"',
        "1.09",
        "bash run.sh",
        "play u1 --dump",
        "out/mod-game-",
        "BB_MODS_CONFIG",
        "Third-party patches",
    )

    mods_rel = "docs/MODS.md"
    mods = _read_text(root, mods_rel, 832, findings)
    if mods is not None:
        for bad in banned_mods:
            if bad in mods:
                findings.append(
                    Finding(
                        issue=832,
                        severity="DRIFT",
                        file=mods_rel,
                        message=f"stale Bloodborne/run.sh claim in docs/MODS.md: {bad}",
                    )
                )
        if "crates/core/src/mods.rs" not in mods:
            findings.append(
                Finding(
                    issue=832,
                    severity="DRIFT",
                    file=mods_rel,
                    message="docs/MODS.md missing crates/core/src/mods.rs JSON overlay status",
                )
            )
        if "uncharted-universal patches --patches-dir" not in mods:
            findings.append(
                Finding(
                    issue=832,
                    severity="DRIFT",
                    file=mods_rel,
                    message="docs/MODS.md missing uncharted-universal patches --patches-dir",
                )
            )

    ru_rel = "docs/ru/MODS.md"
    ru = _read_text(root, ru_rel, 832, findings)
    if ru is not None:
        for bad in banned_mods:
            if bad in ru:
                findings.append(
                    Finding(
                        issue=832,
                        severity="DRIFT",
                        file=ru_rel,
                        message=f"stale Bloodborne/run.sh claim in docs/ru/MODS.md: {bad}",
                    )
                )

    cont_rel = "docs/continue-screen.md"
    cont = _read_text(root, cont_rel, 832, findings)
    if cont is not None:
        for bad in ("waiting for the owner's 'approved' on #288", "written by the Python launcher"):
            if bad in cont:
                findings.append(
                    Finding(
                        issue=832,
                        severity="DRIFT",
                        file=cont_rel,
                        message=f"stale status claim in docs/continue-screen.md: {bad}",
                    )
                )
        if "Slint" not in cont or "2.04" not in cont:
            findings.append(
                Finding(
                    issue=832,
                    severity="DRIFT",
                    file=cont_rel,
                    message="docs/continue-screen.md missing Stage 2.04-2.06 Slint implementation note",
                )
            )

    kb_rel = "docs/keyboard-prompts.md"
    kb = _read_text(root, kb_rel, 832, findings)
    if kb is not None:
        for bad in ("runtime_pad.c", "Tk keysym"):
            if bad in kb:
                findings.append(
                    Finding(
                        issue=832,
                        severity="DRIFT",
                        file=kb_rel,
                        message=f"stale legacy claim in docs/keyboard-prompts.md: {bad}",
                    )
                )
        if re.search(r"## Steam Deck buttons \(Linux fork\)\s*$", kb):
            findings.append(
                Finding(
                    issue=832,
                    severity="DRIFT",
                    file=kb_rel,
                    message="empty trailing ## Steam Deck buttons (Linux fork) section",
                )
            )
    return findings


def audit_root(root: Path) -> list[Finding]:
    """Run all Wave 3 checks in ISSUES order."""
    findings: list[Finding] = []
    findings.extend(check_issue_967(root))
    findings.extend(check_issue_909(root))
    findings.extend(check_issue_895(root))
    findings.extend(check_issue_838(root))
    findings.extend(check_issue_837(root))
    findings.extend(check_issue_833(root))
    findings.extend(check_issue_832(root))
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
