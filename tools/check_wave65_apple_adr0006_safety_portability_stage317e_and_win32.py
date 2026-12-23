# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ISSUES: tuple[int, ...] = (834, 829, 827, 619, 877, 911, 639)


@dataclass(frozen=True)
class Finding:
    issue: int
    severity: str
    file: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "issue": self.issue,
            "severity": self.severity,
            "file": self.file,
            "message": self.message,
        }


def _read(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _add(
    findings: list[Finding],
    issue: int,
    rel: str,
    message: str,
    severity: str = "error",
) -> None:
    findings.append(Finding(issue=issue, severity=severity, file=rel, message=message))


def _first_existing(root: Path, candidates: tuple[str, ...]) -> tuple[str | None, str | None]:
    for rel in candidates:
        text = _read(root, rel)
        if text is not None:
            return rel, text
    return None, None


def _has_safety_comment(lines: list[str], idx: int) -> bool:
    start = max(0, idx - 3)
    end = min(len(lines), idx + 4)
    return any("// SAFETY:" in lines[i] for i in range(start, end))


def check_issue_834(root: Path) -> list[Finding]:
    """docs/apple/*, ADR 0006, and PEERS.md Route A (lumen-emu), SideStore, and macgametest alignment."""
    findings: list[Finding] = []
    feas_rel = "docs/apple/feasibility-211.md"
    feas = _read(root, feas_rel)
    if feas is None:
        _add(findings, 834, feas_rel, f"Missing {feas_rel}.")
    else:
        stale_claims = (
            "Install is by the owner's own provisioning (Xcode signing over a cable)",
            "The synthetic Metal probe was not executed in this run",
            "The Metal renderer is vendored shadPS4 code",
        )
        for claim in stale_claims:
            if claim in feas and "superseded" not in feas.lower():
                _add(
                    findings,
                    834,
                    feas_rel,
                    f"Unmarked stale claim in feasibility-211.md: '{claim}'.",
                )
        for marker in ("ADR 0006", "SideStore", "lumen-emu", "tests/apple_metal/"):
            if marker not in feas:
                _add(
                    findings,
                    834,
                    feas_rel,
                    f"feasibility-211.md must reference {marker}.",
                )

    for rel in ("docs/apple/peer-findings-2026-11.md", "docs/apple/metal-peers.md"):
        text = _read(root, rel)
        if text is None:
            _add(findings, 834, rel, f"Missing {rel}.")
            continue
        if "macgametest/nathan-drake-collection-macos" not in text:
            _add(
                findings,
                834,
                rel,
                f"{rel} must reference macgametest/nathan-drake-collection-macos.",
            )
        if "PEERS.md" not in text:
            _add(findings, 834, rel, f"{rel} must cross-link PEERS.md.")

    for rel in ("docs/apple/metal-peers.md", "docs/apple/metal-renderer-inventory.md"):
        text = _read(root, rel)
        if text is None:
            if rel == "docs/apple/metal-renderer-inventory.md":
                _add(findings, 834, rel, f"Missing {rel}.")
            continue
        if "renderer_metal" not in text or "Route B" not in text or "lumen-emu" not in text:
            _add(
                findings,
                834,
                rel,
                f"{rel} must mark renderer_metal as Route B fallback superseded by Route A (lumen-emu).",
            )
    return findings


def check_issue_829(root: Path) -> list[Finding]:
    """crates/runtime/src/pad/{hooks.rs,u2sniper.rs} // SAFETY: comments on every unsafe block."""
    findings: list[Finding] = []
    for rel in ("crates/runtime/src/pad/hooks.rs", "crates/runtime/src/pad/u2sniper.rs"):
        text = _read(root, rel)
        if text is None:
            _add(findings, 829, rel, f"Missing {rel}.")
            continue
        lines = text.splitlines()
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("//"):
                continue
            if re.search(r"\bunsafe\s*\{", line):
                if not _has_safety_comment(lines, idx):
                    _add(
                        findings,
                        829,
                        rel,
                        f"Line {idx + 1}: unsafe block missing // SAFETY: comment within 3 lines.",
                    )
    return findings


def check_issue_827(root: Path) -> list[Finding]:
    """std::os::* portability boundary across file.rs, trophy.rs, and recomp/src/guard.rs."""
    findings: list[Finding] = []
    for rel in (
        "crates/runtime/src/file.rs",
        "crates/runtime/src/file/tests.rs",
        "crates/runtime/src/trophy.rs",
    ):
        text = _read(root, rel)
        if text is None:
            _add(findings, 827, rel, f"Missing {rel}.")
            continue
        if "std::os::" in text:
            _add(
                findings,
                827,
                rel,
                f"Direct std::os:: import in {rel}; route through crates/runtime/src/os.rs (crate::os::*).",
            )

    guard_rel = "crates/recomp/src/guard.rs"
    guard_rs = _read(root, guard_rel)
    if guard_rs is None:
        _add(findings, 827, guard_rel, f"Missing {guard_rel}.")
    elif "std::os::unix::fs::symlink" in guard_rs:
        lines = guard_rs.splitlines()
        for idx, line in enumerate(lines):
            if "std::os::unix::fs::symlink" in line:
                window = "\n".join(lines[max(0, idx - 3) : idx + 1])
                if "#[cfg(unix)]" not in window:
                    _add(
                        findings,
                        827,
                        guard_rel,
                        f"Line {idx + 1}: std::os::unix::fs::symlink must be guarded by #[cfg(unix)].",
                    )
    return findings


def check_issue_619(root: Path) -> list[Finding]:
    """Stage 3.17e: delete unlinked src/*.c and src/*.h; port benchmark glue and bb_setjmp/bb_longjmp."""
    findings: list[Finding] = []
    legacy_c_files = (
        "src/runtime_memory.c",
        "src/runtime_fiber.c",
        "src/runtime_thread.c",
        "src/cpu_patch.c",
        "src/red_zone.c",
        "src/runtime_benchmark.c",
        "src/compat_win.c",
        "src/runtime.h",
    )
    for rel in legacy_c_files:
        if (root / rel).exists():
            _add(findings, 619, rel, f"Unlinked legacy file {rel} must be deleted in Stage 3.17e.")

    bench_rel = "crates/runtime/src/benchmark.rs"
    if _read(root, bench_rel) is None:
        _add(findings, 619, bench_rel, "Missing Rust benchmark glue crates/runtime/src/benchmark.rs.")

    os_rel, os_text = _first_existing(root, ("crates/runtime/src/os.rs", "crates/runtime/src/fiber.rs"))
    if os_rel is None or os_text is None:
        _add(findings, 619, "crates/runtime/src/os.rs", "Missing crates/runtime/src/os.rs or fiber.rs.")
    else:
        for sym in ("bb_setjmp", "bb_longjmp", "pread", "pwrite"):
            if sym not in os_text:
                _add(findings, 619, os_rel, f"Rust runtime must implement {sym}.")

    cmake_rel = "gpu/CMakeLists.txt"
    cmake = _read(root, cmake_rel)
    if cmake is None:
        _add(findings, 619, cmake_rel, f"Missing {cmake_rel}.")
    elif re.search(r"\bsrc/[A-Za-z0-9_]+\.c\b", cmake):
        _add(
            findings,
            619,
            cmake_rel,
            "gpu/CMakeLists.txt must not link any src/*.c files into uncharted-run.",
        )
    return findings


def check_issue_877(root: Path) -> list[Finding]:
    """M20 C-entry boundary for uncharted_run_main.c and cbindgen.toml _WIN32 16-export validation."""
    findings: list[Finding] = []
    c_entry_rel = "crates/runtime/c/uncharted_run_main.c"
    if (root / c_entry_rel).exists():
        ruled = False
        for doc_rel in ("SPEC.md", "docs/wave-trains-status.md", "docs/adr/0007-m20-c-entry.md"):
            text = _read(root, doc_rel)
            if text is not None and "uncharted_run_main.c" in text and "M20" in text:
                ruled = True
                break
        if not ruled:
            _add(
                findings,
                877,
                c_entry_rel,
                "uncharted_run_main.c exists without an explicit M20 C-entry boundary ruling.",
            )

    cbindgen_rel = "crates/runtime/cbindgen.toml"
    cbindgen = _read(root, cbindgen_rel)
    if cbindgen is None:
        _add(findings, 877, cbindgen_rel, f"Missing {cbindgen_rel}.")
    elif '"target_os = windows" = "_WIN32"' not in cbindgen:
        _add(
            findings,
            877,
            cbindgen_rel,
            'cbindgen.toml [defines] must set "target_os = windows" = "_WIN32".',
        )

    hdr_rel = "crates/runtime/include/uncharted_runtime.h"
    hdr = _read(root, hdr_rel)
    if hdr is None:
        _add(findings, 877, hdr_rel, f"Missing {hdr_rel}.")
    else:
        if "defined(__linux__) || defined(_WIN32)" not in hdr:
            _add(
                findings,
                877,
                hdr_rel,
                "uncharted_runtime.h must guard fiber/thread exports with defined(__linux__) || defined(_WIN32).",
            )
        required_exports = (
            "runtime_thread_tcb_offset",
            "runtime_thread_attach_host",
            "runtime_errno",
            "runtime_set_guest_fpu",
            "runtime_thread_spawn",
            "runtime_ndgi_set",
        )
        for export in required_exports:
            if export not in hdr:
                _add(findings, 877, hdr_rel, f"Missing guarded export declaration: {export}.")

    hdr_test_rel = "crates/runtime/tests/header.rs"
    hdr_test = _read(root, hdr_test_rel)
    if hdr_test is None:
        _add(findings, 877, hdr_test_rel, f"Missing {hdr_test_rel}.")
    elif "_WIN32" not in hdr_test:
        _add(findings, 877, hdr_test_rel, "header.rs must assert _WIN32 guard presence.")
    return findings


def check_issue_911(root: Path) -> list[Finding]:
    """Retire bb-probe, Linux UNCHARTED_GPU_BUILD/-no-pie/mallopt, Windows VEH/TEB, and 7 gameplay patches."""
    findings: list[Finding] = []
    for legacy in ("src/probe.c", "tools/gpu_capabilities.c"):
        if (root / legacy).exists():
            _add(findings, 911, legacy, f"Legacy file {legacy} must be retired.")

    pkg_rel, pkg_text = _first_existing(
        root,
        ("packaging/linux/package.sh", "packaging/rust_faces.sh"),
    )
    if pkg_rel is None or pkg_text is None:
        _add(findings, 911, "packaging/linux/package.sh", "Missing Linux packaging script.")
    elif "UNCHARTED_GPU_BUILD" not in pkg_text or "libbbgpu" not in pkg_text:
        _add(
            findings,
            911,
            pkg_rel,
            "Linux packaging must build/verify uncharted-run with UNCHARTED_GPU_BUILD and libbbgpu.",
        )

    cmd_rel = "crates/cli/src/commands.rs"
    cmd_rs = _read(root, cmd_rel)
    if cmd_rs is None:
        _add(findings, 911, cmd_rel, f"Missing {cmd_rel}.")
    else:
        if "bb-probe" in cmd_rs:
            _add(findings, 911, cmd_rel, "resolve_runtime must select uncharted-run, not bb-probe.")
        if "uncharted-run" not in cmd_rs:
            _add(findings, 911, cmd_rel, "resolve_runtime must reference uncharted-run.")

    build_rs = _read(root, "crates/runtime/build.rs") or ""
    loader_texts = []
    loader_dir = root / "crates/runtime/src/loader"
    if loader_dir.is_dir():
        for path in sorted(loader_dir.rglob("*.rs")):
            loader_texts.append(path.read_text(encoding="utf-8", errors="replace"))
    loader_single = _read(root, "crates/runtime/src/loader.rs")
    if loader_single is not None:
        loader_texts.append(loader_single)
    combined_loader = "\n".join(loader_texts)

    runtime_cfg = build_rs + "\n" + combined_loader
    for token in ("-no-pie", "mallopt", "M_ARENA_MAX", "M_MMAP_THRESHOLD"):
        if token not in runtime_cfg:
            _add(findings, 911, "crates/runtime/build.rs", f"Missing Linux runtime token: {token}.")
    for token in ("MiniDumpWriteDump", "BB_STRICT_HANDLES"):
        if token not in runtime_cfg:
            _add(findings, 911, "crates/runtime/build.rs", f"Missing Windows parity token: {token}.")
    if "gs:[0x08]" not in runtime_cfg and "gs:[0x10]" not in runtime_cfg and "16 MiB" not in runtime_cfg:
        _add(
            findings,
            911,
            "crates/runtime/src/loader/mod.rs",
            "Missing Windows TEB stack bounds (gs:[0x08]/gs:[0x10] or 16 MiB main stack).",
        )

    patches = (
        "patch_collection_skip",
        "patch_eop_tick_wait",
        "patch_job_sleep",
        "patch_null_binding_handler",
        "patch_job_lock_wait",
        "patch_u1_sticky",
        "patch_job_descriptor_guard",
    )
    for patch in patches:
        if patch not in combined_loader:
            _add(
                findings,
                911,
                "crates/runtime/src/loader/mod.rs",
                f"Missing gameplay-critical loader patch: {patch}.",
            )
    return findings


def check_issue_639(root: Path) -> list[Finding]:
    """Windows zip ships CLANG64 GPU-linked bin/uncharted-run.exe (vulkan-1.dll)."""
    findings: list[Finding] = []
    pkg_rel = "packaging/windows/package.sh"
    pkg = _read(root, pkg_rel)
    if pkg is None:
        _add(findings, 639, pkg_rel, f"Missing {pkg_rel}.")
    else:
        if "out/uncharted-run.exe" not in pkg or "$dest/bin/uncharted-run.exe" not in pkg:
            _add(
                findings,
                639,
                pkg_rel,
                "package.sh must copy out/uncharted-run.exe into $dest/bin/uncharted-run.exe.",
            )
        if "target/" in pkg and "uncharted-run.exe" in pkg:
            _add(
                findings,
                639,
                pkg_rel,
                "package.sh must not copy the unlinked cargo target/.../uncharted-run.exe stub.",
            )
        if "ldd" not in pkg:
            _add(findings, 639, pkg_rel, "package.sh must scan bin/uncharted-run.exe with ldd.")
        if "vulkan-1.dll" not in pkg or "SDL3" not in pkg:
            _add(
                findings,
                639,
                pkg_rel,
                "package.sh must verify vulkan-1.dll and SDL3 import presence.",
            )

    cmd_rel = "crates/cli/src/commands.rs"
    cmd_rs = _read(root, cmd_rel)
    if cmd_rs is None:
        _add(findings, 639, cmd_rel, f"Missing {cmd_rel}.")
    elif "bin/uncharted-run.exe" not in cmd_rs:
        _add(
            findings,
            639,
            cmd_rel,
            "resolve_runtime must resolve bin/uncharted-run.exe on Windows.",
        )
    return findings


_CHECKS = {
    834: check_issue_834,
    829: check_issue_829,
    827: check_issue_827,
    619: check_issue_619,
    877: check_issue_877,
    911: check_issue_911,
    639: check_issue_639,
}


def audit_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for issue in ISSUES:
        findings.extend(_CHECKS[issue](root))
    return findings


def build_report(root: Path) -> dict[str, object]:
    findings = audit_repo(root)
    error_count = sum(1 for f in findings if f.severity == "error")
    warning_count = sum(1 for f in findings if f.severity == "warning")
    by_issue = {
        str(issue): [f.to_dict() for f in findings if f.issue == issue]
        for issue in ISSUES
    }
    return {
        "wave": 65,
        "issues": list(ISSUES),
        "total_findings": len(findings),
        "error_count": error_count,
        "warning_count": warning_count,
        "clean": len(findings) == 0,
        "by_issue": by_issue,
        "findings": [f.to_dict() for f in findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 65 Wave 3 auditor (Apple ADR 0006, safety, portability, Stage 3.17e, Win32)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any finding (including warnings).")
    args = parser.parse_args(argv)

    report = build_report(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for f in report["findings"]:
            assert isinstance(f, dict)
            print(f"[#{f['issue']}] {f['severity'].upper()} {f['file']}: {f['message']}")
        print(
            f"Wave 65 summary: {report['total_findings']} findings "
            f"({report['error_count']} errors, {report['warning_count']} warnings)"
        )

    if args.strict:
        return 1 if report["total_findings"] > 0 else 0
    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
