# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 77 (Wave 7) invariants for save-relay pins, recomp layout, Apple no-JIT CI, macOS/iOS bundling, and doc hygiene.
# How it fits: Runs as a read-only CLI checker in CI or locally, emitting a shared JSON/text report contract across 7 tracked issues.
# What to read next: tests/test_wave77_m18_relay_recomp_nojit_apple_ci_dropbox_and_docs.py and docs/wave77-m18-relay-apple-recomp-safety-stage317e-and-win32-plan.md.
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

WAVE = 77
ISSUES: tuple[int, ...] = (249, 946, 944, 860, 859, 858, 848)

LOCKFILES: tuple[str, ...] = (
    "packaging/linux/components.lock.json",
    "packaging/macos/components.lock.json",
    "packaging/windows/components.lock.json",
    "apple/ios/components.lock.json",
)
RECOMP_MODULES: tuple[str, ...] = (
    "crates/recomp/src/lib.rs",
    "crates/recomp/src/main.rs",
    "crates/recomp/src/pipeline.rs",
    "crates/recomp/src/tools.rs",
    "crates/recomp/src/guard.rs",
    "crates/recomp/src/c_flags.rs",
)
RELAY_LICENSE_CANDIDATES: tuple[str, ...] = (
    "packaging/macos/bundle.sh",
    "packaging/macos/bundle_relay.py",
    "packaging/save_relay_common.py",
)
ISSUE_858_FILES: tuple[str, ...] = (
    "apple/ios/App/RelayHost.swift",
    "apple/ios/games.json",
    "apple/tests/relay_host_test.sh",
)


def _add(findings: list[dict[str, Any]], issue: int, severity: str, rel_path: str, msg: str) -> None:
    findings.append({"issue": issue, "severity": severity, "path": rel_path, "message": msg})


def _read_text(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], required: bool = True) -> str | None:
    p = root / rel
    if not p.exists():
        if required:
            _add(findings, issue, "error", rel, "missing required file")
        return None
    if not p.is_file():
        _add(findings, issue, "error", rel, "expected a regular file")
        return None
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"failed to read file: {exc}")
        return None


def _require_nonempty(root: Path, rel: str, issue: int, findings: list[dict[str, Any]]) -> str | None:
    text = _read_text(root, rel, issue, findings)
    if text is not None and not text.strip():
        _add(findings, issue, "error", rel, "file must be non-empty")
        return None
    return text


def _require_tokens(text: str | None, rel: str, issue: int, tokens: tuple[str, ...], findings: list[dict[str, Any]]) -> None:
    if text is None:
        return
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"missing required token: {tok}")


def _check_249(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel in LOCKFILES:
        text = _read_text(root, rel, 249, findings)
        if text is None:
            continue
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            _add(findings, 249, "error", rel, f"invalid JSON: {exc}")
            continue
        _require_tokens(text, rel, 249, ("save-relay", "v1.0.0-rc.3"), findings)
    for idx in (1, 2, 3):
        rel = f"packaging/save-relay/uncharted-{idx}.json"
        text = _read_text(root, rel, 249, findings)
        if text is None:
            continue
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            _add(findings, 249, "error", rel, f"invalid JSON: {exc}")
            continue
        _require_tokens(text, rel, 249, (f"SAVEDATA0{idx}",), findings)


def _check_946(root: Path, findings: list[dict[str, Any]]) -> None:
    rel = "crates/recomp/Cargo.toml"
    _require_tokens(_read_text(root, rel, 946, findings), rel, 946, ('name = "uncharted_recomp"',), findings)
    for mod in RECOMP_MODULES:
        _require_nonempty(root, mod, 946, findings)


def _check_944(root: Path, findings: list[dict[str, Any]]) -> None:
    rel = "crates/recomp/build.rs"
    _require_tokens(_read_text(root, rel, 944, findings), rel, 944, ("CARGO_CFG_TARGET_VENDOR", "apple", "aarch64"), findings)


def _check_860(root: Path, findings: list[dict[str, Any]]) -> None:
    run_rel = "tests/apple_nojit/run.sh"
    _require_tokens(_read_text(root, run_rel, 860, findings), run_rel, 860, ("GPL-2.0-only", "bbcpu"), findings)
    ci_rel = ".github/workflows/check.yml"
    _require_tokens(_read_text(root, ci_rel, 860, findings), ci_rel, 860, ("apple-nojit-synthetic", "tests/apple_nojit/run.sh"), findings)


def _check_859(root: Path, findings: list[dict[str, Any]]) -> None:
    b_rel = "packaging/macos/bundle.sh"
    b_txt = _read_text(root, b_rel, 859, findings)
    _require_tokens(b_txt, b_rel, 859, ("rust_licences.py", "bundle_relay.py"), findings)
    texts = [b_txt] if b_txt is not None else []
    for opt in RELAY_LICENSE_CANDIDATES[1:]:
        ot = _read_text(root, opt, 859, findings, required=False)
        if ot is not None:
            texts.append(ot)
    if not any("save-relay-LICENSE.txt" in t for t in texts):
        _add(findings, 859, "error", b_rel, "missing save-relay-LICENSE.txt reference across bundle scripts")
    ci_rel = ".github/workflows/check.yml"
    _require_tokens(_read_text(root, ci_rel, 859, findings), ci_rel, 859, ("aarch64-apple-ios", "uncharted_runtime"), findings)


def _check_858(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel in ISSUE_858_FILES:
        _require_nonempty(root, rel, 858, findings)


def _check_848(root: Path, findings: list[dict[str, Any]]) -> None:
    for rel in ("PIPELINE.md", "docs/README.md"):
        _require_tokens(_read_text(root, rel, 848, findings), rel, 848, ("SPEC.md", "ROADMAP.md"), findings)
    for rel in ("run.py", "launcher"):
        if (root / rel).exists():
            _add(findings, 848, "error", rel, "retired path must not exist")


def audit_repo(root: Path) -> dict[str, Any]:
    r = Path(root)
    findings: list[dict[str, Any]] = []
    for fn in (_check_249, _check_946, _check_944, _check_860, _check_859, _check_858, _check_848):
        fn(r, findings)
    err_n = sum(1 for f in findings if f["severity"] == "error")
    warn_n = sum(1 for f in findings if f["severity"] == "warning")
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": err_n,
        "warning_count": warn_n,
        "ok": err_n == 0,
        "clean": len(findings) == 0,
        "by_issue": {str(i): sum(1 for f in findings if f["issue"] == i) for i in ISSUES},
        "findings": findings,
    }


run_audit = audit_repo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit Wave 77 (Wave 7) invariants.")
    ap.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path("."))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    report = audit_repo(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Wave {report['wave']} audit: {'OK' if report['ok'] else 'FAIL'} ({report['error_count']} errors, {report['warning_count']} warnings)")
        for f in report["findings"]:
            print(f"  [#{f['issue']}][{f['severity']}] {f['path']}: {f['message']}")
    return 1 if report["error_count"] > 0 or (args.strict and not report["clean"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
