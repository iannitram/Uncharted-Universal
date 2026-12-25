# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Waves 142-143 bbcpu TSC counter/lazy-flags/vec-clamp and bbrecomp TSV/path helpers.
# How it fits: Run locally or in CI with --root/--repo-root, --strict, and --json; zero subprocesses.
# What to read next: docs/wave142-146-imported-bbcpu-tsc-flags-bbrecomp-tsv-and-gpu-pacing.md.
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

    x86_sem = _read_text(root / "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    _check(checks, "x86_sem_exists", x86_sem is not None, "apple/vendor/bbcpu/src/cpu/x86_sem.h")
    if x86_sem is not None:
        _check(
            checks,
            "x86_sem_tsc_scale_counter",
            "static inline uint64_t bb_x86_tsc_scale_counter(" in x86_sem
            and "if (den == 0 || num == 0) return 0;" in x86_sem,
            "bb_x86_tsc_scale_counter with zero-divisor guard",
        )
        _check(
            checks,
            "x86_sem_lazy_flags",
            "BB_X86_FK_INC = 4" in x86_sem
            and "BB_X86_FK_DEC = 5" in x86_sem
            and "static inline uint64_t bb_x86_lazy_flags(" in x86_sem,
            "BB_X86_FK_* and bb_x86_lazy_flags",
        )
        _check(
            checks,
            "x86_sem_vec_clamp_bytes",
            "static inline int bb_x86_vec_clamp_bytes(int bytes, int cap)" in x86_sem,
            "bb_x86_vec_clamp_bytes",
        )

    rc_h = _read_text(root / "apple/vendor/bbcpu/src/recomp/rc.h")
    _check(checks, "rc_h_exists", rc_h is not None, "apple/vendor/bbcpu/src/recomp/rc.h")
    if rc_h is not None:
        _check(
            checks,
            "rc_h_delegates_lazy_flags",
            "return bb_x86_lazy_flags(kind, a, b, r, size, saved_cf, cpu_flags);" in rc_h,
            "rc_flags delegates to bb_x86_lazy_flags",
        )
        _check(
            checks,
            "rc_h_delegates_tsc_counter",
            "bb_x86_tsc_scale_counter(counter, __atomic_load_n(&num, __ATOMIC_RELAXED), d)" in rc_h,
            "rc_tsc delegates to bb_x86_tsc_scale_counter",
        )
        _check(
            checks,
            "rc_h_uses_vec_clamp",
            rc_h.count("bb_x86_vec_clamp_bytes(") >= 3,
            "rc_vld/rc_vst/rc_vset use bb_x86_vec_clamp_bytes",
        )

    interp_c = _read_text(root / "apple/vendor/bbcpu/src/cpu/interp.c")
    _check(checks, "interp_c_exists", interp_c is not None, "apple/vendor/bbcpu/src/cpu/interp.c")
    if interp_c is not None:
        _check(
            checks,
            "interp_c_delegates_tsc_counter",
            "return bb_x86_tsc_scale_counter(counter, num, den);" in interp_c,
            "bbcpu_tsc delegates to bb_x86_tsc_scale_counter",
        )
        _check(
            checks,
            "interp_c_delegates_lazy_flags",
            "bb_x86_lazy_flags(BB_X86_FK_LOGIC," in interp_c
            and "bb_x86_lazy_flags(BB_X86_FK_INC," in interp_c
            and "bb_x86_lazy_flags(BB_X86_FK_DEC," in interp_c,
            "interp.c routes LOGIC/INC/DEC flags through bb_x86_lazy_flags",
        )

    interp_vec = _read_text(root / "apple/vendor/bbcpu/src/cpu/interp_vec.c")
    _check(checks, "interp_vec_exists", interp_vec is not None, "apple/vendor/bbcpu/src/cpu/interp_vec.c")
    if interp_vec is not None:
        _check(
            checks,
            "interp_vec_clamps_vread_vwrite",
            interp_vec.count("bb_x86_vec_clamp_bytes(") >= 3
            and "(const void *)(uintptr_t)bbcpu_addr(" in interp_vec
            and "(void *)(uintptr_t)bbcpu_addr(" in interp_vec,
            "interp_vec.c vread/vwrite clamp bytes and cast via uintptr_t",
        )

    bbcpu_vendor = _read_text(root / "apple/vendor/bbcpu/VENDOR.txt")
    _check(checks, "bbcpu_vendor_wave142", bbcpu_vendor is not None and "Wave 142 (#928)" in bbcpu_vendor, "bbcpu VENDOR.txt Wave 142")

    test_bbcpu = _read_text(root / "apple/vendor/bbcpu/tests/test_wave17_bbcpu.c")
    _check(
        checks,
        "test_bbcpu_wave142",
        test_bbcpu is not None
        and "bb_x86_tsc_scale_counter(" in test_bbcpu
        and "test_wave17_bbcpu_wave142:" in test_bbcpu
        and "test_wave17_bbcpu: %d/8 passed" in test_bbcpu,
        "test_wave17_bbcpu.c covers Wave 142 helpers and preserves 8 passed summary",
    )

    elf64 = _read_text(root / "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    _check(checks, "elf64_exists", elf64 is not None, "apple/vendor/bloodborne-recomp/include/bbrecomp_elf64.h")
    if elf64 is not None:
        _check(checks, "elf64_setjmp_fn", "static inline int bbrecomp_is_setjmp_symbol(" in elf64, "bbrecomp_is_setjmp_symbol")
        _check(
            checks,
            "elf64_parent_dir_fn",
            "static inline int bbrecomp_parent_dir_prefix(" in elf64
            and "if (prefix_len >= out_cap)" in elf64,
            "truncation-safe bbrecomp_parent_dir_prefix",
        )
        _check(
            checks,
            "elf64_tsv_pair_fn",
            "static inline int bbrecomp_parse_tsv_u64_pair(" in elf64
            and "(UINT64_MAX - (uint64_t)d) / (uint64_t)base" in elf64,
            "overflow-safe bbrecomp_parse_tsv_u64_pair",
        )

    bbrecomp_c = _read_text(root / "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c")
    _check(checks, "bbrecomp_c_exists", bbrecomp_c is not None, "apple/vendor/bloodborne-recomp/tools/recomp/bbrecomp.c")
    if bbrecomp_c is not None:
        _check(
            checks,
            "bbrecomp_c_xrealloc",
            "static void *bbrecomp_xrealloc_array(" in bbrecomp_c
            and "SIZE_MAX / elem_size" in bbrecomp_c
            and bbrecomp_c.count("bbrecomp_xrealloc_array(") >= 7,
            "bbrecomp.c routes dynamic tables through OOM-safe bbrecomp_xrealloc_array",
        )
        _check(
            checks,
            "bbrecomp_c_uses_tsv_and_dir_helpers",
            "bbrecomp_parent_dir_prefix(argv[2], dir, sizeof(dir))" in bbrecomp_c
            and "bbrecomp_is_setjmp_symbol(name)" in bbrecomp_c
            and bbrecomp_c.count("bbrecomp_parse_tsv_u64_pair(") >= 2,
            "bbrecomp.c uses parent_dir_prefix, is_setjmp_symbol, and parse_tsv_u64_pair",
        )
        _check(
            checks,
            "bbrecomp_c_shard_truncation_guard",
            "if (stem >= sizeof(path) - 24u)" in bbrecomp_c
            and "if (shard_len < 0 || (size_t)shard_len >= sizeof(path))" in bbrecomp_c,
            "Carbon-64 shard path truncation guard before fopen",
        )

    bbrecomp_vendor = _read_text(root / "apple/vendor/bloodborne-recomp/VENDOR.txt")
    _check(checks, "bbrecomp_vendor_wave143", bbrecomp_vendor is not None and "Wave 143 (#929)" in bbrecomp_vendor, "bloodborne-recomp VENDOR.txt Wave 143")

    test_bbrecomp = _read_text(root / "apple/vendor/bloodborne-recomp/tests/test_wave17_bbrecomp.c")
    _check(
        checks,
        "test_bbrecomp_wave143",
        test_bbrecomp is not None
        and "bbrecomp_parse_tsv_u64_pair(" in test_bbrecomp
        and "bbrecomp_parent_dir_prefix(" in test_bbrecomp
        and "test_wave17_bbrecomp: %d/3 passed" in test_bbrecomp,
        "test_wave17_bbrecomp.c covers Wave 143 helpers and preserves 3 passed summary",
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
    parser = argparse.ArgumentParser(description="Audit Waves 142-143 bbcpu and bbrecomp contracts.")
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
