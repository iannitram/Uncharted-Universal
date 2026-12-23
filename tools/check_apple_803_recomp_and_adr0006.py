# Teaching guide — What it does: Audits Apple Stage 8.03 AOT recompiler address parameterization, synthetic generator tests & GPL-2.0/bbnet20 rules (#396), and ADR-0006 doc drift (#834).
# How it fits: Read-only Wave Train 18 Wave 3 checker covering Stage 8.03 Gate 2 / M9 hygiene and Apple doc alignment.
# What to read next: tests/test_wave48_apple_803_recomp_and_adr0006.py and docs/adr/0006-apple-recompiled-metal.md.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

RECOMP_SRC_DIR = "crates/recomp/src"
RECOMP_DIR = "crates/recomp"
RECOMP_TESTS_DIR = "tests/recomp"
APPLE_DIR = "apple"

SOURCE_EXTENSIONS: frozenset[str] = frozenset(
    {".rs", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".mm", ".swift"}
)
HARDCODED_BB_BASE = "0x7020000000"
GENERATED_PATTERNS: tuple[str, ...] = ("_gen.c", ".dylib", "recomp-out")

APPLE_DOC_FILES: tuple[str, ...] = (
    "docs/apple/feasibility-211.md",
    "docs/adr/0006-apple-recompiled-metal.md",
    "docs/apple/metal-peers.md",
    "docs/apple/peer-findings-2026-11.md",
)

DOC_DRIFT_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "xcode_cable_signing",
        "Xcode signing over a cable",
        ("superseded", "historical", "no longer", "SideStore"),
    ),
    (
        "unrun_metal_probe",
        "synthetic Metal probe was not executed",
        ("superseded", "historical", "tests/apple_metal"),
    ),
    (
        "truwa_repo_name",
        "truwa/nathan-drake-collection-macos",
        ("macgametest", "renamed"),
    ),
    (
        "renderer_metal_base",
        "renderer_metal remains the base",
        ("lumen-emu", "Route A", "superseded"),
    ),
)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def _iter_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.rglob("*") if p.is_file())


def _check_recomp_addresses_and_m9(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    hardcoded_hits: list[str] = []
    generated_hits: list[str] = []

    scan_dirs = [root / RECOMP_SRC_DIR, root / APPLE_DIR]
    for base in scan_dirs:
        for path in _iter_files(base):
            rel = path.relative_to(root).as_posix()
            if any(pat in rel for pat in GENERATED_PATTERNS):
                generated_hits.append(rel)
            if path.suffix.lower() in SOURCE_EXTENSIONS:
                text = _read_text(path)
                if HARDCODED_BB_BASE in text.lower():
                    hardcoded_hits.append(rel)

    # Also check top-level crates/recomp for committed generated outputs.
    for path in _iter_files(root / RECOMP_DIR):
        rel = path.relative_to(root).as_posix()
        if any(pat in rel for pat in GENERATED_PATTERNS) and rel not in generated_hits:
            generated_hits.append(rel)

    if hardcoded_hits:
        findings.append(
            {
                "issue": 396,
                "check": "recomp_hardcoded_bb_guest_base",
                "path": ", ".join(hardcoded_hits),
                "message": (
                    f"Hardcoded Bloodborne guest base {HARDCODED_BB_BASE} found in "
                    f"{len(hardcoded_hits)} file(s); parameterize per Gate 2."
                ),
            }
        )

    if generated_hits:
        findings.append(
            {
                "issue": 396,
                "check": "recomp_committed_generated_output",
                "path": ", ".join(generated_hits),
                "message": (
                    f"Generated per-title output committed in repo ({', '.join(generated_hits)}); "
                    "must live outside the clone per M9."
                ),
            }
        )

    return {
        "id": "recomp_803_no_hardcoded_bb_addresses",
        "issues": [396],
        "hardcoded_base_hits": hardcoded_hits,
        "generated_output_hits": generated_hits,
        "findings": findings,
    }


def _check_recomp_synthetic_tests_and_license(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    synthetic_test_files: list[str] = []
    for path in _iter_files(root / RECOMP_TESTS_DIR):
        synthetic_test_files.append(path.relative_to(root).as_posix())

    recomp_files = _iter_files(root / RECOMP_DIR)
    for path in recomp_files:
        rel = path.relative_to(root).as_posix()
        if "test" in rel.lower() and path.suffix.lower() in SOURCE_EXTENSIONS:
            synthetic_test_files.append(rel)

    if not synthetic_test_files:
        findings.append(
            {
                "issue": 396,
                "check": "recomp_missing_synthetic_tests",
                "path": f"{RECOMP_TESTS_DIR}, {RECOMP_DIR}",
                "message": "No synthetic authored-code generator tests found under tests/recomp/ or crates/recomp/.",
            }
        )

    has_gpl2_spdx = False
    bbnet20_hits: list[str] = []
    for path in recomp_files:
        if path.suffix.lower() not in SOURCE_EXTENSIONS and path.name not in {"Cargo.toml", "NOTICE", "LICENSE"}:
            continue
        text = _read_text(path)
        rel = path.relative_to(root).as_posix()
        if re.search(r"SPDX-License-Identifier:\s*GPL-2\.0", text) or "GPL-2.0" in text:
            has_gpl2_spdx = True
        if "bbnet20" in text.lower():
            bbnet20_hits.append(rel)

    if not has_gpl2_spdx:
        findings.append(
            {
                "issue": 396,
                "check": "recomp_missing_gpl2_spdx_notice",
                "path": RECOMP_DIR,
                "message": "No GPL-2.0 SPDX / license notice found under crates/recomp/.",
            }
        )

    if bbnet20_hits:
        findings.append(
            {
                "issue": 396,
                "check": "recomp_forbidden_bbnet20_reference",
                "path": ", ".join(bbnet20_hits),
                "message": "Forbidden GPL-3.0 bbnet20 reference found under crates/recomp/.",
            }
        )

    return {
        "id": "recomp_803_synthetic_generator_tests",
        "issues": [396],
        "synthetic_test_files": synthetic_test_files,
        "has_gpl2_spdx": has_gpl2_spdx,
        "bbnet20_hits": bbnet20_hits,
        "findings": findings,
    }


def _check_apple_docs_adr0006_834(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    checked_docs: list[str] = []

    for rel in APPLE_DOC_FILES:
        path = root / rel
        if not path.is_file():
            continue
        checked_docs.append(rel)
        text = _read_text(path)
        text_lower = text.lower()
        for rule_id, needle, markers in DOC_DRIFT_RULES:
            needle_lower = needle.lower()
            idx = text_lower.find(needle_lower)
            if idx == -1:
                continue
            window_start = max(0, idx - 200)
            window_end = min(len(text_lower), idx + len(needle_lower) + 200)
            context = text_lower[window_start:window_end]
            if not any(m.lower() in context for m in markers):
                findings.append(
                    {
                        "issue": 834,
                        "check": f"apple_doc_unmarked_{rule_id}",
                        "path": rel,
                        "message": (
                            f"Superseded claim '{needle}' in {rel} lacks supersession marker "
                            f"({', '.join(markers)})."
                        ),
                    }
                )

    return {
        "id": "apple_docs_adr0006_alignment_834",
        "issues": [834],
        "checked_docs": checked_docs,
        "findings": findings,
    }


def audit_repo(root: Path) -> dict[str, Any]:
    resolved = root.resolve()
    checks = [
        _check_recomp_addresses_and_m9(resolved),
        _check_recomp_synthetic_tests_and_license(resolved),
        _check_apple_docs_adr0006_834(resolved),
    ]
    all_findings: list[dict[str, Any]] = []
    for check in checks:
        all_findings.extend(check["findings"])
    return {
        "root": str(resolved),
        "issues": [396, 834],
        "status": "clean" if not all_findings else "findings",
        "finding_count": len(all_findings),
        "checks": {c["id"]: c for c in checks},
        "findings": all_findings,
    }


def _format_text(report: dict[str, Any]) -> str:
    lines = [
        "Apple Stage 8.03 Recompiler & ADR-0006 Doc Drift Audit (#396, #834)",
        f"Root: {report['root']}",
        f"Status: {report['status']} ({report['finding_count']} finding(s))",
        "",
    ]
    for check_id, check in report["checks"].items():
        state = "OK" if not check["findings"] else f"FINDINGS ({len(check['findings'])})"
        lines.append(f"[{state}] {check_id}")
        for item in check["findings"]:
            lines.append(f"  - [#{item['issue']}] {item['check']} @ {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Apple Stage 8.03 recompiler address parameterization (#396) and ADR-0006 doc drift (#834)."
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
        help="Exit 1 when open findings remain.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_format_text(report))

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
