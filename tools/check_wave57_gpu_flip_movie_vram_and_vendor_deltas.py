# Teaching guide — What it does: Audits Wave 57 Wave 5 GPU/vendor/doc contracts for deferred flip ownership (#592), U1 movie crop alignment (#675), U3 readback default (#191), small-card VRAM budget and arena probation (#140), common header bbport markers (#841), PEERS.md forks (#847), and SPEC/PIPELINE/trophies deltas (#850).
# How it fits: Pure Python 3 stdlib auditor with CI-safe non-strict report mode and strict synthetic-fixture gate mode under GPL-2.0-only.
# What to read next: tests/test_wave57_gpu_flip_movie_vram_and_vendor_deltas.py and docs/wave57-android-3app-full-boot-and-gpu-flip-vram-plan.md.
"""Wave 57 Wave 5 auditor for #592, #675, #191, #140, #841, #847, and #850."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = 1
WAVE = 57
ISSUES = [592, 675, 191, 140, 841, 847, 850]
CHECKER_ISSUES = ISSUES

_COMMON_HEADERS = (
    "gpu/shadps4/common/serdes.h",
    "gpu/shadps4/common/logging/log.h",
    "gpu/shadps4/common/slot_vector.h",
    "gpu/shadps4/common/lru_cache.h",
)
_MOVIE_1920X1088_RE = re.compile(r"\b1920\s*[xX×,]\s*1088\b")
_MOVIE_1920X1080_RE = re.compile(r"\b1920\s*[xX×,]\s*1080\b")
_SPEC_STALE_PHRASES = (
    ("host runtime (`src/`)", "stale host runtime (`src/`) instead of crates/runtime"),
    ("packaging/windows/make_uncharted_art.py", "non-existent packaging/windows/make_uncharted_art.py"),
    ("bbnet stays as upstream has it", "stale bbnet claim omitting Wozzardman/shadp2p / np_tus.cpp"),
    ("trophies to the launcher (#12)", "implemented trophies (#12) still listed as Won't"),
    ("5120x2160 (#158)", "implemented 5120x2160 (#158) still listed as Won't"),
)


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _finding(
    code: str,
    issue: int,
    rel_path: str,
    message: str,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "code": code,
        "issue": issue,
        "severity": severity,
        "file": rel_path,
        "message": message,
    }


def _check_result(
    issue: int,
    findings: list[dict[str, Any]],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "issue": issue,
        "passed": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
        "details": details or {},
    }


def check_592_gpu_deferred_flip_scheduler_ownership(root: Path) -> dict[str, Any]:
    """Audit #592 deferred flip handoff and command-buffer recording ownership."""
    findings: list[dict[str, Any]] = []

    liverpool_rel = "gpu/shadps4/video_core/amdgpu/liverpool.cpp"
    scheduler_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_scheduler.cpp"
    presenter_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    gate_rel = "gpu/shadps4/video_core/landing_gate.h"

    liverpool = _read_text(root / liverpool_rel)
    scheduler = _read_text(root / scheduler_rel)
    presenter = _read_text(root / presenter_rel)
    gate = _read_text(root / gate_rel)

    problems: list[str] = []
    if liverpool is None:
        problems.append(f"missing {liverpool_rel}")
    if scheduler is None:
        problems.append(f"missing {scheduler_rel}")
    if presenter is None:
        problems.append(f"missing {presenter_rel}")
    if gate is None:
        problems.append(f"missing {gate_rel}")

    combined = "\n".join(part for part in (liverpool, scheduler, presenter, gate) if part)
    if combined:
        has_landing_active = "LandingGate::Active" in combined
        has_flush_in_landing = (
            has_landing_active
            and ("draw_scheduler.Flush" in combined or "current_cmdbuf.end()" in combined)
        )
        has_ownership_handoff = any(
            tok in combined
            for tok in (
                "record_mutex",
                "cmdbuf_owner",
                "command_thread",
                "defer_flip_to_gpu",
                "EnqueueDeferredFlip",
            )
        )
        if has_flush_in_landing and not has_ownership_handoff:
            problems.append(
                "LandingGate::Active deferred flip calls draw_scheduler.Flush / current_cmdbuf.end() without GPU command-thread ownership handoff"
            )
        elif not has_ownership_handoff:
            problems.append("missing explicit GPU command-buffer recording ownership guard")

    if problems:
        findings.append(
            _finding(
                "GPU_DEFERRED_FLIP_CROSS_THREAD_FLUSH_RACE",
                592,
                presenter_rel,
                f"Deferred flip scheduler ownership issue(s): {'; '.join(problems)}.",
            )
        )

    return _check_result(592, findings)


def check_675_u1_movie_crop_and_pitch_alignment(root: Path) -> dict[str, Any]:
    """Audit #675 U1 1920x1088 videodec2 movie crop to active 1920x1080 without padded pitch."""
    findings: list[dict[str, Any]] = []

    presenter_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp"
    presenter = _read_text(root / presenter_rel)
    scene_res = _read_text(root / "gpu/shadps4/video_core/scene_resolution.h") or ""

    if presenter is None:
        findings.append(
            _finding(
                "GPU_MOVIE_CROP_DARK_COLUMN_DRIFT",
                675,
                presenter_rel,
                "Missing vk_presenter.cpp for movie crop and pitch alignment audit.",
            )
        )
        return _check_result(675, findings)

    blob = presenter + "\n" + scene_res
    has_crop_logic = any(
        tok in blob for tok in ("crop_rect", "active_width", "movie_crop", "scissor", "image_extent")
    )
    has_1088_to_1080 = bool(_MOVIE_1920X1088_RE.search(blob) and _MOVIE_1920X1080_RE.search(blob))
    has_dark_column_bug = "1840x1032" in blob or "1835x1032" in blob
    if has_dark_column_bug or (not has_crop_logic and not has_1088_to_1080):
        findings.append(
            _finding(
                "GPU_MOVIE_CROP_DARK_COLUMN_DRIFT",
                675,
                presenter_rel,
                "Movie presentation lacks clean 1920x1088->1920x1080 crop/stride alignment (risking ~13 px right-edge dark column).",
            )
        )

    return _check_result(675, findings)


def check_191_u3_readback_default_and_measurement_gate(root: Path) -> dict[str, Any]:
    """Audit #191 U3 BB_READBACK_SMALL_BUFFERS default honoring owner ruling ('off until measured')."""
    findings: list[dict[str, Any]] = []

    rast_rel = "gpu/shadps4/video_core/renderer_vulkan/vk_rasterizer.cpp"
    rast = _read_text(root / rast_rel) or ""
    run_env = _read_text(root / "crates/core/src/run_env.rs") or ""
    tune = _read_text(root / "crates/core/src/tune.rs") or ""
    env_blob = run_env + "\n" + tune

    unset_enabled = (
        "NoteSmallWrittenBuffers" in rast
        and "BB_READBACK_SMALL_BUFFERS" in rast
        and ("= true" in rast or "default_on" in rast or "unset" in rast.lower())
        and "BB_READBACK_SMALL_BUFFERS=0" not in env_blob
        and '"BB_READBACK_SMALL_BUFFERS", "0"' not in env_blob
        and "cartagena" not in env_blob.lower()
        and "chateau" not in env_blob.lower()
    )
    if not rast or unset_enabled:
        findings.append(
            _finding(
                "U3_READBACK_UNSET_IMPLICITLY_ENABLED",
                191,
                rast_rel,
                "BB_READBACK_SMALL_BUFFERS is missing or implicitly enabled when unset without explicit =0 for U3 or Cartagena/chateau measurements.",
            )
        )

    return _check_result(191, findings)


def check_140_small_card_vram_budget_and_arena_probation(root: Path) -> dict[str, Any]:
    """Audit #140 small-card VRAM pressure eviction and GPU-timeline buffer-arena unmap probation."""
    findings: list[dict[str, Any]] = []

    vk_inst = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp") or ""
    vk_vram = _read_text(root / "gpu/shadps4/video_core/renderer_vulkan/vk_vram.h") or ""
    buf_dir = root / "gpu/shadps4/video_core/buffer_cache"
    tex_dir = root / "gpu/shadps4/video_core/texture_cache"

    buf_blob = ""
    if buf_dir.is_dir():
        for p in sorted(buf_dir.iterdir()):
            if p.is_file() and p.suffix in (".h", ".hpp", ".cpp"):
                buf_blob += (_read_text(p) or "") + "\n"
    tex_blob = ""
    if tex_dir.is_dir():
        for p in sorted(tex_dir.iterdir()):
            if p.is_file() and p.suffix in (".h", ".hpp", ".cpp"):
                tex_blob += (_read_text(p) or "") + "\n"

    vram_blob = vk_inst + "\n" + vk_vram + "\n" + tex_blob
    has_vram_budget = any(
        tok in vram_blob for tok in ("vk_vram", "vram_budget", "pressure_evict", "evict_for_budget")
    )
    has_probation = any(
        tok in buf_blob for tok in ("arena_probation", "deferred_unmap", "probation_queue", "fence_unmap")
    )
    if not has_vram_budget or not has_probation:
        missing = []
        if not has_vram_budget:
            missing.append("vk_vram budget/pressure eviction")
        if not has_probation:
            missing.append("GPU-timeline buffer-arena unmap probation")
        findings.append(
            _finding(
                "GPU_VRAM_BUDGET_OR_ARENA_PROBATION_MISSING",
                140,
                "gpu/shadps4/video_core/renderer_vulkan/vk_instance.cpp",
                f"Missing small-card VRAM contract component(s): {', '.join(missing)}.",
            )
        )

    return _check_result(140, findings)


def check_841_common_headers_bbport_markers_and_vendor_txt(root: Path) -> dict[str, Any]:
    """Audit #841 bbport: markers on 4 common headers, gpu/VENDOR.txt, and triage/delta docs."""
    findings: list[dict[str, Any]] = []

    missing_markers: list[str] = []
    for rel in _COMMON_HEADERS:
        text = _read_text(root / rel)
        if text is None or "bbport:" not in text:
            missing_markers.append(rel)
    if missing_markers:
        findings.append(
            _finding(
                "COMMON_HEADER_MISSING_BBPORT_MARKER",
                841,
                missing_markers[0],
                f"Common header(s) missing `bbport:` marker: {', '.join(missing_markers)}.",
            )
        )

    vendor_rel = "gpu/VENDOR.txt"
    vendor_text = _read_text(root / vendor_rel) or ""
    missing_vendor = [Path(rel).name for rel in _COMMON_HEADERS if Path(rel).name not in vendor_text]
    if missing_vendor:
        findings.append(
            _finding(
                "VENDOR_TXT_MISSING_COMMON_HEADER",
                841,
                vendor_rel,
                f"gpu/VENDOR.txt does not list common header(s): {', '.join(missing_vendor)}.",
            )
        )

    triage = _read_text(root / "docs/shadps4-triage.md") or ""
    delta = _read_text(root / "docs/shadps4-core-delta.md") or ""
    doc_blob = triage + "\n" + delta
    doc_missing: list[str] = []
    if "serdes.h" not in doc_blob or ("TryRead" not in doc_blob and "CanRead" not in doc_blob):
        doc_missing.append("serdes.h (TryRead/CanRead)")
    if "logging/log.h" not in doc_blob:
        doc_missing.append("logging/log.h")
    if doc_missing:
        findings.append(
            _finding(
                "TRIAGE_DOC_MISSING_SERDES_OR_LOG_H",
                841,
                "docs/shadps4-triage.md",
                f"docs/shadps4-triage.md / shadps4-core-delta.md missing entry for: {', '.join(doc_missing)}.",
            )
        )

    return _check_result(841, findings)


def check_847_peers_md_427_and_vendored_forks(root: Path) -> dict[str, Any]:
    """Audit #847 PEERS.md stale (#427, partial) heading and vendored fork entries."""
    findings: list[dict[str, Any]] = []

    peers_rel = "PEERS.md"
    peers = _read_text(root / peers_rel)
    if peers is None:
        findings.append(
            _finding("PEERS_MD_MISSING_SHADP2P_OR_IFREEMZ", 847, peers_rel, "Missing PEERS.md.")
        )
        return _check_result(847, findings)

    if "(#427, partial)" in peers:
        findings.append(
            _finding(
                "PEERS_MD_STALE_427_PARTIAL",
                847,
                peers_rel,
                "PEERS.md still contains stale `(#427, partial)` heading marker.",
            )
        )

    missing_forks = [
        fork
        for fork in ("Wozzardman/shadp2p", "IFreemz/shadPS4-Bloodborne-DLSS-FSR")
        if fork not in peers
    ]
    if missing_forks:
        findings.append(
            _finding(
                "PEERS_MD_MISSING_SHADP2P_OR_IFREEMZ",
                847,
                peers_rel,
                f"PEERS.md missing vendored repository entry/entries: {', '.join(missing_forks)}.",
            )
        )

    return _check_result(847, findings)


def check_850_spec_pipeline_and_trophies_delta(root: Path) -> dict[str, Any]:
    """Audit #850 SPEC.md, PIPELINE.md, and crates/core/src/trophies.rs stale comments/claims."""
    findings: list[dict[str, Any]] = []

    spec_rel = "SPEC.md"
    spec = _read_text(root / spec_rel)
    if spec is None:
        findings.append(
            _finding("SPEC_MD_STALE_M20_OR_WONTS_CLAIMS", 850, spec_rel, "Missing SPEC.md.")
        )
    else:
        spec_hits = [desc for phrase, desc in _SPEC_STALE_PHRASES if phrase in spec]
        if "crates/runtime" not in spec:
            spec_hits.append("missing crates/runtime reference")
        if "Wozzardman/shadp2p" not in spec and "np_tus.cpp" not in spec:
            spec_hits.append("missing Wozzardman/shadp2p or np_tus.cpp provenance")
        if "CMake" not in spec or "Cargo" not in spec:
            spec_hits.append("missing Windows CMake->Cargo build-order note")
        if spec_hits:
            findings.append(
                _finding(
                    "SPEC_MD_STALE_M20_OR_WONTS_CLAIMS",
                    850,
                    spec_rel,
                    f"SPEC.md drift: {', '.join(spec_hits)}.",
                )
            )

    pipe_rel = "PIPELINE.md"
    pipe = _read_text(root / pipe_rel)
    if pipe is None or "skeleton CLI (every command still says not built)" in pipe:
        findings.append(
            _finding(
                "PIPELINE_MD_STALE_SKELETON_CLI",
                850,
                pipe_rel,
                "PIPELINE.md is missing or retains stale 'skeleton CLI (every command still says not built)' text.",
            )
        )

    trophies_rel = "crates/core/src/trophies.rs"
    trophies = _read_text(root / trophies_rel)
    if trophies is None:
        findings.append(
            _finding(
                "TROPHIES_RS_STALE_WONT_OR_C_COMMENT",
                850,
                trophies_rel,
                "Missing crates/core/src/trophies.rs.",
            )
        )
    else:
        stale_t = [
            tok
            for tok in ("showing trophies in the launcher is after 1.0", "src/runtime_trophy.c")
            if tok in trophies
        ]
        if stale_t:
            findings.append(
                _finding(
                    "TROPHIES_RS_STALE_WONT_OR_C_COMMENT",
                    850,
                    trophies_rel,
                    f"trophies.rs retains stale comment(s): {', '.join(stale_t)}.",
                )
            )

    return _check_result(850, findings)


def run_all_checks(repo_root: Path) -> dict[str, Any]:
    """Run all Wave 57 Wave 5 checks against repo_root and return structured JSON report."""
    checks = [
        check_592_gpu_deferred_flip_scheduler_ownership(repo_root),
        check_675_u1_movie_crop_and_pitch_alignment(repo_root),
        check_191_u3_readback_default_and_measurement_gate(repo_root),
        check_140_small_card_vram_budget_and_arena_probation(repo_root),
        check_841_common_headers_bbport_markers_and_vendor_txt(repo_root),
        check_847_peers_md_427_and_vendored_forks(repo_root),
        check_850_spec_pipeline_and_trophies_delta(repo_root),
    ]
    finding_count = sum(c["finding_count"] for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "repo_root": str(repo_root),
        "passed": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        f"Wave {report['wave']} Wave 5 Audit ({report['repo_root']}): "
        f"{'PASS' if report['passed'] else 'FINDINGS'} ({report['finding_count']} finding(s))"
    ]
    for chk in report["checks"]:
        status = "OK" if chk["passed"] else f"{chk['finding_count']} finding(s)"
        lines.append(f"  #{chk['issue']}: {status}")
        for f in chk["findings"]:
            lines.append(f"    - [{f['code']}] {f['file']}: {f['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 57 Wave 5 auditor (#592, #675, #191, #140, #841, #847, #850)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root to audit.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict", action="store_true", help="Exit 1 when any finding is present."
    )
    args = parser.parse_args(argv)

    report = run_all_checks(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text(report))

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
