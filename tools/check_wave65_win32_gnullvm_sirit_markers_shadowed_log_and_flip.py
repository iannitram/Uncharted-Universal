# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (641, 845, 843, 842, 841, 592, 675)

_GNULLVM_TARGET = "x86_64-pc-windows-gnullvm"
_MSVC_TARGET = "x86_64-pc-windows-msvc"
_MSVC_RUSTFLAGS = "CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS"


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


def _has_bbport(text: str) -> bool:
    return "bbport:" in text


def check_issue_641(root: Path) -> list[Finding]:
    """Check Win32 gnullvm Rust face target and license inventory contract."""
    findings: list[Finding] = []
    issue = 641

    pkg_rel = "packaging/windows/package.sh"
    pkg_text = _read_text(root, pkg_rel)
    if pkg_text is None:
        findings.append(_missing(issue, pkg_rel))
    else:
        if f"--target {_GNULLVM_TARGET}" not in pkg_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pkg_rel,
                    message=f"Must explicitly pass --target {_GNULLVM_TARGET} for Windows packaging.",
                )
            )
        if _MSVC_RUSTFLAGS in pkg_text or _MSVC_TARGET in pkg_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pkg_rel,
                    message="Must not reference MSVC host target or MSVC RUSTFLAGS.",
                )
            )
        if "rust_licences.py" in pkg_text and f"--target {_GNULLVM_TARGET}" not in pkg_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pkg_rel,
                    message=f"rust_licences.py invocation must pass --target {_GNULLVM_TARGET}.",
                )
            )
        if "rust_licences.py" not in pkg_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="warning",
                    file=pkg_rel,
                    message="Expected packaging/rust_licences.py invocation in Windows packager.",
                )
            )
        elif not re.search(
            r"rust_licences\.py[^\n]*--target\s+x86_64-pc-windows-gnullvm",
            pkg_text,
        ):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pkg_rel,
                    message=f"rust_licences.py must be invoked with --target {_GNULLVM_TARGET}.",
                )
            )

    faces_rel = "packaging/rust_faces.sh"
    faces_text = _read_text(root, faces_rel)
    if faces_text is None:
        findings.append(_missing(issue, faces_rel))
    else:
        if f"--target {_GNULLVM_TARGET}" not in faces_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=faces_rel,
                    message=f"Must explicitly pass --target {_GNULLVM_TARGET} when building Windows Rust faces.",
                )
            )
        if _MSVC_RUSTFLAGS in faces_text or _MSVC_TARGET in faces_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=faces_rel,
                    message="Must not rely on MSVC host target or MSVC RUSTFLAGS.",
                )
            )
        if re.search(r"rustc\s+-vV", faces_text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=faces_rel,
                    message="Must not rely on implicit rustc -vV host triple for Windows faces.",
                )
            )
        for exe in ("uncharted-app.exe", "uncharted-universal.exe"):
            if exe not in faces_text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="warning",
                        file=faces_rel,
                        message=f"Expected Windows Rust face reference: {exe}",
                    )
                )

    spec_rel = "SPEC.md"
    spec_text = _read_text(root, spec_rel)
    if spec_text is None:
        findings.append(_missing(issue, spec_rel))
    else:
        if _GNULLVM_TARGET not in spec_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=spec_rel,
                    message=f"SPEC.md must confirm {_GNULLVM_TARGET} target.",
                )
            )
        if re.search(r"\bor\s+MSVC\b", spec_text, flags=re.IGNORECASE):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=spec_rel,
                    message='SPEC.md must not retain unresolved "or MSVC" ambiguity.',
                )
            )

    return findings


def check_issue_845(root: Path) -> list[Finding]:
    """Check sirit OpNClamp bbport: markers and vendor/docs entries."""
    findings: list[Finding] = []
    issue = 845

    header_rel = "gpu/third_party/sirit/include/sirit/sirit.h"
    header_text = _read_text(root, header_rel)
    if header_text is None:
        findings.append(_missing(issue, header_rel))
    else:
        if "OpNClamp" not in header_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=header_rel,
                    message="Missing OpNClamp declaration.",
                )
            )
        if not _has_bbport(header_text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=header_rel,
                    message="Missing bbport: marker comment for local OpNClamp patch.",
                )
            )

    impl_rel = "gpu/third_party/sirit/src/instructions/extension.cpp"
    impl_text = _read_text(root, impl_rel)
    if impl_text is None:
        findings.append(_missing(issue, impl_rel))
    else:
        if "GLSLstd450NClamp" not in impl_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=impl_rel,
                    message="Missing GLSLstd450NClamp implementation.",
                )
            )
        if not _has_bbport(impl_text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=impl_rel,
                    message="Missing bbport: marker comment for local GLSLstd450NClamp patch.",
                )
            )

    for doc_rel in ("gpu/VENDOR.txt", "docs/shadps4-triage.md"):
        doc_text = _read_text(root, doc_rel)
        if doc_text is None:
            findings.append(_missing(issue, doc_rel))
        elif "sirit" not in doc_text.lower() or "opnclamp" not in doc_text.lower():
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=doc_rel,
                    message="Must document local sirit OpNClamp patch.",
                )
            )
        elif "5257" not in doc_text and "5bdb6e6c" not in doc_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="warning",
                    file=doc_rel,
                    message="Should cite upstream sirit OpNClamp patch #5257 (5bdb6e6c).",
                )
            )

    codemap_text = _read_text(root, "docs/code-map.md")
    status_text = _read_text(root, "docs/wave-trains-status.md")
    if codemap_text is None and status_text is None:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file="docs/code-map.md",
                message="Neither docs/code-map.md nor docs/wave-trains-status.md is present to document sirit patch.",
            )
        )
    else:
        combined = f"{codemap_text or ''}\n{status_text or ''}".lower()
        if "sirit" not in combined or "opnclamp" not in combined:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file="docs/code-map.md",
                    message="docs/code-map.md or docs/wave-trains-status.md must document sirit OpNClamp patch.",
                )
            )

    return findings


def check_issue_843(root: Path) -> list[Finding]:
    """Check bbport: markers on locally added/modified gpu/shadps4/ files and triage list."""
    findings: list[Finding] = []
    issue = 843

    targets: tuple[tuple[str, str | None], ...] = (
        ("gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h", None),
        ("gpu/shadps4/video_core/host_shaders/taa_sharpen.comp", None),
        ("gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp", "IsRecordingDeferred"),
        ("gpu/shadps4/video_core/amdgpu/pm4_cmds.h", "TestValue"),
        ("gpu/shadps4/video_core/texture_cache/sampler.h", "extra_lod_bias"),
        ("gpu/shadps4/video_core/texture_cache/sampler.cpp", "extra_lod_bias"),
    )

    for rel, symbol in targets:
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if not _has_bbport(text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Missing bbport: marker comment.",
                )
            )
        if symbol is not None and symbol not in text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message=f"Expected local symbol {symbol} not found.",
                )
            )

    triage_rel = "docs/shadps4-triage.md"
    triage_text = _read_text(root, triage_rel)
    if triage_text is None:
        findings.append(_missing(issue, triage_rel))
    else:
        for name in ("scene_resolution.h", "taa_sharpen.comp", "sampler.cpp"):
            if name not in triage_text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=triage_rel,
                        message=f"Triage doc must list {name}.",
                    )
                )

    return findings


def check_issue_842(root: Path) -> list[Finding]:
    """Check shadowed gpu/shadps4/common/logging/log.h drift vs shim override."""
    findings: list[Finding] = []
    issue = 842

    shim_rel = "gpu/shim/common/logging/log.h"
    shim_text = _read_text(root, shim_rel)
    if shim_text is None:
        findings.append(_missing(issue, shim_rel))
    elif "<spdlog/" in shim_text:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=shim_rel,
                message="Shim logging header must not depend on <spdlog/> headers.",
            )
        )

    log_rel = "gpu/shadps4/common/logging/log.h"
    log_text = _read_text(root, log_rel)
    if log_text is None:
        findings.append(_missing(issue, log_rel))
        return findings

    drift_tokens = ("Common::Log::basename", "class_arg", "level_arg", "fmt_arg")
    found_drift = [tok for tok in drift_tokens if tok in log_text]
    has_spdlog = "<spdlog/" in log_text
    has_marker = _has_bbport(log_text)

    if found_drift and has_spdlog:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=log_rel,
                message=(
                    "Shadowed log.h mixes local drift "
                    f"({', '.join(found_drift)}) with unconfigured <spdlog/> headers."
                ),
            )
        )
    elif found_drift and not has_marker:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=log_rel,
                message=f"Local drift ({', '.join(found_drift)}) requires bbport: marker.",
            )
        )
    elif has_marker and has_spdlog:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=log_rel,
                message="Marked log.h must not rely on unconfigured <spdlog/> headers.",
            )
        )

    if has_marker or found_drift:
        for doc_rel in ("docs/shadps4-triage.md", "gpu/VENDOR.txt"):
            doc_text = _read_text(root, doc_rel)
            if doc_text is None:
                findings.append(_missing(issue, doc_rel))
            elif "logging/log.h" not in doc_text or "shadow" not in doc_text.lower():
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=doc_rel,
                        message="Must document gpu/shadps4/common/logging/log.h as shadowed by gpu/shim.",
                    )
                )

    return findings


def check_issue_841(root: Path) -> list[Finding]:
    """Check four gpu/shadps4/common/ headers markers and docs/inventory sync."""
    findings: list[Finding] = []
    issue = 841

    header_checks: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("gpu/shadps4/common/serdes.h", ("Remaining", "CanRead", "TryRead")),
        ("gpu/shadps4/common/slot_vector.h", ("SlotVectorReservePages",)),
        ("gpu/shadps4/common/lru_cache.h", ("invoke_result_t",)),
    )

    for rel, symbols in header_checks:
        text = _read_text(root, rel)
        if text is None:
            findings.append(_missing(issue, rel))
            continue
        if not _has_bbport(text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=rel,
                    message="Missing bbport: marker comment.",
                )
            )
        for sym in symbols:
            if sym not in text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=rel,
                        message=f"Expected symbol {sym} not found.",
                    )
                )

    for doc_rel in ("gpu/VENDOR.txt", "docs/shadps4-triage.md"):
        doc_text = _read_text(root, doc_rel)
        if doc_text is None:
            findings.append(_missing(issue, doc_rel))
            continue
        for header_name in ("serdes.h", "slot_vector.h", "lru_cache.h", "logging/log.h"):
            if header_name not in doc_text:
                findings.append(
                    Finding(
                        issue=issue,
                        severity="error",
                        file=doc_rel,
                        message=f"Must document {header_name}.",
                    )
                )
        if doc_rel == "docs/shadps4-triage.md" and "Totals: 192 changed files" in doc_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=doc_rel,
                    message="Contains stale count: 'Totals: 192 changed files'.",
                )
            )

    inv_rel = "docs/apple/metal-renderer-inventory.md"
    inv_text = _read_text(root, inv_rel)
    if inv_text is None:
        findings.append(_missing(issue, inv_rel))
    else:
        if re.search(r"serdes\.h[^\n]{0,40}\b159\b", inv_text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=inv_rel,
                    message="Reports stale serdes.h line count (159 lines).",
                )
            )
        if re.search(r"slot_vector\.h[^\n]{0,40}\b299\b", inv_text):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=inv_rel,
                    message="Reports stale slot_vector.h line count (299 lines).",
                )
            )

    return findings


def check_issue_592(root: Path) -> list[Finding]:
    """Check deferred flip landing-thread draw-scheduler flush synchronization."""
    findings: list[Finding] = []
    issue = 592

    sync_tokens = (
        "recording_mutex",
        "EnqueueFlipOnGpuThread",
        "owner_thread",
        "AssertOwnerThread",
    )

    gate_rel = "gpu/shadps4/video_core/renderer_vulkan/landing_gate.h"
    gate_text = _read_text(root, gate_rel)
    if gate_text is None:
        findings.append(_missing(issue, gate_rel))
    elif "LandingGate" not in gate_text:
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=gate_rel,
                message="Expected LandingGate definition.",
            )
        )
    elif not any(tok in gate_text for tok in sync_tokens):
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=gate_rel,
                message="LandingGate must declare recording synchronization or GPU-thread handoff.",
            )
        )

    liverpool_rel = "gpu/shadps4/video_core/amdgpu/liverpool.cpp"
    liverpool_text = _read_text(root, liverpool_rel)
    if liverpool_text is None:
        findings.append(_missing(issue, liverpool_rel))
    else:
        if "SignalFlip" not in liverpool_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=liverpool_rel,
                    message="Missing SignalFlip implementation.",
                )
            )
        if "LandingGate::Active()" not in liverpool_text or not any(
            tok in liverpool_text for tok in sync_tokens
        ):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=liverpool_rel,
                    message="SignalFlip must guard LandingGate::Active() with synchronization or GPU-thread handoff.",
                )
            )

    sched_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp"
    sched_text = _read_text(root, sched_rel)
    if sched_text is None:
        findings.append(_missing(issue, sched_rel))
    else:
        if "current_cmdbuf.end()" in sched_text and not any(
            tok in sched_text for tok in sync_tokens
        ):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=sched_rel,
                    message="current_cmdbuf.end() must be protected by recording_mutex or owner-thread assertion.",
                )
            )

    pres_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    pres_text = _read_text(root, pres_rel)
    if pres_text is None:
        findings.append(_missing(issue, pres_rel))
    else:
        if "PrepareFrame" not in pres_text:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pres_rel,
                    message="Missing PrepareFrame implementation.",
                )
            )
        if "draw_scheduler.Flush" in pres_text and not any(
            tok in pres_text for tok in sync_tokens
        ):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pres_rel,
                    message="PrepareFrame must serialize draw_scheduler.Flush or hand off to GPU command thread.",
                )
            )

    return findings


def check_issue_675(root: Path) -> list[Finding]:
    """Check macroblock-aligned 1920x1088 crop to 1920x1080 and 1840 vs 1835 pitch handling."""
    findings: list[Finding] = []
    issue = 675

    vdec_rel = "gpu/shadps4/core/libraries/videodec/videodec2_impl.cpp"
    vdec_text = _read_text(root, vdec_rel)
    if vdec_text is None:
        findings.append(_missing(issue, vdec_rel))
    else:
        has_crop_dims = "1088" in vdec_text and "1080" in vdec_text
        has_crop_logic = bool(
            re.search(r"crop|display_height|active_height", vdec_text, flags=re.IGNORECASE)
        )
        if not (has_crop_dims and has_crop_logic):
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=vdec_rel,
                    message="Must crop macroblock-aligned 1920x1088 decode output to active 1920x1080 extent.",
                )
            )

    pres_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    pres_text = _read_text(root, pres_rel)
    if pres_text is None:
        findings.append(_missing(issue, pres_rel))
    else:
        has_pitch_distinction = bool(
            re.search(r"pitch|stride|row_pitch|buffer_width", pres_text, flags=re.IGNORECASE)
        ) and bool(
            re.search(r"display_width|active_width|client_width|viewport", pres_text, flags=re.IGNORECASE)
        )
        if not has_pitch_distinction:
            findings.append(
                Finding(
                    issue=issue,
                    severity="error",
                    file=pres_rel,
                    message="Presenter must distinguish macroblock row pitch/stride (e.g. 1840) from unaligned client width (e.g. 1835).",
                )
            )

    scene_rel = "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h"
    scene_text = _read_text(root, scene_rel)
    if scene_text is None:
        findings.append(_missing(issue, scene_rel))
    elif not re.search(r"pitch|stride|crop|active_width|display_width", scene_text, flags=re.IGNORECASE):
        findings.append(
            Finding(
                issue=issue,
                severity="error",
                file=scene_rel,
                message="scene_resolution.h must model active display extent or crop separately from aligned buffer pitch.",
            )
        )

    return findings


def audit_repo(root: Path) -> list[Finding]:
    checks = {
        641: check_issue_641,
        845: check_issue_845,
        843: check_issue_843,
        842: check_issue_842,
        841: check_issue_841,
        592: check_issue_592,
        675: check_issue_675,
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
        description="Audit Wave 65 Wave 4 issues (#641, #845, #843, #842, #841, #592, #675)."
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
            f"Wave 65 Wave 4 audit: {report['total_findings']} findings "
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
