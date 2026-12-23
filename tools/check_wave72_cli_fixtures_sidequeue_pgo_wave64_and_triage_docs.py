# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Wave 72 (Wave 4) static auditor for CLI fixtures, buffer-cache SideQueue, PGO flags, Wave64 lowering, triage/MODS docs, core boundary, and ROADMAP redirect.
# How it fits: Complements tests/test_wave72_cli_fixtures_sidequeue_pgo_wave64_and_triage_docs.py and docs/wave72-gpu-sidequeue-pgo-wave64-m21-l10n-updater-and-apk-plan.md.
# What to read next: tools/check_wave72_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ISSUES = ("#932", "#967", "#909", "#895", "#838", "#837", "#833")


def _add(findings: list[dict[str, str]], issue: str, severity: str, path: str, message: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": path, "message": message})


def _read_text(root: Path, rel: str, issue: str, findings: list[dict[str, str]]) -> str | None:
    target = root / rel
    if not target.is_file():
        _add(findings, issue, "error", rel, f"missing required file: {rel}")
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _require_tokens(
    findings: list[dict[str, str]],
    issue: str,
    rel: str,
    text: str,
    tokens: tuple[str, ...],
) -> None:
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"missing required token: {tok}")


def check_932_cli_fixtures(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate synthetic CLI test harness inline in cli.rs or extracted in common/mod.rs."""
    cli_rel = "crates/cli/tests/cli.rs"
    common_rel = "crates/cli/tests/common/mod.rs"
    cli_text = _read_text(root, cli_rel, "#932", findings)
    if cli_text is None:
        return

    common_path = root / common_rel
    combined = cli_text
    if common_path.is_file():
        common_text = common_path.read_text(encoding="utf-8", errors="replace")
        combined = cli_text + "\n" + common_text

    required = (
        "CARGO_BIN_EXE_uncharted-universal",
        "struct TempDir",
        "fn sfo(",
        "fn dump(",
        "fn uu(",
    )
    _require_tokens(findings, "#932", cli_rel, combined, required)

    test_count = len(re.findall(r"#\[test\]", cli_text))
    if test_count < 4:
        _add(findings, "#932", "error", cli_rel, f"expected >= 4 #[test] functions, found {test_count}")


def check_967_sidequeue(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate buffer_cache SideQueue, mutexes, and DeferGuestCopy anchors."""
    h_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.h"
    cpp_rel = "gpu/shadps4/video_core/buffer_cache/buffer_cache.cpp"
    h_text = _read_text(root, h_rel, "#967", findings)
    cpp_text = _read_text(root, cpp_rel, "#967", findings)

    tokens = ("SideQueue", "DownloadOnSideQueue", "landing_mutex", "shadow_mutex", "DeferGuestCopy")
    if h_text is not None:
        _require_tokens(findings, "#967", h_rel, h_text, tokens)
    if cpp_text is not None:
        _require_tokens(findings, "#967", cpp_rel, cpp_text, tokens)
        if "BufferCache::CanDeferGuestCopy" not in cpp_text:
            _add(findings, "#967", "error", cpp_rel, "missing BufferCache::CanDeferGuestCopy definition")


def check_909_pgo_and_exclude(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate BB_PGO compiler flags and EXCLUDE_FROM_ALL target isolation."""
    rel = "gpu/CMakeLists.txt"
    text = _read_text(root, rel, "#909", findings)
    if text is None:
        return

    _require_tokens(
        findings,
        "#909",
        rel,
        text,
        (
            "BB_PGO",
            "-fprofile-generate",
            "-fprofile-use=",
            "-fprofile-update=atomic",
            "EXCLUDE_FROM_ALL",
            "add_executable(",
        ),
    )
    exclude_hits = text.count("EXCLUDE_FROM_ALL")
    if exclude_hits < 5:
        _add(findings, "#909", "warning", rel, f"expected >= 5 EXCLUDE_FROM_ALL uses, found {exclude_hits}")


def check_895_wave64_ballot(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate LowerWave64BallotPass declaration, definition, and invocation."""
    rec_rel = "gpu/shadps4/shader_recompiler/recompiler.cpp"
    hdr_rel = "gpu/shadps4/shader_recompiler/ir/passes/ir_passes.h"
    pass_rel = "gpu/shadps4/shader_recompiler/ir/passes/lower_wave64_pass.cpp"

    rec_text = _read_text(root, rec_rel, "#895", findings)
    hdr_text = _read_text(root, hdr_rel, "#895", findings)
    pass_text = _read_text(root, pass_rel, "#895", findings)

    if rec_text is not None:
        _require_tokens(findings, "#895", rec_rel, rec_text, ("LowerWave64BallotPass(",))
    if hdr_text is not None:
        _require_tokens(findings, "#895", hdr_rel, hdr_text, ("void LowerWave64BallotPass(",))
    if pass_text is not None:
        _require_tokens(findings, "#895", pass_rel, pass_text, ("void LowerWave64BallotPass(", "Ballot"))


def check_838_triage_and_mods(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate shadPS4 triage doc, MODS guide, and runtime file overlay support."""
    triage_rel = "docs/shadps4-triage.md"
    mods_rel = "docs/MODS.md"
    file_rel = "crates/runtime/src/file.rs"

    triage_text = _read_text(root, triage_rel, "#838", findings)
    mods_text = _read_text(root, mods_rel, "#838", findings)
    file_text = _read_text(root, file_rel, "#838", findings)

    if triage_text is not None:
        _require_tokens(findings, "#838", triage_rel, triage_text, ("# shadPS4 triage", "## Per-game files", "bbport"))
    if mods_text is not None:
        _require_tokens(findings, "#838", mods_rel, mods_text, ("# File mods", "Uncharted", "eboot.bin"))
    if file_text is not None:
        _require_tokens(findings, "#838", file_rel, file_text, ("/app0", "mod overlay", "pub fn from_io"))


def check_837_core_boundary(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate core-delta documentation and bbport_core_boundary.h allow-list contract."""
    doc_rel = "docs/shadps4-core-delta.md"
    hdr_rel = "gpu/shim/bbport_core_boundary.h"

    doc_text = _read_text(root, doc_rel, "#837", findings)
    hdr_text = _read_text(root, hdr_rel, "#837", findings)

    if doc_text is not None:
        _require_tokens(
            findings,
            "#837",
            doc_rel,
            doc_text,
            ("BB_SHADPS4_CORE_DIR", "bbport_core_boundary.h", "bbgpu.h"),
        )
    if hdr_text is not None:
        _require_tokens(
            findings,
            "#837",
            hdr_rel,
            hdr_text,
            ("#define BBPORT_SHIM_BOUNDARY_VERSION", "AllowedShimHeaders", "bbgpu.h", "bbport_core_boundary.h"),
        )


def check_833_roadmap_redirect(root: Path, findings: list[dict[str, str]]) -> None:
    """Validate SPEC.md, docs/README.md, root ROADMAP.md, and docs/ROADMAP.md redirect."""
    spec_rel = "SPEC.md"
    readme_rel = "docs/README.md"
    docs_roadmap_rel = "docs/ROADMAP.md"
    root_roadmap_rel = "ROADMAP.md"

    spec_text = _read_text(root, spec_rel, "#833", findings)
    readme_text = _read_text(root, readme_rel, "#833", findings)
    docs_roadmap_text = _read_text(root, docs_roadmap_rel, "#833", findings)
    root_roadmap_text = _read_text(root, root_roadmap_rel, "#833", findings)

    if spec_text is not None:
        _require_tokens(findings, "#833", spec_rel, spec_text, ("# Uncharted Universal: spec for 1.0", "## "))
    if readme_text is not None:
        _require_tokens(findings, "#833", readme_rel, readme_text, ("../ROADMAP.md", "../SPEC.md"))
    if docs_roadmap_text is not None:
        _require_tokens(findings, "#833", docs_roadmap_rel, docs_roadmap_text, ("../ROADMAP.md",))
        if len(docs_roadmap_text.strip().splitlines()) > 5:
            _add(
                findings,
                "#833",
                "warning",
                docs_roadmap_rel,
                "docs/ROADMAP.md should remain a concise redirect stub",
            )
    if root_roadmap_text is not None and len(root_roadmap_text.strip()) < 100:
        _add(findings, "#833", "error", root_roadmap_rel, "root ROADMAP.md appears empty or truncated")


def run_audit(repo_root: Path) -> dict[str, object]:
    """Run all Wave 4 checks against repo_root and return a structured report."""
    findings: list[dict[str, str]] = []
    check_932_cli_fixtures(repo_root, findings)
    check_967_sidequeue(repo_root, findings)
    check_909_pgo_and_exclude(repo_root, findings)
    check_895_wave64_ballot(repo_root, findings)
    check_838_triage_and_mods(repo_root, findings)
    check_837_core_boundary(repo_root, findings)
    check_833_roadmap_redirect(repo_root, findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    return {
        "wave": 72,
        "group": "wave4",
        "repo_root": str(repo_root),
        "clean": error_count == 0 and warning_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "issues_checked": list(ISSUES),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 72 Wave 4 static auditor")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Path to repository root")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--strict", action="store_true", help="Fail on warnings as well as errors")
    args = parser.parse_args(argv)

    report = run_audit(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "CLEAN" if report["clean"] else "FAIL"
        print(
            f"Wave 72 Wave 4 audit: {status} "
            f"(errors={report['error_count']}, warnings={report['warning_count']})"
        )
        for item in report["findings"]:
            print(f"  [{item['severity'].upper()}] {item['issue']} {item['path']}: {item['message']}")

    if report["error_count"] > 0:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
