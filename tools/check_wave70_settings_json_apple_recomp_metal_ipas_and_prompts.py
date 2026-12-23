# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 70 Wave 4 invariants for issues #921, #396, #408, #409, #410, #441, and #523.
# How it fits: Runs read-only checks against a repository root and emits JSON reports compatible with CI --strict gating.
# What to read next: tests/test_wave70_settings_json_apple_recomp_metal_ipas_and_prompts.py and docs/wave70-settings-apple-metal-sidestore-and-android-708-plan.md.
"""Wave 70 Wave 4 read-only auditor."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

WAVE = 70
ISSUES: tuple[int, ...] = (921, 396, 408, 409, 410, 441, 523)

FORBIDDEN_TITLE_RE = re.compile("CUSA" + r"\d{5}")
FORBIDDEN_ENTITLEMENTS: tuple[str, ...] = (
    "increased-memory-limit",
    "extended-virtual-addressing",
)
APPLE_GAMEPADS: tuple[str, ...] = (
    "GCXboxGamepad",
    "GCDualShockGamepad",
    "GCDualSenseGamepad",
    "Switch Pro Controller",
)
FIRST_BOOT_PROMPT = "Would you like to download the rest of the game files?"


@dataclass(frozen=True)
class Finding:
    """Single audit finding."""

    issue: int
    severity: str
    code: str
    path: str
    message: str


def _add(findings: list[Finding], issue: int, severity: str, code: str, path: str, message: str) -> None:
    findings.append(
        Finding(issue=issue, severity=severity, code=code, path=path, message=message)
    )


def _read_text(root: Path, rel_path: str) -> str | None:
    target = root / rel_path
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _require_file(root: Path, findings: list[Finding], issue: int, rel_path: str, code: str) -> str | None:
    text = _read_text(root, rel_path)
    if text is None:
        _add(findings, issue, "error", code, rel_path, f"Required file is missing: {rel_path}")
    return text


def check_921(root: Path, findings: list[Finding]) -> None:
    """Verify atomic settings.json persistence and button_prompts parsing."""
    settings_store = _require_file(root, findings, 921, "app/src/settings_store.rs", "settings-store-missing")
    language = _require_file(root, findings, 921, "crates/core/src/language.rs", "language-rs-missing")
    _require_file(root, findings, 921, "crates/core/src/launch_settings.rs", "launch-settings-missing")
    settings_file = _require_file(root, findings, 921, "app/src/settings_file.rs", "settings-file-missing")
    commands = _require_file(root, findings, 921, "crates/cli/src/commands.rs", "cli-commands-missing")

    if settings_store is not None and "rename" not in settings_store:
        _add(findings, 921, "error", "settings-store-no-rename", "app/src/settings_store.rs", "app/src/settings_store.rs must persist settings.json atomically via rename.")
    if language is not None and "rename" not in language:
        _add(findings, 921, "error", "language-no-rename", "crates/core/src/language.rs", "crates/core/src/language.rs must persist settings.json atomically via rename.")
    if (
        settings_file is not None
        and "fs::write" in settings_file
        and "rename" not in settings_file
    ):
        _add(findings, 921, "warning", "settings-file-non-atomic-write", "app/src/settings_file.rs", "app/src/settings_file.rs uses fs::write without atomic rename.")
    if (
        commands is not None
        and "button_prompts" in commands
        and "Choice::from_id" not in commands
    ):
        _add(findings, 921, "warning", "commands-prompt-parse-manual", "crates/cli/src/commands.rs", "crates/cli/src/commands.rs handles button_prompts without Choice::from_id.")


def check_396(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 8.03 Apple AOT recompiler crates/recomp invariants."""
    lib_rs = _require_file(root, findings, 396, "crates/recomp/src/lib.rs", "recomp-lib-missing")
    guard_rs = _require_file(root, findings, 396, "crates/recomp/src/guard.rs", "recomp-guard-missing")

    if lib_rs is not None:
        if "ADR 0006" not in lib_rs:
            _add(findings, 396, "error", "recomp-lib-missing-adr", "crates/recomp/src/lib.rs", "crates/recomp/src/lib.rs must reference ADR 0006.")
        if "0x7020000000" in lib_rs:
            _add(findings, 396, "error", "recomp-lib-hardcoded-addr", "crates/recomp/src/lib.rs", "crates/recomp/src/lib.rs must not hardcode 0x7020000000.")
        if FORBIDDEN_TITLE_RE.search(lib_rs):
            _add(findings, 396, "error", "recomp-lib-title-id", "crates/recomp/src/lib.rs", "crates/recomp/src/lib.rs must not contain a raw title ID.")

    if guard_rs is not None:
        for token in ("check_output_dir", "recomp-out"):
            if token not in guard_rs:
                _add(findings, 396, "error", "recomp-guard-missing-token", "crates/recomp/src/guard.rs", f"crates/recomp/src/guard.rs must reference {token}.")
        if "0x7020000000" in guard_rs:
            _add(findings, 396, "error", "recomp-guard-hardcoded-addr", "crates/recomp/src/guard.rs", "crates/recomp/src/guard.rs must not hardcode 0x7020000000.")
        guard_prod = guard_rs.split("#[cfg(test)]", 1)[0]
        if FORBIDDEN_TITLE_RE.search(guard_prod):
            _add(findings, 396, "error", "recomp-guard-title-id", "crates/recomp/src/guard.rs", "crates/recomp/src/guard.rs must not contain a raw title ID.")

    if not (root / ".github/workflows/apple-recomp.yml").is_file():
        _add(findings, 396, "warning", "apple-recomp-workflow-missing", ".github/workflows/apple-recomp.yml", "Apple AOT recompiler workflow is not yet added.")


def check_408(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 8.04 Apple Metal renderer probe invariants."""
    probe = _require_file(root, findings, 408, "tests/apple_metal/probe.m", "metal-probe-missing")
    if probe is not None:
        if "MTLCreateSystemDefaultDevice" not in probe:
            _add(findings, 408, "error", "metal-probe-missing-device", "tests/apple_metal/probe.m", "tests/apple_metal/probe.m must call MTLCreateSystemDefaultDevice.")
        if "crc" not in probe:
            _add(findings, 408, "error", "metal-probe-missing-crc", "tests/apple_metal/probe.m", "tests/apple_metal/probe.m must compute or check a crc.")
        if "gpu/bbnet20" in probe:
            _add(findings, 408, "error", "metal-probe-forbidden-ref", "tests/apple_metal/probe.m", "tests/apple_metal/probe.m must not reference gpu/bbnet20.")

    if not (root / "docs/apple/metal-renderer-inventory.md").is_file():
        _add(findings, 408, "warning", "metal-inventory-missing", "docs/apple/metal-renderer-inventory.md", "Metal renderer inventory document is missing.")


def check_409(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 8.05 macOS bundle and SideStore unsigned IPA packaging."""
    bundle_sh = _require_file(root, findings, 409, "packaging/macos/bundle.sh", "macos-bundle-missing")
    manifest_py = _require_file(root, findings, 409, "tools/write_ci_manifest.py", "ci-manifest-missing")
    package_ipa = _require_file(root, findings, 409, "apple/package_ipa.sh", "package-ipa-missing")
    _require_file(root, findings, 409, "apple/check_ios.sh", "check-ios-missing")

    if manifest_py is not None and "uncharted-macos.zip" not in manifest_py:
        _add(findings, 409, "error", "ci-manifest-missing-macos-zip", "tools/write_ci_manifest.py", "tools/write_ci_manifest.py must reference uncharted-macos.zip.")

    if package_ipa is not None:
        for ent in FORBIDDEN_ENTITLEMENTS:
            if ent in package_ipa:
                _add(findings, 409, "error", "ipa-forbidden-entitlement", "apple/package_ipa.sh", f"apple/package_ipa.sh must not request forbidden entitlement {ent}.")

    info_plist = _read_text(root, "apple/ios/Info.plist.in")
    if info_plist is not None:
        for ent in FORBIDDEN_ENTITLEMENTS:
            if ent in info_plist:
                _add(findings, 409, "error", "plist-forbidden-entitlement", "apple/ios/Info.plist.in", f"apple/ios/Info.plist.in must not request forbidden entitlement {ent}.")

    if bundle_sh is not None and "1.x" in bundle_sh:
        _add(findings, 409, "warning", "macos-bundle-obsolete-1x", "packaging/macos/bundle.sh", "packaging/macos/bundle.sh still references obsolete 1.x.")


def check_410(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 8.06 Apple GameController mappings and touch-hiding wiring."""
    apple_rs = _require_file(root, findings, 410, "crates/runtime/src/pad/apple.rs", "pad-apple-missing")
    if apple_rs is not None:
        for token in APPLE_GAMEPADS:
            if token not in apple_rs:
                _add(findings, 410, "error", "pad-apple-missing-controller", "crates/runtime/src/pad/apple.rs", f"crates/runtime/src/pad/apple.rs must map {token}.")

    title_vc = _read_text(root, "apple/ios/App/TitleViewController.swift")
    if title_vc is None or "touchControlsHidden" not in title_vc:
        _add(findings, 410, "warning", "ios-touch-hiding-missing", "apple/ios/App/TitleViewController.swift", "TitleViewController.swift is missing or lacks touchControlsHidden wiring.")


def check_441(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 8.12 detected button prompt families on Mac and iOS."""
    apple_rs = _require_file(root, findings, 441, "crates/runtime/src/pad/apple.rs", "prompt-apple-missing")
    if apple_rs is not None:
        if "PromptFamily" not in apple_rs or "prompt_family" not in apple_rs:
            _add(findings, 441, "error", "prompt-apple-missing-family", "crates/runtime/src/pad/apple.rs", "crates/runtime/src/pad/apple.rs must define PromptFamily and prompt_family.")
        if "manual_override" not in apple_rs:
            _add(findings, 441, "warning", "prompt-apple-no-manual-override", "crates/runtime/src/pad/apple.rs", "crates/runtime/src/pad/apple.rs lacks manual_override prompt hook.")


def check_523(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 8.13 iOS/iPadOS per-game first-boot download files."""
    _require_file(root, findings, 523, "apple/ios/App/RelayHost.swift", "relay-host-missing")
    _require_file(root, findings, 523, "apple/ios/components.lock.json", "ios-lock-missing")
    _require_file(root, findings, 523, "apple/ios/games.json", "ios-games-missing")

    title_vc = _read_text(root, "apple/ios/App/TitleViewController.swift")
    if title_vc is None or FIRST_BOOT_PROMPT not in title_vc:
        _add(findings, 523, "warning", "ios-first-boot-prompt-missing", "apple/ios/App/TitleViewController.swift", "TitleViewController.swift lacks the expected first-boot download prompt.")


def _build_report(findings: list[Finding]) -> dict[str, Any]:
    by_issue: dict[str, list[dict[str, Any]]] = {str(i): [] for i in ISSUES}
    serialized: list[dict[str, Any]] = []
    error_count = 0
    warning_count = 0
    for item in findings:
        row = asdict(item)
        serialized.append(row)
        by_issue[str(item.issue)].append(row)
        if item.severity == "error":
            error_count += 1
        else:
            warning_count += 1
    total = len(serialized)
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": total,
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": total == 0,
        "by_issue": by_issue,
        "findings": serialized,
    }


def run_audit(root: Path) -> dict[str, Any]:
    """Run all Wave 70 Wave 4 checks against root."""
    findings: list[Finding] = []
    check_921(root, findings)
    check_396(root, findings)
    check_408(root, findings)
    check_409(root, findings)
    check_410(root, findings)
    check_441(root, findings)
    check_523(root, findings)
    return _build_report(findings)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point supporting --root, --json, and --strict."""
    parser = argparse.ArgumentParser(description="Wave 70 Wave 4 repository auditor.")
    parser.add_argument("--root", default=".", help="Repository root directory.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict", action="store_true", help="Exit 1 when report is not clean."
    )
    args = parser.parse_args(argv)
    report = run_audit(Path(args.root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"wave={report['wave']} clean={report['clean']} "
            f"errors={report['error_count']} warnings={report['warning_count']}"
        )
    if args.strict and not report["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
