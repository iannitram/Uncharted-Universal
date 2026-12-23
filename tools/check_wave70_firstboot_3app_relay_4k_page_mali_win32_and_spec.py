# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 70 Wave 5 invariants for issues #252, #1148, #853, #536, #626, #628, and #850.
# How it fits: Runs read-only checks against a repository root and emits JSON reports compatible with CI --strict gating.
# What to read next: tests/test_wave70_firstboot_3app_relay_4k_page_mali_win32_and_spec.py and docs/wave70-settings-apple-metal-sidestore-and-android-708-plan.md.
"""Wave 70 Wave 5 read-only auditor."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

WAVE = 70
ISSUES: tuple[int, ...] = (252, 1148, 853, 536, 626, 628, 850)

FORBIDDEN_TITLE_RE = re.compile("CUSA" + r"\d{5}")
RELAY_TAG = "v1.0.0-rc.3"
RELAY_COMMIT = "a6ce1ee948a9e9f5a61065b1f1ed95fdb0eeee50"
VULKAN_DRIVER_TOKENS: tuple[str, ...] = (
    "0x13B5",
    "0x5143",
    "dynamic_rendering",
    "synchronization2",
    "timeline_semaphore",
    "buffer_device_address",
    "VK_KHR_swapchain",
)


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


def check_252(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 9.03 save-relay bundling inside released macOS app."""
    bundle_sh = _require_file(root, findings, 252, "packaging/macos/bundle.sh", "macos-bundle-missing")
    lock_json = _require_file(root, findings, 252, "packaging/macos/components.lock.json", "macos-lock-missing")
    if lock_json is not None and RELAY_TAG not in lock_json:
        _add(findings, 252, "error", "macos-lock-wrong-tag", "packaging/macos/components.lock.json", f"packaging/macos/components.lock.json must pin {RELAY_TAG}.")
    if bundle_sh is not None and "uncharted-1.app" not in bundle_sh:
        _add(findings, 252, "warning", "macos-bundle-single-app", "packaging/macos/bundle.sh", "packaging/macos/bundle.sh does not yet build 3 separate per-game .app bundles.")


def check_1148(root: Path, findings: list[Finding]) -> None:
    """Verify save-relay v1.0.0-rc.3 pinning across 3 isolated Uncharted apps."""
    upstream = _require_file(root, findings, 1148, "packaging/save-relay/upstream.json", "relay-upstream-missing")
    if upstream is not None:
        if RELAY_TAG not in upstream or RELAY_COMMIT not in upstream:
            _add(findings, 1148, "error", "relay-upstream-unpinned", "packaging/save-relay/upstream.json", f"packaging/save-relay/upstream.json must pin {RELAY_TAG} and {RELAY_COMMIT}.")

    for idx in (1, 2, 3):
        rel_path = f"packaging/save-relay/uncharted-{idx}.json"
        cfg = _require_file(root, findings, 1148, rel_path, f"relay-uncharted-{idx}-missing")
        expected_glob = f"SAVEDATA0{idx}*/**"
        if cfg is not None and expected_glob not in cfg:
            _add(findings, 1148, "error", f"relay-uncharted-{idx}-bad-glob", rel_path, f"{rel_path} must isolate {expected_glob}.")

    licenses = _read_text(root, "android/LICENSES.md")
    if (
        licenses is None
        or "v1.0.0-rc.2" in licenses
        or "961513cb" in licenses
    ):
        _add(findings, 1148, "warning", "android-licenses-stale-relay", "android/LICENSES.md", "android/LICENSES.md is missing or still references v1.0.0-rc.2 / 961513cb.")

    if (root / "android/save_relay_bridge.cpp").is_file():
        _add(findings, 1148, "warning", "android-legacy-relay-bridge", "android/save_relay_bridge.cpp", "Legacy android/save_relay_bridge.cpp is still present.")


def check_853(root: Path, findings: list[Finding]) -> None:
    """Verify Android Stage 7.06 DisplayAdaptation and 4 KB page-size guard."""
    entry_rs = _require_file(root, findings, 853, "android/apk/src/entry.rs", "android-entry-missing")
    _require_file(root, findings, 853, "android/apk/src/display.rs", "android-display-missing")
    bridge_cpp = _require_file(root, findings, 853, "android/apk/native/android_bridge.cpp", "android-bridge-missing")

    if bridge_cpp is not None:
        if "sysconf(_SC_PAGESIZE)" not in bridge_cpp:
            _add(findings, 853, "warning", "android-bridge-no-pagesize", "android/apk/native/android_bridge.cpp", "android_bridge.cpp lacks sysconf(_SC_PAGESIZE) guard.")
        if "DisplayAdaptation" not in bridge_cpp:
            _add(findings, 853, "warning", "android-bridge-no-display-adaptation", "android/apk/native/android_bridge.cpp", "android_bridge.cpp lacks DisplayAdaptation reference.")

    if entry_rs is not None and "4096" not in entry_rs:
        _add(findings, 853, "warning", "android-entry-no-4096", "android/apk/src/entry.rs", "android/apk/src/entry.rs lacks 4096 page-size guard.")


def check_536(root: Path, findings: list[Finding]) -> None:
    """Verify Stage 7.08 Android Tensor/Mali and Snapdragon/Turnip Vulkan 1.3."""
    driver_rs = _require_file(root, findings, 536, "android/apk/src/driver.rs", "android-driver-missing")
    if driver_rs is not None:
        for token in VULKAN_DRIVER_TOKENS:
            if token not in driver_rs:
                _add(findings, 536, "error", "android-driver-missing-token", "android/apk/src/driver.rs", f"android/apk/src/driver.rs must reference {token}.")

    entry_rs = _read_text(root, "android/apk/src/entry.rs")
    if entry_rs is not None and "0x13B5" not in entry_rs:
        _add(findings, 536, "warning", "android-entry-no-mali-id", "android/apk/src/entry.rs", "android/apk/src/entry.rs does not reference Mali vendor ID 0x13B5.")


def check_626(root: Path, findings: list[Finding]) -> None:
    """Verify x86_64-pc-windows-gnullvm workspace test OOM job cap."""
    check_yml = _require_file(root, findings, 626, ".github/workflows/check.yml", "check-yml-missing")
    if check_yml is None:
        return
    if "x86_64-pc-windows-gnullvm" not in check_yml:
        _add(findings, 626, "error", "check-yml-missing-gnullvm", ".github/workflows/check.yml", ".github/workflows/check.yml must include x86_64-pc-windows-gnullvm.")
    if "CARGO_BUILD_JOBS=" not in check_yml:
        _add(findings, 626, "error", "check-yml-missing-job-cap", ".github/workflows/check.yml", ".github/workflows/check.yml must cap build parallelism via CARGO_BUILD_JOBS=.")
    if "0xc0000409" not in check_yml:
        _add(findings, 626, "warning", "check-yml-no-oom-note", ".github/workflows/check.yml", ".github/workflows/check.yml does not document the 0xc0000409 OOM failure code.")


def check_628(root: Path, findings: list[Finding]) -> None:
    """Verify Windows packaging/windows/package.sh rayon sysroot/target isolation."""
    package_sh = _require_file(root, findings, 628, "packaging/windows/package.sh", "win-package-missing")
    if package_sh is None:
        return
    for token in ("rust_faces.sh", "bundle_relay.py"):
        if token not in package_sh:
            _add(findings, 628, "error", "win-package-missing-step", "packaging/windows/package.sh", f"packaging/windows/package.sh must invoke {token}.")
    if "CARGO_TARGET_DIR" not in package_sh or "rustc --print sysroot" not in package_sh:
        _add(findings, 628, "warning", "win-package-no-isolation", "packaging/windows/package.sh", "packaging/windows/package.sh lacks CARGO_TARGET_DIR or rustc --print sysroot.")


def check_850(root: Path, findings: list[Finding]) -> None:
    """Verify documentation drift reconciliation across SPEC, PIPELINE, trophies."""
    spec_md = _require_file(root, findings, 850, "SPEC.md", "spec-md-missing")
    pipeline_md = _require_file(root, findings, 850, "PIPELINE.md", "pipeline-md-missing")
    trophies_rs = _require_file(root, findings, 850, "crates/core/src/trophies.rs", "trophies-rs-missing")

    if spec_md is not None:
        if "crates/runtime" not in spec_md:
            _add(findings, 850, "error", "spec-missing-runtime", "SPEC.md", "SPEC.md must reference crates/runtime.")
        if FORBIDDEN_TITLE_RE.search(spec_md):
            _add(findings, 850, "error", "spec-raw-title-id", "SPEC.md", "SPEC.md must not contain a raw 5-digit title ID.")
        if "make_uncharted_art.py" in spec_md or "shadp2p" not in spec_md:
            _add(findings, 850, "warning", "spec-drift-art-or-shadp2p", "SPEC.md", "SPEC.md still mentions make_uncharted_art.py or omits shadp2p.")

    if pipeline_md is not None and "Rust" not in pipeline_md:
        _add(findings, 850, "error", "pipeline-missing-rust", "PIPELINE.md", "PIPELINE.md must reference Rust.")

    if trophies_rs is not None and "Won't" in trophies_rs:
        _add(findings, 850, "warning", "trophies-wont-drift", "crates/core/src/trophies.rs", "crates/core/src/trophies.rs still contains stale Won't note.")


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
    """Run all Wave 70 Wave 5 checks against root."""
    findings: list[Finding] = []
    check_252(root, findings)
    check_1148(root, findings)
    check_853(root, findings)
    check_536(root, findings)
    check_626(root, findings)
    check_628(root, findings)
    check_850(root, findings)
    return _build_report(findings)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point supporting --root, --json, and --strict."""
    parser = argparse.ArgumentParser(description="Wave 70 Wave 5 repository auditor.")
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
