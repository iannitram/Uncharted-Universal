# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 73 Wave 2 contracts across Save Relay, recomp, Apple CI, and docs.
# How it fits: Pure stdlib checker invoked locally or in CI with --repo-root/--root, --strict, and --json.
# What to read next: tests/test_wave73_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py for fixtures.

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys

WAVE = 73
TRACK = "wave2-neon"
ISSUES: tuple[int, ...] = (249, 946, 944, 860, 859, 858, 848)

HEX40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
PACKAGE_RE = re.compile(r'^\s*name\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
IOS_JOB_RE = re.compile(r"^\s*ios\s*:", re.MULTILINE)

LOCK_FILES = (
    "packaging/linux/components.lock.json",
    "packaging/macos/components.lock.json",
    "packaging/windows/components.lock.json",
    "apple/ios/components.lock.json",
)
RECOMP_MODULES = (
    "crates/recomp/src/lib.rs",
    "crates/recomp/src/main.rs",
    "crates/recomp/src/pipeline.rs",
    "crates/recomp/src/tools.rs",
    "crates/recomp/src/guard.rs",
    "crates/recomp/src/c_flags.rs",
)


@dataclass(frozen=True)
class Finding:
    issue: str
    severity: str
    path: str
    message: str


def _read_text(root: Path, rel_path: str) -> str | None:
    target = root / rel_path
    return target.read_text(encoding="utf-8", errors="replace") if target.is_file() else None


def _add(out: list[Finding], issue: str, severity: str, path: str, message: str) -> None:
    out.append(Finding(issue=issue, severity=severity, path=path, message=message))


def _check_249_save_relay(root: Path, out: list[Finding]) -> None:
    versions: set[str] = set()
    commits: set[str] = set()
    for rel in LOCK_FILES:
        raw = _read_text(root, rel)
        if raw is None:
            _add(out, "#249", "error", rel, "Missing components.lock.json file.")
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            _add(out, "#249", "error", rel, f"Invalid JSON: {exc.msg}.")
            continue
        relay = data.get("save-relay") if isinstance(data, dict) else None
        if not isinstance(relay, dict):
            _add(out, "#249", "error", rel, "Missing 'save-relay' object entry.")
            continue
        ver, sha = relay.get("version"), relay.get("source_commit")
        if not isinstance(ver, str) or not ver.startswith("v1."):
            _add(out, "#249", "error", rel, "save-relay.version must start with 'v1.'.")
        else:
            versions.add(ver)
        if not isinstance(sha, str) or not HEX40_RE.match(sha):
            _add(out, "#249", "error", rel, "save-relay.source_commit must be 40-hex SHA.")
        else:
            commits.add(sha.lower())
    if len(versions) > 1:
        _add(out, "#249", "info", "packaging/*/components.lock.json", f"save-relay versions differ: {sorted(versions)}.")
    if len(commits) > 1:
        _add(out, "#249", "info", "packaging/*/components.lock.json", f"save-relay commits differ: {len(commits)} distinct.")
    for idx in (1, 2, 3):
        rel = f"packaging/save-relay/uncharted-{idx}.json"
        raw = _read_text(root, rel)
        if raw is None:
            _add(out, "#249", "error", rel, "Missing Save Relay game manifest.")
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            _add(out, "#249", "error", rel, f"Invalid JSON: {exc.msg}.")
            continue
        if not isinstance(data, dict):
            _add(out, "#249", "error", rel, "Manifest root must be a JSON object.")
            continue
        if data.get("format") != 1:
            _add(out, "#249", "error", rel, "Manifest 'format' must equal 1.")
        exp_id, exp_slot = f"uncharted-{idx}", f"SAVEDATA0{idx}"
        if data.get("id") != exp_id:
            _add(out, "#249", "error", rel, f"Manifest 'id' must equal '{exp_id}'.")
        inc = data.get("include")
        if not isinstance(inc, list) or not any(isinstance(x, str) and exp_slot in x for x in inc):
            _add(out, "#249", "error", rel, f"Manifest 'include' must contain '{exp_slot}'.")


def _check_946_recomp_layout(root: Path, out: list[Finding]) -> None:
    cargo = "crates/recomp/Cargo.toml"
    text = _read_text(root, cargo)
    match = PACKAGE_RE.search(text) if text is not None else None
    if text is None:
        _add(out, "#946", "error", cargo, "Missing crates/recomp/Cargo.toml.")
    elif not match or match.group(1) != "uncharted_recomp":
        _add(out, "#946", "error", cargo, "Package name must be 'uncharted_recomp'.")
    for rel in RECOMP_MODULES:
        mod = _read_text(root, rel)
        if mod is None:
            _add(out, "#946", "error", rel, "Missing required recomp source module.")
        elif not mod.strip():
            _add(out, "#946", "error", rel, "Recomp source module is empty.")


def _check_944_recomp_build_gate(root: Path, out: list[Finding]) -> None:
    rel = "crates/recomp/build.rs"
    text = _read_text(root, rel)
    if text is None or not text.strip():
        _add(out, "#944", "error", rel, "Missing or empty crates/recomp/build.rs.")
        return
    ok_vendor = "CARGO_CFG_TARGET_VENDOR" in text
    ok_apple = '"apple"' in text or "'apple'" in text
    ok_arm64 = '"aarch64"' in text or "'aarch64'" in text
    if not (ok_vendor and ok_apple and ok_arm64):
        _add(out, "#944", "error", rel, "build.rs must gate vendored C on CARGO_CFG_TARGET_VENDOR ('apple') and 'aarch64'.")
    if "apple/vendor" not in text:
        _add(out, "#944", "info", rel, "build.rs does not explicitly reference 'apple/vendor'.")


def _check_860_apple_nojit(root: Path, out: list[Finding]) -> None:
    runner = "tests/apple_nojit/run.sh"
    rtext = _read_text(root, runner)
    if rtext is None:
        _add(out, "#860", "error", runner, "Missing tests/apple_nojit/run.sh.")
    else:
        if "SPDX-License-Identifier: GPL-2.0-only" not in rtext:
            _add(out, "#860", "error", runner, "Runner must carry GPL-2.0-only SPDX header.")
        if not ("bbcpu" in rtext and ("BB_JIT" in rtext or "BB_NO_JIT" in rtext)):
            _add(out, "#860", "error", runner, "Runner must exercise bbcpu with BB_JIT or BB_NO_JIT.")
    ci = ".github/workflows/check.yml"
    ctext = _read_text(root, ci)
    if ctext is None:
        _add(out, "#860", "error", ci, "Missing .github/workflows/check.yml.")
    else:
        if "apple-nojit-synthetic" not in ctext:
            _add(out, "#860", "error", ci, "check.yml must define 'apple-nojit-synthetic'.")
        if "tests/apple_nojit/run.sh" not in ctext:
            _add(out, "#860", "error", ci, "check.yml must invoke tests/apple_nojit/run.sh.")


def _check_859_apple_ci_and_licenses(root: Path, out: list[Finding]) -> None:
    bundle = "packaging/macos/bundle.sh"
    btext = _read_text(root, bundle)
    if btext is None:
        _add(out, "#859", "error", bundle, "Missing packaging/macos/bundle.sh.")
    else:
        if "rust_licences.py" not in btext:
            _add(out, "#859", "error", bundle, "bundle.sh must include rust_licences.py output.")
        relay_py = _read_text(root, "packaging/macos/bundle_relay.py")
        common_py = _read_text(root, "packaging/save_relay_common.py")
        relay_ok = (
            relay_py is None
            or "save-relay-LICENSE.txt" in relay_py
            or (
                "stage_support_files" in relay_py
                and (common_py is None or "save-relay-LICENSE.txt" in common_py)
            )
        )
        has_relay_lic = "save-relay-LICENSE.txt" in btext or (
            "bundle_relay.py" in btext and relay_ok
        )
        if not has_relay_lic:
            _add(out, "#859", "error", bundle, "bundle.sh must bundle save-relay-LICENSE.txt.")
    ci = ".github/workflows/check.yml"
    ctext = _read_text(root, ci)
    if ctext is None:
        _add(out, "#859", "error", ci, "Missing .github/workflows/check.yml.")
    else:
        if not IOS_JOB_RE.search(ctext):
            _add(out, "#859", "error", ci, "check.yml must define an 'ios' job.")
        if "aarch64-apple-ios" not in ctext:
            _add(out, "#859", "error", ci, "check.yml must build for 'aarch64-apple-ios'.")
        if "uncharted_runtime" not in ctext:
            _add(out, "#859", "error", ci, "check.yml ios job must reference 'uncharted_runtime'.")


def _check_858_ios_relay_host(root: Path, out: list[Finding]) -> None:
    for rel in (
        "apple/ios/App/RelayHost.swift",
        "apple/ios/games.json",
        "apple/tests/relay_host_test.sh",
    ):
        text = _read_text(root, rel)
        if text is None or not text.strip():
            _add(out, "#858", "error", rel, "Missing or empty required iOS Relay host file.")


def _check_848_docs_and_retired_paths(root: Path, out: list[Finding]) -> None:
    for rel in ("PIPELINE.md", "docs/README.md"):
        text = _read_text(root, rel)
        if text is None:
            _add(out, "#848", "error", rel, "Missing required documentation file.")
            continue
        if "SPEC.md" not in text:
            _add(out, "#848", "error", rel, f"{rel} must reference SPEC.md.")
        if "ROADMAP.md" not in text:
            _add(out, "#848", "error", rel, f"{rel} must reference ROADMAP.md.")
    if (root / "run.py").exists():
        _add(out, "#848", "error", "run.py", "Retired root run.py must not exist.")
    if (root / "launcher").exists():
        _add(out, "#848", "error", "launcher", "Retired root launcher/ must not exist.")


def audit_repo(root: Path) -> list[Finding]:
    repo_root = Path(root)
    out: list[Finding] = []
    _check_249_save_relay(repo_root, out)
    _check_946_recomp_layout(repo_root, out)
    _check_944_recomp_build_gate(repo_root, out)
    _check_860_apple_nojit(repo_root, out)
    _check_859_apple_ci_and_licenses(repo_root, out)
    _check_858_ios_relay_host(repo_root, out)
    _check_848_docs_and_retired_paths(repo_root, out)
    return out


def run_audit(root: Path) -> dict[str, object]:
    repo_root = Path(root)
    findings = audit_repo(repo_root)
    errors = [f"{f.issue} {f.path}: {f.message}" for f in findings if f.severity == "error"]
    warnings = [f"{f.issue} {f.path}: {f.message}" for f in findings if f.severity == "warn"]
    checks = []
    for num in ISSUES:
        sub = [f for f in findings if f.issue == f"#{num}"]
        sub_err = [f"{f.path}: {f.message}" for f in sub if f.severity == "error"]
        checks.append({
            "issue": num,
            "status": "ok" if not sub_err else "failed",
            "errors": sub_err,
            "warnings": [f"{f.path}: {f.message}" for f in sub if f.severity == "warn"],
            "notes": [f"{f.path}: {f.message}" for f in sub if f.severity == "info"],
        })
    clean = not errors and not warnings
    return {
        "wave": WAVE, "track": TRACK, "issues": list(ISSUES), "repo_root": str(repo_root),
        "clean": clean, "ok": clean, "error_count": len(errors), "warning_count": len(warnings),
        "errors": errors, "warnings": warnings, "checks": checks,
        "findings": [asdict(item) for item in findings],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave 73 Wave 2 repository auditor.")
    ap.add_argument("--repo-root", "--root", dest="repo_root", type=Path, default=Path("."))
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = run_audit(args.repo_root.resolve())
    if args.json:
        sys.stdout.write(json.dumps(rep, indent=2) + "\n")
    else:
        for item in rep["findings"]:
            sys.stdout.write(f"[{item['severity']}] {item['issue']} {item['path']}: {item['message']}\n")
        sys.stdout.write(f"Summary: clean={rep['clean']} errors={rep['error_count']} warnings={rep['warning_count']}\n")
    return 1 if int(rep["error_count"]) > 0 or (args.strict and int(rep["warning_count"]) > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
