# Teaching guide — What it does: Audits legacy uncharted_pc per-game save isolation (#1022), cross-platform CI/release gates (#913, #859), and stale crate docstrings/VM code-map (#828).
# How it fits: Pure stdlib read-only Wave 5 checker for Wave Train 17; report mode exits 0 and --strict exits 1 when open gaps remain.
# What to read next: tests/test_wave47_legacy_saves_and_release_gates.py and docs/code-map.md.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _make_check(
    check_id: str,
    issue: str,
    status: str,
    summary: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": check_id,
        "issue": issue,
        "status": status,  # "pass" | "gap" | "missing"
        "summary": summary,
        "evidence": evidence,
    }


def check_per_game_save_folders(root: Path) -> dict[str, Any]:
    """Audit #1022: per-game save directory isolation and legacy uncharted_pc compatibility."""
    saves_rs = _read_text(root / "crates/core/src/saves.rs")
    if saves_rs is None:
        return _make_check(
            "per_game_save_folders_1022",
            "#1022",
            "missing",
            "crates/core/src/saves.rs not found under root",
            {},
        )

    has_relay_saves_dir = "relay_saves_dir" in saves_rs
    has_save_prefix = "save_prefix" in saves_rs or "SAVEDATA0" in saves_rs
    has_game_isolation = bool(
        re.search(r"split_saves|save_root|game\.name\(\)|game_of_entry", saves_rs)
    )
    has_legacy_marker = "uncharted_pc" in saves_rs

    evidence: dict[str, Any] = {
        "saves_rs_present": True,
        "has_relay_saves_dir": has_relay_saves_dir,
        "has_save_prefix": has_save_prefix,
        "has_game_isolation": has_game_isolation,
        "has_legacy_uncharted_pc_marker": has_legacy_marker,
    }
    gaps: list[str] = []
    if not has_relay_saves_dir:
        gaps.append("crates/core/src/saves.rs missing relay_saves_dir")
    if not has_save_prefix:
        gaps.append("crates/core/src/saves.rs missing per-game save_prefix / SAVEDATA0N mapping")
    if not has_game_isolation:
        gaps.append("crates/core/src/saves.rs missing per-game directory isolation helpers")
    if not has_legacy_marker:
        gaps.append("crates/core/src/saves.rs has no legacy uncharted_pc (#83) migration/compat marker")

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "per-game save isolation and legacy uncharted_pc marker verified in saves.rs"
    )
    return _make_check("per_game_save_folders_1022", "#1022", status, summary, evidence)


def check_cross_platform_ci_and_m9_gates(root: Path) -> dict[str, Any]:
    """Audit #913: ci_unittest platforms, expected-test-skips keys, and check_no_game_data coverage."""
    ci_unittest = _read_text(root / "tools/ci_unittest.py")
    skips_raw = _read_text(root / "tools/expected-test-skips.json")
    check_no_game_data = _read_text(root / "tools/check_no_game_data.sh")
    linux_pkg = _read_text(root / "packaging/linux/package.sh")
    win_pkg = _read_text(root / "packaging/windows/package.sh")

    if all(t is None for t in (ci_unittest, skips_raw, check_no_game_data, linux_pkg, win_pkg)):
        return _make_check(
            "cross_platform_ci_unittest_and_m9_gates_913",
            "#913",
            "missing",
            "CI unittest and M9 release-gate files not found under root",
            {},
        )

    evidence: dict[str, Any] = {}
    gaps: list[str] = []

    if ci_unittest is None:
        gaps.append("missing tools/ci_unittest.py")
        evidence["ci_unittest_platforms"] = []
    else:
        found_platforms = [
            plat
            for plat in ("linux", "windows", "macos")
            if re.search(rf'["\']{plat}["\']', ci_unittest)
        ]
        evidence["ci_unittest_platforms"] = found_platforms
        missing_plats = [p for p in ("linux", "windows", "macos") if p not in found_platforms]
        if missing_plats:
            gaps.append(f"tools/ci_unittest.py missing --platform choices: {', '.join(missing_plats)}")

    if skips_raw is None:
        gaps.append("missing tools/expected-test-skips.json")
        evidence["expected_skips_platforms"] = []
    else:
        try:
            skips_data = json.loads(skips_raw)
        except json.JSONDecodeError:
            skips_data = {}
        keys = [k for k in ("linux", "windows", "macos") if k in skips_data]
        evidence["expected_skips_platforms"] = keys
        missing_keys = [k for k in ("linux", "windows", "macos") if k not in keys]
        if missing_keys:
            gaps.append(
                f"tools/expected-test-skips.json missing platform keys: {', '.join(missing_keys)}"
            )

    if check_no_game_data is None:
        gaps.append("missing tools/check_no_game_data.sh")
        evidence["check_no_game_data_tar_gz"] = False
    else:
        has_tar_gz = ".tar.gz" in check_no_game_data
        evidence["check_no_game_data_tar_gz"] = has_tar_gz
        if not has_tar_gz:
            gaps.append("tools/check_no_game_data.sh lacks .tar.gz archive coverage")

    linux_invokes = linux_pkg is not None and "check_no_game_data.sh" in linux_pkg
    win_invokes = win_pkg is not None and "check_no_game_data.sh" in win_pkg
    evidence["linux_package_runs_gate"] = linux_invokes
    evidence["windows_package_runs_gate"] = win_invokes
    if not linux_invokes:
        gaps.append("packaging/linux/package.sh does not invoke check_no_game_data.sh")
    if not win_invokes:
        gaps.append("packaging/windows/package.sh does not invoke check_no_game_data.sh")

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "cross-platform ci_unittest, expected-test-skips, and M9 release gates verified"
    )
    return _make_check(
        "cross_platform_ci_unittest_and_m9_gates_913",
        "#913",
        status,
        summary,
        evidence,
    )


def check_apple_ci_nojit_and_licence_gates(root: Path) -> dict[str, Any]:
    """Audit #859: vendored bbcpu in apple_nojit, Darwin target flag, and recomp licence scans."""
    apple_nojit = _read_text(root / "tests/apple_nojit/run.sh")
    mac_bundle = _read_text(root / "packaging/macos/bundle.sh")
    rust_licences = _read_text(root / "packaging/rust_licences.py")
    licence_check = _read_text(root / "packaging/licence_check.py")

    if all(t is None for t in (apple_nojit, mac_bundle, rust_licences, licence_check)):
        return _make_check(
            "apple_ci_nojit_and_licence_gates_859",
            "#859",
            "missing",
            "Apple CI no-JIT and licence-gate files not found under root",
            {},
        )

    evidence: dict[str, Any] = {}
    gaps: list[str] = []

    if apple_nojit is None:
        gaps.append("missing tests/apple_nojit/run.sh")
        evidence["apple_nojit_uses_vendored_bbcpu"] = False
        evidence["apple_nojit_clones_github"] = False
    else:
        uses_vendored = "apple/vendor/bbcpu" in apple_nojit
        clones_github = bool(re.search(r"git\s+clone.*github\.com", apple_nojit, re.IGNORECASE))
        evidence["apple_nojit_uses_vendored_bbcpu"] = uses_vendored
        evidence["apple_nojit_clones_github"] = clones_github
        if clones_github or not uses_vendored:
            gaps.append("tests/apple_nojit/run.sh should use vendored apple/vendor/bbcpu instead of cloning GitHub")

    if mac_bundle is None or "--target aarch64-apple-darwin" not in mac_bundle:
        gaps.append("packaging/macos/bundle.sh missing --target aarch64-apple-darwin")
        evidence["mac_bundle_has_darwin_target"] = False
    else:
        evidence["mac_bundle_has_darwin_target"] = True

    if rust_licences is None or "uncharted_recomp" not in rust_licences:
        gaps.append("packaging/rust_licences.py missing uncharted_recomp coverage")
        evidence["rust_licences_has_recomp"] = False
    else:
        evidence["rust_licences_has_recomp"] = True

    if licence_check is None or "crates/recomp" not in licence_check:
        gaps.append("packaging/licence_check.py missing crates/recomp scan coverage")
        evidence["licence_check_has_recomp"] = False
    else:
        evidence["licence_check_has_recomp"] = True

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "Apple no-JIT vendored bbcpu, Darwin target, and recomp licence gates clean"
    )
    return _make_check("apple_ci_nojit_and_licence_gates_859", "#859", status, summary, evidence)


def check_crate_root_docstrings_and_vm_codemap(root: Path) -> dict[str, Any]:
    """Audit #828: stale skeleton/pending docstrings and omitted app/src/vm/* files in code-map.md."""
    core_lib = _read_text(root / "crates/core/src/lib.rs")
    runtime_lib = _read_text(root / "crates/runtime/src/lib.rs")
    runtime_mem = _read_text(root / "crates/runtime/src/memory.rs")
    runtime_mem_linux = _read_text(root / "crates/runtime/src/memory/linux.rs")
    code_map = _read_text(root / "docs/code-map.md")

    if all(
        t is None
        for t in (core_lib, runtime_lib, runtime_mem, runtime_mem_linux, code_map)
    ):
        return _make_check(
            "crate_root_docstrings_and_vm_codemap_828",
            "#828",
            "missing",
            "Crate-root source files and docs/code-map.md not found under root",
            {},
        )

    evidence: dict[str, Any] = {}
    gaps: list[str] = []

    if core_lib is not None:
        stale = [tok for tok in ("planned", "no dependencies") if tok in core_lib]
        evidence["core_lib_stale_tokens"] = stale
        if stale:
            gaps.append(f"crates/core/src/lib.rs contains stale tokens: {', '.join(stale)}")

    if runtime_lib is not None:
        stale = [
            tok
            for tok in (
                "loader are still pending",
                "has no game loader yet",
                "# Remaining planned modules",
            )
            if tok in runtime_lib
        ]
        evidence["runtime_lib_stale_tokens"] = stale
        if stale:
            gaps.append(f"crates/runtime/src/lib.rs contains stale tokens: {', '.join(stale)}")

    if runtime_mem is not None:
        has_stale = "build the table only" in runtime_mem
        evidence["memory_rs_stale_table_only"] = has_stale
        if has_stale:
            gaps.append("crates/runtime/src/memory.rs contains stale 'build the table only'")

    if runtime_mem_linux is not None:
        has_stale = "src/runtime_fault.c" in runtime_mem_linux
        evidence["memory_linux_rs_stale_fault_c"] = has_stale
        if has_stale:
            gaps.append("crates/runtime/src/memory/linux.rs references deleted src/runtime_fault.c")

    if code_map is not None:
        missing_vm = [
            name
            for name in ("vm/about.rs", "vm/fleet.rs", "vm/mod.rs")
            if name not in code_map
        ]
        evidence["code_map_missing_vm_files"] = missing_vm
        if missing_vm:
            gaps.append(f"docs/code-map.md omits: {', '.join(missing_vm)}")

    status = "gap" if gaps else "pass"
    summary = (
        "; ".join(gaps)
        if gaps
        else "crate-root docstrings and docs/code-map.md app/src/vm entries clean"
    )
    return _make_check(
        "crate_root_docstrings_and_vm_codemap_828",
        "#828",
        status,
        summary,
        evidence,
    )


def run_audit(root: Path) -> dict[str, Any]:
    checks = [
        check_per_game_save_folders(root),
        check_cross_platform_ci_and_m9_gates(root),
        check_apple_ci_nojit_and_licence_gates(root),
        check_crate_root_docstrings_and_vm_codemap(root),
    ]
    open_gaps = sum(1 for c in checks if c["status"] != "pass")
    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(root),
        "checks": checks,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "open_gaps": open_gaps,
        },
    }


def _print_text_report(report: dict[str, Any]) -> None:
    print(f"Legacy saves / release gates / docstrings audit ({report['root']})")
    for chk in report["checks"]:
        print(f"  [{chk['status'].upper()}] {chk['id']} ({chk['issue']}): {chk['summary']}")
    s = report["summary"]
    print(f"Summary: {s['passed']}/{s['total']} passed, {s['open_gaps']} open gap(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit per-game saves (#1022), cross-platform release gates (#913, #859), and crate docstrings (#828)."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any open gap exists")
    args = parser.parse_args(argv)

    report = run_audit(args.root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        _print_text_report(report)

    if args.strict and report["summary"]["open_gaps"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
