# SPDX-License-Identifier: GPL-2.0-only
"""Wave 66 (Wave 5) auditor for issues #252, #1148, #853, #536, #626, #628, #850."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Callable, Sequence

WAVE: int = 66
ISSUES: tuple[int, ...] = (252, 1148, 853, 536, 626, 628, 850)

SAVE_RELAY_TAG = "v1.0.0-rc.3"
SAVE_RELAY_UPSTREAM_SHA = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
FORBIDDEN_TITLE_ID_RE = re.compile("CUSA" + r"\d{5}")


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


def check_issue_252(root: Path) -> list[Finding]:
    """Check Stage 9.03 macOS 3-app save-relay bundling & license packaging."""
    findings: list[Finding] = []
    bundle_rel = "packaging/macos/bundle.sh"
    bundle_text = _read_text(root, bundle_rel)
    if not _check_missing(findings, 252, bundle_rel, bundle_text):
        return findings
    assert bundle_text is not None
    for manifest in ("uncharted-1.json", "uncharted-2.json", "uncharted-3.json"):
        if manifest not in bundle_text:
            findings.append(
                Finding(
                    252,
                    "error",
                    bundle_rel,
                    f"Missing per-game manifest reference in macOS bundle.sh: {manifest}",
                )
            )
    if "Contents/Resources/licenses" not in bundle_text:
        findings.append(
            Finding(
                252,
                "warning",
                bundle_rel,
                "bundle.sh should copy licenses into Contents/Resources/licenses/.",
            )
        )
    if SAVE_RELAY_UPSTREAM_SHA not in bundle_text and SAVE_RELAY_TAG not in bundle_text:
        findings.append(
            Finding(
                252,
                "warning",
                bundle_rel,
                f"bundle.sh does not record save-relay pin {SAVE_RELAY_TAG}.",
            )
        )
    return findings


def check_issue_1148(root: Path) -> list[Finding]:
    """Check save-relay v1.0.0-rc.3 pin, save-folder isolation, and legacy bridge removal."""
    findings: list[Finding] = []
    lic_rel = "android/LICENSES.md"
    lic_text = _read_text(root, lic_rel)
    if _check_missing(findings, 1148, lic_rel, lic_text):
        assert lic_text is not None
        if SAVE_RELAY_TAG not in lic_text or SAVE_RELAY_UPSTREAM_SHA not in lic_text:
            findings.append(
                Finding(
                    1148,
                    "error",
                    lic_rel,
                    f"android/LICENSES.md must pin save-relay {SAVE_RELAY_TAG} ({SAVE_RELAY_UPSTREAM_SHA}).",
                )
            )
        if "961513cb" in lic_text:
            findings.append(
                Finding(
                    1148,
                    "error",
                    lic_rel,
                    "Stale save-relay v1.0.0-rc.2 commit 961513cb still present in android/LICENSES.md.",
                )
            )

    legacy_bridge = "android/save_relay_bridge.cpp"
    if (root / legacy_bridge).is_file():
        findings.append(
            Finding(
                1148,
                "error",
                legacy_bridge,
                "Uncompiled legacy android/save_relay_bridge.cpp must be removed or quarantined.",
            )
        )

    for idx in (1, 2, 3):
        rel = _first_existing(
            root,
            (
                f"packaging/manifests/uncharted-{idx}.json",
                f"packaging/save-relay/uncharted-{idx}.json",
            ),
        )
        text = _read_text(root, rel)
        if not _check_missing(findings, 1148, rel, text):
            continue
        assert text is not None
        expected_glob = f"SAVEDATA0{idx}*/**"
        if expected_glob not in text:
            findings.append(
                Finding(
                    1148,
                    "error",
                    rel,
                    f"{rel} must isolate saves with {expected_glob}.",
                )
            )
    return findings


def check_issue_853(root: Path) -> list[Finding]:
    """Check Android Stage 7.06 DisplayAdaptation & fail-closed 4 KB page-size guard."""
    findings: list[Finding] = []
    bridge_rel = _first_existing(
        root,
        (
            "android/apk/cpp/android_bridge.cpp",
            "android/apk/native/android_bridge.cpp",
        ),
    )
    bridge_text = _read_text(root, bridge_rel)
    if _check_missing(findings, 853, bridge_rel, bridge_text):
        assert bridge_text is not None
        if "sysconf(_SC_PAGESIZE)" not in bridge_text or "4096" not in bridge_text:
            findings.append(
                Finding(
                    853,
                    "error",
                    bridge_rel,
                    "android_bridge.cpp must fail closed unless sysconf(_SC_PAGESIZE) == 4096.",
                )
            )
        for token in ("DisplayAdaptation", "WindowMetrics", "InputDeviceListener"):
            if token not in bridge_text:
                findings.append(
                    Finding(
                        853,
                        "warning",
                        bridge_rel,
                        f"android_bridge.cpp is missing Stage 7.06 wiring: {token}",
                    )
                )

    entry_rel = "android/apk/src/entry.rs"
    entry_text = _read_text(root, entry_rel)
    if _check_missing(findings, 853, entry_rel, entry_text):
        assert entry_text is not None
        if "REQUIRED_PAGE_SIZE_BYTES" not in entry_text or "validate_page_size" not in entry_text:
            findings.append(
                Finding(
                    853,
                    "error",
                    entry_rel,
                    "android/apk/src/entry.rs must enforce REQUIRED_PAGE_SIZE_BYTES = 4096 via validate_page_size.",
                )
            )
    return findings


def check_issue_536(root: Path) -> list[Finding]:
    """Check Stage 7.08 Android Tensor/Mali (0x13B5) & Snapdragon/Turnip (0x5143) Vulkan 1.3."""
    findings: list[Finding] = []
    rel = "android/apk/src/entry.rs"
    text = _read_text(root, rel)
    if not _check_missing(findings, 536, rel, text):
        return findings
    assert text is not None
    for token, label in (
        ("0x13B5", "ARM/Mali vendor ID"),
        ("0x5143", "Qualcomm/Snapdragon vendor ID"),
        ("dynamicRendering", "Vulkan 1.3 dynamicRendering"),
        ("synchronization2", "Vulkan 1.3 synchronization2"),
        ("timelineSemaphore", "Vulkan 1.3 timelineSemaphore"),
        ("bufferDeviceAddress", "Vulkan 1.3 bufferDeviceAddress"),
        ("VK_KHR_swapchain", "VK_KHR_swapchain"),
    ):
        if token not in text:
            findings.append(
                Finding(536, "error", rel, f"Missing {label} ({token}) check in {rel}.")
            )
    return findings


def check_issue_626(root: Path) -> list[Finding]:
    """Check gnullvm workspace test OOM mitigation (CARGO_BUILD_JOBS=4)."""
    findings: list[Finding] = []
    rel = "docs/win32-gnullvm-testing.md"
    text = _read_text(root, rel)
    if not _check_missing(findings, 626, rel, text):
        return findings
    assert text is not None
    if "CARGO_BUILD_JOBS=4" not in text:
        findings.append(
            Finding(
                626,
                "error",
                rel,
                "Document CARGO_BUILD_JOBS=4 mitigation for gnullvm rustc-LLVM OOM (0xc0000409).",
            )
        )
    if "0xc0000409" not in text:
        findings.append(
            Finding(
                626,
                "warning",
                rel,
                "Reference exit code 0xc0000409 when documenting the gnullvm OOM failure mode.",
            )
        )
    return findings


def check_issue_628(root: Path) -> list[Finding]:
    """Check Windows package.sh isolated CARGO_TARGET_DIR & rustc sysroot guard."""
    findings: list[Finding] = []
    rel = "packaging/windows/package.sh"
    text = _read_text(root, rel)
    if not _check_missing(findings, 628, rel, text):
        return findings
    assert text is not None
    if "CARGO_TARGET_DIR" not in text:
        findings.append(
            Finding(
                628,
                "error",
                rel,
                "packaging/windows/package.sh must use an isolated CARGO_TARGET_DIR.",
            )
        )
    if "rustc --print sysroot" not in text:
        findings.append(
            Finding(
                628,
                "warning",
                rel,
                "packaging/windows/package.sh should verify/log `rustc --print sysroot`.",
            )
        )
    return findings


def check_issue_850(root: Path) -> list[Finding]:
    """Check SPEC.md, PIPELINE.md, ROADMAP.md & trophies.rs doc-drift fixes."""
    findings: list[Finding] = []
    spec_rel = "SPEC.md"
    spec_text = _read_text(root, spec_rel)
    if _check_missing(findings, 850, spec_rel, spec_text):
        assert spec_text is not None
        if "make_uncharted_art.py" in spec_text:
            findings.append(
                Finding(
                    850,
                    "error",
                    spec_rel,
                    "Replace deleted packaging/windows/make_uncharted_art.py with launcher/uncharted_art.py.",
                )
            )
        if "crates/runtime" not in spec_text:
            findings.append(
                Finding(
                    850,
                    "warning",
                    spec_rel,
                    "SPEC.md should reference crates/runtime instead of stale src/.",
                )
            )
        if "shadp2p" not in spec_text or "np_tus.cpp" not in spec_text:
            findings.append(
                Finding(
                    850,
                    "warning",
                    spec_rel,
                    "SPEC.md should record bbnet provenance (Wozzardman/shadp2p + np_tus.cpp).",
                )
            )
        if FORBIDDEN_TITLE_ID_RE.search(spec_text):
            findings.append(
                Finding(850, "error", spec_rel, "Forbidden literal 5-digit title ID in SPEC.md.")
            )

    pipe_rel = "PIPELINE.md"
    pipe_text = _read_text(root, pipe_rel)
    if _check_missing(findings, 850, pipe_rel, pipe_text):
        assert pipe_text is not None
        if "pre-rust" in pipe_text.lower():
            findings.append(
                Finding(
                    850,
                    "warning",
                    pipe_rel,
                    "Remove stale pre-Rust note from PIPELINE.md.",
                )
            )

    trophies_rel = "crates/core/src/trophies.rs"
    trophies_text = _read_text(root, trophies_rel)
    if _check_missing(findings, 850, trophies_rel, trophies_text):
        assert trophies_text is not None
        if "after-1.0" in trophies_text.lower() or "won't" in trophies_text.lower():
            findings.append(
                Finding(
                    850,
                    "warning",
                    trophies_rel,
                    "Update shipped trophies (#12) comment out of After-1.0 Won't status.",
                )
            )
    return findings


CHECKERS: tuple[Callable[[Path], list[Finding]], ...] = (
    check_issue_252,
    check_issue_1148,
    check_issue_853,
    check_issue_536,
    check_issue_626,
    check_issue_628,
    check_issue_850,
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
    parser = argparse.ArgumentParser(description="Wave 66 (Wave 5) repository auditor.")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
