# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 76 Wave 4 repo invariants for CLI fixtures, GPU SideQueue, PGO, Wave64, and docs.
# How it fits: Read-only stdlib checker covering issues 932, 967, 909, 895, 838, 837, and 833 for CI and local verification.
# What to read next: tests/test_wave76_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py.
"""Wave 76 Wave 4 repository invariant auditor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

WAVE = 76
ISSUES = (932, 967, 909, 895, 838, 837, 833)

TOKEN_RULES: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (967, "gpu/shadps4/video_core/buffer_cache/buffer_cache.h",
     ("SideQueue", "DownloadOnSideQueue", "landing_mutex", "shadow_mutex")),
    (967, "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp",
     ("SideQueue", "DownloadOnSideQueue", "landing_mutex", "shadow_mutex", "DeferGuestCopy")),
    (909, "gpu/CMakeLists.txt",
     ("BB_PGO", "-fprofile-generate", "-fprofile-use=", "-fprofile-update=atomic", "add_executable(")),
    (895, "gpu/shadps4/shader_recompiler/recompiler.cpp", ("LowerWave64BallotPass(",)),
    (895, "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h", ("void LowerWave64BallotPass(",)),
    (895, "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp", ("void LowerWave64BallotPass(", "Ballot")),
    (838, "docs/shadps4-triage.md", ("# shadPS4 triage", "## Per-game files", "bbport")),
    (838, "docs/MODS.md", ("# File mods", "Uncharted", "eboot.bin")),
    (838, "crates/runtime/src/file.rs", ("/app0", "mod overlay", "pub fn from_io")),
    (837, "docs/shadps4-core-delta.md", ("BB_SHADPS4_CORE_DIR", "bbport_core_boundary.h", "bbgpu.h")),
    (837, "gpu/shim/bbport_core_boundary.h",
     ("#define BBPORT_SHIM_BOUNDARY_VERSION", "AllowedShimHeaders", "bbgpu.h", "bbport_core_boundary.h")),
    (833, "SPEC.md", ("# Uncharted Universal: spec for 1.0", "## ")),
    (833, "docs/README.md", ("../ROADMAP.md", "../SPEC.md")),
    (833, "docs/ROADMAP.md", ("../ROADMAP.md",)),
)


def _add(findings: list[dict[str, Any]], issue: int, sev: str, rel: str, msg: str) -> None:
    findings.append({"issue": issue, "severity": sev, "path": rel, "message": msg})


def _read(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], req: bool = True) -> str | None:
    p = root / rel
    if not p.is_file():
        if req:
            _add(findings, issue, "error", rel, f"Missing required file: {rel}")
        return None
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"Read error: {exc}")
        return None


def _req(text: str, tokens: tuple[str, ...], issue: int, rel: str, findings: list[dict[str, Any]]) -> None:
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"Missing token: {tok!r}")


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 76 Wave 4 invariant checks against *root*."""
    root = Path(root)
    findings: list[dict[str, Any]] = []
    cache: dict[str, str | None] = {}

    def get(rel: str, issue: int, req: bool = True) -> str | None:
        if rel not in cache:
            cache[rel] = _read(root, rel, issue, findings, req)
        return cache[rel]

    cli_rel = "crates/cli/tests/cli.rs"
    cli = get(cli_rel, 932)
    if cli is not None:
        if cli.count("#[test]") < 4:
            _add(findings, 932, "error", cli_rel, "Expected >= 4 #[test] attributes")
        common = get("crates/cli/tests/common/mod.rs", 932, False)
        combined = cli + ("\n" + common if common is not None else "")
        _req(combined, ("CARGO_BIN_EXE_uncharted-universal", "TempDir", "fn sfo(", "fn dump(", "fn uu("), 932, cli_rel, findings)

    for issue, rel, tokens in TOKEN_RULES:
        text = get(rel, issue)
        if text is not None:
            _req(text, tokens, issue, rel, findings)

    cmake = cache.get("gpu/CMakeLists.txt")
    if cmake is not None and cmake.count("EXCLUDE_FROM_ALL") < 2:
        _add(findings, 909, "error", "gpu/CMakeLists.txt", "Expected >= 2 EXCLUDE_FROM_ALL")

    drm = cache.get("docs/ROADMAP.md")
    if drm is not None and len(drm) >= 1024:
        _add(findings, 833, "error", "docs/ROADMAP.md", f"Expected < 1024 chars, got {len(drm)}")

    rm = get("ROADMAP.md", 833)
    if rm is not None and len(rm.strip()) < 40:
        _add(findings, 833, "error", "ROADMAP.md", f"Expected stripped len >= 40, got {len(rm.strip())}")

    err_n = sum(1 for f in findings if f["severity"] == "error")
    warn_n = sum(1 for f in findings if f["severity"] == "warning")
    by_issue = {str(i): sum(1 for f in findings if f["issue"] == i) for i in ISSUES}
    return {
        "wave": WAVE, "issues": list(ISSUES), "total_findings": len(findings),
        "error_count": err_n, "warning_count": warn_n, "ok": err_n == 0,
        "clean": not findings, "by_issue": by_issue, "findings": findings,
    }


run_audit = audit_repo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave 76 Wave 4 auditor")
    ap.add_argument("--root", "--repo-root", dest="root", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"Wave {WAVE} ({'OK' if rep['ok'] else 'FAIL'}): {rep['error_count']} errors, {rep['warning_count']} warnings")
        for f in rep["findings"]:
            print(f"  [{f['severity']}] #{f['issue']} {f['path']}: {f['message']}")
    return 1 if rep["error_count"] > 0 or (args.strict and not rep["clean"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
