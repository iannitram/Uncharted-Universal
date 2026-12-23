# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 87-89 recomp build gating (#944, #946, #827), runtime intra-FFI cleanup (#959), and Settings benchmark validation (#943).
# How it fits: Runs standalone or under CI unittest discovery to enforce native Rust deduplication invariants without mutating repository files.
# What to read next: tests/test_wave87_89_recomp_runtime_and_settings_dedup.py and docs/wave87-91-runtime-recomp-autotune-and-codemap-sync.md.
"""Waves 87-89 native Rust deduplication and intra-crate FFI auditor."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Sequence

WAVE = 89
ISSUES: tuple[int, ...] = (944, 946, 827, 959, 943)

_EXTERN_C_NDGI_RE = re.compile(
    r'extern\s+"C"\s*\{[^}]*\bruntime_ndgi_set\b',
    re.DOTALL,
)
_INVITATION_TERM_BODY_RE = re.compile(
    r"\bfn\s+invitation_term\s*\([^)]*\)\s*(?:->\s*[^{]+)?\{([^}]*)\}",
    re.DOTALL,
)


def _add(
    findings: list[dict[str, Any]],
    issue: int,
    rel_path: str,
    code: str,
    message: str,
) -> None:
    findings.append(
        {
            "issue": issue,
            "severity": "error",
            "path": rel_path,
            "code": code,
            "message": message,
        }
    )


def _read_utf8(
    root: Path,
    rel_path: str,
    issue: int,
    findings: list[dict[str, Any]],
) -> str | None:
    target = root / rel_path
    if not target.is_file():
        _add(findings, issue, rel_path, "missing_file", f"missing required file: {rel_path}")
        return None
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, rel_path, "unreadable_file", f"cannot read {rel_path}: {exc}")
        return None
    if not text.strip():
        _add(findings, issue, rel_path, "empty_file", f"file is empty: {rel_path}")
        return None
    return text.replace("\r\n", "\n")


def _check_recomp(root: Path, findings: list[dict[str, Any]]) -> None:
    cargo_rel = "crates/recomp/Cargo.toml"
    cargo_txt = _read_utf8(root, cargo_rel, 944, findings)
    if cargo_txt is not None:
        apple_dep = "[target.'cfg(target_vendor = \"apple\")'.build-dependencies]"
        if apple_dep not in cargo_txt:
            _add(
                findings,
                944,
                cargo_rel,
                "missing_apple_target_build_deps",
                "cc build-dependency must be target-gated to target_vendor = \"apple\"",
            )
        if re.search(r"(?m)^\[build-dependencies\]\s*$", cargo_txt):
            _add(
                findings,
                944,
                cargo_rel,
                "unconditional_build_deps",
                "unconditional [build-dependencies] table must not remain in crates/recomp/Cargo.toml",
            )
        if 'cc = "1"' not in cargo_txt:
            _add(findings, 944, cargo_rel, "missing_cc_dep", 'missing cc = "1" entry')

    api_rel = "crates/recomp/src/api_version.rs"
    api_txt = _read_utf8(root, api_rel, 946, findings)
    if api_txt is not None and "pub const API_VERSION: u32 = 4;" not in api_txt:
        _add(
            findings,
            946,
            api_rel,
            "missing_api_version_const",
            "expected pub const API_VERSION: u32 = 4; in src/api_version.rs",
        )

    build_rel = "crates/recomp/build.rs"
    build_txt = _read_utf8(root, build_rel, 946, findings)
    if build_txt is not None:
        if "api_version" not in build_txt:
            _add(
                findings,
                946,
                build_rel,
                "build_rs_missing_shared_api_version",
                "build.rs must share API_VERSION from src/api_version.rs",
            )
        if "UU_RECOMP_LIB_DIR" in build_txt:
            _add(
                findings,
                946,
                build_rel,
                "dead_uu_recomp_lib_dir",
                "dead UU_RECOMP_LIB_DIR env emission must be removed from build.rs",
            )

    lib_rel = "crates/recomp/src/lib.rs"
    lib_txt = _read_utf8(root, lib_rel, 946, findings)
    if lib_txt is not None:
        if "API_VERSION" not in lib_txt:
            _add(findings, 946, lib_rel, "lib_missing_api_version", "lib.rs must export API_VERSION")
        if "pub mod guard;" not in lib_txt or "#[cfg(unix)]" not in lib_txt:
            _add(
                findings,
                827,
                lib_rel,
                "guard_not_unix_enabled",
                "lib.rs must expose pub mod guard under #[cfg(unix)]",
            )

    main_rel = "crates/recomp/src/main.rs"
    main_txt = _read_utf8(root, main_rel, 946, findings)
    if main_txt is not None:
        if "expand_home(" not in main_txt:
            _add(
                findings,
                946,
                main_rel,
                "main_missing_guard_expand_home",
                "main.rs must reuse guard::expand_home",
            )
        if "fn expand_home_path" in main_txt:
            _add(
                findings,
                946,
                main_rel,
                "duplicate_expand_home_path",
                "duplicate fn expand_home_path must be removed from main.rs",
            )


def _check_runtime_intra_ffi(root: Path, findings: list[dict[str, Any]]) -> None:
    hooks_rel = "crates/runtime/src/pad/hooks.rs"
    hooks_txt = _read_utf8(root, hooks_rel, 959, findings)
    if hooks_txt is not None:
        if "crate::fiber::runtime_ndgi_set" not in hooks_txt:
            _add(
                findings,
                959,
                hooks_rel,
                "missing_direct_fiber_ndgi_call",
                "pad/hooks.rs must call crate::fiber::runtime_ndgi_set directly",
            )
        if _EXTERN_C_NDGI_RE.search(hooks_txt):
            _add(
                findings,
                959,
                hooks_rel,
                "intra_ffi_extern_c_ndgi",
                "pad/hooks.rs must not declare runtime_ndgi_set in an extern \"C\" block",
            )

    svc_rel = "crates/runtime/src/services.rs"
    svc_txt = _read_utf8(root, svc_rel, 959, findings)
    if svc_txt is not None:
        match = _INVITATION_TERM_BODY_RE.search(svc_txt)
        if match is None:
            _add(
                findings,
                959,
                svc_rel,
                "missing_invitation_term",
                "services.rs must define fn invitation_term",
            )
        else:
            body = match.group(1)
            if "dialog_term(" not in body:
                _add(
                    findings,
                    959,
                    svc_rel,
                    "invitation_term_missing_dialog_term",
                    "invitation_term must delegate teardown to dialog_term(INVITATION)",
                )
            if "DIALOGS" in body:
                _add(
                    findings,
                    959,
                    svc_rel,
                    "invitation_term_direct_dialogs_mutation",
                    "invitation_term must not mutate DIALOGS directly",
                )


def _check_settings_autotune(root: Path, findings: list[dict[str, Any]]) -> None:
    set_rel = "app/src/vm/settings.rs"
    set_txt = _read_utf8(root, set_rel, 943, findings)
    if set_txt is not None and "parse_bench_summary" not in set_txt:
        _add(
            findings,
            943,
            set_rel,
            "missing_parse_bench_summary",
            "app/src/vm/settings.rs must validate benchmark JSON via parse_bench_summary",
        )

    test_rel = "app/src/vm/settings/tests.rs"
    test_txt = _read_utf8(root, test_rel, 943, findings)
    if test_txt is not None:
        for token, code in (
            ("benchmarks_match_their_card", "missing_benchmarks_match_test"),
            ("reached_gameplay", "missing_reached_gameplay_rejection_test"),
        ):
            if token not in test_txt:
                _add(
                    findings,
                    943,
                    test_rel,
                    code,
                    f"{test_rel} missing required benchmark validation token: {token}",
                )


def audit_repo(root: Path | str) -> dict[str, Any]:
    repo_root = Path(root)
    findings: list[dict[str, Any]] = []
    _check_recomp(repo_root, findings)
    _check_runtime_intra_ffi(repo_root, findings)
    _check_settings_autotune(repo_root, findings)

    by_issue = {str(i): 0 for i in ISSUES}
    for item in findings:
        key = str(item["issue"])
        if key in by_issue:
            by_issue[key] += 1

    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": len(findings),
        "warning_count": 0,
        "ok": len(findings) == 0,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": findings,
    }


run_audit = audit_repo


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Waves 87-89 recomp, runtime intra-FFI, and Settings benchmark dedup."
    )
    parser.add_argument("pos_root", nargs="?", default=None)
    parser.add_argument("--root", "--repo-root", dest="opt_root", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    ns = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    default_root = Path(__file__).resolve().parents[1]
    target_root = Path(ns.opt_root or ns.pos_root or default_root)
    report = audit_repo(target_root)
    if ns.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"Wave {report['wave']} audit: total={report['total_findings']} clean={report['clean']}"
        )
        for item in report["findings"]:
            print(f"[error] #{item['issue']} {item['path']} ({item['code']}): {item['message']}")
    if ns.strict and not report["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
