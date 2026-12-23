# Teaching guide — What it does: Audits runtime ERRNO TLS consolidation, `// SAFETY:` comments on `pad/` unsafe blocks, `std::os::*` portability boundaries, and stale deleted-script / C / `src/probe.c` references.
# How it fits: Pure Python 3 stdlib Wave 51 (Train 21, Wave 2) checker covering issues #953, #830, #829, #827, and #824 under GPL-2.0-only.
# What to read next: docs/runtime-errno-safety-and-portability-plan.md and tests/test_wave51_runtime_errno_safety_and_portability.py.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
WAVE = 51
ISSUES = [953, 830, 829, 827, 824]

_UNSAFE_BLOCK_RE = re.compile(r"\bunsafe\s*\{")
_FREEBSD_MAPPING_RE = re.compile(
    r"0x8002_?0000|\bmod\s+errno\b|\bfn\s+from_host_code\b|\bfn\s+guest_errno\b"
)
_SHARED_ERRNO_RE = re.compile(r"\bcrate::errno\b")
_STALE_REF_RE = re.compile(
    r"\b(?:run\.py|scripts/trophies\.py|scripts/mods\.py|compat_win\.c|runtime_thread\.c)\b"
)
_HISTORICAL_QUALIFIER_RE = re.compile(
    r"\b(?:deleted|removed|retired|historical|former|legacy)\b", re.IGNORECASE
)
_PORTABILITY_EXCEPTION_RE = re.compile(
    r"//\s*(?:Apple-only|std::os portability exception)", re.IGNORECASE
)


def find_undocumented_unsafe_blocks(text: str) -> list[int]:
    """Return 1-indexed line numbers of `unsafe {` blocks lacking `// SAFETY:` nearby."""
    lines = text.splitlines()
    undocumented: list[int] = []
    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("//"):
            continue
        if not _UNSAFE_BLOCK_RE.search(line):
            continue
        if "// SAFETY:" in line:
            continue
        cursor = idx - 1
        documented = False
        while cursor >= 0:
            candidate = lines[cursor].strip()
            if not candidate:
                cursor -= 1
                continue
            if candidate.startswith("//"):
                if "// SAFETY:" in candidate:
                    documented = True
                    break
                cursor -= 1
                continue
            if candidate.startswith("#["):
                cursor -= 1
                continue
            break
        if documented:
            continue
        undocumented.append(idx + 1)
    return undocumented


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _make_check(
    check_id: str,
    issues: list[int],
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issues": issues,
        "status": "fail" if findings else "pass",
        "findings": findings,
    }


def _check_split_errno_tls_and_freebsd_mapping(root: Path) -> dict[str, Any]:
    rels = [
        "crates/runtime/src/kernel.rs",
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/guest.rs",
        "crates/runtime/src/sync.rs",
    ]
    missing = [rel for rel in rels if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_runtime_errno_targets_953",
                "message": f"Missing runtime errno target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("split_errno_tls_and_freebsd_mapping_953", [953], findings)

    kernel_text = _read_text(root / "crates/runtime/src/kernel.rs")
    file_text = _read_text(root / "crates/runtime/src/file.rs")
    guest_text = _read_text(root / "crates/runtime/src/file/guest.rs")
    sync_text = _read_text(root / "crates/runtime/src/sync.rs")

    defines_guest_tls = bool(
        re.search(r"\bthread_local!\s*\{[^}]*\bERRNO\b", guest_text, re.DOTALL)
    ) or bool(re.search(r"\bfn\s+runtime_errno\s*\(", guest_text))
    uses_shared_slot = bool(
        re.search(r"\b(?:kernel::errno_slot|crate::errno)\b", guest_text)
    )
    if defines_guest_tls and not uses_shared_slot:
        findings.append(
            {
                "code": "split_file_guest_errno_tls_953",
                "message": (
                    "crates/runtime/src/file/guest.rs defines its own ERRNO TLS or "
                    "runtime_errno() instead of delegating to kernel::errno_slot or crate::errno."
                ),
                "files": ["crates/runtime/src/file/guest.rs"],
            }
        )

    if (
        _FREEBSD_MAPPING_RE.search(kernel_text)
        and _FREEBSD_MAPPING_RE.search(file_text)
        and _FREEBSD_MAPPING_RE.search(sync_text)
        and not (
            _SHARED_ERRNO_RE.search(kernel_text)
            and _SHARED_ERRNO_RE.search(file_text)
            and _SHARED_ERRNO_RE.search(sync_text)
        )
    ):
        findings.append(
            {
                "code": "triplicated_freebsd_errno_tables_953",
                "message": (
                    "FreeBSD errno / 0x8002_0000 mapping appears independently in "
                    "kernel.rs, file.rs, and sync.rs without delegating to crate::errno."
                ),
                "files": [
                    "crates/runtime/src/kernel.rs",
                    "crates/runtime/src/file.rs",
                    "crates/runtime/src/sync.rs",
                ],
            }
        )

    return _make_check("split_errno_tls_and_freebsd_mapping_953", [953], findings)


def _check_pad_unsafe_blocks_safety_comments(root: Path) -> dict[str, Any]:
    hooks_rel = "crates/runtime/src/pad/hooks.rs"
    u2sniper_rel = "crates/runtime/src/pad/u2sniper.rs"
    missing = [rel for rel in (hooks_rel, u2sniper_rel) if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_pad_safety_targets_829",
                "message": f"Missing pad safety target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("pad_unsafe_blocks_safety_comments_829", [829], findings)

    hooks_lines = find_undocumented_unsafe_blocks(_read_text(root / hooks_rel))
    if hooks_lines:
        findings.append(
            {
                "code": "undocumented_unsafe_in_pad_hooks_829",
                "message": f"Undocumented unsafe block(s) in {hooks_rel} at lines {hooks_lines}.",
                "files": [hooks_rel],
                "lines": hooks_lines,
            }
        )

    u2sniper_lines = find_undocumented_unsafe_blocks(_read_text(root / u2sniper_rel))
    if u2sniper_lines:
        findings.append(
            {
                "code": "undocumented_unsafe_in_pad_u2sniper_829",
                "message": (
                    f"Undocumented unsafe block(s) in {u2sniper_rel} at lines {u2sniper_lines}."
                ),
                "files": [u2sniper_rel],
                "lines": u2sniper_lines,
            }
        )

    return _make_check("pad_unsafe_blocks_safety_comments_829", [829], findings)


def _check_std_os_portability_boundary(root: Path) -> dict[str, Any]:
    file_rel = "crates/runtime/src/file.rs"
    trophy_rel = "crates/runtime/src/trophy.rs"
    guard_rel = "crates/recomp/src/guard.rs"
    missing = [rel for rel in (file_rel, trophy_rel, guard_rel) if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_std_os_targets_827",
                "message": f"Missing std::os target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("std_os_portability_boundary_827", [827], findings)

    offenders: list[str] = []
    for rel in (file_rel, trophy_rel):
        if "std::os::" in _read_text(root / rel):
            offenders.append(rel)
    if offenders:
        findings.append(
            {
                "code": "unrouted_std_os_in_runtime_file_or_trophy_827",
                "message": f"Direct std::os:: usage found in {', '.join(offenders)}.",
                "files": offenders,
            }
        )

    guard_text = _read_text(root / guard_rel)
    if "std::os::" in guard_text and not _PORTABILITY_EXCEPTION_RE.search(guard_text):
        findings.append(
            {
                "code": "undocumented_recomp_guard_std_os_827",
                "message": (
                    f"{guard_rel} uses std::os:: without an explicit "
                    "`// Apple-only` or `// std::os portability exception` comment."
                ),
                "files": [guard_rel],
            }
        )

    return _make_check("std_os_portability_boundary_827", [827], findings)


def _check_stale_script_c_and_probe_loader_refs(root: Path) -> dict[str, Any]:
    runtime_rels = [
        "crates/runtime/src/trophy.rs",
        "crates/runtime/src/services.rs",
        "crates/runtime/src/display.rs",
    ]
    core_rels = [
        "crates/core/src/patches.rs",
        "crates/core/src/link.rs",
    ]
    all_rels = runtime_rels + core_rels
    missing = [rel for rel in all_rels if not (root / rel).is_file()]
    findings: list[dict[str, Any]] = []
    if missing:
        findings.append(
            {
                "code": "missing_docstring_targets_830_824",
                "message": f"Missing docstring target files: {', '.join(missing)}",
                "files": missing,
            }
        )
        return _make_check("stale_script_c_and_probe_loader_refs_830_824", [830, 824], findings)

    stale_hits: list[str] = []
    for rel in runtime_rels:
        for lineno, line in enumerate(_read_text(root / rel).splitlines(), start=1):
            if _STALE_REF_RE.search(line) and not _HISTORICAL_QUALIFIER_RE.search(line):
                stale_hits.append(f"{rel}:{lineno}")
    if stale_hits:
        findings.append(
            {
                "code": "stale_deleted_script_or_c_ref_in_runtime_830",
                "message": (
                    "Runtime file(s) cite deleted script/C names without a historical qualifier: "
                    + ", ".join(stale_hits)
                ),
                "files": stale_hits,
            }
        )

    loader_omissions: list[str] = []
    for rel in core_rels:
        text = _read_text(root / rel)
        if "src/probe.c" in text and not (
            "crates/runtime" in text or "runtime::loader" in text
        ):
            loader_omissions.append(rel)
    if loader_omissions:
        findings.append(
            {
                "code": "core_patches_or_link_omits_runtime_loader_824",
                "message": (
                    "Core file(s) mention src/probe.c without citing crates/runtime or "
                    f"runtime::loader: {', '.join(loader_omissions)}"
                ),
                "files": loader_omissions,
            }
        )

    return _make_check("stale_script_c_and_probe_loader_refs_830_824", [830, 824], findings)


def audit(root: Path) -> dict[str, Any]:
    checks = [
        _check_split_errno_tls_and_freebsd_mapping(root),
        _check_pad_unsafe_blocks_safety_comments(root),
        _check_std_os_portability_boundary(root),
        _check_stale_script_c_and_probe_loader_refs(root),
    ]
    finding_count = sum(len(check["findings"]) for check in checks)
    return {
        "schema_version": SCHEMA_VERSION,
        "wave": WAVE,
        "issues": list(ISSUES),
        "root": str(root),
        "finding_count": finding_count,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Audit runtime ERRNO TLS consolidation, pad unsafe // SAFETY: comments, "
            "std::os::* boundaries, and stale script/C/probe references."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root to inspect.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any finding is reported.",
    )
    args = parser.parse_args(argv)
    report = audit(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Wave {report['wave']} audit ({report['issues']}): "
            f"{report['finding_count']} finding(s)"
        )
        for check in report["checks"]:
            print(f"  [{check['status'].upper()}] {check['id']}")
            for finding in check["findings"]:
                print(f"    - {finding['code']}: {finding['message']}")
    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
