# SPDX-License-Identifier: GPL-2.0-only
"""Wave 66 (Wave 4) auditor for issues #921, #396, #408, #409, #410, #441, #523."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Callable, Sequence

WAVE: int = 66
ISSUES: tuple[int, ...] = (921, 396, 408, 409, 410, 441, 523)

FORBIDDEN_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")
FORBIDDEN_DVDROOT_RE = re.compile("dvdroot_" + "ps4")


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


def _read_text(root: Path, rel_path: str) -> str | None:
    path = root / rel_path
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _check_missing(
    findings: list[Finding], issue: int, rel_path: str, content: str | None
) -> bool:
    if content is None:
        findings.append(
            Finding(issue, "error", rel_path, f"Missing required file: {rel_path}")
        )
        return False
    return True


def check_issue_921(root: Path) -> list[Finding]:
    """Check centralized atomic settings.json helpers and prompts::Choice::from_id."""
    findings: list[Finding] = []
    settings_file = "app/src/settings_file.rs"
    text = _read_text(root, settings_file)
    if _check_missing(findings, 921, settings_file, text):
        assert text is not None
        if "fs::write(" in text and "rename(" not in text:
            findings.append(
                Finding(
                    921,
                    "error",
                    settings_file,
                    "Non-atomic fs::write detected in settings_file.rs; use temp file + rename.",
                )
            )

    for rel in (
        "crates/core/src/language.rs",
        "crates/core/src/launch_settings.rs",
        "app/src/settings_store.rs",
    ):
        body = _read_text(root, rel)
        if body is None:
            findings.append(
                Finding(921, "error", rel, f"Missing settings.json caller file: {rel}")
            )
            continue
        if "atomic_write" not in body and "settings_json" not in body:
            findings.append(
                Finding(
                    921,
                    "warning",
                    rel,
                    f"{rel} does not reference shared atomic settings_json helper in crates/core.",
                )
            )

    cli_rel = "crates/cli/src/commands.rs"
    cli_text = _read_text(root, cli_rel)
    if _check_missing(findings, 921, cli_rel, cli_text):
        assert cli_text is not None
        if "button_prompts" in cli_text and "Choice::from_id" not in cli_text:
            findings.append(
                Finding(
                    921,
                    "error",
                    cli_rel,
                    "crates/cli/src/commands.rs must parse button_prompts via prompts::Choice::from_id.",
                )
            )
    return findings


def check_issue_396(root: Path) -> list[Finding]:
    """Check Stage 8.03 AOT recompiler invariants (no JIT, GPL-2.0 only, no hardcoded range)."""
    findings: list[Finding] = []
    rel = "crates/recomp/README.md"
    if not (root / rel).is_file():
        rel = "recomp/README.md"
    text = _read_text(root, rel)
    if not _check_missing(findings, 396, rel, text):
        return findings
    assert text is not None
    if "0x7020000000" in text:
        findings.append(
            Finding(
                396,
                "error",
                rel,
                "Hardcoded guest base address 0x7020000000 found; make guest ranges configurable.",
            )
        )
    if "bbnet20" in text.lower() and "never" not in text.lower():
        findings.append(
            Finding(
                396,
                "error",
                rel,
                "Disallowed bbnet20 (GPL v3) reference without explicit exclusion.",
            )
        )
    if "interpreter" not in text.lower() or "recomp-out" not in text:
        findings.append(
            Finding(
                396,
                "warning",
                rel,
                "Document interpreter fallback and out-of-clone ~/Games/Uncharted-Universal/recomp-out/ output.",
            )
        )
    if FORBIDDEN_TITLE_ID_RE.search(text) or FORBIDDEN_DVDROOT_RE.search(text):
        findings.append(
            Finding(396, "error", rel, "Forbidden title identifier or dump path literal found.")
        )
    return findings


def check_issue_408(root: Path) -> list[Finding]:
    """Check Stage 8.04 Apple Metal renderer invariants (narrow C ABI, no GPL v3)."""
    findings: list[Finding] = []
    rel = "apple/README.md"
    text = _read_text(root, rel)
    if not _check_missing(findings, 408, rel, text):
        return findings
    assert text is not None
    if "gpu/bbnet20" in text.lower() and "never" not in text.lower():
        findings.append(
            Finding(
                408,
                "error",
                rel,
                "Disallowed gpu/bbnet20 GPL v3 source reference without explicit exclusion.",
            )
        )
    for token, label in (
        ("c abi", "narrow C ABI boundary (M20)"),
        ("checksum", "synthetic Metal triangle + texture checksum probe"),
        ("notice", "NOTICE attribution"),
    ):
        if token not in text.lower():
            findings.append(
                Finding(408, "warning", rel, f"Missing {label} requirement in {rel}.")
            )
    return findings


def check_issue_409(root: Path) -> list[Finding]:
    """Check Stage 8.05 macOS zip publishing and 3 thin unsigned iOS IPAs for SideStore."""
    findings: list[Finding] = []
    bundle_rel = "packaging/macos/bundle.sh"
    bundle_text = _read_text(root, bundle_rel)
    if _check_missing(findings, 409, bundle_rel, bundle_text):
        assert bundle_text is not None
        if "uncharted-macos.zip" not in bundle_text:
            findings.append(
                Finding(
                    409,
                    "warning",
                    bundle_rel,
                    "bundle.sh does not mention publishing uncharted-macos.zip.",
                )
            )
        if "1.x" in bundle_text:
            findings.append(
                Finding(
                    409,
                    "warning",
                    bundle_rel,
                    "Obsolete 1.x comment found in packaging/macos/bundle.sh.",
                )
            )

    manifest_rel = "tools/write_ci_manifest.py"
    manifest_text = _read_text(root, manifest_rel)
    if _check_missing(findings, 409, manifest_rel, manifest_text):
        assert manifest_text is not None
        if "uncharted-macos.zip" not in manifest_text:
            findings.append(
                Finding(
                    409,
                    "error",
                    manifest_rel,
                    "write_ci_manifest.py must emit uncharted-macos.zip alongside Linux/Windows.",
                )
            )

    ent_rel = "apple/ios/Entitlements.plist"
    ent_text = _read_text(root, ent_rel)
    if _check_missing(findings, 409, ent_rel, ent_text):
        assert ent_text is not None
        for forbidden in ("increased-memory-limit", "extended-virtual-addressing"):
            if forbidden in ent_text:
                findings.append(
                    Finding(
                        409,
                        "error",
                        ent_rel,
                        f"Forbidden SideStore/free-Apple-ID entitlement present: {forbidden}",
                    )
                )
    return findings


def check_issue_410(root: Path) -> list[Finding]:
    """Check Stage 8.06 Apple GameController mapping, hot-plug & touch hiding."""
    findings: list[Finding] = []
    rel = "apple/controller/GameControllerMap.swift"
    text = _read_text(root, rel)
    if not _check_missing(findings, 410, rel, text):
        return findings
    assert text is not None
    for token in (
        "GCController",
        "touchControlsHidden",
        "hotPlug",
    ):
        if token not in text:
            findings.append(
                Finding(
                    410,
                    "error",
                    rel,
                    f"Missing required GameController contract symbol: {token}",
                )
            )
    if "Xbox" not in text or "PlayStation" not in text or "Switch" not in text:
        findings.append(
            Finding(
                410,
                "warning",
                rel,
                "Controller mapping should cover Xbox, PlayStation, Switch Pro/Joy-Con, MFi, and generic.",
            )
        )
    return findings


def check_issue_441(root: Path) -> list[Finding]:
    """Check Stage 8.12 detected button prompts on Mac & iOS."""
    findings: list[Finding] = []
    rel = "apple/controller/ButtonPrompts.swift"
    text = _read_text(root, rel)
    if not _check_missing(findings, 441, rel, text):
        return findings
    assert text is not None
    for token in ("GCXboxGamepad", "GCDualShockGamepad", "GCDualSenseGamepad"):
        if token not in text:
            findings.append(
                Finding(
                    441,
                    "error",
                    rel,
                    f"Missing Apple GameController prompt profile: {token}",
                )
            )
    if "manualOverride" not in text:
        findings.append(
            Finding(
                441,
                "warning",
                rel,
                "ButtonPrompts.swift should support manual override and mid-game switching.",
            )
        )
    return findings


def check_issue_523(root: Path) -> list[Finding]:
    """Check Stage 8.13 iOS/iPadOS per-game first-boot resumable Dropbox download."""
    findings: list[Finding] = []
    rel = "bindings/ios/SaveRelay.swift"
    text = _read_text(root, rel)
    if not _check_missing(findings, 523, rel, text):
        return findings
    assert text is not None
    expected_prompt = "Would you like to download the rest of the game files?"
    if expected_prompt not in text:
        findings.append(
            Finding(
                523,
                "error",
                rel,
                f"Missing exact first-boot prompt: {expected_prompt!r}",
            )
        )
    for token in ("Range", "SHA256", ".part", "Keychain"):
        if token not in text:
            findings.append(
                Finding(
                    523,
                    "error",
                    rel,
                    f"Missing resumable download/OAuth primitive in SaveRelay.swift: {token}",
                )
            )
    return findings


CHECKERS: tuple[Callable[[Path], list[Finding]], ...] = (
    check_issue_921,
    check_issue_396,
    check_issue_408,
    check_issue_409,
    check_issue_410,
    check_issue_441,
    check_issue_523,
)


def audit_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for checker in CHECKERS:
        findings.extend(checker(root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    findings = audit_repo(root)
    by_issue: dict[str, int] = {str(issue): 0 for issue in ISSUES}
    error_count = 0
    warning_count = 0
    for item in findings:
        key = str(item.issue)
        by_issue[key] = by_issue.get(key, 0) + 1
        if item.severity == "error":
            error_count += 1
        else:
            warning_count += 1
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


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Wave 66 (Wave 4) repository auditor.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any error or warning finding is present.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )
        for item in report["findings"]:
            print(
                f"  [#{item['issue']}] {item['severity'].upper()} "
                f"{item['file']}: {item['message']}"
            )
    if args.strict and not report["clean"]:
        return 1
    if report["error_count"] > 0 and not args.strict:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
