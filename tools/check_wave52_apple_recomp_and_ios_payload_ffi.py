# Teaching guide — What it does: Audits Wave 4 Apple recomp CLI/build gating, iOS BB_NO_JIT e2e corpus, and Dropbox payload/streaming/OAuth wiring.
# How it fits: Wave Train 22 / Wave 52 / issues #946, #944, #860, #858 / GPL-2.0-only pure-stdlib checker.
# What to read next: docs/wave52-apple-recomp-ios-staging-and-wave64-plan.md and tests/test_wave52_apple_recomp_and_ios_payload_ffi.py.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 52
ISSUES = [946, 944, 860, 858]
CHECKER_ISSUES = ISSUES


def _line_number(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _finding(code: str, file_rel: str, line: int, message: str) -> dict[str, Any]:
    return {
        "code": code,
        "file": file_rel,
        "line": line,
        "message": message,
    }


def _make_check(check_id: str, issue: int, findings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _extract_toml_section(text: str, target_header: str) -> tuple[int, str] | None:
    headers = list(re.finditer(r"(?m)^\[([^\]]+)\]\s*$", text))
    for idx, match in enumerate(headers):
        if match.group(1).strip() == target_header:
            start = match.end()
            end = headers[idx + 1].start() if idx + 1 < len(headers) else len(text)
            return start, text[start:end]
    return None


def check_recomp_cli_single_load_and_game_dir(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    rel = "crates/recomp/src/main.rs"
    text = _read_text(repo_root / rel)
    if text is not None:
        m_dir = re.search(r"DEFAULT_GAME_DIR[^\n]*shadps4 games/CUSA02320", text)
        if m_dir and not ("BB_GAME_DIR" in text and "uses_own_eboot" in text):
            findings.append(
                _finding(
                    "RECOMP_HARDCODED_CUSA_GAME_DIR",
                    rel,
                    _line_number(text, m_dir.start()),
                    "DEFAULT_GAME_DIR hardcodes shadps4 games/CUSA02320 without BB_GAME_DIR and uses_own_eboot resolution.",
                )
            )

        if "load_image(" in text and "recomp_inputs_from_image" not in text:
            m_redundant = re.search(
                r"\brecomp_inputs\s*\(\s*&bytes\s*\)|\bModule::read\s*\(\s*&bytes\s*\)|\bfn\s+sha256_hex\b",
                text,
            )
            if m_redundant:
                findings.append(
                    _finding(
                        "RECOMP_TRIPLE_IMAGE_LOAD",
                        rel,
                        _line_number(text, m_redundant.start()),
                        "Executable image is parsed multiple times or retains unused sha256_hex instead of using single-parse recomp_inputs_from_image.",
                    )
                )

    return _make_check("check_recomp_cli_single_load_and_game_dir", 946, findings)


def check_recomp_non_apple_cc_and_dead_consts(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    cargo_rel = "crates/recomp/Cargo.toml"
    cargo_text = _read_text(repo_root / cargo_rel)
    if cargo_text is not None:
        section = _extract_toml_section(cargo_text, "build-dependencies")
        if section is not None:
            sec_start, sec_body = section
            m_cc = re.search(r"(?m)^\s*cc\s*=", sec_body)
            if m_cc:
                findings.append(
                    _finding(
                        "RECOMP_UNCONDITIONAL_CC_BUILD_DEP",
                        cargo_rel,
                        _line_number(cargo_text, sec_start + m_cc.start()),
                        "cc build-dependency must be gated under [target.'cfg(target_vendor = \"apple\")'.build-dependencies].",
                    )
                )

    build_rel = "crates/recomp/build.rs"
    build_text = _read_text(repo_root / build_rel)
    if build_text is not None:
        m_env = re.search(r"cargo:rustc-env=UU_RECOMP_LIB_DIR=", build_text)
        if m_env:
            findings.append(
                _finding(
                    "RECOMP_DEAD_UU_LIB_DIR_ENV",
                    build_rel,
                    _line_number(build_text, m_env.start()),
                    "Remove dead cargo:rustc-env=UU_RECOMP_LIB_DIR= emission from build.rs.",
                )
            )

    lib_rel = "crates/recomp/src/lib.rs"
    lib_text = _read_text(repo_root / lib_rel)
    if lib_text is not None:
        m_api = re.search(r"(?m)^\s*pub\s+const\s+API_VERSION\s*:\s*u32\s*=\s*4\s*;", lib_text)
        if m_api:
            findings.append(
                _finding(
                    "RECOMP_DUPLICATE_API_VERSION",
                    lib_rel,
                    _line_number(lib_text, m_api.start()),
                    "Remove duplicate unused pub const API_VERSION: u32 = 4 from crates/recomp/src/lib.rs.",
                )
            )

    return _make_check("check_recomp_non_apple_cc_and_dead_consts", 944, findings)


def check_recomp_ios_nojit_e2e_corpus(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    e2e_rel = "crates/recomp/tests/e2e.rs"
    e2e_text = _read_text(repo_root / e2e_rel)
    if e2e_text is not None:
        if not re.search(r"bbcpu_is_tcb_load|\bfs:\s*\[|\bgs:\s*\[|tcb_load|tls_tcb", e2e_text, re.IGNORECASE):
            findings.append(
                _finding(
                    "RECOMP_E2E_MISSING_TLS_TCB_CASE",
                    e2e_rel,
                    1,
                    "crates/recomp/tests/e2e.rs is missing a synthetic TLS/TCB (fs:/gs: / bbcpu_is_tcb_load) execution test.",
                )
            )

        if not re.search(
            r"bbcpu_call.*reentran|reentran.*bbcpu_call|nested.*callback|guest.*host.*guest",
            e2e_text,
            re.IGNORECASE | re.DOTALL,
        ):
            findings.append(
                _finding(
                    "RECOMP_E2E_MISSING_REENTRANT_CALLBACK_CASE",
                    e2e_rel,
                    1,
                    "crates/recomp/tests/e2e.rs is missing a nested guest->host->guest bbcpu_call re-entrant callback test.",
                )
            )

        if not (re.search(r"\bsetjmp\b", e2e_text, re.IGNORECASE) and re.search(r"\blongjmp\b", e2e_text, re.IGNORECASE)):
            findings.append(
                _finding(
                    "RECOMP_E2E_MISSING_SETJMP_LONGJMP_CASE",
                    e2e_rel,
                    1,
                    "crates/recomp/tests/e2e.rs is missing a setjmp/longjmp frame-unwinding test across translated frames.",
                )
            )

    build_rel = "crates/recomp/build.rs"
    build_text = _read_text(repo_root / build_rel)
    if build_text is not None:
        m_sim = re.search(
            r"iphonesimulator[^\n]*(?:skip|return|continue|unsupported|ignore)"
            r"|(?:skip|return|continue|unsupported|ignore)[^\n]*iphonesimulator",
            build_text,
            re.IGNORECASE,
        )
        if m_sim:
            findings.append(
                _finding(
                    "RECOMP_BUILD_SKIPS_IPHONESIMULATOR_NOJIT",
                    build_rel,
                    _line_number(build_text, m_sim.start()),
                    "crates/recomp/build.rs skips iphonesimulator BB_NO_JIT static archive builds.",
                )
            )

    return _make_check("check_recomp_ios_nojit_e2e_corpus", 860, findings)


def check_ios_dropbox_staging_streaming_and_oauth(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    for relay_rel in ("apple/ios/RelayHost.swift", "apple/shared/RelayHost.swift"):
        relay_text = _read_text(repo_root / relay_rel)
        if relay_text is not None:
            m_append = re.search(r"transfer\.body\.append\s*\(\s*data\s*\)", relay_text)
            if m_append:
                findings.append(
                    _finding(
                        "RELAY_HOST_IN_MEMORY_BODY_APPEND",
                        relay_rel,
                        _line_number(relay_text, m_append.start()),
                        "RelayHost.swift buffers payload bytes in memory via transfer.body.append(data); stream to disk with FileHandle.",
                    )
                )

    header_rel = "save-relay/include/save_relay.h"
    header_text = _read_text(repo_root / header_rel)
    if header_text is not None:
        if not re.search(r"save_relay_download|resumable|file_path", header_text, re.IGNORECASE):
            findings.append(
                _finding(
                    "SAVE_RELAY_HEADER_MISSING_RESUMABLE_DOWNLOAD_FFI",
                    header_rel,
                    1,
                    "save_relay.h is missing a resumable/streaming HTTP range-download C FFI entry point.",
                )
            )

    plist_rel = "apple/ios/Info.plist.in"
    plist_text = _read_text(repo_root / plist_rel)
    if plist_text is not None:
        if "CFBundleURLTypes" not in plist_text or "CFBundleURLSchemes" not in plist_text:
            findings.append(
                _finding(
                    "IOS_PLIST_MISSING_OAUTH_URL_TYPES",
                    plist_rel,
                    1,
                    "apple/ios/Info.plist.in is missing CFBundleURLTypes/CFBundleURLSchemes for OAuth callback scheme.",
                )
            )

    scene_rel = "apple/ios/SceneDelegate.swift"
    scene_text = _read_text(repo_root / scene_rel)
    if scene_text is not None:
        if "openURLContexts" not in scene_text:
            findings.append(
                _finding(
                    "IOS_SCENEDELEGATE_MISSING_OPEN_URL_CONTEXTS",
                    scene_rel,
                    1,
                    "apple/ios/SceneDelegate.swift is missing scene(_:openURLContexts:) for PKCE OAuth callback forwarding.",
                )
            )

    return _make_check("check_ios_dropbox_staging_streaming_and_oauth", 858, findings)


def audit_repo(repo_root: Path) -> dict[str, Any]:
    root = Path(repo_root)
    checks = [
        check_recomp_cli_single_load_and_game_dir(root),
        check_recomp_non_apple_cc_and_dead_consts(root),
        check_recomp_ios_nojit_e2e_corpus(root),
        check_ios_dropbox_staging_streaming_and_oauth(root),
    ]
    finding_count = sum(len(c["findings"]) for c in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": finding_count == 0,
        "finding_count": finding_count,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Wave 4 Apple recomp CLI/build gating, iOS BB_NO_JIT corpus, and Dropbox payload/OAuth wiring."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to the repository root to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit_repo(args.repo_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[Wave {WAVE}] {status} — {report['finding_count']} finding(s) across {len(report['checks'])} checks")
        for check in report["checks"]:
            for item in check["findings"]:
                print(f"  - [{item['code']}] {item['file']}:{item['line']} {item['message']}")

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
