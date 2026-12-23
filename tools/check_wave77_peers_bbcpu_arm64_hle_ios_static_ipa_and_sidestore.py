# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 10 invariants for issues 847, 929, 928, 880, 878, 874, and 873.
# How it fits: Pure stdlib read-only checker exposing audit_repo, run_audit, and CLI main for Wave 77.
# What to read next: tests/test_wave77_peers_bbcpu_arm64_hle_ios_static_ipa_and_sidestore.py

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

WAVE = 77
ISSUES = (847, 929, 928, 880, 878, 874, 873)


def _add(findings: list[dict[str, Any]], issue: int, severity: str, path: str, message: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": path, "message": message})


def _read_text(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], cache: dict[str, str | None], optional: bool = False) -> str | None:
    if rel in cache:
        return cache[rel]
    target = root / rel
    if not target.is_file():
        if not optional:
            _add(findings, issue, "error", rel, f"Missing required file: {rel}")
            cache[rel] = None
        return None
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"Failed to read {rel}: {exc}")
        cache[rel] = None
        return None
    cache[rel] = text
    return text


def _non_empty(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], cache: dict[str, str | None]) -> str | None:
    text = _read_text(root, rel, issue, findings, cache)
    if text is not None and not text.strip():
        _add(findings, issue, "error", rel, f"File is empty: {rel}")
        return None
    return text


def _req(text: str | None, rel: str, issue: int, tokens: tuple[str, ...], findings: list[dict[str, Any]]) -> None:
    if text is None:
        return
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"Missing {tok!r} in {rel}")


def _build_report(findings: list[dict[str, Any]]) -> dict[str, Any]:
    err_n = sum(1 for item in findings if item["severity"] == "error")
    warn_n = sum(1 for item in findings if item["severity"] == "warning")
    by_issue = {str(i): 0 for i in ISSUES}
    for item in findings:
        key = str(item["issue"])
        by_issue[key] = by_issue.get(key, 0) + 1
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": err_n,
        "warning_count": warn_n,
        "ok": err_n == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


def _check_847(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _req(_read_text(root, "PEERS.md", 847, f, c), "PEERS.md", 847, ("shadps4-emu/shadPS4",), f)
    _req(_read_text(root, "gpu/VENDOR.txt", 847, f, c), "gpu/VENDOR.txt", 847, ("shadps4-emu/shadPS4", "Wozzardman/shadp2p"), f)
    _non_empty(root, "tests/test_shader_scalar_64.cpp", 847, f, c)
    _req(_read_text(root, "gpu/CMakeLists.txt", 847, f, c), "gpu/CMakeLists.txt", 847, ("shader-scalar-64-test",), f)


def _check_929(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    for rel in ("crates/recomp/build.rs", "packaging/macos/bundle.sh"):
        _req(_read_text(root, rel, 929, f, c), rel, 929, ("apple/vendor", "bbcpu", "zydis"), f)


def _check_928(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _non_empty(root, "apple/Runtime/module.modulemap", 928, f, c)
    _non_empty(root, "crates/runtime/cbindgen.toml", 928, f, c)


def _check_880(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _req(_read_text(root, "crates/runtime/src/abi.rs", 880, f, c), "crates/runtime/src/abi.rs", 880, ('target_arch = "x86_64"', "pub mod libc;"), f)
    _req(_read_text(root, "crates/runtime/build.rs", 880, f, c), "crates/runtime/build.rs", 880, ("UNCHARTED_GPU_BUILD", "apple"), f)


def _check_878(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    _req(_read_text(root, "crates/runtime/Cargo.toml", 878, f, c), "crates/runtime/Cargo.toml", 878, ('"staticlib"',), f)
    for rel in ("apple/build_ios.sh", ".github/workflows/check.yml"):
        _req(_read_text(root, rel, 878, f, c), rel, 878, ("aarch64-apple-ios",), f)


def _check_874(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    ipa_rel = "apple/package_ipa.sh"
    ipa_text = _non_empty(root, ipa_rel, 874, f, c)
    _non_empty(root, "apple/export_ipas.sh", 874, f, c)
    _non_empty(root, "apple/tests/package_ipa_test.sh", 874, f, c)
    _req(_read_text(root, "packaging/macos/bundle.sh", 874, f, c), "packaging/macos/bundle.sh", 874, ("check_no_game_data.sh",), f)
    if ipa_text is not None and "check_no_game_data.sh" not in ipa_text:
        delegated = False
        if "check_ios.sh" in ipa_text:
            ci = _read_text(root, "apple/check_ios.sh", 874, f, c, optional=True)
            delegated = ci is not None and "check_no_game_data.sh" in ci
        if not delegated:
            _add(f, 874, "error", ipa_rel, f"Expected 'check_no_game_data.sh' in {ipa_rel} or delegated apple/check_ios.sh")


def _check_873(root: Path, f: list[dict[str, Any]], c: dict[str, str | None]) -> None:
    for rel in ("apple/check_games_json.py", "apple/ios/games.json", "apple/ios/Info.plist.in", "apple/check_ios.sh"):
        _non_empty(root, rel, 873, f, c)
    _req(_read_text(root, ".github/workflows/check.yml", 873, f, c), ".github/workflows/check.yml", 873, ("./apple/check_games_json.py",), f)


def audit_repo(root: Path) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    cache: dict[str, str | None] = {}
    for fn in (_check_847, _check_929, _check_928, _check_880, _check_878, _check_874, _check_873):
        fn(repo_root, findings, cache)
    return _build_report(findings)


run_audit = audit_repo


def _format_text(report: dict[str, Any]) -> str:
    lines = [f"Wave {report['wave']} audit: {report['total_findings']} findings ({report['error_count']} errors, {report['warning_count']} warnings)"]
    for item in report["findings"]:
        lines.append(f"[{item['severity'].upper()}] #{item['issue']} {item['path']}: {item['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave 77 Wave 10 invariant auditor")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path("."))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    report = audit_repo(args.root)
    print(json.dumps(report, indent=2) if args.json else _format_text(report))
    return 1 if report["error_count"] > 0 or (args.strict and not report["clean"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
