# SPDX-License-Identifier: GPL-2.0-only
"""Wave 66 Wave 3 auditor: rules #23, AT3, auto-tune, crash help, saves, and M21."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Sequence

WAVE = 66
ISSUES: tuple[int, ...] = (23, 173, 166, 165, 1022, 433, 436)
FORBIDDEN_LICENSE_RE = re.compile(
    r"SPDX-License-Identifier:\s*(?:" + "GPL" + r"-3\.0|MIT|Apache)", re.I
)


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


def _first_existing(root: Path, candidates: Sequence[str]) -> str:
    for rel in candidates:
        if (root / rel).is_file():
            return rel
    return candidates[0]


def _read_text(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def check_issue_23(root: Path) -> list[Finding]:
    """Check project goals & rules invariants (#23)."""
    findings: list[Finding] = []
    roadmap_rel = "ROADMAP.md"
    roadmap = _read_text(root, roadmap_rel)
    if roadmap is None:
        findings.append(Finding(23, "error", roadmap_rel, "Missing ROADMAP.md."))
    else:
        for token in ("GPL-2.0", "20 W"):
            if token not in roadmap:
                findings.append(
                    Finding(23, "error", roadmap_rel, f"Missing rule token in ROADMAP.md: {token}")
                )

    for rel in ("tools/check_wave66_rules23_at3_autotune_crash_saves_and_m21_resize.py",):
        text = _read_text(root, rel)
        if text is not None and FORBIDDEN_LICENSE_RE.search(text):
            findings.append(Finding(23, "error", rel, "Forbidden SPDX license header detected."))

    py_dir = root / "tools"
    if py_dir.is_dir():
        for py_file in sorted(py_dir.glob("*.py")):
            text = py_file.read_text(encoding="utf-8", errors="replace")
            if FORBIDDEN_LICENSE_RE.search(text):
                findings.append(
                    Finding(
                        23,
                        "error",
                        str(py_file.relative_to(root)),
                        "Forbidden SPDX license header detected.",
                    )
                )
    return findings


def check_issue_173(root: Path) -> list[Finding]:
    """Check AT3 BB_BENCHMARK harness contract (#173)."""
    findings: list[Finding] = []
    pad_rel = _first_existing(
        root,
        (
            "crates/runtime/src/pad.rs",
            "crates/runtime/src/pad/mod.rs",
            "crates/runtime/src/benchmark.rs",
        ),
    )
    pad_text = _read_text(root, pad_rel)
    if pad_text is None:
        findings.append(Finding(173, "error", pad_rel, "Missing crates/runtime/src/pad.rs."))
    elif "BB_BENCHMARK" not in pad_text:
        findings.append(
            Finding(173, "error", pad_rel, "Missing BB_BENCHMARK support in runtime pad.")
        )

    shim_rel = _first_existing(
        root, ("gpu/shim/bbport_benchmark.cpp", "crates/runtime/src/benchmark.rs")
    )
    shim_text = _read_text(root, shim_rel)
    if shim_text is None:
        findings.append(Finding(173, "error", shim_rel, "Missing gpu/shim/bbport_benchmark.cpp."))
    elif "benchmark.json" not in shim_text:
        findings.append(
            Finding(173, "error", shim_rel, "Missing benchmark.json writer in gpu/shim.")
        )
    return findings


def check_issue_166(root: Path) -> list[Finding]:
    """Check Auto-tune M5 three profile cards and VRAM gate (#166)."""
    findings: list[Finding] = []
    tune_rel = "crates/core/src/tune.rs"
    tune_text = _read_text(root, tune_rel)
    if tune_text is None:
        findings.append(Finding(166, "error", tune_rel, "Missing crates/core/src/tune.rs."))
        return findings

    for card in ("Handheld 30", "Balanced 60", "Max quality"):
        if card not in tune_text:
            findings.append(
                Finding(166, "error", tune_rel, f"Missing auto-tune profile card: {card}")
            )
    if "6_144" not in tune_text and "6144" not in tune_text and "6 GB" not in tune_text:
        findings.append(
            Finding(166, "warning", tune_rel, "Missing explicit < 6 GB VRAM gate marker.")
        )
    return findings


def check_issue_165(root: Path) -> list[Finding]:
    """Check crash help artifacts and KnownIssue stub (#165)."""
    findings: list[Finding] = []
    logs_rel = "crates/core/src/logs.rs"
    logs_text = _read_text(root, logs_rel)
    if logs_text is None:
        findings.append(Finding(165, "error", logs_rel, "Missing crates/core/src/logs.rs."))
        return findings

    for token in ("where.json", "Crash:"):
        if token not in logs_text:
            findings.append(
                Finding(165, "error", logs_rel, f"Missing crash diagnostic marker: {token}")
            )
    if "KnownIssue" not in logs_text:
        findings.append(
            Finding(165, "warning", logs_rel, "Missing KnownIssue struct/stub in logs.rs.")
        )
    return findings


def check_issue_1022(root: Path) -> list[Finding]:
    """Check per-game save folders parity (#1022)."""
    findings: list[Finding] = []
    saves_rel = "crates/core/src/saves.rs"
    saves_text = _read_text(root, saves_rel)
    if saves_text is None:
        findings.append(Finding(1022, "error", saves_rel, "Missing crates/core/src/saves.rs."))
        return findings

    if "per_game" not in saves_text and "game_dir" not in saves_text and "slot" not in saves_text:
        findings.append(
            Finding(1022, "error", saves_rel, "Missing per-game save folder handling in saves.rs.")
        )
    if "590d9cdd" not in saves_text and "3e8d574b" not in saves_text:
        findings.append(
            Finding(
                1022,
                "warning",
                saves_rel,
                "Missing provenance comment referencing unchanged upstream #83 commits.",
            )
        )
    return findings


def check_issue_433(root: Path) -> list[Finding]:
    """Check M21b HUD safe-area anchoring across aspects (#433)."""
    findings: list[Finding] = []
    aspect_rel = "crates/core/src/aspect.rs"
    aspect_text = _read_text(root, aspect_rel)
    if aspect_text is None:
        findings.append(Finding(433, "error", aspect_rel, "Missing crates/core/src/aspect.rs."))
        return findings

    if "safe_area" not in aspect_text:
        findings.append(
            Finding(433, "error", aspect_rel, "Missing safe_area calculation in aspect.rs.")
        )
    for ratio in ("6:5", "3:2", "16:9", "16:10"):
        if ratio not in aspect_text:
            findings.append(
                Finding(433, "warning", aspect_rel, f"Aspect ratio not covered in aspect.rs: {ratio}")
            )
            break
    return findings


def check_issue_436(root: Path) -> list[Finding]:
    """Check M21e runtime resize and Pixel Fold transition (#436)."""
    findings: list[Finding] = []
    resize_rel = "gpu/shim/bbport_presenter.cpp"
    resize_text = _read_text(root, resize_rel)
    if resize_text is None:
        findings.append(Finding(436, "error", resize_rel, "Missing gpu/shim/bbport_presenter.cpp."))
        return findings

    if "resize" not in resize_text.lower():
        findings.append(
            Finding(436, "error", resize_rel, "Missing runtime resize handler in presenter.")
        )
    if "2092x1080" not in resize_text or "2208x1840" not in resize_text:
        findings.append(
            Finding(
                436,
                "warning",
                resize_rel,
                "Pixel Fold transition dimensions (2092x1080 / 2208x1840) not documented or handled.",
            )
        )
    return findings


CHECKERS = {
    23: check_issue_23,
    173: check_issue_173,
    166: check_issue_166,
    165: check_issue_165,
    1022: check_issue_1022,
    433: check_issue_433,
    436: check_issue_436,
}


def audit_repo(root: Path) -> list[Finding]:
    """Run all Wave 66 Wave 3 checks against ``root``."""
    findings: list[Finding] = []
    for issue in ISSUES:
        findings.extend(CHECKERS[issue](root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    """Return the structured Wave 66 JSON report."""
    findings = audit_repo(root)
    error_count = sum(1 for item in findings if item.severity == "error")
    warning_count = sum(1 for item in findings if item.severity == "warning")
    by_issue = {str(issue): 0 for issue in ISSUES}
    for item in findings:
        by_issue[str(item.issue)] = by_issue.get(str(item.issue), 0) + 1
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": [item.to_dict() for item in findings],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 66 Wave 3 auditor")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--strict", action="store_true", help="Exit nonzero on findings")
    args = parser.parse_args(argv)

    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {WAVE}: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(f"  [#{item['issue']}] {item['severity']}: {item['file']} — {item['message']}")
    if args.strict and not report["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
