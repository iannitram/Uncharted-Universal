# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 69 Wave 5 invariants for peer provenance, Apple bbcpu deduplication, ARM64 HLE, staticlib, IPA, and SideStore.
# Teaching guide — How it fits: Verifies repo contracts for issues #847, #929, #928, #880, #878, #874, and #873 without modifying repo state or invoking shells.
# Teaching guide — What to read next: tests/test_wave69_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py and docs/wave69-win32-pkg-sirit-bbport-flip-movie-peers-and-apple-plan.md.

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys


@dataclass(frozen=True)
class Finding:
    issue: str
    severity: str
    path: str
    message: str


def _add(out: list[Finding], issue: str, severity: str, path: str, message: str) -> None:
    out.append(Finding(issue=issue, severity=severity, path=path, message=message))


def _read_text(root: Path, rel: str) -> str | None:
    """Read a UTF-8 repository file relative to root, or return None if absent."""
    target = root / rel
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def _require_file(out: list[Finding], root: Path, issue: str, rel: str) -> str | None:
    """Require that a repository-relative file exists and return its contents."""
    text = _read_text(root, rel)
    if text is None:
        _add(out, issue, "error", rel, f"Missing required file: {rel}")
    return text


def _require_tokens(
    out: list[Finding],
    issue: str,
    rel: str,
    text: str,
    tokens: tuple[tuple[str, str], ...],
) -> None:
    """Record an error finding for each required token absent from text."""
    for needle, description in tokens:
        if needle not in text:
            _add(out, issue, "error", rel, f"Missing {description} ('{needle}')")


def _strip_cmake_comments(text: str) -> str:
    """Strip line-end CMake comments before checking target declarations."""
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def check_847_peers_and_vendor(root: Path, out: list[Finding]) -> None:
    """Validate peer fork provenance, vendor metadata, and scalar-64 test wiring."""
    issue = "#847"
    peers_rel = "PEERS.md"
    vendor_rel = "gpu/VENDOR.txt"
    scalar_rel = "tests/test_shader_scalar_64.cpp"
    cmake_rel = "gpu/CMakeLists.txt"

    peers = _require_file(out, root, issue, peers_rel)
    vendor = _require_file(out, root, issue, vendor_rel)
    _require_file(out, root, issue, scalar_rel)
    cmake = _require_file(out, root, issue, cmake_rel)

    if vendor is not None:
        _require_tokens(
            out,
            issue,
            vendor_rel,
            vendor,
            (
                ("shadps4-emu/shadPS4", "upstream shadps4-emu/shadPS4 provenance"),
                ("Wozzardman/shadp2p", "Wozzardman/shadp2p co-op provenance"),
            ),
        )

    if cmake is not None and "shader-scalar-64-test" not in _strip_cmake_comments(cmake):
        _add(out, issue, "error", cmake_rel, "Missing shader-scalar-64-test target")

    if peers is not None:
        for line in peers.splitlines():
            if line.lstrip().startswith("#") and "(partial)" in line.lower():
                _add(
                    out,
                    issue,
                    "info",
                    peers_rel,
                    f"Tracked partial hot-file heading: {line.strip()}",
                )


def check_929_apple_vendor_bbcpu(root: Path, out: list[Finding]) -> None:
    """Ensure Apple AOT/interpreter builds share the single vendored tree."""
    issue = "#929"
    required = (
        ("apple/vendor", "shared apple/vendor root"),
        ("bbcpu", "shared vendored bbcpu reference"),
        ("zydis", "shared vendored zydis reference"),
    )
    for rel in ("crates/recomp/build.rs", "packaging/macos/bundle.sh"):
        text = _require_file(out, root, issue, rel)
        if text is not None:
            _require_tokens(out, issue, rel, text, required)


def check_928_apple_modulemap_and_abi_header(root: Path, out: list[Finding]) -> None:
    """Verify the Apple Swift modulemap and C ABI header or cbindgen config."""
    issue = "#928"
    mm_rel = "apple/Runtime/module.modulemap"
    hdr_rel = "crates/runtime/include/uncharted_runtime.h"
    cb_rel = "crates/runtime/cbindgen.toml"

    _require_file(out, root, issue, mm_rel)
    has_hdr = _read_text(root, hdr_rel) is not None
    has_cb = _read_text(root, cb_rel) is not None
    if not (has_hdr or has_cb):
        _add(
            out,
            issue,
            "error",
            hdr_rel,
            f"Missing both {hdr_rel} and {cb_rel} for Apple Swift C ABI bridge",
        )


def check_880_non_x86_64_abi_guards(root: Path, out: list[Finding]) -> None:
    """Check non-x86_64 cfg guards in abi.rs and Apple GPU build refusal."""
    issue = "#880"
    abi_rel = "crates/runtime/src/abi.rs"
    build_rel = "crates/runtime/build.rs"

    abi = _require_file(out, root, issue, abi_rel)
    build = _require_file(out, root, issue, build_rel)

    if abi is not None:
        libc_guarded = bool(
            re.search(
                r'#\[cfg\(target_arch\s*=\s*"x86_64"\)\]\s*pub\s+mod\s+libc\s*;',
                abi,
            )
        )
        if not libc_guarded:
            _add(
                out,
                issue,
                "error",
                abi_rel,
                'pub mod libc; must be gated by #[cfg(target_arch = "x86_64")]',
            )
        host_fallback = bool(
            re.search(
                r'#\[cfg\(not\(target_arch\s*=\s*"x86_64"\)\)\]\s*(?:pub(?:\s*\([^)]*\))?\s+)?mod\s+host\b',
                abi,
            )
        )
        if not host_fallback:
            _add(
                out,
                issue,
                "error",
                abi_rel,
                'Missing #[cfg(not(target_arch = "x86_64"))] host module',
            )

    if build is not None:
        has_flag = "UNCHARTED_GPU_BUILD" in build
        has_vendor = "CARGO_CFG_TARGET_VENDOR" in build and '"apple"' in build
        if not (has_flag and has_vendor):
            _add(
                out,
                issue,
                "error",
                build_rel,
                'Must reject UNCHARTED_GPU_BUILD when CARGO_CFG_TARGET_VENDOR == "apple"',
            )


def check_878_ios_staticlib_and_ci(root: Path, out: list[Finding]) -> None:
    """Confirm staticlib crate output and aarch64-apple-ios build/CI wiring."""
    issue = "#878"
    cargo_rel = "crates/runtime/Cargo.toml"
    build_rel = "apple/build_ios.sh"
    ci_rel = ".github/workflows/check.yml"

    cargo = _require_file(out, root, issue, cargo_rel)
    build = _require_file(out, root, issue, build_rel)
    ci = _require_file(out, root, issue, ci_rel)

    if cargo is not None and not re.search(r'["\']staticlib["\']', cargo):
        _add(out, issue, "error", cargo_rel, 'Missing "staticlib" crate-type')
    if build is not None and "aarch64-apple-ios" not in build:
        _add(out, issue, "error", build_rel, "Must target aarch64-apple-ios")
    if ci is not None and "aarch64-apple-ios" not in ci:
        _add(out, issue, "error", ci_rel, "CI must target aarch64-apple-ios")


def check_874_ipa_packaging_and_no_game_data(root: Path, out: list[Finding]) -> None:
    """Verify thin IPA scripts and check_no_game_data.sh gates on both bundles."""
    issue = "#874"
    pkg_rel = "apple/package_ipa.sh"
    exp_rel = "apple/export_ipas.sh"
    tst_rel = "apple/tests/package_ipa_test.sh"
    mac_rel = "packaging/macos/bundle.sh"

    pkg = _require_file(out, root, issue, pkg_rel)
    _require_file(out, root, issue, exp_rel)
    _require_file(out, root, issue, tst_rel)
    mac = _require_file(out, root, issue, mac_rel)

    if pkg is not None:
        check_ios = _read_text(root, "apple/check_ios.sh") or ""
        ipa_guarded = "check_no_game_data.sh" in pkg or (
            "check_ios.sh" in pkg and "check_no_game_data.sh" in check_ios
        )
        if not ipa_guarded:
            _add(
                out,
                issue,
                "error",
                pkg_rel,
                "Must invoke tools/check_no_game_data.sh",
            )

    if mac is not None and "check_no_game_data.sh" not in mac:
        _add(
            out,
            issue,
            "error",
            mac_rel,
            "Must invoke tools/check_no_game_data.sh",
        )


def check_873_sidestore_and_games_json(root: Path, out: list[Finding]) -> None:
    """Verify SideStore metadata files and CI check_games_json.py exemption."""
    issue = "#873"
    for rel in (
        "apple/check_games_json.py",
        "apple/ios/games.json",
        "apple/ios/Info.plist.in",
        "apple/check_ios.sh",
    ):
        _require_file(out, root, issue, rel)
    ci_rel = ".github/workflows/check.yml"
    ci = _require_file(out, root, issue, ci_rel)

    if ci is not None and "./apple/check_games_json.py" not in ci:
        _add(
            out,
            issue,
            "error",
            ci_rel,
            "CI must exempt ./apple/check_games_json.py in Python-runtime check",
        )


def audit_repo(root: Path) -> list[Finding]:
    """Run all Wave 69 Wave 5 checks against the given repository root."""
    resolved = Path(root).resolve()
    findings: list[Finding] = []
    check_847_peers_and_vendor(resolved, findings)
    check_929_apple_vendor_bbcpu(resolved, findings)
    check_928_apple_modulemap_and_abi_header(resolved, findings)
    check_880_non_x86_64_abi_guards(resolved, findings)
    check_878_ios_staticlib_and_ci(resolved, findings)
    check_874_ipa_packaging_and_no_game_data(resolved, findings)
    check_873_sidestore_and_games_json(resolved, findings)
    return findings


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Wave 69 Wave 5 invariants on Uncharted-Universal."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON findings.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning 1 if any error-severity finding is reported."""
    args = _parse_args(argv)
    findings = audit_repo(args.root)
    if args.json:
        print(json.dumps([asdict(item) for item in findings], indent=2))
    else:
        for item in findings:
            print(f"[{item.severity}] {item.issue} {item.path}: {item.message}")
    return 1 if any(item.severity == "error" for item in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
