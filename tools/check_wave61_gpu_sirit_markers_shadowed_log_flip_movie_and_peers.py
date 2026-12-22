# Teaching guide — What it does: Audits Wave 61 Wave 3 invariants (#845, #843, #842, #841, #592, #675, #847).
# How it fits: Pure-stdlib CLI drift checker invoked in Wave Train 31 CI and by its unittest suite.
# What to read next: tests/test_wave61_gpu_sirit_markers_shadowed_log_flip_movie_and_peers.py and docs/wave61-runtime-safety-stage317e-win32-and-gpu-vendor-flip-plan.md
#
# License: GPL-2.0-only
"""Audit Wave 61 Wave 3 GPU vendor markers, shadowed log.h, flip race, movie crop, and PEERS.md."""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (845, 843, 842, 841, 592, 675, 847)

ISSUE_843_FILES: tuple[str, ...] = (
    "gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
    "gpu/shadps4/video_core/host_shaders/taa_sharpen.comp",
    "gpu/shadps4/video_core/renderer_vulkan/vk_pipeline_common.cpp",
    "gpu/shadps4/video_core/amdgpu/pm4_cmds.h",
    "gpu/shadps4/video_core/amdgpu/sampler.h",
    "gpu/shadps4/video_core/amdgpu/sampler.cpp",
)

ISSUE_841_HEADERS: tuple[str, ...] = (
    "gpu/shadps4/common/serdes.h",
    "gpu/shadps4/common/logging/log.h",
    "gpu/shadps4/common/slot_vector.h",
    "gpu/shadps4/common/lru_cache.h",
)


@dataclass(frozen=True)
class Finding:
    """Single audit finding emitted by a Wave 61 Wave 3 issue check."""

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


def _read_optional(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _skip_raw_string(text: str, start: int) -> int | None:
    n = len(text)
    i = start
    if i >= n or text[i] != "r":
        return None
    if i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_"):
        return None
    i += 1
    hashes = 0
    while i < n and text[i] == "#":
        hashes += 1
        i += 1
    if i >= n or text[i] != '"':
        return None
    closing = '"' + ("#" * hashes)
    end_idx = text.find(closing, i + 1)
    if end_idx < 0:
        return n
    return end_idx + len(closing)


def _skip_char_literal(text: str, start: int) -> int | None:
    n = len(text)
    if start + 2 >= n or text[start] != "'":
        return None
    nxt = text[start + 1]
    if nxt == "\\":
        j = start + 2
        if j >= n:
            return None
        if j + 1 < n and text[j + 1] == "'":
            return j + 2
        return None
    if text[start + 2] == "'":
        return start + 3
    return None


def _extract_braced_body(text: str, open_brace_idx: int) -> str:
    """Return balanced {...} body skipping comments, strings, raw strings, and char literals."""
    n = len(text)
    if open_brace_idx < 0 or open_brace_idx >= n or text[open_brace_idx] != "{":
        raise ValueError(f"open_brace_idx {open_brace_idx} does not point to '{{'")
    depth = 1
    i = open_brace_idx + 1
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
        if ch == "r":
            raw_end = _skip_raw_string(text, i)
            if raw_end is not None:
                i = raw_end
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
        if ch == "'":
            char_end = _skip_char_literal(text, i)
            if char_end is not None:
                i = char_end
                continue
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


def _has_adjacent_bbport_marker(text: str, token: str, window_lines: int = 3) -> bool:
    lines = text.splitlines()
    found_token = False
    for idx, line in enumerate(lines):
        if token in line:
            found_token = True
            start = max(0, idx - window_lines)
            end = min(len(lines), idx + window_lines + 1)
            if any("bbport:" in lines[k] for k in range(start, end)):
                return True
    return not found_token


def check_issue_845(root: Path, findings: list[Finding]) -> None:
    """Verify Sirit OpNClamp patch carries bbport: markers and vendor/triage entries."""
    sirit_files = (
        "gpu/third_party/sirit/include/sirit/sirit.h",
        "gpu/third_party/sirit/src/instructions/extension.cpp",
    )
    for rel in sirit_files:
        text = _read_text(root, rel, 845, findings)
        if text is None:
            continue
        if "OpNClamp" not in text and "GLSLstd450NClamp" not in text:
            findings.append(
                Finding(
                    issue=845,
                    severity="DRIFT",
                    file=rel,
                    message=f"missing OpNClamp / GLSLstd450NClamp reference in {rel}",
                )
            )
            continue
        token = "OpNClamp" if "OpNClamp" in text else "GLSLstd450NClamp"
        if not _has_adjacent_bbport_marker(text, token):
            findings.append(
                Finding(
                    issue=845,
                    severity="DRIFT",
                    file=rel,
                    message=f"missing adjacent bbport: marker comment near {token} in {rel}",
                )
            )

    for doc in ("gpu/VENDOR.txt", "docs/shadps4-triage.md"):
        text = _read_text(root, doc, 845, findings)
        if text is not None and "OpNClamp" not in text and "sirit" not in text.lower():
            findings.append(
                Finding(
                    issue=845,
                    severity="DRIFT",
                    file=doc,
                    message=f"{doc} missing Sirit OpNClamp tracking entry",
                )
            )


def check_issue_843(root: Path, findings: list[Finding]) -> None:
    """Verify local gpu/shadps4/ additions/edits carry bbport: markers and triage entries."""
    triage = _read_text(root, "docs/shadps4-triage.md", 843, findings) or ""
    vendor = _read_text(root, "gpu/VENDOR.txt", 843, findings) or ""

    found_any = False
    for rel in ISSUE_843_FILES:
        text = _read_optional(root, rel)
        if text is None:
            continue
        found_any = True
        if "bbport:" not in text:
            findings.append(
                Finding(
                    issue=843,
                    severity="DRIFT",
                    file=rel,
                    message=f"missing bbport: marker comment in {rel}",
                )
            )
        name = Path(rel).name
        if triage and name not in triage:
            findings.append(
                Finding(
                    issue=843,
                    severity="DRIFT",
                    file="docs/shadps4-triage.md",
                    message=f"docs/shadps4-triage.md missing entry for {name}",
                )
            )
        if vendor and name not in vendor:
            findings.append(
                Finding(
                    issue=843,
                    severity="DRIFT",
                    file="gpu/VENDOR.txt",
                    message=f"gpu/VENDOR.txt missing entry for {name}",
                )
            )

    if not found_any:
        findings.append(
            Finding(
                issue=843,
                severity="DRIFT",
                file="gpu/shadps4/video_core/renderer_vulkan/scene_resolution.h",
                message="none of the #843 gpu/shadps4/ target files were found",
            )
        )


def check_issue_842(root: Path, findings: list[Finding]) -> None:
    """Flag dead <spdlog/...> includes in shadowed gpu/shadps4/common/logging/log.h."""
    log_h = _read_text(root, "gpu/shadps4/common/logging/log.h", 842, findings)
    if log_h is None:
        return

    if "<spdlog/" in log_h:
        findings.append(
            Finding(
                issue=842,
                severity="DRIFT",
                file="gpu/shadps4/common/logging/log.h",
                message="shadowed log.h contains unconfigured <spdlog/...> include",
            )
        )

    shim = _read_optional(root, "gpu/shim/common/logging/log.h")
    if shim is None:
        findings.append(
            Finding(
                issue=842,
                severity="DRIFT",
                file="gpu/shim/common/logging/log.h",
                message="missing active shim gpu/shim/common/logging/log.h",
            )
        )

    if "bbport:" not in log_h:
        findings.append(
            Finding(
                issue=842,
                severity="DRIFT",
                file="gpu/shadps4/common/logging/log.h",
                message="shadowed log.h missing bbport: note explaining clean restoration or shim delegation",
            )
        )


def check_issue_841(root: Path, findings: list[Finding]) -> None:
    """Verify 4 modified gpu/shadps4/common/ headers carry bbport: markers and doc tracking."""
    vendor = _read_text(root, "gpu/VENDOR.txt", 841, findings) or ""
    triage = _read_text(root, "docs/shadps4-triage.md", 841, findings) or ""
    inventory = _read_text(root, "docs/apple/metal-renderer-inventory.md", 841, findings) or ""

    for rel in ISSUE_841_HEADERS:
        text = _read_text(root, rel, 841, findings)
        if text is None:
            continue
        if "bbport:" not in text:
            findings.append(
                Finding(
                    issue=841,
                    severity="DRIFT",
                    file=rel,
                    message=f"missing bbport: marker in {rel}",
                )
            )
        name = Path(rel).name
        if vendor and name not in vendor:
            findings.append(
                Finding(
                    issue=841,
                    severity="DRIFT",
                    file="gpu/VENDOR.txt",
                    message=f"gpu/VENDOR.txt missing entry for {name}",
                )
            )
        if triage and name not in triage:
            findings.append(
                Finding(
                    issue=841,
                    severity="DRIFT",
                    file="docs/shadps4-triage.md",
                    message=f"docs/shadps4-triage.md missing entry for {name}",
                )
            )

    if inventory and "4" not in inventory:
        findings.append(
            Finding(
                issue=841,
                severity="DRIFT",
                file="docs/apple/metal-renderer-inventory.md",
                message="metal-renderer-inventory.md missing updated common header count (4)",
            )
        )


def check_issue_592(root: Path, findings: list[Finding]) -> None:
    """Verify deferred flip Flush/current_cmdbuf.end() is synchronized off the landing thread."""
    presenter_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    scheduler_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp"
    presenter = _read_text(root, presenter_rel, 592, findings)
    scheduler = _read_text(root, scheduler_rel, 592, findings)
    if presenter is None or scheduler is None:
        return

    guard_tokens = (
        "std::lock_guard",
        "std::scoped_lock",
        "std::unique_lock",
        "mutex",
        "owner_thread",
        "command_thread",
        "marshal",
    )

    if "PrepareFrame" in presenter and "draw_scheduler.Flush" in presenter:
        match = re.search(r"PrepareFrame\s*\([^)]*\)\s*\{", presenter)
        body = _extract_braced_body(presenter, presenter.find("{", match.start())) if match else presenter
        if "draw_scheduler.Flush" in body and not any(tok in body for tok in guard_tokens):
            findings.append(
                Finding(
                    issue=592,
                    severity="DRIFT",
                    file=presenter_rel,
                    message="PrepareFrame calls draw_scheduler.Flush without command-thread marshaling or mutex guard",
                )
            )

    if "current_cmdbuf.end" in scheduler:
        if not any(tok in scheduler for tok in guard_tokens):
            findings.append(
                Finding(
                    issue=592,
                    severity="DRIFT",
                    file=scheduler_rel,
                    message="vk_scheduler.cpp calls current_cmdbuf.end() without mutex or owner-thread guard",
                )
            )


def check_issue_675(root: Path, findings: list[Finding]) -> None:
    """Verify movie presenter crops to visible frame_width instead of padded stride."""
    candidates = (
        "gpu/shim/video_core/videodec2_presenter.cpp",
        "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp",
    )
    texts: list[tuple[str, str]] = []
    for rel in candidates:
        txt = _read_optional(root, rel)
        if txt is not None:
            texts.append((rel, txt))

    if not texts:
        findings.append(
            Finding(
                issue=675,
                severity="DRIFT",
                file=candidates[0],
                message="missing movie presenter source for #675 crop verification",
            )
        )
        return

    found_fit = False
    for rel, txt in texts:
        if "bbgpu_movie_fit_rect" in txt or "frame_width" in txt:
            found_fit = True
            if "1840" in txt and "frame_width" not in txt and "crop" not in txt.lower():
                findings.append(
                    Finding(
                        issue=675,
                        severity="DRIFT",
                        file=rel,
                        message=f"{rel} references aligned stride 1840 without visible frame_width crop",
                    )
                )
            if re.search(r"uv_width\s*=\s*1\.0f\s*;", txt) and "frame_width" not in txt:
                findings.append(
                    Finding(
                        issue=675,
                        severity="DRIFT",
                        file=rel,
                        message=f"{rel} samples full padded width (uv_width = 1.0f) instead of visible frame_width",
                    )
                )
    if not found_fit:
        findings.append(
            Finding(
                issue=675,
                severity="DRIFT",
                file=candidates[0],
                message="missing bbgpu_movie_fit_rect / frame_width visible crop logic",
            )
        )


def check_issue_847(root: Path, findings: list[Finding]) -> None:
    """Verify PEERS.md removes stale (#427, partial) and lists imported peers."""
    peers = _read_optional(root, "PEERS.md")
    if peers is None:
        status = _read_optional(root, "docs/wave-trains-status.md")
        if status is None:
            findings.append(
                Finding(
                    issue=847,
                    severity="DRIFT",
                    file="PEERS.md",
                    message="missing PEERS.md (and no companion delta in docs/wave-trains-status.md)",
                )
            )
        elif "shadp2p" not in status or "shadPS4-Bloodborne-DLSS-FSR" not in status:
            findings.append(
                Finding(
                    issue=847,
                    severity="DRIFT",
                    file="docs/wave-trains-status.md",
                    message="docs/wave-trains-status.md missing peer delta for shadp2p or DLSS-FSR",
                )
            )
        return

    if "(#427, partial)" in peers:
        findings.append(
            Finding(
                issue=847,
                severity="DRIFT",
                file="PEERS.md",
                message="PEERS.md still contains stale (#427, partial) heading",
            )
        )

    if "## Imported code" not in peers:
        findings.append(
            Finding(
                issue=847,
                severity="DRIFT",
                file="PEERS.md",
                message="PEERS.md missing '## Imported code' section",
            )
        )
        return

    imported = peers.split("## Imported code", 1)[1]
    next_heading = re.search(r"\n##\s+", imported)
    if next_heading:
        imported = imported[: next_heading.start()]

    for peer in ("Wozzardman/shadp2p", "IFreemz/shadPS4-Bloodborne-DLSS-FSR"):
        if peer not in imported:
            findings.append(
                Finding(
                    issue=847,
                    severity="DRIFT",
                    file="PEERS.md",
                    message=f"PEERS.md missing {peer} under '## Imported code'",
                )
            )


CHECKS = {
    845: check_issue_845,
    843: check_issue_843,
    842: check_issue_842,
    841: check_issue_841,
    592: check_issue_592,
    675: check_issue_675,
    847: check_issue_847,
}


def audit_repo(repo_root: Path, issues: Iterable[int] | None = None) -> list[Finding]:
    """Run selected Wave 61 Wave 3 checks against repo_root and return findings."""
    selected = tuple(ISSUES if issues is None else issues)
    findings: list[Finding] = []
    for issue in selected:
        fn = CHECKS.get(issue)
        if fn is None:
            raise ValueError(f"unsupported issue number: {issue}")
        fn(repo_root, findings)
    return findings


def _parse_issues(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ISSUES
    parsed: list[int] = []
    for token in raw.split(","):
        tok = token.strip().lstrip("#")
        if not tok:
            continue
        parsed.append(int(tok))
    return tuple(parsed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Wave 61 Wave 3 invariants.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--issues", type=str, default=None, help="Comma-separated issue numbers")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero when findings exist")
    args = parser.parse_args(argv)

    findings = audit_repo(args.repo_root, _parse_issues(args.issues))
    if args.json:
        print(json.dumps({"findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"[#{f.issue}] {f.severity} {f.file}: {f.message}")
        if not findings:
            print("Wave 61 Wave 3 audit: clean (0 findings).")

    if args.strict and findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
