# Teaching guide — What it does: Read-only audit checker for Android release keystore/APK versioning and hub_android wiring (#854), host C++ test wiring in build.sh (#855), split-manifest and driver.rs package hygiene (#851), and MSYS2 CLANG64 package list parity (#930).
# How it fits: Exposes parse_msys2_package_tokens and runs in report mode (exit 0) or strict CI mode (--strict, exit 1 on findings) using only the Python 3 standard library under Wave Train 21 (Wave 51), GPL-2.0-only.
# What to read next: tests/test_wave51_android_signing_hub_manifest_and_msys2.py and packaging/windows/msys2-deps.txt.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 51
CHECKER_NAME = "check_android_signing_hub_manifest_and_msys2"
CHECKER_ISSUES = [854, 855, 851, 930]

_BRACE_TOKEN_RE = re.compile(r"mingw-w64-clang-x86_64-\{([^}]+)\}")
_PLAIN_TOKEN_RE = re.compile(r"mingw-w64-clang-x86_64-(?!\{)([A-Za-z0-9._+-]+)")

_RELEASE_SIGNING_GUARDS = (
    "RELEASE_KEYSTORE",
    "ANDROID_KEYSTORE",
    "KEYSTORE_PATH",
    "release_keystore",
    "release-signing",
    "if [ -n",
)


def parse_msys2_package_tokens(text: str) -> list[str]:
    """Extract sorted unique mingw-w64-clang-x86_64-* package names from text.

    Ignores '#' comment lines and expands single-level brace expressions such as
    ``mingw-w64-clang-x86_64-{toolchain,cmake,ninja}``.
    """
    tokens: set[str] = set()
    for raw_line in text.splitlines():
        if raw_line.lstrip().startswith("#"):
            continue
        for brace_match in _BRACE_TOKEN_RE.finditer(raw_line):
            for part in brace_match.group(1).split(","):
                item = part.strip()
                if item:
                    tokens.add(f"mingw-w64-clang-x86_64-{item}")
        stripped = _BRACE_TOKEN_RE.sub(" ", raw_line)
        for plain_match in _PLAIN_TOKEN_RE.finditer(stripped):
            tokens.add(f"mingw-w64-clang-x86_64-{plain_match.group(1)}")
    return sorted(tokens)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _make_finding(code: str, message: str, paths: list[str] | None = None) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "paths": paths or [],
    }


def _check_android_signing_and_hub_854(root: Path) -> dict[str, Any]:
    check_id = "android_release_keystore_versioning_and_hub_wiring_854"
    issues = [854]
    build_apks_rel = "android/scripts/build_apks.sh"
    core_hub_rel = "crates/core/src/hub.rs"
    cli_hub_rel = "crates/cli/src/commands/hub.rs"
    rel_paths = [build_apks_rel, core_hub_rel, cli_hub_rel]
    missing = [rel for rel in rel_paths if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_android_packaging_targets_854",
                f"Missing required Android packaging/hub file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    build_apks_txt = _read_text(root / build_apks_rel)
    core_hub_txt = _read_text(root / core_hub_rel)
    cli_hub_txt = _read_text(root / cli_hub_rel)

    unversioned_apk = (
        ("uncharted-$game-thin.apk" in build_apks_txt or "uncharted-${game}-thin.apk" in build_apks_txt)
        and "APK_VERSION" not in build_apks_txt
    )
    ephemeral_keystore = (
        "androiddebugkey" in build_apks_txt
        and not any(guard in build_apks_txt for guard in _RELEASE_SIGNING_GUARDS)
    )
    if unversioned_apk or ephemeral_keystore:
        reasons: list[str] = []
        if unversioned_apk:
            reasons.append("hardcodes unversioned thin APK filename without APK_VERSION")
        if ephemeral_keystore:
            reasons.append("uses androiddebugkey without a release-signing guard")
        findings.append(
            _make_finding(
                "ephemeral_keystore_or_unversioned_apk_854",
                f"android/scripts/build_apks.sh {'; '.join(reasons)}.",
                [build_apks_rel],
            )
        )

    hub_combined = core_hub_txt + "\n" + cli_hub_txt
    if "hub_android" not in hub_combined and "AndroidHubManifest" not in hub_combined:
        findings.append(
            _make_finding(
                "hub_android_manifest_unwired_in_hub_serve_854",
                "Neither crates/core/src/hub.rs nor crates/cli/src/commands/hub.rs references hub_android or AndroidHubManifest.",
                [core_hub_rel, cli_hub_rel],
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def _check_android_host_cpp_suites_855(root: Path) -> dict[str, Any]:
    check_id = "android_host_cpp_suites_wired_in_build_test_855"
    issues = [855]
    build_sh_rel = "build.sh"
    vk_test_rel = "tests/test_android_vulkan_loader.cpp"
    relay_test_rel = "android/test_save_relay_bridge.cpp"
    rel_paths = [build_sh_rel, vk_test_rel, relay_test_rel]
    missing = [rel for rel in rel_paths if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_android_cpp_test_targets_855",
                f"Missing required Android host C++ test file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    build_sh_txt = _read_text(root / build_sh_rel)
    has_runner = "run_host_cpp_tests.sh" in build_sh_txt
    has_both_tests = (
        "test_android_vulkan_loader.cpp" in build_sh_txt
        and "test_save_relay_bridge.cpp" in build_sh_txt
    )
    if not has_runner and not has_both_tests:
        findings.append(
            _make_finding(
                "build_sh_test_omits_android_cpp_suites_855",
                "build.sh does not invoke run_host_cpp_tests.sh or both Android host C++ test suites.",
                [build_sh_rel],
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def _check_android_split_manifest_hygiene_851(root: Path) -> dict[str, Any]:
    check_id = "android_split_manifest_and_driver_pkg_hygiene_851"
    issues = [851]
    driver_rel = "android/apk/src/driver.rs"
    orphan_manifest_rel = "android/apk/AndroidManifest.xml"
    findings: list[dict[str, Any]] = []

    if not (root / driver_rel).is_file():
        findings.append(
            _make_finding(
                "missing_android_manifest_targets_851",
                f"Missing required target file: {driver_rel}",
                [driver_rel],
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    if (root / orphan_manifest_rel).is_file():
        findings.append(
            _make_finding(
                "orphaned_single_apk_manifest_present_851",
                "Orphaned single-APK android/apk/AndroidManifest.xml is still present on disk.",
                [orphan_manifest_rel],
            )
        )

    driver_txt = _read_text(root / driver_rel)
    has_pre_split = (
        '"org.uncharted.universal"' in driver_txt
        or "org.uncharted.universal/files" in driver_txt
    )
    has_per_game_suffix = any(
        suffix in driver_txt
        for suffix in (
            "org.uncharted.universal.u1",
            "org.uncharted.universal.u2",
            "org.uncharted.universal.u3",
        )
    )
    if has_pre_split and not has_per_game_suffix:
        findings.append(
            _make_finding(
                "driver_rs_uses_pre_split_package_path_851",
                "android/apk/src/driver.rs references pre-split org.uncharted.universal without .u1/.u2/.u3 suffix.",
                [driver_rel],
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def _check_msys2_package_parity_930(root: Path) -> dict[str, Any]:
    check_id = "msys2_clang64_package_list_parity_930"
    issues = [930]
    manifest_rel = "packaging/windows/msys2-deps.txt"
    readme_rel = "packaging/windows/README.md"
    missing = [rel for rel in (manifest_rel, readme_rel) if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            _make_finding(
                "missing_msys2_manifest_or_readme_930",
                f"Missing required Windows MSYS2 file(s): {', '.join(missing)}",
                missing,
            )
        )
        return {"id": check_id, "issues": issues, "status": "findings", "findings": findings}

    manifest_txt = _read_text(root / manifest_rel)
    readme_txt = _read_text(root / readme_rel)
    manifest_pkgs = set(parse_msys2_package_tokens(manifest_txt))
    readme_pkgs = set(parse_msys2_package_tokens(readme_txt))

    delegates_to_manifest = (
        len(readme_pkgs) == 0
        and ("msys2-deps.txt" in readme_txt or "install_msys2_deps.sh" in readme_txt)
        and len(manifest_pkgs) > 0
    )
    if not delegates_to_manifest and (
        manifest_pkgs != readme_pkgs or (len(manifest_pkgs) == 0 and len(readme_pkgs) == 0)
    ):
        only_manifest = sorted(manifest_pkgs - readme_pkgs)
        only_readme = sorted(readme_pkgs - manifest_pkgs)
        findings.append(
            _make_finding(
                "divergent_msys2_package_lists_930",
                f"MSYS2 package lists diverge (only in manifest: {only_manifest}; only in README: {only_readme}).",
                [manifest_rel, readme_rel],
            )
        )

    return {
        "id": check_id,
        "issues": issues,
        "status": "findings" if findings else "ok",
        "findings": findings,
    }


def run_checks(root: Path) -> dict[str, Any]:
    resolved_root = Path(root)
    checks = [
        _check_android_signing_and_hub_854(resolved_root),
        _check_android_host_cpp_suites_855(resolved_root),
        _check_android_split_manifest_hygiene_851(resolved_root),
        _check_msys2_package_parity_930(resolved_root),
    ]
    finding_count = sum(len(c["findings"]) for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "checker": CHECKER_NAME,
        "issues": list(CHECKER_ISSUES),
        "root": str(resolved_root),
        "finding_count": finding_count,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Android release signing/hub wiring, host C++ test suites, split-manifest hygiene, and MSYS2 parity."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when finding_count > 0.")
    args = parser.parse_args(argv)

    report = run_checks(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(f"{CHECKER_NAME} (wave {WAVE}) — findings: {report['finding_count']}")
        for check in report["checks"]:
            print(f"  [{check['status'].upper()}] {check['id']} (issues: {check['issues']})")
            for finding in check["findings"]:
                print(f"    - {finding['code']}: {finding['message']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
