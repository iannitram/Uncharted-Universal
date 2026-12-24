# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 132-133 bbcpu F16C/minmax/rc.h and bbrecomp RIP window contracts.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave132-136-imported-bbcpu-f16c-bbrecomp-rip-movie-fit-and-peers.md.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _check(checks: list[dict[str, Any]], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "ok": ok, "detail": detail})


def audit(root: Path, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    x86_sem_path = root / "apple/vendor/bbcpu/src/cpu/x86_sem.h"
    x86_sem = _read_text(x86_sem_path)
    _check(checks, "x86_sem_exists", x86_sem is not None, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    if x86_sem is not None:
        _check(checks, "x86_sem_string_h", "#include <string.h>" in x86_sem, "memcpy header")
        for sym in (
            "bb_x86_fminf(",
            "bb_x86_fmaxf(",
            "bb_x86_fmind(",
            "bb_x86_fmaxd(",
            "bb_x86_f32_to_f16(",
            "bb_x86_f16_to_f32(",
        ):
            _check(checks, f"x86_sem_{sym.rstrip('(')}", sym in x86_sem, sym)
        _check(checks, "x86_sem_qnan_payload", "0x0200u | (mant >> 13)" in x86_sem, "F16C qNaN payload")

    interp_vec_path = root / "apple/vendor/bbcpu/src/cpu/interp_vec.c"
    interp_vec = _read_text(interp_vec_path)
    _check(checks, "interp_vec_exists", interp_vec is not None, "apple/vendor/bbcpu/src/cpu/interp_vec.c")
    if interp_vec is not None:
        for sym in (
            "return bb_x86_fminf(a, b);",
            "return bb_x86_fmaxf(a, b);",
            "return bb_x86_fmind(a, b);",
            "return bb_x86_fmaxd(a, b);",
            "return bb_x86_f32_to_f16(value);",
            "return bb_x86_f16_to_f32(h);",
        ):
            _check(checks, f"interp_vec_delegates_{sym.split('(')[0].split()[-1]}", sym in interp_vec, sym)
        _check(
            checks,
            "interp_vec_legacy_wave102",
            all(
                tok in interp_vec
                for tok in (
                    "bb_x86_f2i32(",
                    "bb_x86_f2i64(",
                    "bb_x86_round_mode(",
                    "bb_x86_fcompare(",
                    "bb_x86_comis_flags(",
                )
            ),
            "legacy Wave 102 delegations retained",
        )

    rc_h_path = root / "apple/vendor/bbcpu/src/recomp/rc.h"
    rc_h = _read_text(rc_h_path)
    _check(checks, "rc_h_exists", rc_h is not None, "apple/vendor/bbcpu/src/recomp/rc.h")
    if rc_h is not None:
        _check(checks, "rc_h_uintptr_vld", "(const void *)(uintptr_t)address" in rc_h, "rc_vld uintptr_t cast")
        _check(checks, "rc_h_uintptr_vst", "(void *)(uintptr_t)address" in rc_h, "rc_vst uintptr_t cast")
        _check(
            checks,
            "rc_h_clamp_size",
            "if (size <= 0) return" in rc_h and "if (size > (int)sizeof(v.b))" in rc_h,
            "rc_vld/rc_vst size clamp",
        )
        _check(
            checks,
            "rc_h_clamp_vset",
            "if (!d) return;" in rc_h and "if (bytes < 0) bytes = 0;" in rc_h and "if (bytes > (int)sizeof(d->b))" in rc_h,
            "rc_vset NULL + bytes clamp",
        )
        for sym in ("rc_fminf(", "rc_fmaxf(", "rc_fmind(", "rc_fmaxd(", "rc_f32_to_f16(", "rc_f16_to_f32("):
            _check(checks, f"rc_h_{sym.rstrip('(')}", sym in rc_h, sym)

    bbcpu_vendor = _read_text(root / "apple/vendor/bbcpu/VENDOR.txt")
    _check(checks, "bbcpu_vendor_wave132", bbcpu_vendor is not None and "Wave 132 (#928)" in bbcpu_vendor, "bbcpu VENDOR.txt Wave 132")

    test_bbcpu = _read_text(root / "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c")
    _check(
        checks,
        "test_bbcpu_wave132",
        test_bbcpu is not None
        and "test_f16c_and_minmax_sem_parity" in test_bbcpu
        and "test_wave17_bbcpu: %d/8 passed" in test_bbcpu,
        "test_wave17_bbcpu.c has Wave 132 test and preserves 8 passed summary",
    )

    elf64_path = root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h"
    elf64 = _read_text(elf64_path)
    _check(checks, "elf64_exists", elf64 is not None, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    if elf64 is not None:
        _check(checks, "elf64_rip_fn", "bbrecomp_valid_rip_window(" in elf64, "bbrecomp_valid_rip_window")
        _check(checks, "elf64_rip_null_guard", "if (page == 0) return 0;" in elf64, "NULL page rejection")
        _check(
            checks,
            "elf64_rip_overflow_guard",
            "UINT64_MAX - (uint64_t)window_bytes" in elf64 and "UINT64_MAX - (uint64_t)access_bytes" in elf64,
            "overflow guards",
        )

    fuzz_path = root / "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c"
    fuzz = _read_text(fuzz_path)
    _check(checks, "fuzz_exists", fuzz is not None, "apple/vendor/bloodborne-recomp/tests/fuzz_recomp.c")
    if fuzz is not None:
        _check(checks, "fuzz_uses_rip_helper", "bbrecomp_valid_rip_window(" in fuzz, "map_rip_target delegates")
        _check(checks, "fuzz_uintptr_mmap", "mmap((void *)(uintptr_t)page" in fuzz, "mmap uintptr_t cast")
        _check(checks, "fuzz_legacy_gpr64", "bbrecomp_gpr64_index_range(" in fuzz, "legacy Wave 113 helper retained")

    bbrecomp_vendor = _read_text(root / "apple/vendor/bloodborne-recomp/VENDOR.txt")
    _check(checks, "bbrecomp_vendor_wave133", bbrecomp_vendor is not None and "Wave 133 (#929)" in bbrecomp_vendor, "bloodborne-recomp VENDOR.txt Wave 133")

    test_bbrecomp = _read_text(root / "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c")
    _check(
        checks,
        "test_bbrecomp_wave133",
        test_bbrecomp is not None
        and "test_rip_window_helpers" in test_bbrecomp
        and "test_wave17_bbrecomp: %d/3 passed" in test_bbrecomp,
        "test_wave17_bbrecomp.c has Wave 133 test and preserves 3 passed summary",
    )

    failed = [c for c in checks if not c["ok"]]
    return {
        "ok": len(failed) == 0,
        "strict": strict,
        "total": len(checks),
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Waves 132-133 bbcpu and bbrecomp contracts.")
    parser.add_argument("--root", "--repo-root", dest="root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    result = audit(args.root, strict=args.strict)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in result["checks"]:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"[{status}] {item['id']}: {item['detail']}")
        print(f"Summary: {result['passed']}/{result['total']} checks passed")
    return 0 if (result["ok"] or not args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
