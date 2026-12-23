# Teaching guide — What it does: Audits post-Wave-30 runtime cbindgen header parity, cross-arch cfg/allocator safety, and CI test gates (#952, #880, #878, #913, #859).
# How it fits: Complements docs/post-wave30-runtime-cbindgen-and-ci-plan.md inside Wave Train 20 (Wave 50) using pure Python 3 stdlib checks.
# What to read next: tests/test_wave50_post_wave30_runtime_and_cbindgen.py and docs/post-wave30-runtime-cbindgen-and-ci-plan.md.
"""Post-Wave-30 runtime, cbindgen header parity, and CI test-gate auditor."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 50
ISSUES = [952, 880, 878, 913, 859]


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _has_cbindgen_ignore_nearby(text: str, match_start: int) -> bool:
    """Return True if a cbindgen:ignore marker appears in the preceding 3 lines."""
    prefix = text[:match_start]
    lines = prefix.splitlines()
    window = lines[-3:] if len(lines) >= 3 else lines
    return any("cbindgen:ignore" in line for line in window)


def _check_cbindgen_header_export_parity(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    cbindgen_toml = root / "crates/runtime/cbindgen.toml"
    header_h = root / "crates/runtime/include/uncharted_runtime.h"
    rtc_rs = root / "crates/runtime/src/rtc.rs"
    time_rs = root / "crates/runtime/src/time.rs"

    missing = [
        str(p.relative_to(root))
        for p in (cbindgen_toml, header_h, rtc_rs, time_rs)
        if not p.is_file()
    ]
    if missing:
        findings.append(
            {
                "code": "missing_runtime_cbindgen_inputs",
                "message": "Missing runtime/cbindgen files: " + ", ".join(missing),
            }
        )
        return {
            "id": "cbindgen_header_export_parity",
            "issues": [952, 880, 878],
            "ok": False,
            "findings": findings,
        }

    toml_text = _read_text(cbindgen_toml)
    header_text = _read_text(header_h)
    rtc_text = _read_text(rtc_rs)
    time_text = _read_text(time_rs)

    rtc_match = re.search(r"\bpub\s+const\s+UNIX_EPOCH_TICKS\b", rtc_text)
    if rtc_match:
        ignored = _has_cbindgen_ignore_nearby(rtc_text, rtc_match.start())
        in_toml = "UNIX_EPOCH_TICKS" in toml_text
        in_header = "UNIX_EPOCH_TICKS" in header_text
        if not ignored and not in_toml and not in_header:
            findings.append(
                {
                    "code": "unignored_pub_unix_epoch_ticks_in_rtc",
                    "message": (
                        "crates/runtime/src/rtc.rs exports pub const UNIX_EPOCH_TICKS "
                        "without cbindgen:ignore and it is absent from both cbindgen.toml "
                        "and uncharted_runtime.h."
                    ),
                }
            )

    guest_structs = ("GuestTimespec", "GuestTimeval", "GuestTimezone")
    drifted_structs: list[str] = []
    for name in guest_structs:
        match = re.search(rf"\bpub\s+struct\s+{name}\b", time_text)
        if not match:
            continue
        ignored = _has_cbindgen_ignore_nearby(time_text, match.start())
        in_toml = name in toml_text
        in_header = name in header_text
        if not ignored and not in_toml and not in_header:
            drifted_structs.append(name)

    if drifted_structs:
        findings.append(
            {
                "code": "unignored_pub_guest_time_structs_in_time",
                "message": (
                    "crates/runtime/src/time.rs exports pub struct(s) without "
                    "cbindgen:ignore and absent from cbindgen.toml and "
                    "uncharted_runtime.h: " + ", ".join(drifted_structs)
                ),
            }
        )

    return {
        "id": "cbindgen_header_export_parity",
        "issues": [952, 880, 878],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_cross_arch_runtime_cfg_and_allocator_safety(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    lib_rs = root / "crates/runtime/src/lib.rs"
    file_rs = root / "crates/runtime/src/file.rs"
    image_rs = root / "crates/runtime/src/loader/image.rs"

    missing = [
        str(p.relative_to(root))
        for p in (lib_rs, file_rs, image_rs)
        if not p.is_file()
    ]
    if missing:
        findings.append(
            {
                "code": "missing_runtime_cross_arch_inputs",
                "message": "Missing runtime source files: " + ", ".join(missing),
            }
        )
        return {
            "id": "cross_arch_runtime_cfg_and_allocator_safety",
            "issues": [952, 880, 878],
            "ok": False,
            "findings": findings,
        }

    lib_text = _read_text(lib_rs)
    if re.search(
        r'#\[cfg\(target_arch\s*=\s*"x86_64"\)\]\s*\n\s*pub\s+mod\s+(rtc|time)\s*;',
        lib_text,
    ):
        findings.append(
            {
                "code": "gated_rtc_or_time_mod_in_lib_rs",
                "message": (
                    "crates/runtime/src/lib.rs gates pub mod rtc; or pub mod time; "
                    'behind #[cfg(target_arch = "x86_64")].'
                ),
            }
        )

    file_text = _read_text(file_rs)
    if re.search(r"GuestTimespec\s*\{\s*sec\b", file_text) or re.search(
        r"\.(mtime|ctime)\.sec\b", file_text
    ):
        findings.append(
            {
                "code": "stale_guest_timespec_sec_nsec_in_file_rs",
                "message": (
                    "crates/runtime/src/file.rs still uses legacy GuestTimespec "
                    ".sec field instead of .seconds/.nanoseconds."
                ),
            }
        )

    image_text = _read_text(image_rs)
    alloc_match = re.search(r"\bfn\s+allocate_rw\b", image_text)
    if alloc_match:
        alloc_body = image_text[alloc_match.start() :]
        next_fn = re.search(r"\n\s*(?:pub(?:\([^)]*\))?\s+)?fn\s+", alloc_body[1:])
        if next_fn:
            alloc_body = alloc_body[: next_fn.start() + 1]
        if "if !low.is_null()" in alloc_body:
            has_not_any_fallback = "not(any(" in alloc_body
            has_default_let_low = bool(
                re.search(r"^\s*let\s+(?:mut\s+)?low\b", alloc_body, flags=re.MULTILINE)
            )
            # A cfg-gated `let low` right before `if !low.is_null()` without a
            # `not(any(...))` fallback leaves `low` unbound on other targets.
            has_cfg_low_before = bool(
                re.search(
                    r'#\[cfg\([^\]]*(target_os|windows)[^\]]*\)\]\s*\n\s*let\s+(?:mut\s+)?low\b',
                    alloc_body,
                )
            )
            if has_cfg_low_before and not has_not_any_fallback:
                findings.append(
                    {
                        "code": "unguarded_low_binding_in_loader_image_allocate_rw",
                        "message": (
                            "crates/runtime/src/loader/image.rs::allocate_rw checks "
                            "if !low.is_null() without a #[cfg(not(any(...)))] fallback "
                            "binding for low."
                        ),
                    }
                )
            elif not has_default_let_low and not has_not_any_fallback:
                findings.append(
                    {
                        "code": "unguarded_low_binding_in_loader_image_allocate_rw",
                        "message": (
                            "crates/runtime/src/loader/image.rs::allocate_rw checks "
                            "if !low.is_null() without a fallback binding for low."
                        ),
                    }
                )

    return {
        "id": "cross_arch_runtime_cfg_and_allocator_safety",
        "issues": [952, 880, 878],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def _check_ci_unittest_and_build_test_gates(root: Path) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    build_sh = root / "build.sh"
    if not build_sh.is_file() or "--test" not in _read_text(build_sh):
        findings.append(
            {
                "code": "missing_build_sh_test_gate",
                "message": "build.sh is missing or does not expose a --test gate (#913).",
            }
        )

    no_game_data_sh = root / "tools/check_no_game_data.sh"
    no_game_data_apk = root / "tools/check_apk_no_game_data.py"
    if not no_game_data_sh.is_file() and not no_game_data_apk.is_file():
        findings.append(
            {
                "code": "missing_no_game_data_gate_859",
                "message": (
                    "Neither tools/check_no_game_data.sh nor "
                    "tools/check_apk_no_game_data.py exists (#859)."
                ),
            }
        )

    return {
        "id": "ci_unittest_and_build_test_gates_913_859",
        "issues": [913, 859],
        "ok": len(findings) == 0,
        "findings": findings,
    }


def audit(root: Path) -> dict[str, Any]:
    """Run all post-Wave-30 runtime, cbindgen, and CI test-gate checks."""
    checks = [
        _check_cbindgen_header_export_parity(root),
        _check_cross_arch_runtime_cfg_and_allocator_safety(root),
        _check_ci_unittest_and_build_test_gates(root),
    ]
    finding_count = sum(len(check["findings"]) for check in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "root": str(root),
        "checks": checks,
        "finding_count": finding_count,
        "ok": finding_count == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit post-Wave-30 runtime cbindgen parity, cross-arch cfg safety, and CI test gates."
    )
    parser.add_argument("--root", default=".", help="Repository root to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)

    report = audit(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print(
            f"Wave {report['wave']} post-Wave-30 runtime/cbindgen audit: "
            f"{report['finding_count']} finding(s), ok={report['ok']}"
        )
        for check in report["checks"]:
            status = "OK" if check["ok"] else "FINDINGS"
            print(f"  [{status}] {check['id']}")
            for finding in check["findings"]:
                print(f"    - {finding['code']}: {finding['message']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
