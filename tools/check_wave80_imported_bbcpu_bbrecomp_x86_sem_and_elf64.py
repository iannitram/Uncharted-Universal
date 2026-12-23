# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 80 bbcpu x86 semantics, weak defaults, ELF64 header, and live invariants.
# How it fits: Run by CI and tests/test_wave80_imported_bbcpu_bbrecomp_x86_sem_and_elf64.py with --root/--repo-root/--json/--strict.
# What to read next: apple/vendor/bbcpu/src/cpu/x86_sem.h and apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h.
"""Wave 80 audit for imported bbcpu and bloodborne-recomp C helpers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

WAVE = 80
ISSUES = (928, 929, 878, 880, 874, 873, 860)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(name: str, issue: int, passed: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "issue": issue, "ok": bool(passed), "detail": detail}


def audit_repo(root: Path) -> dict[str, Any]:
    root = Path(root)
    checks: list[dict[str, Any]] = []

    x86_sem_path = root / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
    x86_sem = _read_text(x86_sem_path)
    checks.append(
        _check(
            "x86_sem_cc_eval",
            928,
            x86_sem is not None
            and "bb_x86_cc_eval(" in x86_sem
            and "bb_x86_cc_of(" in x86_sem
            and "bb_x86_is_string_mnemonic(" in x86_sem
            and "bb_x86_string_width(" in x86_sem,
            "x86_sem.h defines bb_x86_cc_eval and Zydis-guarded helpers",
        )
    )

    rc_h = _read_text(root / "apple/vendor/bbcpu/src/recomp/rc.h")
    checks.append(
        _check(
            "rc_h_uses_x86_sem",
            928,
            rc_h is not None and '../cpu/x86_sem.h' in rc_h and "bb_x86_cc_eval(" in rc_h,
            "rc.h includes ../cpu/x86_sem.h and delegates rc_cond to bb_x86_cc_eval",
        )
    )

    cpu_c = _read_text(root / "apple/vendor/bbcpu/src/cpu/cpu.c")
    checks.append(
        _check(
            "cpu_c_weak_defaults",
            929,
            cpu_c is not None
            and "__attribute__((weak))" in cpu_c
            and "runtime_low_map(" in cpu_c
            and "bb_image_base" in cpu_c,
            "cpu.c defines weak defaults for bb_image_base and runtime_low_map",
        )
    )

    elf64_h = _read_text(root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    checks.append(
        _check(
            "bbrecomp_elf64_header",
            929,
            elf64_h is not None
            and "bbrecomp_elf64_valid_phdrs(" in elf64_h
            and "PT_LOAD = 1" in elf64_h
            and "PT_GNU_EH_FRAME = 0x6474e550" in elf64_h
            and "PF_X = 1" in elf64_h,
            "bbrecomp_elf64.h defines portable ELF64 types, enum, and validator",
        )
    )

    host_c = _read_text(root / "tests/recomp/host.c")
    checks.append(
        _check(
            "recomp_host_uses_elf64_header",
            929,
            host_c is not None
            and "bbrecomp_elf64.h" in host_c
            and "bbrecomp_elf64_valid_phdrs(" in host_c
            and "extern uint64_t bb_image_base;" in host_c,
            "tests/recomp/host.c uses bbrecomp_elf64.h and extern bb_image_base",
        )
    )

    backend_c = _read_text(root / "tests/apple_nojit/backend_bbcpu.c")
    checks.append(
        _check(
            "backend_bbcpu_uses_weak_defaults",
            929,
            backend_c is not None
            and "extern uint64_t bb_image_base;" in backend_c
            and "MAP_FAILED" not in backend_c,
            "tests/apple_nojit/backend_bbcpu.c omits duplicate stubs and MAP_FAILED",
        )
    )

    apple_mem = _read_text(root / "crates/runtime/src/memory/apple.rs")
    checks.append(
        _check(
            "runtime_memory_apple_nonempty",
            878,
            apple_mem is not None and len(apple_mem.strip()) > 0,
            "crates/runtime/src/memory/apple.rs exists and is non-empty",
        )
    )

    bbcpu_h = _read_text(root / "apple/vendor/bbcpu/src/cpu/bbcpu.h")
    checks.append(
        _check(
            "bbcpu_h_declares_call",
            880,
            bbcpu_h is not None and "bbcpu_call" in bbcpu_h,
            "apple/vendor/bbcpu/src/cpu/bbcpu.h declares bbcpu_call",
        )
    )

    pipeline_rs = _read_text(root / "crates/recomp/src/pipeline.rs")
    checks.append(
        _check(
            "recomp_pipeline_nonempty",
            874,
            pipeline_rs is not None and len(pipeline_rs.strip()) > 0,
            "crates/recomp/src/pipeline.rs exists and is non-empty",
        )
    )

    prepare_rs = _read_text(root / "crates/core/src/prepare.rs")
    checks.append(
        _check(
            "core_prepare_nonempty",
            873,
            prepare_rs is not None and len(prepare_rs.strip()) > 0,
            "crates/core/src/prepare.rs exists and is non-empty",
        )
    )

    run_sh = _read_text(root / "tests/apple_nojit/run.sh")
    checks.append(
        _check(
            "apple_nojit_run_sh_bbcpu",
            860,
            run_sh is not None and "bbcpu" in run_sh,
            "tests/apple_nojit/run.sh references bbcpu",
        )
    )

    failures = [c for c in checks if not c["ok"]]
    return {
        "wave": WAVE,
        "issues": list(ISSUES),
        "ok": len(failures) == 0,
        "checks": checks,
        "failures": failures,
    }


run_audit = audit_repo


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit Wave 80 bbcpu and ELF64 invariants.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root path.")
    parser.add_argument("--repo-root", dest="repo_root", type=Path, default=None, help="Alias for --root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero on any failure.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    target = args.root if args.root is not None else args.repo_root
    if target is None:
        target = Path(__file__).resolve().parent.parent
    report = audit_repo(target)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"wave80: {status} ({len(report['checks']) - len(report['failures'])}/{len(report['checks'])})")
        for item in report["failures"]:
            print(f"  FAIL [#{item['issue']}] {item['name']}: {item['detail']}")
    if args.strict or not report["ok"]:
        return 0 if report["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
